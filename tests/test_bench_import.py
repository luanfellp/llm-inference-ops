"""BENCH-01: AIPerf import, sanitization and the BenchmarkRun schema (ADR-025)."""

import json
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from inferenceops.bench.aiperf import (
    Declared,
    ImportRefused,
    assert_sanitized,
    build_run,
    load_aiperf_dir,
    write_run,
)
from inferenceops.bench.models import BenchmarkRun
from inferenceops.cli import SCHEMA_PATH, benchmark_schema_text
from inferenceops.config.models import Inventory
from tests.aiperf_fixture import MODEL, TOKENIZER
from tests.aiperf_fixture import write_run as fake

NOW = datetime(2027, 1, 15, 12, tzinfo=UTC)


@pytest.fixture
def target(demo_data):
    return Inventory.model_validate(demo_data).targets[0]


def declared(target, **over):
    base = {
        "engine_revision": target.engine_revision,
        "measured_from": "same_host",
        "prefix_cache": "unknown",
        "cache_isolation": "same_seed",
        "workload_name": "isl512-osl256",
    }
    return Declared(**{**base, **over})


def sweep(tmp_path, levels=(1, 4, 16), **kw):
    return [
        load_aiperf_dir(
            fake(
                tmp_path,
                f"c{c}",
                concurrency=c,
                ttft_p95_ms=100 * c,
                tps_user_p50=60 / c**0.5,
                **kw,
            )
        )
        for c in levels
    ]


def test_import_keeps_measurements_and_drops_environment(tmp_path, target):
    run, warnings = build_run(sweep(tmp_path), target, declared(target), now=NOW)
    text = run.model_dump_json()
    for leaked in ("example.invalid", MODEL, TOKENIZER, "cli_command", "never read", "424242"):
        assert leaked not in text  # url, model, tokenizer, command, prompts, warmup metrics
    assert [p.concurrency for p in run.points] == [1, 4, 16]
    p16 = run.points[-1]
    assert p16.metrics["time_to_first_token"].p95 == pytest.approx(1600)
    assert p16.metrics["output_token_throughput_per_user"].p5 == pytest.approx(12.0)
    assert p16.phases.warmup.requests == 4 and p16.phases.profiling.requests == 120
    assert p16.phases.profiling.start_ns == 1_800_000_002_000_000_000  # manifest, not start_time
    assert run.subject.model_alias == target.model_alias  # from the inventory
    assert run.workload.isl_mean == 512 and run.workload.ignore_eos is True
    assert run.tool.version == "0.14.0" and run.boundary.endpoint_type == "completions"
    assert any("same random seed" in w for w in warnings)


def test_missing_metric_is_none_never_zero(tmp_path, target):
    raw = load_aiperf_dir(fake(tmp_path, "c1", concurrency=1, ttft_p95_ms=100, tps_user_p50=50))
    del raw.export["time_to_first_output_token"]
    del raw.export["request_throughput"]
    run, _ = build_run([raw], target, declared(target), now=NOW)
    assert "time_to_first_output_token" not in run.points[0].metrics
    assert run.points[0].scalars["request_throughput"] is None


def test_errors_keep_category_and_count_only(tmp_path, target):
    summary = [
        {
            "error_details": {
                "code": 503,
                "type": "HTTPError",
                "message": "upstream http://10.0.0.9 overloaded",
            },
            "count": 3,
        }
    ]
    raw = load_aiperf_dir(
        fake(
            tmp_path,
            "c4",
            concurrency=4,
            ttft_p95_ms=200,
            tps_user_p50=40,
            errors=3,
            error_summary=summary,
        )
    )
    run, _ = build_run([raw], target, declared(target), now=NOW)
    e = run.points[0].errors[0]
    assert (e.code, e.type, e.count) == (503, "HTTPError", 3)
    assert "10.0.0.9" not in run.model_dump_json()


@pytest.mark.parametrize(
    ("kw", "error"),
    [
        ({"partial": True}, "partial"),
        ({"complete": False}, "partial"),
        ({"schema": "9.9"}, "not verified"),
        ({"unit_ttft": "s"}, "unit"),
    ],
)
def test_refused_inputs(tmp_path, target, kw, error):
    with pytest.raises(ImportRefused, match=error):
        raw = load_aiperf_dir(
            fake(tmp_path, "c1", concurrency=1, ttft_p95_ms=100, tps_user_p50=50, **kw)
        )
        build_run([raw], target, declared(target), now=NOW)


def test_partial_allowed_explicitly(tmp_path, target):
    raw = load_aiperf_dir(
        fake(tmp_path, "c1", concurrency=1, ttft_p95_ms=100, tps_user_p50=50, partial=True)
    )
    run, _ = build_run([raw], target, declared(target), now=NOW, allow_partial=True)
    assert run.points[0].partial is True


def test_mixed_workloads_and_revision_mismatch_refused(tmp_path, target):
    a = load_aiperf_dir(fake(tmp_path, "a", concurrency=1, ttft_p95_ms=100, tps_user_p50=50))
    b = load_aiperf_dir(
        fake(tmp_path, "b", concurrency=2, ttft_p95_ms=100, tps_user_p50=50, isl=1024)
    )
    with pytest.raises(ImportRefused, match="different workloads"):
        build_run([a, b], target, declared(target), now=NOW)
    with pytest.raises(ImportRefused, match="engine revision"):
        build_run([a], target, declared(target, engine_revision="other"), now=NOW)
    run, warnings = build_run(
        [a],
        target,
        declared(target, engine_revision="other"),
        now=NOW,
        allow_revision_mismatch=True,
    )
    assert run.subject.engine_revision == "other" and warnings


def test_low_confidence_and_effective_concurrency_warnings(tmp_path, target):
    raw = load_aiperf_dir(
        fake(
            tmp_path,
            "c16",
            concurrency=16,
            ttft_p95_ms=900,
            tps_user_p50=20,
            requests=64,
            ec_avg=9.0,
        )
    )
    _, warnings = build_run([raw], target, declared(target), now=NOW)
    assert any("low confidence" in w for w in warnings)
    assert any("effective concurrency" in w for w in warnings)


def test_reimport_is_idempotent(tmp_path, target):
    raws = sweep(tmp_path / "in")
    run1, _ = build_run(raws, target, declared(target), now=NOW)
    run2, _ = build_run(raws, target, declared(target), now=datetime(2030, 1, 1, tzinfo=UTC))
    assert run1.run_id == run2.run_id
    path, created = write_run(run1, tmp_path / "out")
    assert created and oct(path.stat().st_mode)[-3:] == "600"
    assert write_run(run2, tmp_path / "out") == (path, False)
    assert BenchmarkRun.model_validate_json(path.read_text()) == run1


@pytest.mark.parametrize("leak", ["http://x/v1", "10.1.2.3", "fe80::1:2:3:4", "secret-host"])
def test_sanitization_fails_closed(leak):
    with pytest.raises(ImportRefused):
        assert_sanitized(json.dumps({"label": leak}), {"secret-host"})


def test_schema_rejects_unknown_metric_and_duplicates(tmp_path, target):
    run, _ = build_run(sweep(tmp_path, levels=(1,)), target, declared(target), now=NOW)
    data = json.loads(run.model_dump_json())
    bad = json.loads(json.dumps(data))
    bad["points"][0]["metrics"]["made_up"] = {"unit": "ms"}
    with pytest.raises(ValidationError, match="allowlist"):
        BenchmarkRun.model_validate(bad)
    dup = json.loads(json.dumps(data))
    dup["points"] = dup["points"] * 2
    with pytest.raises(ValidationError, match="duplicate"):
        BenchmarkRun.model_validate(dup)
    extra = {**data, "url": "x"}
    with pytest.raises(ValidationError, match="Extra inputs"):
        BenchmarkRun.model_validate(extra)


def test_exported_schema_is_current():
    assert SCHEMA_PATH.read_text() == benchmark_schema_text()


def test_public_fixtures_are_synthetic_and_valid():
    from tests.make_bench_fixtures import OUT

    files = sorted(OUT.glob("*.json"))
    assert len(files) == 2
    for f in files:
        run = BenchmarkRun.model_validate_json(f.read_text())
        assert run.source_kind == "synthetic"
        assert_sanitized(f.read_text(), set())


def test_declared_gpu_count_overrides_inventory_binding(tmp_path, target):
    raws = sweep(tmp_path, levels=(1,))
    run, _ = build_run(raws, target, declared(target, gpu_count=1), now=NOW)
    assert (run.subject.gpu_count, run.subject.gpu_relation) == (1, "exclusive")
