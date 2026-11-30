"""Console cost exporter (ADR-022): scrape job rendering and inventory validation."""

import pytest
from pydantic import ValidationError

from inferenceops.config.models import Inventory
from inferenceops.contracts import load_contract
from inferenceops.render import render_inventory_rules, render_prometheus


def cost_data(demo_data, **overrides):
    return {
        "id": "demo-cost-console",
        "host_id": demo_data["targets"][0]["host_id"],
        "metrics": {"url": "http://fixture-server:3300/api/metrics"},
        "basic_auth": {"username": "inferenceops",
                       "password_file": "/run/secrets/console-password"},
        **overrides,
    }


def render(demo_data):
    inv = Inventory.model_validate(demo_data)
    contracts = {t.id: load_contract(t.compatibility_profile, t.engine) for t in inv.targets}
    return inv, contracts, render_prometheus(inv, contracts)


def test_cost_job_is_slow_authenticated_and_allowlisted(demo_data):
    demo_data["cost_exporters"] = [cost_data(demo_data)]
    _, _, prom = render(demo_data)
    job = prom["scrape_configs"][-1]
    assert job["job_name"] == "inferenceops-demo-cost-console"
    assert job["metrics_path"] == "/api/metrics"
    assert job["scrape_interval"] == "5m" and job["scrape_timeout"] == "1m"
    assert job["basic_auth"] == {"username": "inferenceops",
                                 "password_file": "/run/secrets/console-password"}
    assert job["static_configs"][0]["labels"]["target_kind"] == "cost_exporter"
    assert job["metric_relabel_configs"] == [
        {"source_labels": ["__name__"], "regex": "inferenceops_openai_.*", "action": "keep"}]
    assert "password" not in str(job["static_configs"])


def test_cost_exporter_gets_no_engine_rules(demo_data):
    demo_data["cost_exporters"] = [cost_data(demo_data)]
    inv, contracts, _ = render(demo_data)
    text = str(render_inventory_rules(inv, contracts))
    assert "demo-cost-console" not in text


@pytest.mark.parametrize(("override", "error"), [
    ({"id": "demo-llama-01"}, "duplicate id"),
    ({"metrics": {"url": "http://exporter.example/api/metrics"}}, "allowed_metric_hosts"),
    ({"scrape_timeout": "10m"}, "scrape_timeout"),
    ({"metrics": {"url": "http://user:pw@fixture-server:3300/api/metrics"}}, "credentials"),
    ({"basic_auth": {"username": "u", "password": "inline"}}, "Extra inputs"),
])
def test_cost_exporter_validation(demo_data, override, error):
    demo_data["cost_exporters"] = [cost_data(demo_data, **override)]
    with pytest.raises(ValidationError, match=error):
        Inventory.model_validate(demo_data)
