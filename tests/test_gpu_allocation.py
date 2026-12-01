"""GPU-02 (ADR-026): known GPU usage without metrics is declared, validated and rendered."""

import pytest
from pydantic import ValidationError

from inferenceops.config.models import Inventory
from inferenceops.contracts import load_contract
from inferenceops.render import render_inventory_rules

GPU_A = "GPU-00000000-0000-4000-8000-0000000000a1"
GPU_B = "GPU-00000000-0000-4000-8000-0000000000b2"
GPU_UNKNOWN = "GPU-00000000-0000-4000-8000-0000000000ff"


def exporter(demo_data: dict, **extra) -> dict:
    return {
        "id": "demo-gpu-01",
        "host_id": demo_data["targets"][0]["host_id"],
        "exporter_revision": "fixture",
        "compatibility_profile": "base-dcgm-test",
        "validation_level": "synthetic",
        "source_kind": "synthetic",
        "metrics": {"url": "http://fixture-server:8080/dcgm/01/metrics"},
        "expected_gpus": [GPU_A, GPU_B],
        **extra,
    }


def test_unmanaged_usage_renders_a_record_per_gpu(demo_data):
    demo_data["gpu_exporters"] = [exporter(demo_data, unmanaged_usage=[
        {"gpu_uuid": GPU_B, "owner": "legacy-llama"}])]
    inv = Inventory.model_validate(demo_data)
    llama = load_contract("llama-cpp-demo-v1", "llama_cpp")
    gpu = llama.model_copy(update={"engine": None, "exporter": "nvidia_dcgm",
                                  "profile_id": "base-dcgm-test", "capabilities": []})
    contracts = {t.id: llama for t in inv.targets} | {inv.gpu_exporters[0].id: gpu}
    rules = render_inventory_rules(inv, contracts)["groups"][0]["rules"]
    usage = [r for r in rules if r["record"] == "inferenceops:gpu_unmanaged_usage"]
    assert len(usage) == 1
    assert usage[0]["labels"]["gpu_uuid"] == GPU_B
    assert usage[0]["labels"]["owner"] == "legacy-llama"
    assert usage[0]["labels"]["source_kind"] == "synthetic"


@pytest.mark.parametrize(("usage", "error"), [
    ([{"gpu_uuid": GPU_UNKNOWN, "owner": "x"}], "not in expected_gpus"),
    ([{"gpu_uuid": GPU_A, "owner": "x"}, {"gpu_uuid": GPU_A, "owner": "y"}], "duplicate"),
    ([{"gpu_uuid": GPU_A, "owner": "Has Spaces"}], "owner"),
    ([{"gpu_uuid": GPU_A, "owner": "x", "note": "free text"}], "Extra inputs"),
])
def test_unmanaged_usage_validation(demo_data, usage, error):
    demo_data["gpu_exporters"] = [exporter(demo_data, unmanaged_usage=usage)]
    with pytest.raises(ValidationError, match=error):
        Inventory.model_validate(demo_data)


def test_a_gpu_cannot_be_both_bound_and_unmanaged(demo_data):
    demo_data["gpu_exporters"] = [exporter(demo_data, unmanaged_usage=[
        {"gpu_uuid": GPU_A, "owner": "legacy"}])]
    demo_data["targets"][0]["gpu_bindings"] = [{"gpu_uuid": GPU_A, "relation": "exclusive"}]
    with pytest.raises(ValidationError, match="both bound to .* and declared unmanaged"):
        Inventory.model_validate(demo_data)
