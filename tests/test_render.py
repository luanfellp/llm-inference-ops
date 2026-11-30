import json

import yaml

from inferenceops.config.models import load_inventory
from inferenceops.render import render_all
from inferenceops.render.dashboards import OUT_DIR, render_dashboards
from tests.conftest import ROOT


def rendered():
    return render_all(load_inventory(ROOT / "config/demo.yaml"), "config/demo.yaml")


def test_render_is_deterministic():
    assert rendered() == rendered()


def test_scrape_jobs_one_per_target_with_identity_labels():
    prom = yaml.safe_load(rendered()["prometheus.yml"])
    jobs = prom["scrape_configs"]
    assert [j["job_name"] for j in jobs] == ["inferenceops-demo-llama-01",
                                             "inferenceops-demo-llama-02"]
    for j in jobs:
        labels = j["static_configs"][0]["labels"]
        assert labels["source_kind"] == "synthetic"
        assert j["follow_redirects"] is False
        assert j["metric_relabel_configs"][0]["action"] == "keep"
    assert prom["global"]["scrape_timeout"] == "5s"


def test_generated_rules_have_no_zero_fill():
    text = rendered()["generated/inventory.yml"]
    assert "or vector(0)" not in text
    rules = yaml.safe_load(text)["groups"]
    alerts = [r["alert"] for r in rules[1]["rules"]]
    assert alerts.count("ExpectedTargetMissing") == 2
    assert alerts.count("PersistentQueue") == 2
    assert alerts.count("RequiredMetricMissing") == 8  # 4 required families x 2 targets


def test_static_rules_have_no_zero_fill():
    for path in (ROOT / "monitoring").rglob("*.yml"):
        assert "vector(0)" not in path.read_text(), path


def test_committed_dashboards_are_current():
    for name, content in render_dashboards().items():
        assert (OUT_DIR / name).read_text() == content, f"{name} stale: run make dashboards"


def test_dashboards_never_zero_fill_and_source_kind_single_select():
    for content in render_dashboards().values():
        dash = json.loads(content)
        exprs = [t["expr"] for p in dash["panels"] for t in p.get("targets", [])]
        assert not any("vector(0)" in e for e in exprs)
        data_exprs = [e for e in exprs if "capability_status" not in e and "ALERTS" not in e]
        assert all('source_kind="$source_kind"' in e for e in data_exprs)
        sk = next(v for v in dash["templating"]["list"] if v["name"] == "source_kind")
        assert sk["multi"] is False and sk["includeAll"] is False


def test_two_vllm_targets_do_not_produce_duplicate_recording_rules(tmp_path):
    # Regression (LIVE-01): a real inventory with two vLLM targets rendered
    # `inferenceops:histogram_incomplete` twice with identical labels; promtool rejects that.
    raw = yaml.safe_load((ROOT / "config/demo-p1.yaml").read_text())
    vllm = next(t for t in raw["targets"] if t["engine"] == "vllm")
    clone = {**vllm, "id": "demo-vllm-02", "engine_instance_id": "demo-vllm-process-02",
             "metrics": {**vllm["metrics"], "url": vllm["metrics"]["url"].replace("/01/", "/02/")},
             "gpu_bindings": []}
    raw["targets"].append(clone)
    path = tmp_path / "two-vllm.yaml"
    path.write_text(yaml.safe_dump(raw))
    rules = yaml.safe_load(render_all(load_inventory(path), str(path))["generated/inventory.yml"])
    keys = [
        (r["record"], tuple(sorted(r.get("labels", {}).items())))
        for g in rules["groups"] for r in g["rules"] if "record" in r
    ]
    duplicates = {k for k in keys if keys.count(k) > 1}
    assert not duplicates


def _bundle_inventory(tmp_path, **monitoring):
    raw = yaml.safe_load((ROOT / "config/demo.yaml").read_text())
    raw["monitoring"].update(layout="bundle", **monitoring)
    path = tmp_path / "bundle.yaml"
    path.write_text(yaml.safe_dump(raw))
    return load_inventory(path), str(path)


def test_bundle_layout_uses_relative_rule_paths_and_ships_static_rules(tmp_path):
    inv, src = _bundle_inventory(tmp_path)
    files = render_all(inv, src)
    prom = yaml.safe_load(files["prometheus.yml"])
    assert prom["rule_files"] == ["rules/*.yml", "alerts/*.yml", "generated/*.yml"]
    assert "alerting" not in prom  # no Alertmanager unless configured
    for rel in ("rules/llama_cpp.yml", "rules/vllm.yml", "alerts/inferenceops.yml"):
        assert files[rel] == (ROOT / "monitoring" / rel).read_text()


def test_bundle_layout_can_point_to_an_existing_alertmanager(tmp_path):
    inv, src = _bundle_inventory(tmp_path, alertmanagers=["am.example:9093"])
    prom = yaml.safe_load(render_all(inv, src)["prometheus.yml"])
    assert prom["alerting"]["alertmanagers"][0]["static_configs"][0]["targets"] == [
        "am.example:9093"
    ]


def test_container_layout_is_unchanged_by_default():
    prom = yaml.safe_load(rendered()["prometheus.yml"])
    assert prom["rule_files"][0] == "/etc/prometheus/rules/*.yml"
    assert prom["alerting"]["alertmanagers"][0]["static_configs"][0]["targets"] == [
        "alertmanager:9093"
    ]
    assert "rules/llama_cpp.yml" not in rendered()
