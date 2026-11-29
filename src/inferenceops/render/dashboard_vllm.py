"""Grafana dashboard module for vLLM V1 serving targets (`vllm_detail()`).

Rules: explicit units, no zero-filling of absent data, `source_kind` is single-select so
synthetic and native series are never mixed, and TTFT/ITL/TPOT are shown separately.
"""

from __future__ import annotations

DS = {"type": "prometheus", "uid": "prometheus"}
NO_DATA = "No data (absent ≠ 0)"
TOK_S = "suffix: tok/s"

VLLM_FILTER = (
    'environment=~"$environment",host_id=~"$host_id",'
    'service_id=~"$service_id",deployment_id=~"$deployment_id",'
    'engine="vllm",engine_instance_id=~"$engine_instance_id",'
    'model_alias=~"$model_alias",source_kind="$source_kind"'
)
VLLM_UP = f'up{{job=~"inferenceops-.*",{VLLM_FILTER}}}'

BANNER = (
    "**Source kind: `$source_kind` · Engine: `vllm` (V1).** "
    "When `source_kind` is `synthetic`, all series come from the demo fixture server and validate "
    "the observability chain rather than real serving performance. "
    "TTFT, ITL and TPOT are separate histograms; idle windows and unqueried prefix caches remain "
    "absent (never zero-filled)."
)


def _var(name: str, *, multi: bool = True, query: str | None = None) -> dict:
    q = query or f'label_values(inferenceops:target_expected{{engine="vllm"}}, {name})'
    return {
        "name": name,
        "label": name,
        "type": "query",
        "datasource": DS,
        "query": {"query": q, "refId": f"var-{name}"},
        "refresh": 2,
        "multi": multi,
        "includeAll": multi,
        "sort": 1,
        **({"current": {"text": "All", "value": "$__all"}} if multi else {}),
    }


def _templating() -> dict:
    names = [
        "environment",
        "host_id",
        "service_id",
        "deployment_id",
        "engine_instance_id",
        "model_alias",
    ]
    return {"list": [_var(n) for n in names] + [_var("source_kind", multi=False)]}


class _Layout:
    def __init__(self) -> None:
        self.x = 0
        self.y = 0
        self.row_h = 0
        self.next_id = 1

    def place(self, w: int, h: int) -> dict:
        if self.x + w > 24:
            self.x = 0
            self.y += self.row_h
            self.row_h = 0
        pos = {"x": self.x, "y": self.y, "w": w, "h": h}
        self.x += w
        self.row_h = max(self.row_h, h)
        return pos

    def nid(self) -> int:
        nid = self.next_id
        self.next_id += 1
        return nid


def _targets(
    exprs: list[tuple[str, str]],
    *,
    instant: bool = False,
    table: bool = False,
) -> list[dict]:
    return [
        {
            "datasource": DS,
            "expr": expr,
            "legendFormat": legend,
            "refId": chr(65 + i),
            "instant": instant,
            "range": not instant,
            **({"format": "table"} if table else {}),
        }
        for i, (expr, legend) in enumerate(exprs)
    ]


def _map(value: str, label: str, color: str) -> dict:
    return {"type": "value", "options": {value: {"text": label, "color": color, "index": 0}}}


UP_MAP = [_map("1", "SCRAPE OK", "green"), _map("0", "SCRAPE FAILED", "red")]
HIDE_COLS = {
    "id": "organize",
    "options": {"excludeByName": {"Time": True, "__name__": True, "Value": True}},
}


def _thresholds(steps: list[tuple[str, float | None]]) -> dict:
    return {
        "mode": "absolute",
        "steps": [{"color": color, "value": val} for color, val in steps],
    }


def _panel(
    lay: _Layout,
    kind: str,
    title: str,
    desc: str,
    exprs: list[tuple[str, str]],
    *,
    w: int = 12,
    h: int = 8,
    unit: str | None = None,
    mappings: list[dict] | None = None,
    thresholds: dict | None = None,
    min_val: float | None = None,
    max_val: float | None = None,
    instant: bool = False,
    table: bool = False,
    transformations: list[dict] | None = None,
) -> dict:
    defaults: dict = {"noValue": NO_DATA}
    if unit:
        defaults["unit"] = unit
    if mappings:
        defaults["mappings"] = mappings
    if thresholds:
        defaults["thresholds"] = thresholds
    if min_val is not None:
        defaults["min"] = min_val
    if max_val is not None:
        defaults["max"] = max_val
    if kind == "timeseries":
        defaults["custom"] = {
            "spanNulls": False,
            "insertNulls": False,
            "showPoints": "never",
            "fillOpacity": 12,
            "lineWidth": 2,
        }
    p: dict = {
        "id": lay.nid(),
        "type": kind,
        "title": title,
        "description": desc,
        "datasource": DS,
        "gridPos": lay.place(w, h),
        "targets": _targets(exprs, instant=instant, table=table),
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "options": {},
    }
    if kind == "stat":
        p["options"] = {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": "background",
            "graphMode": "none",
            "textMode": "value_and_name",
        }
    if transformations:
        p["transformations"] = transformations
    return p


def _text(lay: _Layout, title: str, content: str, *, w: int = 24, h: int = 3) -> dict:
    return {
        "id": lay.nid(),
        "type": "text",
        "title": title,
        "gridPos": lay.place(w, h),
        "options": {"mode": "markdown", "content": content},
    }


def vllm_detail() -> dict:
    """Build the Grafana dashboard definition for vLLM V1 serving telemetry."""
    lay = _Layout()
    f = VLLM_FILTER
    ps = [
        _text(lay, "Read me", BANNER, w=24, h=3),
        # Row 1: KPI summary cards
        _panel(
            lay,
            "stat",
            "Collection state",
            "Prometheus up for vLLM targets. Telemetry state only; not serving availability.",
            [(VLLM_UP, "{{target_id}}")],
            w=4,
            h=5,
            mappings=UP_MAP,
        ),
        _panel(
            lay,
            "stat",
            "TTFT p95 (5m)",
            "Server-side Time to First Token p95. Absent when no requests completed in window.",
            [(f"inferenceops:vllm_ttft_seconds:p95{{{f}}}", "{{engine_instance_id}}")],
            w=4,
            h=5,
            unit="s",
            thresholds=_thresholds([("green", None), ("yellow", 1.0), ("red", 2.0)]),
        ),
        _panel(
            lay,
            "stat",
            "ITL p95 (5m)",
            "Server-side Inter-Token Latency p95. Absent when no decode tokens occurred.",
            [(f"inferenceops:vllm_itl_seconds:p95{{{f}}}", "{{engine_instance_id}}")],
            w=4,
            h=5,
            unit="s",
            thresholds=_thresholds([("green", None), ("yellow", 0.08), ("red", 0.15)]),
        ),
        _panel(
            lay,
            "stat",
            "TPOT p95 (5m)",
            "Per-request mean Time Per Output Token p95 (vLLM V1 histogram). Absent when idle.",
            [(f"inferenceops:vllm_tpot_seconds:p95{{{f}}}", "{{engine_instance_id}}")],
            w=4,
            h=5,
            unit="s",
            thresholds=_thresholds([("green", None), ("yellow", 0.08), ("red", 0.15)]),
        ),
        _panel(
            lay,
            "stat",
            "KV cache usage",
            "Allocated KV cache block ratio (0-1). Primary LLM memory saturation signal.",
            [(f"inferenceops:vllm_kv_cache_usage_ratio{{{f}}}", "{{engine_instance_id}}")],
            w=4,
            h=5,
            unit="percentunit",
            min_val=0.0,
            max_val=1.0,
            thresholds=_thresholds([("green", None), ("yellow", 0.75), ("red", 0.90)]),
        ),
        _panel(
            lay,
            "stat",
            "Prefix cache hit rate (5m)",
            "rate(prefix_cache_hits_total) / rate(prefix_cache_queries_total). Absent when idle.",
            [(f"inferenceops:vllm_prefix_cache_hit_ratio:rate5m{{{f}}}", "{{engine_instance_id}}")],
            w=4,
            h=5,
            unit="percentunit",
            min_val=0.0,
            max_val=1.0,
            thresholds=_thresholds([("orange", None), ("yellow", 0.3), ("green", 0.6)]),
        ),
        # Row 2: Separated Latency Histograms
        _panel(
            lay,
            "timeseries",
            "TTFT — Time to First Token (p50 / p95 / p99)",
            "From vllm:time_to_first_token_seconds_bucket (rate before quantile, per instance).",
            [
                (f"inferenceops:vllm_ttft_seconds:p50{{{f}}}", "{{engine_instance_id}} p50"),
                (f"inferenceops:vllm_ttft_seconds:p95{{{f}}}", "{{engine_instance_id}} p95"),
                (f"inferenceops:vllm_ttft_seconds:p99{{{f}}}", "{{engine_instance_id}} p99"),
            ],
            w=8,
            h=8,
            unit="s",
        ),
        _panel(
            lay,
            "timeseries",
            "ITL — Inter-Token Latency (p50 / p95 / p99)",
            "From vllm:inter_token_latency_seconds_bucket (token-to-token decode spacing).",
            [
                (f"inferenceops:vllm_itl_seconds:p50{{{f}}}", "{{engine_instance_id}} p50"),
                (f"inferenceops:vllm_itl_seconds:p95{{{f}}}", "{{engine_instance_id}} p95"),
                (f"inferenceops:vllm_itl_seconds:p99{{{f}}}", "{{engine_instance_id}} p99"),
            ],
            w=8,
            h=8,
            unit="s",
        ),
        _panel(
            lay,
            "timeseries",
            "TPOT — Request Time Per Output Token (p50 / p95 / p99)",
            "From vllm:request_time_per_output_token_seconds_bucket (per-request mean decode).",
            [
                (f"inferenceops:vllm_tpot_seconds:p50{{{f}}}", "{{engine_instance_id}} p50"),
                (f"inferenceops:vllm_tpot_seconds:p95{{{f}}}", "{{engine_instance_id}} p95"),
                (f"inferenceops:vllm_tpot_seconds:p99{{{f}}}", "{{engine_instance_id}} p99"),
            ],
            w=8,
            h=8,
            unit="s",
        ),
        # Row 3: Throughput & Cache Efficiency
        _panel(
            lay,
            "timeseries",
            "Token throughput (output vs prompt)",
            "rate(vllm:generation_tokens_total) [5m/1m] and rate(vllm:prompt_tokens_total) [5m].",
            [
                (
                    f"inferenceops:vllm_output_tokens_per_second:rate5m{{{f}}}",
                    "{{engine_instance_id}} output 5m",
                ),
                (
                    f"inferenceops:vllm_output_tokens_per_second:rate1m{{{f}}}",
                    "{{engine_instance_id}} output 1m",
                ),
                (
                    f"inferenceops:vllm_prompt_tokens_per_second:rate5m{{{f}}}",
                    "{{engine_instance_id}} prompt 5m",
                ),
            ],
            w=12,
            h=8,
            unit=TOK_S,
        ),
        _panel(
            lay,
            "timeseries",
            "KV cache usage vs Prefix cache hit rate",
            "KV block utilization (0-1) alongside token-level prefix cache hit ratio (0-1).",
            [
                (
                    f"inferenceops:vllm_kv_cache_usage_ratio{{{f}}}",
                    "{{engine_instance_id}} KV cache",
                ),
                (
                    f"inferenceops:vllm_prefix_cache_hit_ratio:rate5m{{{f}}}",
                    "{{engine_instance_id}} prefix hit rate",
                ),
            ],
            w=12,
            h=8,
            unit="percentunit",
            min_val=0.0,
            max_val=1.0,
        ),
        # Row 4: Queue, Running, Preemptions & Completions
        _panel(
            lay,
            "timeseries",
            "Scheduler concurrency (running vs waiting)",
            "vllm:num_requests_running and vllm:num_requests_waiting per instance.",
            [
                (f"inferenceops:vllm_requests_running{{{f}}}", "{{engine_instance_id}} running"),
                (f"inferenceops:vllm_requests_waiting{{{f}}}", "{{engine_instance_id}} waiting"),
            ],
            w=8,
            h=8,
            unit="short",
        ),
        _panel(
            lay,
            "timeseries",
            "Preemptions (5m rate & 15m increase)",
            "KV-cache induced request preemptions from vllm:num_preemptions_total.",
            [
                (
                    f"inferenceops:vllm_preemptions_per_second:rate5m{{{f}}}",
                    "{{engine_instance_id}} rate/s",
                ),
                (
                    f"inferenceops:vllm_preemptions:increase15m{{{f}}}",
                    "{{engine_instance_id}} increase 15m",
                ),
            ],
            w=8,
            h=8,
            unit="short",
        ),
        _panel(
            lay,
            "timeseries",
            "Completed requests by finished_reason",
            "rate(vllm:request_success_total[5m]) split by stop / length / abort.",
            [
                (
                    f"inferenceops:vllm_request_success_per_second:rate5m{{{f}}}",
                    "{{engine_instance_id}} · {{finished_reason}}",
                ),
            ],
            w=8,
            h=8,
            unit="reqps",
        ),
        # Row 5: End-to-End Latency & EngineCore index diagnostic
        _panel(
            lay,
            "timeseries",
            "End-to-End request latency (p95, 5m)",
            "Optional diagnostic histogram vllm:e2e_request_latency_seconds.",
            [(f"inferenceops:vllm_e2e_latency_seconds:p95{{{f}}}", "{{engine_instance_id}} e2e")],
            w=12,
            h=7,
            unit="s",
        ),
        _panel(
            lay,
            "timeseries",
            "Requests running by EngineCore index (vllm_engine_index)",
            "Preserves upstream V1 engine index normalized from exported_engine.",
            [
                (
                    f"vllm:num_requests_running{{{f}}}",
                    "{{engine_instance_id}} core={{vllm_engine_index}}",
                ),
            ],
            w=12,
            h=7,
            unit="short",
        ),
        # Row 6: Capability matrix
        _panel(
            lay,
            "table",
            "vLLM capability matrix",
            "Contract-declared capabilities for vLLM profiles (synthetic until live-validated).",
            [('inferenceops:capability_status{engine="vllm"}', "")],
            w=24,
            h=6,
            instant=True,
            table=True,
            transformations=[HIDE_COLS],
        ),
    ]
    return {
        "uid": "inferenceops-engine-detail-vllm",
        "title": "InferenceOps · Engine Detail (vLLM V1)",
        "description": (
            "Per-instance vLLM V1 serving telemetry: TTFT, ITL, TPOT, KV cache, prefix caching, "
            "queue depth, preemptions and completions."
        ),
        "tags": ["inferenceops", "vllm"],
        "editable": True,
        "schemaVersion": 39,
        "version": 1,
        "time": {"from": "now-30m", "to": "now"},
        "refresh": "15s",
        "timezone": "utc",
        "templating": _templating(),
        "panels": ps,
        "links": [
            {
                "title": "InferenceOps",
                "type": "dashboards",
                "tags": ["inferenceops"],
                "asDropdown": True,
            }
        ],
        "annotations": {"list": []},
    }
