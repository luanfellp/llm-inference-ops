"""Smoke tests against the running demo (make demo-up). Restores scenario 'healthy' at the end."""

from __future__ import annotations

import json
import os
import time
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


def scenario(name: str) -> None:
    req = urllib.request.Request(f"{FIXTURES}/control/scenario?name={name}", method="POST")
    urllib.request.urlopen(req, timeout=5).read()


@pytest.fixture(autouse=True, scope="module")
def healthy_after():
    scenario("healthy")
    yield
    scenario("healthy")


def test_all_targets_scraped():
    result = wait_for('up{job=~"inferenceops-.*"} == 1', lambda r: len(r) == 2)
    assert {r["metric"]["source_kind"] for r in result} == {"synthetic"}


def test_inventory_and_capability_series_present():
    assert len(query("inferenceops:target_expected")) == 2
    caps = query('inferenceops:capability_status{capability="server_ttft"}')
    assert caps and caps[0]["metric"]["status"] == "unsupported"


def test_rules_loaded_and_healthy():
    groups = get(f"{PROM}/api/v1/rules")["data"]["groups"]
    names = {g["name"] for g in groups}
    assert {"inferenceops_llama_cpp", "inferenceops_telemetry", "inferenceops_inventory",
            "inferenceops_inventory_alerts"} <= names
    bad = [r["name"] for g in groups for r in g["rules"] if r.get("health") == "err"]
    assert not bad


def test_throughput_recording_rule_produces_data():
    wait_for("inferenceops:output_tokens_per_second:rate1m > 0", lambda r: len(r) == 2,
             timeout=120)


def test_scrape_failure_shows_up_zero_not_missing():
    scenario("scrape_failure")
    try:
        wait_for('up{job=~"inferenceops-.*"} == 0', lambda r: len(r) == 2, timeout=60)
    finally:
        scenario("healthy")
    wait_for('up{job=~"inferenceops-.*"} == 1', lambda r: len(r) == 2, timeout=60)


def test_grafana_provisioned_dashboards():
    health = get(f"{GRAFANA}/api/health")
    assert health["database"] == "ok"
    found = get(f"{GRAFANA}/api/search?tag=inferenceops")
    uids = {d["uid"] for d in found}
    assert {"inferenceops-serving-overview", "inferenceops-telemetry-compat",
            "inferenceops-engine-detail", "inferenceops-host-operations"} <= uids
    ds = get(f"{GRAFANA}/api/datasources/uid/prometheus/health")
    assert ds["status"] == "OK"


def test_every_dashboard_query_is_valid_promql():
    """Smoke: each panel expression (variables substituted) is accepted by Prometheus."""
    from inferenceops.render.dashboards import render_dashboards

    def panels(nodes):
        for panel in nodes:
            yield panel
            yield from panels(panel.get("panels", []))

    for name, content in render_dashboards().items():
        for p in panels(json.loads(content)["panels"]):
            for t in p.get("targets", []):
                expr = t["expr"].replace('"$source_kind"', '"synthetic"')
                expr = expr.replace('"$environment"', '"demo"')
                expr = expr.replace('"$host_id"', '"demo-host"')
                for var in ("service_id", "deployment_id", "engine_instance_id", "engine",
                            "model_alias"):
                    expr = expr.replace(f'"${var}"', '".*"')
                assert "$" not in expr.replace("$value", ""), (name, expr)
                query(expr)  # asserts status == success
