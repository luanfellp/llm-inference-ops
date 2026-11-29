"""Grafana dashboard for GPU hosts (GPU-01): `gpu_fleet()`.

Consumes ONLY the normalized `inferenceops:gpu_*` recording rules (SI units), never raw DCGM
names, so the same board works for dcgm-exporter 4.8.4 and 4.9.0. Same rules as the other boards:
explicit units, no zero-filling (absent stays "No data"), `source_kind` is single-select, and
every panel says what it shows. Registration in the dashboard registry belongs to the base.
"""

from __future__ import annotations

from inferenceops.render.dashboards import DS, NO_DATA, _Layout, _map, panel, text

UID = "inferenceops-gpu-fleet"
GFILTER = ('environment=~"$environment",host_id=~"$host_id",gpu_uuid=~"$gpu_uuid",'
           'source_kind="$source_kind"')
LEGEND = "{{host_id}} · GPU {{gpu}}"
VARS = ("environment", "host_id", "gpu_uuid")


def _m(record: str) -> str:
    return f"inferenceops:{record}{{{GFILTER}}}"


def _var(name: str, multi: bool = True) -> dict:
    return {
        "name": name, "label": name, "type": "query", "datasource": DS,
        "query": {"query": f"label_values(inferenceops:gpu_expected, {name})",
                  "refId": f"var-{name}"},
        "refresh": 2, "multi": multi, "includeAll": multi, "sort": 1,
        **({"current": {"text": "All", "value": "$__all"}} if multi else {}),
    }


def _templating() -> dict:
    return {"list": [_var(n) for n in VARS] + [_var("source_kind", multi=False)]}


def _steps(*pairs: tuple[str, float | None]) -> dict:
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for c, v in pairs]}


def _fc(unit: str, steps: dict | None = None, lo: float | None = None,
        hi: float | None = None, custom: dict | None = None, decimals: int | None = None) -> dict:
    d: dict = {"noValue": NO_DATA, "unit": unit}
    if steps:
        d["thresholds"] = steps
        d["color"] = {"mode": "thresholds"}
    if lo is not None:
        d["min"] = lo
    if hi is not None:
        d["max"] = hi
    if custom:
        d["custom"] = custom
    if decimals is not None:
        d["decimals"] = decimals
    return {"fieldConfig": {"defaults": d, "overrides": []}}


TS = {"spanNulls": False, "insertNulls": False, "showPoints": "never", "lineWidth": 2,
      "fillOpacity": 12, "gradientMode": "opacity"}
TS_THRESH = {**TS, "thresholdsStyle": {"mode": "dashed"}}
GREEN = ("green", None)
RATIO_STEPS = _steps(GREEN, ("yellow", 0.8), ("red", 0.95))
TEMP_STEPS = _steps(GREEN, ("yellow", 75), ("red", 85))
BAR = {"displayMode": "gradient", "orientation": "horizontal", "showUnfilled": True,
       "valueMode": "color", "namePlacement": "left",
       "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}}
STAT = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        "colorMode": "background", "graphMode": "area", "textMode": "value",
        "justifyMode": "center"}
XID_MAP = [_map("0", "no XID", "green")]


def _row(lay: _Layout, title: str) -> dict:
    lay.x, lay.y, lay.row_h = 0, lay.y + lay.row_h, 0
    p = {"id": lay.nid(), "type": "row", "title": title, "collapsed": False,
         "gridPos": lay.place(24, 1), "panels": []}
    return p


def gpu_fleet() -> dict:
    lay = _Layout()
    exp = f"inferenceops:gpu_expected{{{GFILTER}}}"
    ps = [
        text(lay, "Read me",
             "**Source kind: `$source_kind`.** One row per physical GPU (`gpu_uuid`). Values are "
             "normalized to SI units from dcgm-exporter 4.8.4 or 4.9.0. *No data* means the "
             "family is absent (exporter down, opt-in field disabled or GPU missing) — it is "
             "never shown as 0. Synthetic data proves the observability chain, not GPU "
             "performance.", h=3),
        _row(lay, "Fleet now"),
        panel(lay, "stat", "GPUs reporting / expected",
              "Reporting = GPUs with a VRAM series now; expected = inventory "
              "(inferenceops:gpu_expected).",
              [(f"count({_m('gpu_memory_used_bytes')})", "reporting"),
               (f"count({exp})", "expected")], w=4, h=5, unit="short",
              extra={"options": {**STAT, "colorMode": "none", "textMode": "value_and_name"}}),
        panel(lay, "stat", "VRAM used (selection)",
              "Sum of used framebuffer bytes across selected GPUs (bytes are additive).",
              [(f"sum({_m('gpu_memory_used_bytes')})", "used")], w=4, h=5,
              extra={"options": STAT, **_fc("bytes", _steps(("blue", None)))}),
        panel(lay, "stat", "Average GPU utilization",
              "Mean of per-GPU utilization ratios (coarse NVML metric).",
              [(f"avg({_m('gpu_utilization_ratio')})", "util")], w=4, h=5,
              extra={"options": STAT, **_fc("percentunit", RATIO_STEPS, 0, 1)}),
        panel(lay, "stat", "Hottest GPU",
              "Max GPU temperature across the selection.",
              [(f"max({_m('gpu_temperature_celsius')})", "max")], w=4, h=5,
              extra={"options": STAT, **_fc("celsius", TEMP_STEPS)}),
        panel(lay, "stat", "Board power (selection)",
              "Sum of instantaneous board power across selected GPUs.",
              [(f"sum({_m('gpu_power_watts')})", "power")], w=4, h=5,
              extra={"options": STAT, **_fc("watt", _steps(("purple", None)))}),
        panel(lay, "stat", "GPUs with XID",
              "Count of GPUs whose last XID code is non-zero. No data = no GPU reports XID "
              "(or the family is absent); check GPUs reporting.",
              [(f"count({_m('gpu_xid_code')} > 0)", "xid")], w=4, h=5,
              extra={"options": STAT, **_fc("short", _steps(("red", None)))}),
        _row(lay, "Per GPU"),
        panel(lay, "bargauge", "VRAM used per GPU",
              "used / (used + free). High VRAM is normal for engines that pre-allocate memory "
              "(e.g. vLLM); use KV-cache usage for saturation.",
              [(_m("gpu_memory_used_ratio"), LEGEND)], w=8, h=9,
              extra={"options": BAR, **_fc("percentunit", RATIO_STEPS, 0, 1)}),
        panel(lay, "bargauge", "Utilization per GPU",
              "Coarse GPU utilization (fraction of time a kernel ran).",
              [(_m("gpu_utilization_ratio"), LEGEND)], w=8, h=9,
              extra={"options": BAR, **_fc("percentunit", RATIO_STEPS, 0, 1)}),
        panel(lay, "bargauge", "Temperature per GPU",
              "GPU die temperature. Generic thresholds: 75 °C warn, 85 °C alert.",
              [(_m("gpu_temperature_celsius"), LEGEND)], w=8, h=9,
              extra={"options": BAR, **_fc("celsius", TEMP_STEPS, 20, 100)}),
        _row(lay, "Compute & memory over time"),
        panel(lay, "timeseries", "GPU utilization",
              "inferenceops:gpu_utilization_ratio per GPU.",
              [(_m("gpu_utilization_ratio"), LEGEND)],
              extra=_fc("percentunit", None, 0, 1, TS)),
        panel(lay, "timeseries", "SM active vs tensor active (DCP profiling)",
              "SM active is opt-in upstream; both need DCP-capable datacenter GPUs. A better "
              "saturation signal than coarse utilization.",
              [(_m("gpu_sm_active_ratio"), "SM · " + LEGEND),
               (_m("gpu_tensor_active_ratio"), "tensor · " + LEGEND)],
              extra=_fc("percentunit", None, 0, 1, TS)),
        panel(lay, "timeseries", "VRAM used",
              "Used framebuffer bytes per GPU.",
              [(_m("gpu_memory_used_bytes"), LEGEND)], extra=_fc("bytes", None, 0, None, TS)),
        panel(lay, "timeseries", "Memory bandwidth activity (DRAM active)",
              "Fraction of cycles the device memory interface is busy. Decode-heavy LLM serving "
              "is usually memory-bandwidth bound.",
              [(_m("gpu_dram_active_ratio"), LEGEND)],
              extra=_fc("percentunit", None, 0, 1, TS)),
        _row(lay, "Thermal, power & clocks"),
        panel(lay, "timeseries", "GPU and memory temperature",
              "Die and HBM temperature per GPU.",
              [(_m("gpu_temperature_celsius"), "die · " + LEGEND),
               (_m("gpu_memory_temperature_celsius"), "mem · " + LEGEND)],
              w=8, extra=_fc("celsius", TEMP_STEPS, None, None, TS_THRESH)),
        panel(lay, "timeseries", "Board power vs energy-derived power",
              "Instantaneous gauge vs rate() of the energy counter (5m). A gap between them "
              "is expected (sampling); the counter survives scrape gaps.",
              [(_m("gpu_power_watts"), "gauge · " + LEGEND),
               (_m("gpu_energy_watts:rate5m"), "energy rate · " + LEGEND)],
              w=8, extra=_fc("watt", None, 0, None, TS)),
        panel(lay, "timeseries", "SM clock",
              "Drops under thermal or power throttling.",
              [(_m("gpu_sm_clock_hertz"), LEGEND)], w=8, extra=_fc("hertz", None, 0, None, TS)),
        panel(lay, "timeseries", "Throttled time (fraction, 5m)",
              "rate() of throttle-time counters: 0.2 = clocks reduced 20% of the time. Opt-in "
              "upstream; absent when the exporter does not enable them.",
              [(_m("gpu_thermal_throttle_ratio:rate5m"), "thermal · " + LEGEND),
               (_m("gpu_power_throttle_ratio:rate5m"), "power · " + LEGEND)],
              w=24, extra=_fc("percentunit", _steps(GREEN, ("red", 0.1)), 0, 1, TS_THRESH)),
        _row(lay, "Reliability & placement"),
        panel(lay, "table", "Reliability per GPU",
              "Last XID code, row-remap failure and uncorrectable remaps in 1h. Absent fields "
              "are opt-in or not reported.",
              [(_m("gpu_xid_code"), "xid"), (_m("gpu_row_remap_failed"), "remap_failed"),
               (_m("gpu_row_remap_uncorrectable:increase1h"), "remap_uncorrectable_1h")],
              w=12, h=8, instant=True, table=True, mappings=XID_MAP,
              extra={"transformations": [
                  {"id": "joinByField", "options": {"byField": "gpu_uuid", "mode": "outer"}},
                  {"id": "organize", "options": {"excludeByName": {"Time": True}}}]}),
        panel(lay, "table", "GPU ↔ engine placement",
              "From the inventory (inferenceops:gpu_binding): which engine instance uses which "
              "GPU, exclusive or shared.",
              [('inferenceops:gpu_binding{gpu_uuid=~"$gpu_uuid"}', "")], w=12, h=8,
              instant=True, table=True,
              extra={"transformations": [{"id": "organize", "options": {
                  "excludeByName": {"Time": True, "__name__": True, "Value": True}}}]}),
        panel(lay, "table", "Firing GPU alerts",
              "Alerts from monitoring/alerts/dcgm.yml with runbook links.",
              [('ALERTS{alertstate="firing",alertname=~"Gpu.*|ExpectedGpuMissing",'
                'environment=~"$environment"}', "")], w=24, h=6, instant=True, table=True,
              extra={"transformations": [{"id": "organize", "options": {
                  "excludeByName": {"Time": True, "__name__": True, "Value": True}}}]}),
    ]
    return {
        "uid": UID, "title": "InferenceOps · GPU Fleet",
        "description": "Per-GPU health, utilization, memory, thermals and placement (DCGM).",
        "tags": ["inferenceops", "gpu"], "editable": True, "schemaVersion": 39, "version": 1,
        "time": {"from": "now-1h", "to": "now"}, "refresh": "15s", "timezone": "utc",
        "graphTooltip": 1, "templating": _templating(), "panels": ps,
        "links": [{"title": "InferenceOps", "type": "dashboards", "tags": ["inferenceops"],
                   "asDropdown": True}],
        "annotations": {"list": []},
    }
