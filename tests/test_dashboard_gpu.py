"""GPU-01: gpu_fleet() dashboard rules (units, no zero-fill, single-select source_kind)."""

import json
import re

import yaml

from inferenceops.render.dashboard_gpu import gpu_fleet
from inferenceops.render.dashboards import NO_DATA
from tests.conftest import ROOT


def panels():
    return [p for p in gpu_fleet()["panels"] if p["type"] not in ("row", "text")]


def exprs():
    return [t["expr"] for p in panels() for t in p["targets"]]


def test_deterministic_and_serializable():
    assert json.dumps(gpu_fleet(), sort_keys=True) == json.dumps(gpu_fleet(), sort_keys=True)
    d = gpu_fleet()
    assert d["uid"] == "inferenceops-gpu-fleet"
    assert "inferenceops" in d["tags"]


def test_source_kind_is_single_select_and_vars_come_from_inventory():
    vars_ = {v["name"]: v for v in gpu_fleet()["templating"]["list"]}
    assert vars_["source_kind"]["multi"] is False
    assert vars_["source_kind"]["includeAll"] is False
    for v in vars_.values():
        assert "inferenceops:gpu_expected" in v["query"]["query"]
    for e in exprs():
        if "inferenceops:gpu_" in e and "gpu_binding" not in e:
            assert 'source_kind="$source_kind"' in e, e


def test_no_zero_fill_and_explicit_units():
    for e in exprs():
        assert "vector(0)" not in e and "or on()" not in e, e
    for p in panels():
        defaults = p["fieldConfig"]["defaults"]
        assert defaults["noValue"] == NO_DATA, p["title"]
        if p["type"] != "table":
            assert defaults.get("unit"), p["title"]
        if p["type"] == "timeseries":
            assert defaults["custom"]["spanNulls"] is False, p["title"]


def test_uses_only_normalized_series_that_rules_or_inventory_provide():
    """Rename-proof: no raw DCGM name; every inferenceops:gpu_* series is recorded or inventory."""
    recorded = {r["record"] for g in yaml.safe_load(
        (ROOT / "monitoring/rules/dcgm.yml").read_text())["groups"] for r in g["rules"]}
    inventory = {"inferenceops:gpu_expected", "inferenceops:gpu_binding"}
    for e in exprs():
        assert "DCGM_" not in e, e
        for name in re.findall(r"inferenceops:gpu_[a-z0-9_:]+", e):
            assert name in recorded | inventory, name


def test_layout_fits_grid_and_ids_unique():
    d = gpu_fleet()
    ids = [p["id"] for p in d["panels"]]
    assert len(ids) == len(set(ids))
    for p in d["panels"]:
        g = p["gridPos"]
        assert g["x"] >= 0 and g["x"] + g["w"] <= 24, p["title"]
    seen = set()
    for p in d["panels"]:  # no two panels overlap
        g = p["gridPos"]
        cells = {(x, y) for x in range(g["x"], g["x"] + g["w"])
                 for y in range(g["y"], g["y"] + g["h"])}
        assert not cells & seen, p["title"]
        seen |= cells


def test_host_overview_covers_required_signals():
    joined = " ".join(exprs())
    for rec in ("gpu_memory_used_bytes", "gpu_utilization_ratio", "gpu_temperature_celsius",
                "gpu_power_watts", "gpu_xid_code", "gpu_memory_used_ratio",
                "gpu_sm_active_ratio", "gpu_dram_active_ratio",
                "gpu_thermal_throttle_ratio:rate5m"):
        assert f"inferenceops:{rec}" in joined, rec
