"""Smoke tests against the running demo (make demo-up). Restores scenario 'healthy' at the end."""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

pytestmark = pytest.mark.integration

PROM = f"http://127.0.0.1:{os.environ.get('INFERENCEOPS_PROMETHEUS_PORT', '19090')}"
GRAFANA = f"http://127.0.0.1:{os.environ.get('INFERENCEOPS_GRAFANA_PORT', '13000')}"
FIXTURES = f"http://127.0.0.1:{os.environ.get('INFERENCEOPS_FIXTURE_PORT', '18080')}"


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as resp:
        return json.loads(resp.read())


def query(expr: str) -> list:
    data = get(f"{PROM}/api/v1/query?" + urllib.parse.urlencode({"query": expr}))
    assert data["status"] == "success"
    return data["data"]["result"]


def wait_for(expr: str, predicate, timeout: float = 90) -> list:
    deadline = time.monotonic() + timeout
    while True:
        result = query(expr)
        if predicate(result):
            return result
        if time.monotonic() > deadline:
            raise AssertionError(f"timeout waiting on {expr}: {result}")
        time.sleep(3)


def scenario(name: str, instance: str = "all") -> None:
    query = urllib.parse.urlencode({"name": name, "instance": instance})
    req = urllib.request.Request(f"{FIXTURES}/control/scenario?{query}", method="POST")
    urllib.request.urlopen(req, timeout=5).read()


@pytest.fixture(autouse=True, scope="module")
def healthy_after():
    for instance in ("all", "dcgm/all", "vllm/all"):
        scenario("healthy", instance)
    yield
    for instance in ("all", "dcgm/all", "vllm/all"):
        scenario("healthy", instance)


def test_all_targets_scraped():
    expected = {"demo-llama-01", "demo-llama-02",
                "demo-dcgm-current", "demo-dcgm-compat", "demo-vllm-01"}
    result = wait_for('up{job=~"inferenceops-.*"} == 1',
                      lambda r: expected <= {x["metric"]["target_id"] for x in r})
    assert {r["metric"]["source_kind"] for r in result} == {"synthetic"}


def test_inventory_and_capability_series_present():
    assert len(query('inferenceops:target_expected{engine="llama_cpp"}')) == 2
    caps = query('inferenceops:capability_status{capability="server_ttft"}')
    assert any(x["metric"]["status"] == "unsupported" for x in caps)


def test_rules_loaded_and_healthy():
    groups = get(f"{PROM}/api/v1/rules")["data"]["groups"]
    names = {g["name"] for g in groups}
    assert {"inferenceops_llama_cpp", "inferenceops_dcgm", "inferenceops_telemetry",
            "inferenceops_inventory", "inferenceops_inventory_alerts",
            "inferenceops_vllm_latency"} <= names
    bad = [r["name"] for g in groups for r in g["rules"] if r.get("health") == "err"]
    assert not bad


def test_throughput_recording_rule_produces_data():
    wait_for("inferenceops:output_tokens_per_second:rate1m > 0", lambda r: len(r) == 2,
             timeout=120)


def test_scrape_failure_shows_up_zero_not_missing():
    scenario("scrape_failure")
    try:
        wait_for('up{engine="llama_cpp"} == 0', lambda r: len(r) == 2, timeout=60)
    finally:
        scenario("healthy")
    wait_for('up{engine="llama_cpp"} == 1', lambda r: len(r) == 2, timeout=60)


def test_grafana_provisioned_dashboards():
    health = get(f"{GRAFANA}/api/health")
    assert health["database"] == "ok"
    found = get(f"{GRAFANA}/api/search?tag=inferenceops")
    uids = {d["uid"] for d in found}
    assert {"inferenceops-serving-overview", "inferenceops-telemetry-compat",
            "inferenceops-engine-detail", "inferenceops-host-operations",
            "inferenceops-gpu-fleet", "inferenceops-engine-detail-vllm"} <= uids
    ds = get(f"{GRAFANA}/api/datasources/uid/prometheus/health")
    assert ds["status"] == "OK"


def test_every_dashboard_query_is_valid_promql():
    """Smoke: each panel expression (variables substituted) is accepted by Prometheus."""
    from inferenceops.render.dashboards import render_dashboards
    from tests.dashboard_vars import substitute, unresolved

    def panels(nodes):
        for panel in nodes:
            yield panel
            yield from panels(panel.get("panels", []))

    for name, content in render_dashboards().items():
        for p in panels(json.loads(content)["panels"]):
            for t in p.get("targets", []):
                expr = substitute(t["expr"])
                assert not unresolved(expr), (name, expr)
                query(expr)  # asserts status == success


def test_both_dcgm_versions_publish_normalized_gpu_values():
    for target, raw, multiplier in (
        ("demo-dcgm-compat", "DCGM_FI_DEV_FB_USED", 1048576),
        ("demo-dcgm-current", "DCGM_FI_DEV_FB_USED_BYTES", 1),
    ):
        match = f'target_id="{target}",source_kind="synthetic"'
        normalized = f'inferenceops:gpu_memory_used_bytes{{{match}}}'
        upstream = f'{raw}{{{match}}}'
        result = wait_for(normalized, lambda r: len(r) == 2)
        assert all(x["metric"]["gpu_uuid"].startswith("GPU-") for x in result)
        by_device = "on(target_id,gpu_uuid,source_kind)"
        check = f'{normalized} == {by_device} ({upstream} * {multiplier})'
        wait_for(check, lambda r: len(r) == 2)

    bindings = query('inferenceops:gpu_binding{host_id="demo-host",source_kind="synthetic"}')
    assert len(bindings) == 3
    shared = [binding for binding in bindings if binding["metric"]["relation"] == "shared"]
    assert len(shared) == 2
    assert len({binding["metric"]["gpu_uuid"] for binding in shared}) == 1
    assert {binding["metric"]["engine"] for binding in bindings} == {"llama_cpp", "vllm"}


def test_dcgm_scrape_failure_is_isolated():
    current = 'up{target_id="demo-dcgm-current",source_kind="synthetic"}'
    compat = 'up{target_id="demo-dcgm-compat",source_kind="synthetic"}'
    scenario("scrape_failure", "dcgm/01")
    try:
        wait_for(f"{current} == 0", bool, timeout=60)
        assert query(f"{compat} == 1")
        assert len(query('up{engine="llama_cpp"} == 1')) == 2
        wait_for('inferenceops:gpu_temperature_celsius{target_id="demo-dcgm-current"}',
                 lambda r: not r, timeout=60)
    finally:
        scenario("healthy", "dcgm/01")
    wait_for(f"{current} == 1", bool, timeout=60)

VLLM = 'environment="demo",host_id="demo-host",target_id="demo-vllm-01",source_kind="synthetic"'
TTFT = f'inferenceops:vllm_ttft_seconds:p95{{{VLLM}}}'
ITL = f'inferenceops:vllm_itl_seconds:p95{{{VLLM}}}'
TPOT = f'inferenceops:vllm_tpot_seconds:p95{{{VLLM}}}'


def test_vllm_publishes_distinct_quantiles_and_preserves_engine_index():
    raw = f'vllm:time_to_first_token_seconds_bucket{{{VLLM},le="+Inf"}}'
    labels = wait_for(raw, bool)[0]["metric"]
    assert labels["engine"] == "vllm"
    assert labels["vllm_engine_index"] == "0"
    assert "exported_engine" not in labels
    ttft, itl, tpot = [float(wait_for(expr, bool)[0]["value"][1]) for expr in (TTFT, ITL, TPOT)]
    assert 0 < itl < tpot < ttft


def test_incomplete_vllm_histogram_is_suppressed_and_recovers():
    scenario("incomplete_histogram", "vllm/01")
    try:
        metric = 'metric="vllm:time_to_first_token_seconds"'
        wait_for(f'inferenceops:histogram_incomplete{{{VLLM},{metric}}}', bool, timeout=60)
        wait_for(TTFT, lambda result: not result, timeout=60)
        assert query(ITL) and query(TPOT)
        assert query(f'up{{{VLLM}}} == 1')
        alert = f'ALERTS{{alertname="RequiredMetricMissing",alertstate="firing",{VLLM},{metric}}}'
        wait_for(alert, bool, timeout=75)
    finally:
        scenario("healthy", "vllm/01")
    wait_for(TTFT, bool, timeout=60)


CONSOLE = f"http://127.0.0.1:{os.environ.get('INFERENCEOPS_CONSOLE_PORT', '13001')}"
CONSOLE_AUTH = "Basic " + base64.b64encode(b"demo:demo").decode()


def console_get(path: str, auth: bool = True) -> dict:
    headers = {"Authorization": CONSOLE_AUTH} if auth else {}
    req = urllib.request.Request(f"{CONSOLE}{path}", headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())


def test_console_refuses_requests_without_login():
    with pytest.raises(urllib.error.HTTPError) as err:
        console_get("/api/snapshot", auth=False)
    assert err.value.code == 401


def test_console_snapshot_is_synthetic_and_every_query_runs():
    wait_for('up{job=~"inferenceops-.*"} == 1', lambda r: len(r) >= 5)
    snap = console_get("/api/snapshot")
    assert snap["sourceKind"] == "synthetic"
    assert snap["results"]["servicesOnline"]["state"] == "ok"
    errors = {k: v["message"] for k, v in snap["results"].items() if v["state"] == "error"}
    assert not errors, errors


def test_console_lists_the_synthetic_benchmark_runs():
    listing = console_get("/api/benchmarks")
    assert listing["state"] == "ok"
    assert not listing["invalid"], listing["invalid"]
    assert len(listing["runs"]) == 2
