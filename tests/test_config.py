import pytest
from pydantic import ValidationError

from inferenceops.config.models import Inventory, load_inventory
from inferenceops.contracts import check_inventory_against_contracts
from tests.conftest import ROOT


def test_demo_inventory_is_valid():
    inv = load_inventory(ROOT / "config/demo.yaml")
    assert inv.environment == "demo"
    assert check_inventory_against_contracts(inv) == []


def test_real_example_refuses_until_filled():
    with pytest.raises(ValidationError):
        load_inventory(ROOT / "config/real.example.yaml")


def _invalid(data, match):
    with pytest.raises(ValidationError, match=match):
        Inventory.model_validate(data)


def test_duplicate_target_id(demo_data):
    demo_data["targets"][1]["id"] = demo_data["targets"][0]["id"]
    _invalid(demo_data, "duplicate id")


def test_duplicate_metrics_url(demo_data):
    demo_data["targets"][1]["metrics"]["url"] = demo_data["targets"][0]["metrics"]["url"]
    _invalid(demo_data, "duplicate url")


def test_unknown_field_rejected(demo_data):
    demo_data["targets"][0]["surprise"] = 1
    _invalid(demo_data, "Extra inputs are not permitted")


def test_timeout_must_be_smaller_than_interval(demo_data):
    demo_data["monitoring"]["scrape_timeout"] = "15s"
    _invalid(demo_data, "scrape_timeout must be smaller")


def test_credentials_in_url_rejected(demo_data):
    demo_data["targets"][0]["metrics"]["url"] = "http://u:p@fixture-server:8080/metrics"
    _invalid(demo_data, "credentials must not be embedded")


def test_non_http_url_rejected(demo_data):
    demo_data["targets"][0]["metrics"]["url"] = "file:///etc/passwd"
    _invalid(demo_data, "http or https")


def test_unregistered_host_rejected(demo_data):
    demo_data["targets"][0]["metrics"]["url"] = "http://10.0.0.5:8080/metrics"
    _invalid(demo_data, "not in monitoring.allowed_metric_hosts")


def test_production_with_synthetic_rejected(demo_data):
    demo_data["environment"] = "production"
    _invalid(demo_data, "production cannot use synthetic")


def test_router_with_autoload_rejected(demo_data):
    demo_data["targets"][0]["metrics"].update(router_mode=True, autoload_allowed=True)
    _invalid(demo_data, "autoload")


def test_probes_enabled_without_probes_rejected(demo_data):
    demo_data["active_probes"]["enabled"] = True
    _invalid(demo_data, "active_probes")


def test_exclusive_gpu_bound_twice_rejected(demo_data):
    for t in demo_data["targets"]:
        t["gpu_bindings"] = [{"gpu_uuid": "GPU-x", "relation": "exclusive"}]
    _invalid(demo_data, "exclusive")


def test_shared_gpu_allowed(demo_data):
    for t in demo_data["targets"]:
        t["gpu_bindings"] = [{"gpu_uuid": "GPU-x", "relation": "shared"}]
    Inventory.model_validate(demo_data)


def test_native_target_cannot_use_synthetic_profile(demo_data):
    demo_data["environment"] = "lab"
    for t in demo_data["targets"]:
        t["source_kind"] = "native"
    inv = Inventory.model_validate(demo_data)
    errors = check_inventory_against_contracts(inv)
    assert any("cannot use synthetic profile" in e for e in errors)


def test_overclaimed_validation_level(demo_data):
    demo_data["targets"][0]["validation_level"] = "lab-validated"
    inv = Inventory.model_validate(demo_data)
    assert any("claims lab-validated" in e for e in check_inventory_against_contracts(inv))


def test_unknown_profile(demo_data):
    demo_data["targets"][0]["compatibility_profile"] = "does-not-exist"
    inv = Inventory.model_validate(demo_data)
    assert any("not found" in e for e in check_inventory_against_contracts(inv))
