"""Host-scoped Grafana dashboard for on-call operation."""

from inferenceops.render.dashboards import (
    TOK_S,
    _dashboard,
    _Layout,
    _map,
    _var,
    panel,
)

HOST = 'environment="$environment",source_kind="$source_kind",host_id="$host_id"'
STATUS = [_map("1", "OK", "green"), _map("0", "FAILED", "red"), _map("-1", "MISSING", "orange")]


def _variable(name: str, label: str, selector: str = "") -> dict:
    variable = _var(name, multi=False)
    query = f"label_values(inferenceops:target_expected{selector}, {name})"
    variable.update(label=label, definition=query)
    variable["query"]["query"] = query
    return variable


def _section(layout: _Layout, title: str) -> dict:
    return {"id": layout.nid(), "type": "row", "title": title,
            "gridPos": layout.place(24, 1), "collapsed": False, "panels": []}


def _stat(layout: _Layout, title: str, desc: str, expr: str, unit: str, color: str) -> dict:
    result = panel(layout, "stat", title, desc, [(expr, "")], w=6, h=4, unit=unit, instant=True)
    result["fieldConfig"]["defaults"]["color"] = {"mode": "fixed", "fixedColor": color}
    result["options"].update(colorMode="value", textMode="value", justifyMode="center")
    return result


def _series(metric: str) -> str:
    return f"{metric}{{{HOST}}}"


def _gpu(layout: _Layout, title: str, desc: str, metric: str, unit: str) -> dict:
    return panel(layout, "timeseries", title, desc,
                 [(_series(metric), "GPU {{gpu}}")], unit=unit)


def host_operations() -> dict:
    lay = _Layout()
    expected = _series("inferenceops:target_expected")
    actual = f'up{{job=~"inferenceops-.*",{HOST}}}'
    matching = "on(environment,source_kind,host_id,target_id)"
    state = f"({expected} * {matching} group_left() {actual}) or ({expected} * -1)"
    alerts = 'ALERTS{alertstate="firing",environment="$environment",source_kind="$source_kind"}'
    host_alerts = (f'({alerts} and on(environment,source_kind,target_id) {expected}) '
                   f'or ALERTS{{alertstate="firing",{HOST}}}')
    utilization = _series("inferenceops:gpu_utilization_ratio")
    used = _series("inferenceops:gpu_memory_used_bytes")
    free = _series("inferenceops:gpu_memory_free_bytes")
    temperature = _series("inferenceops:gpu_temperature_celsius")
    power = _series("inferenceops:gpu_power_watts")
    outputs = _series("inferenceops:vllm_output_tokens_per_second:rate5m")
    queue = _series("inferenceops:vllm_requests_waiting")
    serving_match = "on(environment,source_kind,engine_instance_id)"
    llama_outputs = (f'inferenceops:output_tokens_per_second:rate5m{{engine="llama_cpp",'
                     f'environment="$environment",source_kind="$source_kind"}} '
                     f'and {serving_match} {expected}')
    llama_queue = (f'inferenceops:requests_waiting{{engine="llama_cpp",'
                   f'environment="$environment",source_kind="$source_kind"}} '
                   f'and {serving_match} {expected}')
    gpu_expected = _series("inferenceops:gpu_expected")
    telemetry_match = "on(environment,source_kind,host_id,gpu_uuid)"
    devices = (f"max by (environment,source_kind,host_id,gpu_uuid,gpu) ({used}) "
               f"and {telemetry_match} {gpu_expected}")  # declared devices with a reading
    ratio = f"{used} / (({used} + {free}) > 0)"

    panels = [
        _stat(lay, "Scrape coverage", "Fraction of inventory targets with a successful scrape.",
              f"sum({actual} and {matching} {expected}) / count({expected})",
              "percentunit", "blue"),
        _stat(lay, "GPUs reporting", "Physical GPUs exposing a framebuffer reading.",
              f"count(count by (gpu_uuid) ({used}))", "short", "blue"),
        _stat(lay, "Hottest GPU", "Maximum current GPU temperature for the selected host.",
              f"max({temperature})", "celsius", "orange"),
        _stat(lay, "GPU board power", "Sum of measured board power for the selected host.",
              f"sum({power})", "watt", "purple"),
        panel(lay, "stat", "Collection by target",
              "OK, failed or missing from Prometheus. This reflects collection health.",
              [(state, "{{target_id}}")], w=12, h=5, mappings=STATUS, instant=True),
        panel(lay, "stat", "Expected GPU telemetry",
              "One cell per declared GPU. Missing means framebuffer data are absent.",
              [(f"({gpu_expected} and {telemetry_match} ({devices})) or ({gpu_expected} * -1)",
                "UUID {{gpu_uuid}}")], w=12, h=5, mappings=STATUS, instant=True),
        panel(lay, "table", "Active alerts", "Firing alerts for devices or targets on this host.",
              [(host_alerts, "")], w=24, h=4, instant=True, table=True,
              extra={"transformations": [{"id": "filterFieldsByName", "options": {
                  "include": {"names": ["alertname", "severity", "target_id", "gpu_uuid"]},
              }}]}),
        _section(lay, "GPU · activity and thermal"),
        panel(lay, "timeseries", "GPU utilization", "Engine activity normalized to a ratio.",
              [(utilization, "GPU {{gpu}}")], unit="percentunit"),
        panel(lay, "timeseries", "VRAM usage", "Used over used plus free framebuffer memory.",
              [(ratio, "GPU {{gpu}}")], unit="percentunit"),
        _gpu(lay, "GPU temperature", "Current device temperature.",
             "inferenceops:gpu_temperature_celsius", "celsius"),
        _gpu(lay, "GPU board power", "Measured board power per device.",
             "inferenceops:gpu_power_watts", "watt"),
        panel(lay, "stat", "Last XID code",
              "Last reported NVIDIA device error code. It can outlast the incident.",
              [(_series("inferenceops:gpu_xid_code"), "GPU {{gpu}}")], h=5, unit="none",
              instant=True, mappings=[_map("0", "0", "green")]),
        panel(lay, "table", "Inference bindings",
              "Model aliases mapped to physical GPUs by the inventory.",
              [(_series("inferenceops:gpu_binding"), "")], h=5, instant=True, table=True,
              extra={"transformations": [{"id": "filterFieldsByName", "options": {
                  "include": {"names": ["target_id", "model_alias", "gpu_uuid", "relation"]},
              }}]}),
        _section(lay, "Inference · demand and latency"),
        panel(lay, "timeseries", "Generation throughput", "Output tokens per second.",
              [(outputs, "{{engine_instance_id}}"), (llama_outputs, "{{engine_instance_id}}")],
              unit=TOK_S),
        panel(lay, "timeseries", "Inference queue", "Requests waiting per instance.",
              [(queue, "{{engine_instance_id}}"), (llama_queue, "{{engine_instance_id}}")],
              unit="short"),
        panel(lay, "timeseries", "vLLM latency · p95",
              "P95 for time to first token, interval between outputs and time per output token.",
              [(_series(f"inferenceops:vllm_{name}_seconds:p95"),
                f"{name.upper()} {{{{engine_instance_id}}}}") for name in ("ttft", "itl", "tpot")],
              unit="s", w=16),
        panel(lay, "timeseries", "vLLM KV cache", "Fraction of allocated cache blocks in use.",
              [(_series("inferenceops:vllm_kv_cache_usage_ratio"), "{{engine_instance_id}}")],
              unit="percentunit", w=8),
    ]
    host_metrics_row = _section(lay, "Host resources · Node Exporter required")
    host_metrics = [
        panel(lay, "timeseries", "CPU busy", "Host CPU time outside idle mode.",
              [(f'1 - avg(rate(node_cpu_seconds_total{{mode="idle",{HOST}}}[5m]))', "CPU")],
              unit="percentunit"),
        panel(lay, "timeseries", "RAM used", "Total memory minus memory available for allocation.",
              [(f'1 - {_series("node_memory_MemAvailable_bytes")} / '
                f'({_series("node_memory_MemTotal_bytes")} > 0)', "RAM")], unit="percentunit"),
        panel(lay, "timeseries", "Filesystem used", "Usage per mounted persistent filesystem.",
              [(f'1 - node_filesystem_avail_bytes{{fstype!~"tmpfs|overlay|squashfs|ramfs",{HOST}}}'
                f' / (node_filesystem_size_bytes{{fstype!~"tmpfs|overlay|squashfs|ramfs",{HOST}}}'
                ' > 0)', "{{mountpoint}}")], unit="percentunit"),
        panel(lay, "timeseries", "Network traffic", "Receive and transmit per interface.",
              [(f'rate(node_network_{direction}_bytes_total{{device!="lo",{HOST}}}[5m])',
                f"{label} {{{{device}}}}")
               for direction, label in (("receive", "RX"), ("transmit", "TX"))], unit="Bps"),
    ]
    host_metrics_row.update(collapsed=True, panels=host_metrics)
    for chart in (p for p in [*panels, *host_metrics] if p["type"] == "timeseries"):
        defaults = chart["fieldConfig"]["defaults"]
        defaults["custom"].update(lineWidth=2, fillOpacity=12, gradientMode="opacity")
        chart["options"].update(
            legend={"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull"]},
            tooltip={"mode": "multi", "sort": "desc"},
        )
    for card in (p for p in panels if p["type"] == "stat"):
        card["fieldConfig"]["defaults"]["noValue"] = "—"
        card["options"].update(colorMode="value")
        if card["fieldConfig"]["defaults"].get("mappings"):
            card["fieldConfig"]["defaults"]["thresholds"] = {
                "mode": "absolute", "steps": [{"color": "gray", "value": None}],
            }
    panels.append(host_metrics_row)
    dashboard = _dashboard("inferenceops-host-operations", "InferenceOps · Host Operations",
                           "GPU health, inference load and collection for one host.", panels)
    dashboard["templating"] = {"list": [
        _variable("environment", "Environment"),
        _variable("source_kind", "Source", '{environment="$environment"}'),
        _variable("host_id", "Host",
                  '{environment="$environment",source_kind="$source_kind"}'),
    ]}
    return dashboard
