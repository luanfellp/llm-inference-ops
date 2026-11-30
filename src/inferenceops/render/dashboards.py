"""Generate Grafana dashboards (spec §14). Output is committed in monitoring/grafana/dashboards/.

Rules: explicit units, no zero-filling of absent data, source_kind is single-select so synthetic
and native series are never summed together, every panel says which source it shows.
"""

from __future__ import annotations

import json
from pathlib import Path

DS = {"type": "prometheus", "uid": "${datasource}"}
# First variable of every dashboard: lets an existing Grafana pick the InferenceOps Prometheus
# instead of whatever datasource happens to have a fixed UID.
DATASOURCE_VAR = {"name": "datasource", "label": "Prometheus", "type": "datasource",
                  "query": "prometheus", "current": {}, "hide": 0, "refresh": 1,
                  "regex": "", "options": []}
OUT_DIR = Path(__file__).resolve().parents[3] / "monitoring" / "grafana" / "dashboards"
NO_DATA = "No data (absent ≠ 0)"
FILTER = ('environment=~"$environment",service_id=~"$service_id",'
          'deployment_id=~"$deployment_id",engine_instance_id=~"$engine_instance_id",'
          'engine=~"$engine",model_alias=~"$model_alias",source_kind="$source_kind"')
UP = f'up{{job=~"inferenceops-.*",{FILTER}}}'
TOK_S = "suffix: tok/s"


def _var(name: str, multi: bool = True) -> dict:
    return {
        "name": name, "label": name, "type": "query", "datasource": DS,
        "query": {"query": f"label_values(inferenceops:target_expected, {name})",
                  "refId": f"var-{name}"},
        "refresh": 2, "multi": multi, "includeAll": multi, "sort": 1,
        **({"current": {"text": "All", "value": "$__all"}} if multi else {}),
    }


def _templating() -> dict:
    names = ["environment", "service_id", "deployment_id", "engine_instance_id", "engine",
             "model_alias"]
    return {"list": [_var(n) for n in names] + [_var("source_kind", multi=False)]}


class _Layout:
    def __init__(self) -> None:
        self.x = self.y = self.row_h = 0
        self.next_id = 1

    def place(self, w: int, h: int) -> dict:
        if self.x + w > 24:
            self.x, self.y, self.row_h = 0, self.y + self.row_h, 0
        pos = {"x": self.x, "y": self.y, "w": w, "h": h}
        self.x += w
        self.row_h = max(self.row_h, h)
        return pos

    def nid(self) -> int:
        self.next_id += 1
        return self.next_id - 1


def _targets(exprs: list[tuple[str, str]], instant: bool = False, table: bool = False) -> list:
    return [{"datasource": DS, "expr": e, "legendFormat": legend, "refId": chr(65 + i),
             "instant": instant, "range": not instant,
             **({"format": "table"} if table else {})}
            for i, (e, legend) in enumerate(exprs)]


def panel(lay: _Layout, kind: str, title: str, desc: str, exprs: list[tuple[str, str]],
          w: int = 12, h: int = 8, unit: str | None = None, mappings: list | None = None,
          instant: bool = False, table: bool = False, extra: dict | None = None) -> dict:
    defaults: dict = {"noValue": NO_DATA}
    if unit:
        defaults["unit"] = unit
    if mappings:
        defaults["mappings"] = mappings
    if kind == "timeseries":
        defaults["custom"] = {"spanNulls": False, "insertNulls": False, "showPoints": "never"}
    p = {"id": lay.nid(), "type": kind, "title": title, "description": desc, "datasource": DS,
         "gridPos": lay.place(w, h), "targets": _targets(exprs, instant, table),
         "fieldConfig": {"defaults": defaults, "overrides": []}, "options": {}}
    if kind == "stat":
        p["options"] = {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": "background", "graphMode": "none", "textMode": "value_and_name"}
    if extra:
        for k, v in extra.items():
            p[k] = v if not isinstance(v, dict) else {**p.get(k, {}), **v}
    return p


def text(lay: _Layout, title: str, content: str, w: int = 24, h: int = 3) -> dict:
    return {"id": lay.nid(), "type": "text", "title": title, "gridPos": lay.place(w, h),
            "options": {"mode": "markdown", "content": content}}


def _map(value: str, label: str, color: str) -> dict:
    return {"type": "value", "options": {value: {"text": label, "color": color, "index": 0}}}


UP_MAP = [_map("1", "SCRAPE OK", "green"), _map("0", "SCRAPE FAILED", "red")]
STATE_MAP = UP_MAP + [_map("-1", "NOT DISCOVERED", "orange")]
HIDE_COLS = {"id": "organize", "options": {"excludeByName": {"Time": True, "__name__": True,
                                                             "Value": True}}}


def _dashboard(uid: str, title: str, desc: str, panels: list[dict], links: list | None = None):
    return {
        "uid": uid, "title": title, "description": desc, "tags": ["inferenceops"],
        "editable": True, "schemaVersion": 39, "version": 1, "time": {"from": "now-30m",
                                                                      "to": "now"},
        "refresh": "15s", "timezone": "utc", "templating": _templating(), "panels": panels,
        "links": links or [{"title": "InferenceOps", "type": "dashboards",
                            "tags": ["inferenceops"], "asDropdown": True}],
        "annotations": {"list": []},
    }


BANNER = ("**Source kind: `$source_kind`.** When it is `synthetic`, every value comes from the "
          "demo fixture server: it proves the observability chain, not LLM performance. "
          "Native, synthetic, probe and benchmark data are never mixed in one panel.")


def serving_overview() -> dict:
    lay = _Layout()
    exp = f"inferenceops:target_expected{{{FILTER}}}"
    ps = [
        text(lay, "Read me", BANNER),
        panel(lay, "stat", "Collection state (now)",
              "Prometheus `up` per target. Reflects telemetry collection only: it is NOT "
              "inference availability.", [(UP, "{{target_id}}")], w=8, h=5, mappings=UP_MAP),
        panel(lay, "stat", "Age of last successful scrape",
              "Seconds since the last scrape with up==1 (1h lookback).",
              [(f"time() - max by (target_id) (max_over_time(timestamp({UP} == 1)[1h:15s]))",
                "{{target_id}}")], w=8, h=5, unit="s",
              extra={"fieldConfig": {"defaults": {"noValue": NO_DATA, "unit": "s", "thresholds":
                     {"mode": "absolute", "steps": [{"color": "green", "value": None},
                                                    {"color": "red", "value": 60}]}}}}),
        panel(lay, "stat", "Instances: scraping OK / expected",
              "Expected comes from the inventory (inferenceops:target_expected), not from "
              "Prometheus discovery.",
              [(f"count({UP} == 1)", "scraping OK"), (f"count({exp})", "expected")],
              w=8, h=5, extra={"options": {"colorMode": "none"}}),
        panel(lay, "timeseries", "Output throughput per instance (server, 5m rate)",
              "rate(llamacpp:tokens_predicted_total[5m]) per instance. Aggregate server "
              "throughput — not the speed of an individual response.",
              [(f"inferenceops:output_tokens_per_second:rate5m{{{FILTER}}}",
                "{{engine_instance_id}}")], unit=TOK_S),
        panel(lay, "timeseries", "Output throughput per service (sum of independent replicas)",
              "Sum of per-instance rates. Valid only because the profile declares replicas "
              "independent.",
              [(f"sum by (service_id, source_kind) (inferenceops:output_tokens_per_second:rate5m"
                f"{{{FILTER}}})", "{{service_id}}")], unit=TOK_S),
        panel(lay, "timeseries", "Requests processing", "llamacpp:requests_processing.",
              [(f"inferenceops:requests_active{{{FILTER}}}", "{{engine_instance_id}}")],
              w=8, unit="short"),
        panel(lay, "timeseries", "Requests waiting (queue)", "llamacpp:requests_deferred.",
              [(f"inferenceops:requests_waiting{{{FILTER}}}", "{{engine_instance_id}}")],
              w=8, unit="short"),
        panel(lay, "timeseries", "Prompt tokens processed (server, 5m rate)",
              "Engine-computed prompt tokens. Cache-reuse semantics are NOT validated for this "
              "profile; not equal to logical input tokens.",
              [(f"inferenceops:prompt_processed_tokens_per_second:rate5m{{{FILTER}}}",
                "{{engine_instance_id}}")], w=8, unit=TOK_S),
        panel(lay, "table", "Latency & cache capabilities for selected engines",
              "Server TTFT/TPOT and KV cache are shown only when the profile provides a valid "
              "source. llama-cpp-demo-v1 does not.",
              [('inferenceops:capability_status{engine=~"$engine",source_kind="$source_kind",'
                'capability=~'
                '"server_ttft|server_tpot|kv_cache_usage|client_first_content"}', "")],
              instant=True, table=True, h=6,
              extra={"transformations": [{"id": "organize", "options": {
                  "excludeByName": {"Time": True, "__name__": True, "Value": True,
                                    "source_metric": True}}}]}),
        panel(lay, "table", "Firing alerts", "Links to runbooks in alert annotations.",
              [('ALERTS{alertstate="firing",environment=~"$environment",'
                'source_kind="$source_kind"}', "")],
              instant=True, table=True, h=6, extra={"transformations": [HIDE_COLS]}),
        panel(lay, "table", "Profile and validation level per target",
              "From the inventory and contract. validation_level=synthetic means no real "
              "engine has been homologated.",
              [(exp, "")], w=24, h=5, instant=True, table=True,
              extra={"transformations": [HIDE_COLS]}),
    ]
    return _dashboard("inferenceops-serving-overview", "InferenceOps · Serving Overview",
                      "What is monitored, is there a queue, what is the throughput.", ps)


def telemetry_compat() -> dict:
    lay = _Layout()
    exp = f"inferenceops:target_expected{{{FILTER}}}"
    state = (f"({exp} * on(target_id) group_left() up{{job=~\"inferenceops-.*\",{FILTER}}}) "
             f"or ({exp} * -1)")
    ps = [
        text(lay, "Read me", BANNER + " Use this board to tell *unsupported by the engine* "
             "apart from *broken integration*."),
        panel(lay, "table", "Target collection state",
              "Expected (inventory) joined with up. NOT DISCOVERED = in inventory but Prometheus "
              "has no up series for it.",
              [(state, "")], w=24, h=6, instant=True, table=True, mappings=STATE_MAP,
              extra={"transformations": [{"id": "organize", "options": {
                  "excludeByName": {"Time": True, "__name__": True},
                  "renameByName": {"Value": "state"}}}]}),
        panel(lay, "table", "Capability matrix (engine × capability)",
              "Generated from contracts/<engine>/<profile>.yaml. Status is the contract "
              "declaration; current presence is checked by RequiredMetricMissing.",
              [('inferenceops:capability_status{engine=~"$engine",source_kind="$source_kind"}',
                "")], w=24, h=9,
              instant=True, table=True, extra={"transformations": [HIDE_COLS]}),
        panel(lay, "table", "Native families present now (per target)",
              "Families kept by the allowlist and seen in the latest scrape.",
              [(f'count by (target_id, __name__) ({{__name__=~"llamacpp:.+",{FILTER}}})', "")],
              w=12, h=9, instant=True, table=True,
              extra={"transformations": [{"id": "organize", "options": {
                  "excludeByName": {"Time": True, "Value": True}}}]}),
        panel(lay, "timeseries", "Scrape duration", "scrape_duration_seconds per target.",
              [(f'scrape_duration_seconds{{job=~"inferenceops-.*",{FILTER}}}', "{{target_id}}")],
              unit="s"),
        panel(lay, "timeseries", "Samples kept after allowlist",
              "scrape_samples_post_metric_relabeling — cardinality watch.",
              [(f'scrape_samples_post_metric_relabeling{{job=~"inferenceops-.*",{FILTER}}}',
                "{{target_id}}")], w=24, unit="short"),
    ]
    return _dashboard("inferenceops-telemetry-compat", "InferenceOps · Telemetry & Compatibility",
                      "Is data fresh, supported and backed by a known contract?", ps)


def engine_detail() -> dict:
    lay = _Layout()
    f = FILTER
    ps = [
        text(lay, "Read me", BANNER + " Native llama.cpp series per instance, for diagnosis."),
        panel(lay, "timeseries", "Generated tokens (1m vs 5m rate)",
              "1m is noisier and needs ≥2 samples in the window; 5m is the operational view.",
              [(f"inferenceops:output_tokens_per_second:rate1m{{{f}}}",
                "{{engine_instance_id}} 1m"),
               (f"inferenceops:output_tokens_per_second:rate5m{{{f}}}",
                "{{engine_instance_id}} 5m")], unit=TOK_S),
        panel(lay, "timeseries", "Native gauge: llamacpp:predicted_tokens_seconds",
              "Engine-defined window; reset on each /metrics read in current llama.cpp master "
              "[R02]. Shown raw — never rate()'d, not comparable to the counter-derived rate.",
              [(f"llamacpp:predicted_tokens_seconds{{{f}}}", "{{engine_instance_id}}")],
              unit=TOK_S),
        panel(lay, "timeseries", "Time spent: prompt vs generation (s per s)",
              "rate of llamacpp:prompt_seconds_total and tokens_predicted_seconds_total. "
              "Diagnostic only.",
              [(f"rate(llamacpp:prompt_seconds_total{{{f}}}[5m])",
                "{{engine_instance_id}} prompt"),
               (f"rate(llamacpp:tokens_predicted_seconds_total{{{f}}}[5m])",
                "{{engine_instance_id}} generation")], unit="percentunit"),
        panel(lay, "timeseries", "Busy slots per decode (native)",
              "llamacpp:n_busy_slots_per_decode — engine-specific diagnostic.",
              [(f"llamacpp:n_busy_slots_per_decode{{{f}}}", "{{engine_instance_id}}")],
              unit="short"),
        panel(lay, "timeseries", "Raw counters (resets visible)",
              "Counters drop to 0 on process restart; rate() handles resets.",
              [(f"llamacpp:tokens_predicted_total{{{f}}}", "{{engine_instance_id}} predicted"),
               (f"llamacpp:prompt_tokens_total{{{f}}}", "{{engine_instance_id}} prompt")],
              w=24, unit="short"),
    ]
    return _dashboard("inferenceops-engine-detail", "InferenceOps · Engine Detail (llama.cpp)",
                      "Per-instance native llama.cpp series.", ps)


DASHBOARDS = {
    "serving-overview.json": serving_overview,
    "telemetry-compatibility.json": telemetry_compat,
    "engine-detail-llama-cpp.json": engine_detail,
}


def render_dashboards() -> dict[str, str]:
    from inferenceops.render.dashboard_executive import executive_overview
    from inferenceops.render.dashboard_gpu import gpu_fleet
    from inferenceops.render.dashboard_host import host_operations
    from inferenceops.render.dashboard_vllm import vllm_detail

    dashboards = {
        **DASHBOARDS,
        "host-operations.json": host_operations,
        "gpu-fleet.json": gpu_fleet,
        "engine-detail-vllm.json": vllm_detail,
        "executive-overview.json": executive_overview,
        "executive-overview-pt-br.json": lambda: executive_overview("pt-BR"),
    }
    return {name: json.dumps(_with_datasource_var(fn()), indent=2, ensure_ascii=False) + "\n"
            for name, fn in dashboards.items()}


def _with_datasource_var(dashboard: dict) -> dict:
    variables = dashboard.get("templating", {}).get("list", [])
    # Boards that hide all their variables (presentation boards) hide the datasource too.
    hidden = bool(variables) and all(v.get("hide") == 2 for v in variables)
    ds_var = {**DATASOURCE_VAR, "hide": 2} if hidden else DATASOURCE_VAR
    return {**dashboard, "templating": {**dashboard.get("templating", {}),
                                        "list": [ds_var, *variables]}}
