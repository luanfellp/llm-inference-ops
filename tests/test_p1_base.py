"""Shared collection contracts exercised without GPU, network or engine binaries."""

import re

import pytest
from pydantic import ValidationError

from inferenceops.config.models import Inventory
from inferenceops.contracts import Contract, Family, check_exposition, load_contract
from inferenceops.fixtures.server import FixtureState
from inferenceops.fixtures.simulator import LlamaCppSimulator
from inferenceops.render import render_inventory_rules, render_prometheus

GPU = "GPU-00000000-0000-4000-8000-000000000001"


def histogram_profile():
    family = Family(
        metric_id="ttft", name="example_latency_seconds", type="histogram", unit="seconds",
        measurement_point="server", population="requests", scope="request", required=True,
        aggregation={"operation": "bucket_sum", "allowed_across": "none"},
        description="fixture latency", buckets=[0.1, 1.0],
    )
    return Contract(
        profile_id="base-histogram-test", engine="vllm", validation_level="synthetic",
        source_revision="test", reference_revision="test", fixture_kind="synthetic",
        families=[family], capabilities=[],
    )


VALID = """# TYPE example_latency_seconds histogram
example_latency_seconds_bucket{le="0.1",model="demo"} 0
example_latency_seconds_bucket{model="demo",le="1.0"} 3
example_latency_seconds_bucket{model="demo",le="+Inf"} 3
example_latency_seconds_sum{model="demo"} 0.7
example_latency_seconds_count{model="demo"} 3
"""


def test_labeled_histogram_accepts_reordered_labels():
    result = check_exposition(histogram_profile(), VALID)
    assert result.status == "compatible", result.problems


@pytest.mark.parametrize(("old", "new", "error"), [
    ('le="+Inf"', 'le="2"', "+Inf bucket"),
    ('le="0.1",model="demo"} 0', 'le="0.1",model="demo"} -1', "nonnegative integers"),
    ('le="0.1",model="demo"} 0', 'le="0.1",model="demo"} 4', "cumulative"),
    ('le="0.1",model="demo"} 0', 'le="0.1",model="demo"} 0.5', "nonnegative integers"),
    ('_count{model="demo"} 3', '_count{model="demo"} 5', "must equal"),
    ('_sum{model="demo"} 0.7', '_sum{model="other"} 0.7', "must include"),
    ('_sum{model="demo"} 0.7', '_sum{model="demo"} NaN', "invalid histogram sum"),
    ('_sum{model="demo"} 0.7', '_sum{model="demo"} -1', "invalid histogram sum"),
    ('le="1.0"', 'le="1.1"', "differ from contract"),
    ('_count{model="demo"} 3', '_count{model="demo"} bad', "could not convert"),
    ('histogram\n', 'gauge\n', "differs from contract"),
])
def test_corrupt_histogram_rejected(old, new, error):
    result = check_exposition(histogram_profile(), VALID.replace(old, new))
    assert result.status == "incompatible"
    assert any(error in problem for problem in result.problems), result.problems


def test_duplicate_series_canonical_label_order():
    duplicate = 'example_latency_seconds_bucket{model="demo",le="0.1"} 0\n'
    result = check_exposition(histogram_profile(), VALID + duplicate)
    assert any("duplicate series" in problem for problem in result.problems)


def exporter_data(demo_data):
    return {
        "id": "demo-gpu-01",
        "host_id": demo_data["targets"][0]["host_id"],
        "exporter_revision": "fixture",
        "compatibility_profile": "base-dcgm-test",
        "validation_level": "synthetic",
        "source_kind": "synthetic",
        "metrics": {"url": "http://fixture-server:8080/dcgm/01/metrics"},
        "expected_gpus": [GPU],
    }


@pytest.mark.parametrize(("field", "value", "error"), [
    ("id", "demo-llama-01", "duplicate id"),
    ("expected_gpus", [GPU, GPU], "duplicate GPU UUID"),
    ("expected_gpus", ["fgpu"], "canonical physical GPU UUIDs"),
    ("metrics", {"url": "http://fixture-server:8080/llama/01/metrics/"}, "duplicate url"),
    ("metrics", {"url": "http://exporter.example/metrics"}, "allowed_metric_hosts"),
    ("metrics", {"url": "http://fixture-server/dcgm", "router_mode": True}, "router"),
    ("unexpected", True, "Extra inputs"),
])
def test_gpu_inventory_validation(demo_data, field, value, error):
    demo_data["gpu_exporters"] = [exporter_data(demo_data) | {field: value}]
    with pytest.raises(ValidationError, match=error):
        Inventory.model_validate(demo_data)


def test_bindings_are_scoped_to_the_declared_gpu_host(demo_data):
    demo_data["gpu_exporters"] = [exporter_data(demo_data)]
    demo_data["targets"][0]["host_id"] = "different-demo-host"
    demo_data["targets"][0]["gpu_bindings"] = [{"gpu_uuid": GPU, "relation": "shared"}]
    with pytest.raises(ValidationError, match="belongs to another host"):
        Inventory.model_validate(demo_data)


def test_render_gpu_and_histogram_use_separate_job_types(demo_data):
    demo_data["targets"][0].update(engine="vllm", compatibility_profile="base-histogram-test")
    for t in demo_data["targets"]:
        t["gpu_bindings"] = [{"gpu_uuid": GPU, "relation": "shared"}]
    demo_data["gpu_exporters"] = [exporter_data(demo_data)]
    inv = Inventory.model_validate(demo_data)
    llama = load_contract("llama-cpp-demo-v1", "llama_cpp")
    gpu = llama.model_copy(update={"engine": None, "exporter": "nvidia_dcgm",
                                  "profile_id": "base-dcgm-test", "capabilities": []})
    contracts = {
        inv.targets[0].id: histogram_profile(), inv.targets[1].id: llama,
        inv.gpu_exporters[0].id: gpu,
    }
    prom = render_prometheus(inv, contracts)
    vllm_job, _, gpu_job = prom["scrape_configs"]
    regex = vllm_job["metric_relabel_configs"][0]["regex"]
    assert all(re.fullmatch(regex, f"example_latency_seconds_{suffix}")
               for suffix in ("bucket", "count", "sum"))
    assert not re.fullmatch(regex, "example_latency_seconds")
    assert gpu_job["static_configs"][0]["labels"]["target_kind"] == "gpu_exporter"
    rules = render_inventory_rules(inv, contracts)["groups"]
    assert sum(r["record"] == "inferenceops:gpu_expected" for r in rules[0]["rules"]) == 1
    assert sum(r["record"] == "inferenceops:gpu_binding" for r in rules[0]["rules"]) == 2
    assert sum(r["alert"] == "PersistentQueue" for r in rules[1]["rules"]) == 2
    histogram, = [r for r in rules[0]["rules"]
                  if r["record"] == "inferenceops:histogram_incomplete"]
    assert '_bucket{le="+Inf"' in histogram["expr"]
    assert histogram["labels"]["metric"] == "example_latency_seconds"
    assert any(r["expr"].startswith("inferenceops:histogram_incomplete{")
               for r in rules[1]["rules"] if r["alert"] == "RequiredMetricMissing")


def test_fixture_routes_keep_legacy_scope():
    gpu = LlamaCppSimulator()
    state = FixtureState(["01"], extra_sims={("dcgm", "01"): gpu})
    assert state.control_targets("all") == [state.sims["llama", "01"]]
    assert state.control_targets("dcgm/01") == [gpu]
    assert state.scenarios() == {"01": "healthy", "dcgm/01": "healthy"}
