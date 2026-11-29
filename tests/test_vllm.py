"""Unit tests for VLLM-01: contract, simulator, synthetic/negative fixtures and rule alignment."""

from __future__ import annotations

import math
import re

import pytest
import yaml

from inferenceops.config.models import ID_PATTERN
from inferenceops.contracts import check_exposition, load_contract
from inferenceops.fixtures.vllm import (
    FINISH_REASONS,
    ITL_BUCKETS,
    REQUEST_LATENCY_BUCKETS,
    SCENARIOS,
    TPOT_BUCKETS,
    TTFT_BUCKETS,
    VllmSimulator,
)
from tests.conftest import ROOT

CONTRACT_PATH = ROOT / "contracts/vllm/vllm-v1-0-11-2-demo-v1.yaml"
FIXTURES_DIR = ROOT / "fixtures/synthetic/vllm"

def _raw_contract() -> dict:
    return yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))


def _profile():
    return load_contract("vllm-v1-0-11-2-demo-v1", "vllm")


def test_contract_metadata_slug_and_capabilities():
    contract = _profile()
    assert contract.profile_id == "vllm-v1-0-11-2-demo-v1"
    assert re.match(ID_PATTERN, contract.profile_id)
    assert contract.engine == "vllm"
    assert contract.validation_level == "synthetic"
    assert contract.fixture_kind == "synthetic"
    assert "v0.11.2" in contract.reference_revision
    assert "275de34170654274616082721348b7edd9741d32" in contract.reference_revision

    caps = {c.id: c for c in contract.capabilities}
    assert caps["requests_waiting"].status == "supported"
    assert caps["requests_waiting"].source == "requests_waiting"
    assert contract.family(caps["requests_waiting"].source).name == "vllm:num_requests_waiting"
    for cap_id in (
        "output_throughput",
        "prompt_throughput",
        "requests_active",
        "kv_cache_usage",
        "server_ttft",
        "server_itl",
        "server_tpot",
        "prefix_cache_hit_rate",
        "preemptions",
        "request_completions",
    ):
        assert caps[cap_id].status == "supported"
    assert caps["client_first_content"].status == "unsupported"


def test_contract_histogram_buckets_are_finite_increasing_and_match_simulator():
    raw = _raw_contract()
    expected = {
        "vllm:time_to_first_token_seconds": list(TTFT_BUCKETS),
        "vllm:inter_token_latency_seconds": list(ITL_BUCKETS),
        "vllm:request_time_per_output_token_seconds": list(TPOT_BUCKETS),
        "vllm:e2e_request_latency_seconds": list(REQUEST_LATENCY_BUCKETS),
        "vllm:request_queue_time_seconds": list(REQUEST_LATENCY_BUCKETS),
        "vllm:request_prefill_time_seconds": list(REQUEST_LATENCY_BUCKETS),
        "vllm:request_decode_time_seconds": list(REQUEST_LATENCY_BUCKETS),
    }
    hist_fams = [f for f in raw["families"] if f["type"] == "histogram"]
    assert {f["name"] for f in hist_fams} == set(expected)
    for fam in hist_fams:
        buckets = fam["buckets"]
        assert all(isinstance(b, (int, float)) and math.isfinite(b) and b > 0 for b in buckets)
        assert buckets == sorted(set(buckets))
        assert buckets == expected[fam["name"]]


@pytest.mark.parametrize("scenario", ["healthy", "idle", "queue_pressure", "process_restart"])
def test_simulator_scenarios_pass_strict_contract_validation(scenario: str):
    sim = VllmSimulator(phase=0.5)
    sim.advance(20.0)
    sim.set_scenario(scenario)
    sim.advance(25.0)
    problems = check_exposition(_profile(), sim.render()).problems
    assert problems == [], problems


def test_simulator_render_is_pure_and_deterministic():
    a, b = VllmSimulator(phase=1.25), VllmSimulator(phase=1.25)
    a.advance(15.0)
    b.advance(15.0)
    first = a.render()
    second = a.render()
    assert first == second
    assert first == b.render()
    assert 'engine="0",model_name="demo-vllm-model"' in first
    for reason in FINISH_REASONS:
        assert f'finished_reason="{reason}"' in first


def test_simulator_lifecycle_scenarios_and_error_handling():
    sim = VllmSimulator()
    sim.advance(30.0)
    assert sim.generation_tokens > 0
    assert sim._ttft.count > 0

    sim.set_scenario("process_restart")
    assert sim.scenario == "healthy"
    assert sim.generation_tokens == 0.0
    assert sim._ttft.count == 0

    sim.set_scenario("scrape_failure")
    assert sim.scrape_should_fail is True

    sim.set_scenario("idle")
    assert sim.scrape_should_fail is False
    sim.advance(20.0)
    before = sim._ttft.count
    sim.advance(20.0)
    assert sim._ttft.count == before

    sim.set_scenario("queue_pressure")
    sim.advance(60.0)
    assert sim.requests_waiting >= 10.0
    assert sim.kv_cache_usage > 0.90
    assert sim.preemptions > 0.0

    with pytest.raises(ValueError, match="unknown scenario"):
        sim.set_scenario("nonexistent")

    assert set(SCENARIOS) >= {
        "healthy",
        "idle",
        "queue_pressure",
        "scrape_failure",
        "process_restart",
        "missing_metric",
        "incomplete_histogram",
    }


def test_missing_metric_and_incomplete_histogram_scenarios_fail_validation():
    sim = VllmSimulator()
    sim.advance(20.0)

    sim.set_scenario("missing_metric")
    problems = check_exposition(_profile(), sim.render()).problems
    assert any("vllm:generation_tokens_total" in p for p in problems)

    sim.set_scenario("incomplete_histogram")
    problems = check_exposition(_profile(), sim.render()).problems
    assert any("histogram must include _sum, _count" in p for p in problems)


def test_static_positive_and_negative_fixtures():
    contract = _profile()
    positive = check_exposition(contract, (FIXTURES_DIR / "healthy.prom").read_text())
    assert positive.status == "compatible", positive.problems

    negatives = {
        "v0_legacy_names.prom": "required",
        "missing_inf_bucket.prom": "+Inf bucket",
        "incomplete_histogram.prom": "histogram must include _sum, _count",
        "non_monotonic_buckets.prom": "counts must be cumulative",
        "bucket_boundary_drift.prom": "bucket boundaries differ from contract",
        "duplicate_worker_series.prom": "duplicate series",
    }
    for fname, expected_substr in negatives.items():
        problems = check_exposition(contract, (FIXTURES_DIR / fname).read_text()).problems
        assert problems, f"{fname} should have been rejected"
        assert any(expected_substr in p for p in problems), f"{fname}: {problems}"


def test_rules_and_alerts_reference_only_declared_vllm_families():
    raw = _raw_contract()
    declared: set[str] = set()
    for fam in raw["families"]:
        declared.add(fam["name"])
        if fam["type"] == "histogram":
            declared.update({f"{fam['name']}_bucket", f"{fam['name']}_sum", f"{fam['name']}_count"})

    for path in (ROOT / "monitoring/rules/vllm.yml", ROOT / "monitoring/alerts/vllm.yml"):
        text = path.read_text(encoding="utf-8")
        assert "vector(0)" not in text
        referenced = set(re.findall(r"vllm:[a-zA-Z0-9_:]+", text))
        unknown = referenced - declared
        assert not unknown, f"{path}: references undeclared families {unknown}"
