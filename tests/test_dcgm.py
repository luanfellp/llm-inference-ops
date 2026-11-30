"""GPU-01: DCGM contracts, synthetic simulator and recording-rule consistency.

Self-contained on purpose: the shared contract loader (`exporter:` instead of `engine:`) lives in
p1/base, so these tests validate the YAML with the unchanged `Family` model and run
`check_exposition` with a duck-typed contract that only exposes `.families`.
"""

import re
from types import SimpleNamespace

import pytest
import yaml

from inferenceops.contracts import Family, check_exposition, parse_exposition
from inferenceops.fixtures.dcgm import (
    DEFAULT_GPU_UUIDS,
    FAMILIES,
    SCENARIOS,
    VERSIONS,
    DcgmSimulator,
)
from tests.conftest import ROOT

PROFILES = {"4.8.4": "dcgm-4-8-4-demo-v1", "4.9.0": "dcgm-4-9-0-demo-v1"}
TOP_KEYS = {"profile_id", "exporter", "validation_level", "source_revision", "reference_revision",
            "fixture_kind", "notes", "families", "capabilities"}
_SAMPLE = re.compile(r"^([A-Za-z_:][A-Za-z0-9_:]*)\{([^}]*)\}\s+(\S+)$")


def raw_contract(version: str) -> dict:
    path = ROOT / "contracts" / "nvidia_dcgm" / f"{PROFILES[version]}.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def contract(version: str) -> SimpleNamespace:
    return SimpleNamespace(families=[Family.model_validate(f)
                                     for f in raw_contract(version)["families"]])


def samples(text: str) -> list[tuple[str, dict[str, str], float]]:
    out = []
    for line in text.splitlines():
        if m := _SAMPLE.match(line):
            labels = dict(re.findall(r'(\w+)="([^"]*)"', m.group(2)))
            out.append((m.group(1), labels, float(m.group(3))))
    return out


def by_uuid(sim: DcgmSimulator, name: str) -> dict[str, float]:
    return {lbl[sim.uuid_label]: v for n, lbl, v in samples(sim.render()) if n == name}


# ------------------------------------------------------------------------------- contracts
@pytest.mark.parametrize("version", VERSIONS)
def test_contract_shape_and_metadata(version):
    doc = raw_contract(version)
    assert set(doc) == TOP_KEYS
    assert doc["exporter"] == "nvidia_dcgm"
    assert doc["profile_id"] == PROFILES[version]
    assert doc["validation_level"] == "synthetic" and doc["fixture_kind"] == "synthetic"
    assert version in doc["reference_revision"]
    ids = {f.metric_id for f in contract(version).families}
    for cap in doc["capabilities"]:
        if cap["status"] == "supported":
            assert cap["source"] in ids


@pytest.mark.parametrize("version", VERSIONS)
def test_contract_matches_canonical_table(version):
    fams = {f.metric_id: f for f in contract(version).families}
    assert list(fams) == [f.metric_id for f in FAMILIES]
    for f in FAMILIES:
        c = fams[f.metric_id]
        assert (c.name, c.type, c.unit, c.required) == (
            f.names[version], f.type, f.units[version], f.required)
        assert c.scope == "device" and c.measurement_point == "device"
        assert c.aggregation.allowed_across == "none"


def test_versions_differ_in_every_default_family_name():
    """4.9.0 renamed every default family; only exporter-native/opt-in ECC names are shared."""
    shared = {f.metric_id for f in FAMILIES if f.names["4.8.4"] == f.names["4.9.0"]}
    assert shared == {"xid_errors", "ecc_dbe_volatile"}
    required = [f for f in FAMILIES if f.required]
    assert {f.metric_id for f in required} == {"memory_used", "memory_free", "gpu_utilization",
                                               "gpu_temperature", "power", "energy", "xid_last"}
    assert not any(f.opt_in for f in required)


# ------------------------------------------------------------------------------- simulator
@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("scenario", [s for s in SCENARIOS if s != "scrape_failure"])
def test_every_scenario_is_compatible_with_its_profile(version, scenario):
    sim = DcgmSimulator(version)
    sim.advance(30)
    sim.set_scenario(scenario)
    sim.advance(30)
    result = check_exposition(contract(version), sim.render())
    assert result.status == "compatible", result.problems


@pytest.mark.parametrize(("exporter", "profile"), [("4.9.0", "4.8.4"), ("4.8.4", "4.9.0")])
def test_exporter_upgrade_or_downgrade_is_incompatible(exporter, profile):
    sim = DcgmSimulator(exporter)
    sim.advance(15)
    result = check_exposition(contract(profile), sim.render())
    assert result.status == "incompatible"
    missing = {p.removeprefix("required family missing: ") for p in result.problems}
    assert missing == {f.names[profile] for f in FAMILIES if f.required}


@pytest.mark.parametrize("version", VERSIONS)
def test_types_declared_match_contract(version):
    exp = parse_exposition(DcgmSimulator(version).render())
    for f in contract(version).families:
        assert exp.types[f.name] == f.type


def test_unit_equivalence_between_versions():
    old, new = DcgmSimulator("4.8.4"), DcgmSimulator("4.9.0")
    for sim in (old, new):
        sim.set_scenario("thermal_throttle")
        sim.advance(60)
    for f in FAMILIES:
        if f.metric_id == "xid_errors":
            continue
        a, b = by_uuid(old, f.names["4.8.4"]), by_uuid(new, f.names["4.9.0"])
        assert a.keys() == b.keys() == set(DEFAULT_GPU_UUIDS), f.metric_id
        for uuid in a:
            assert a[uuid] * f.to_si["4.8.4"] == pytest.approx(b[uuid], rel=1e-6, abs=1e-9), (
                f.metric_id)


def test_known_unit_conversions():
    old, new = DcgmSimulator("4.8.4"), DcgmSimulator("4.9.0")
    for sim in (old, new):
        sim.advance(10)
    u = DEFAULT_GPU_UUIDS[0]
    assert by_uuid(old, "DCGM_FI_DEV_FB_USED")[u] * 1048576 == \
        by_uuid(new, "DCGM_FI_DEV_FB_USED_BYTES")[u]
    assert by_uuid(old, "DCGM_FI_DEV_GPU_UTIL")[u] / 100 == pytest.approx(
        by_uuid(new, "DCGM_FI_DEV_GPU_UTIL_RATIO")[u])
    assert by_uuid(old, "DCGM_FI_DEV_TOTAL_ENERGY_CONSUMPTION")[u] / 1000 == pytest.approx(
        by_uuid(new, "DCGM_FI_DEV_GPU_ENERGY_JOULES_TOTAL")[u])
    assert by_uuid(old, "DCGM_FI_DEV_SM_CLOCK")[u] * 1e6 == by_uuid(
        new, "DCGM_FI_DEV_SM_CLOCK_HERTZ")[u]
    assert 0 <= by_uuid(new, "DCGM_FI_DEV_GPU_UTIL_RATIO")[u] <= 1


def test_render_is_pure_and_counters_monotonic():
    sim = DcgmSimulator("4.9.0")
    sim.advance(15)
    assert sim.render() == sim.render()
    before = by_uuid(sim, "DCGM_FI_DEV_GPU_ENERGY_JOULES_TOTAL")
    sim.advance(15)
    after = by_uuid(sim, "DCGM_FI_DEV_GPU_ENERGY_JOULES_TOTAL")
    assert all(after[u] > before[u] for u in before)


def test_driver_reload_resets_counters_and_returns_healthy():
    sim = DcgmSimulator("4.9.0")
    sim.set_scenario("thermal_throttle")
    sim.advance(60)
    assert all(v > 0 for v in by_uuid(
        sim, "DCGM_FI_DEV_GPU_THERMAL_THROTTLE_SECONDS_TOTAL").values())
    sim.set_scenario("driver_reload")
    assert sim.scenario == "healthy"
    assert set(by_uuid(sim, "DCGM_FI_DEV_GPU_ENERGY_JOULES_TOTAL").values()) == {0.0}
    assert set(by_uuid(sim, "DCGM_FI_DEV_GPU_THERMAL_THROTTLE_SECONDS_TOTAL").values()) == {0.0}


def test_fault_scenarios():
    sim = DcgmSimulator("4.8.4")
    u0, u1 = DEFAULT_GPU_UUIDS
    sim.set_scenario("xid_error")
    assert by_uuid(sim, "DCGM_FI_DEV_XID_ERRORS") == {u0: 79.0, u1: 0.0}
    xid = [lbl for n, lbl, _ in samples(sim.render()) if n == "DCGM_EXP_XID_ERRORS_TOTAL"]
    assert [(x[sim.uuid_label], x["xid"]) for x in xid] == [(u0, "79")]
    sim.set_scenario("row_remap_failure")
    assert by_uuid(sim, "DCGM_FI_DEV_ROW_REMAP_FAILURE")[u0] == 1
    sim.set_scenario("vram_pressure")
    used = by_uuid(sim, "DCGM_FI_DEV_FB_USED")[u0]
    free = by_uuid(sim, "DCGM_FI_DEV_FB_FREE")[u0]
    assert used / (used + free) > 0.95
    sim.set_scenario("gpu_missing")
    assert set(by_uuid(sim, "DCGM_FI_DEV_FB_USED")) == {u0}
    assert not sim.scrape_should_fail
    sim.set_scenario("scrape_failure")
    assert sim.scrape_should_fail


def test_power_throttle_holds_power_at_cap_and_accrues_time():
    sim = DcgmSimulator("4.9.0")
    sim.set_scenario("power_throttle")
    sim.advance(10)
    assert set(by_uuid(sim, "DCGM_FI_DEV_BOARD_POWER_WATTS").values()) == {400.0}
    assert all(v == pytest.approx(6.0) for v in by_uuid(
        sim, "DCGM_FI_DEV_GPU_POWER_THROTTLE_SECONDS_TOTAL").values())


def test_opt_in_families_can_be_disabled_like_default_csv():
    sim = DcgmSimulator("4.9.0", opt_in=False)
    names = {n for n, _, _ in samples(sim.render())}
    assert names == {f.names["4.9.0"] for f in FAMILIES if not f.opt_in}


@pytest.mark.parametrize("uuid_label", ["UUID", "uuid"])
def test_upstream_label_shape(uuid_label):
    sim = DcgmSimulator("4.9.0", ["GPU-00000000-0000-4000-8000-0000000000aa"],
                        uuid_label=uuid_label)
    _, lbl, _ = samples(sim.render())[0]
    assert {"gpu", uuid_label, "pci_bus_id", "device", "modelName", "hostname",
            "DCGM_FI_SYSTEM_DRIVER_VERSION"} <= set(lbl)
    old = samples(DcgmSimulator("4.8.4").render())[0][1]
    assert "DCGM_FI_DRIVER_VERSION" in old


def test_invalid_arguments():
    with pytest.raises(ValueError):
        DcgmSimulator("4.7.0")
    with pytest.raises(ValueError):
        DcgmSimulator("4.9.0", [])
    with pytest.raises(ValueError):
        DcgmSimulator("4.9.0", ["GPU-a", "GPU-a"])
    with pytest.raises(ValueError):
        DcgmSimulator().set_scenario("nope")


def test_fixture_carries_no_real_environment_data():
    text = DcgmSimulator("4.9.0").render() + DcgmSimulator("4.8.4").render()
    text += "".join(p.read_text() for p in (ROOT / "contracts/nvidia_dcgm").glob("*.yaml"))
    models = set(re.findall(r'modelName="([^"]*)"', text))
    hosts = set(re.findall(r'hostname="([^"]*)"', text))
    assert models == {"SYNTHETIC-GPU"} and hosts == {"synthetic-host"}
    assert set(re.findall(r'DRIVER_VERSION="([^"]*)"', text)) == {"synthetic"}
    assert not re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text)  # no IPv4 addresses


# ------------------------------------------------------------------------------- rules
RULES = ROOT / "monitoring/rules/dcgm.yml"
ALERTS = ROOT / "monitoring/alerts/dcgm.yml"
PANEL_RECORDS = ("gpu_memory_used_bytes", "gpu_memory_free_bytes", "gpu_utilization_ratio",
                 "gpu_temperature_celsius", "gpu_power_watts", "gpu_xid_code")


def _rules(path):
    return [r for g in yaml.safe_load(path.read_text())["groups"] for r in g["rules"]]


def test_every_contract_family_is_normalized_by_a_rule():
    text = RULES.read_text()
    for f in FAMILIES:
        if f.metric_id == "memory_reserved" or f.metric_id == "row_remap_correctable":
            continue  # exposed for diagnosis only
        for version in VERSIONS:
            assert re.search(rf"\b{f.names[version]}\b", text), (f.metric_id, version)


def test_rules_only_reference_known_dcgm_names():
    known = {f.names[v] for f in FAMILIES for v in VERSIONS}
    # Families confirmed on real exporters (observed contracts) are also legitimate rule inputs.
    for path in (ROOT / "contracts/nvidia_dcgm").glob("*.yaml"):
        known |= {f["name"] for f in yaml.safe_load(path.read_text())["families"]}
    text = RULES.read_text() + ALERTS.read_text()
    assert set(re.findall(r"\bDCGM_[A-Z0-9_]+\b", text)) <= known


def test_rules_contract_for_host_panel_and_no_zero_fill():
    records = {r["record"] for r in _rules(RULES)}
    assert {f"inferenceops:{r}" for r in PANEL_RECORDS} <= records
    for r in _rules(RULES):
        assert "vector(0)" not in r["expr"] and "or on()" not in r["expr"]
        if "DCGM_" in r["expr"]:
            assert "gpu_uuid" in r["expr"] and "source_kind" in r["expr"], r["record"]


def test_alerts_use_only_normalized_series():
    for r in _rules(ALERTS):
        assert "DCGM_" not in r["expr"], r["alert"]
        assert r["labels"]["severity"] in ("critical", "warning", "info")
        assert r["annotations"]["runbook_url"].startswith("docs/runbooks/")
