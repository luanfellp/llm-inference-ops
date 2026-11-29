"""Unit tests for the vLLM V1 Grafana dashboard (`vllm_detail()`)."""

from __future__ import annotations

import re

import yaml

from inferenceops.render.dashboard_vllm import NO_DATA, vllm_detail
from tests.conftest import ROOT

HOST_DASHBOARD_REQUIRED_RECORDS = {
    "inferenceops:vllm_ttft_seconds:p95",
    "inferenceops:vllm_itl_seconds:p95",
    "inferenceops:vllm_tpot_seconds:p95",
    "inferenceops:vllm_kv_cache_usage_ratio",
    "inferenceops:vllm_output_tokens_per_second:rate5m",
    "inferenceops:vllm_requests_waiting",
}


def _vllm_records() -> set[str]:
    doc = yaml.safe_load((ROOT / "monitoring/rules/vllm.yml").read_text(encoding="utf-8"))
    return {
        rule["record"]
        for group in doc["groups"]
        for rule in group["rules"]
        if "record" in rule
    }


def test_vllm_detail_structure_layout_and_invariants():
    dash = vllm_detail()
    assert dash["schemaVersion"] == 39
    assert dash["uid"] == "inferenceops-engine-detail-vllm"
    assert "vllm" in dash["tags"]

    sk = next(v for v in dash["templating"]["list"] if v["name"] == "source_kind")
    assert sk["multi"] is False and sk["includeAll"] is False

    ids = [p["id"] for p in dash["panels"]]
    assert len(ids) == len(set(ids))

    for p in dash["panels"]:
        pos = p["gridPos"]
        assert pos["x"] >= 0 and pos["w"] > 0 and pos["x"] + pos["w"] <= 24
        if p["type"] == "text":
            continue
        defaults = p["fieldConfig"]["defaults"]
        assert defaults["noValue"] == NO_DATA
        if p["type"] == "timeseries":
            assert defaults["custom"]["spanNulls"] is False
            assert defaults["custom"]["insertNulls"] is False
            assert defaults.get("unit")
        for target in p.get("targets", []):
            expr = target["expr"]
            assert "vector(0)" not in expr
            assert 'engine="vllm"' in expr
            if "capability_status" not in expr:
                assert 'source_kind="$source_kind"' in expr


def test_vllm_detail_references_only_existing_recording_rules_and_host_series_exist():
    records = _vllm_records()
    assert records >= HOST_DASHBOARD_REQUIRED_RECORDS

    dash = vllm_detail()
    exprs = [t["expr"] for p in dash["panels"] for t in p.get("targets", [])]
    referenced = {
        name for expr in exprs for name in re.findall(r"inferenceops:vllm_[a-zA-Z0-9_:]+", expr)
    }
    assert referenced <= records, f"dashboard references unknown records: {referenced - records}"
    assert referenced >= HOST_DASHBOARD_REQUIRED_RECORDS
