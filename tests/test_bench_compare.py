"""`inferenceops bench compare` (ADR-025). Parity with web/src/lib/benchcompare.ts: the console test
loads the same fixture pair and hard-codes the same flagged set."""

import json
from pathlib import Path

import pytest

from inferenceops.bench.compare import compare_runs
from inferenceops.bench.models import BenchmarkRun
from inferenceops.cli import main

FIX = Path(__file__).parent / "fixtures/bench"
BASE, CAND = FIX / "base.json", FIX / "candidate.json"
# Keep identical to the expected set in web/src/lib/__tests__/benchcompare.test.ts.
EXPECTED_FLAGGED = {(1, "tps_per_user_p5"), (2, "ttft_p95")}


def _variant(tmp_path: Path, **patch) -> Path:
    """Candidate with a section replaced, e.g. workload={"fingerprint": ...}."""
    data = json.loads(CAND.read_text())
    for section, fields in patch.items():
        data[section].update(fields)
    path = tmp_path / "variant.json"
    path.write_text(json.dumps(data))
    return path


def _run(*argv: str) -> int:
    return main(["bench", "compare", *argv])


def test_fixture_pair_flags_the_expected_regressions():
    comp = compare_runs(BenchmarkRun.model_validate_json(BASE.read_text()),
                        BenchmarkRun.model_validate_json(CAND.read_text()))
    assert comp.kind == "regression"
    assert {(d.concurrency, d.metric) for d in comp.flagged} == EXPECTED_FLAGGED
    assert comp.levels == [1, 2, 4]


def test_trials_are_averaged_per_level():
    comp = compare_runs(BenchmarkRun.model_validate_json(BASE.read_text()),
                        BenchmarkRun.model_validate_json(CAND.read_text()))
    d = next(d for d in comp.deltas if (d.concurrency, d.metric) == (4, "output_token_throughput"))
    assert (d.base, d.cand) == (105.0, 135.0)
    assert d.worse is False and d.flagged is False  # improvement


def test_regression_exits_1(capsys):
    assert _run(str(BASE), str(CAND)) == 1
    assert "FAIL: 2 flagged" in capsys.readouterr().out


def test_no_regression_exits_0(capsys):
    assert _run(str(BASE), str(BASE)) == 0
    assert "PASS" in capsys.readouterr().out


def test_threshold_and_metrics_narrow_the_gate():
    assert _run(str(BASE), str(CAND), "--threshold-pct", "60") == 0
    assert _run(str(BASE), str(CAND), "--metrics", "output_token_throughput,itl_p95") == 0
    assert _run(str(BASE), str(CAND), "--metrics", "ttft_p95") == 1


def test_blocking_difference_exits_2(tmp_path, capsys):
    other = _variant(tmp_path, workload={"fingerprint": "0" * 16})
    assert _run(str(BASE), str(other)) == 2
    assert "blocking differences: workload" in capsys.readouterr().out


def test_hardware_difference_exits_2_without_flags(tmp_path):
    other = _variant(tmp_path, subject={"gpu_count": 8})
    assert _run(str(BASE), str(other)) == 2
    comp = compare_runs(BenchmarkRun.model_validate_json(BASE.read_text()),
                        BenchmarkRun.model_validate_json(other.read_text()))
    assert comp.kind == "environments"
    assert comp.comparability.comparable and not comp.comparability.regression_allowed
    assert not comp.flagged


def test_different_model_has_no_regression_verdict(tmp_path):
    other = _variant(tmp_path, subject={"model_alias": "model-b"})
    assert _run(str(BASE), str(other)) == 2


@pytest.mark.parametrize("content", ["{not json", '{"schema_version": "1.0"}'])
def test_invalid_file_exits_3_without_traceback(tmp_path, capsys, content):
    bad = tmp_path / "bad.json"
    bad.write_text(content)
    assert _run(str(BASE), str(bad)) == 3
    err = capsys.readouterr().err
    assert "not a valid BenchmarkRun" in err and "Traceback" not in err


def test_unreadable_file_and_bad_arguments_exit_3(tmp_path, capsys):
    assert _run(str(BASE), str(tmp_path / "missing.json")) == 3
    assert _run(str(BASE), str(CAND), "--metrics", "nope") == 3
    assert _run(str(BASE), str(CAND), "--threshold-pct", "-5") == 3
    with pytest.raises(SystemExit) as exc:  # argparse usage error
        _run(str(BASE), str(CAND), "--threshold-pct", "abc")
    assert exc.value.code == 3
    assert "Traceback" not in capsys.readouterr().err


def test_missing_metric_stays_null_not_zero(capsys):
    assert _run(str(BASE), str(CAND), "--format", "json") == 1
    out = json.loads(capsys.readouterr().out)
    itl = [d for d in out["deltas"] if d["metric"] == "itl_p95"]
    assert itl and all(d["cand"] is None and d["delta_pct"] is None for d in itl)
    assert all(d["base"] == 20.0 and not d["flagged"] for d in itl)
    assert {(f["concurrency"], f["metric"]) for f in out["flagged"]} == EXPECTED_FLAGGED


def test_levels_on_one_side_are_listed_not_compared(capsys):
    assert _run(str(BASE), str(CAND), "--format", "json") == 1
    out = json.loads(capsys.readouterr().out)
    assert out["levels"] == [1, 2, 4]
    assert (out["base_only_levels"], out["cand_only_levels"]) == ([8], [16])
    assert {d["concurrency"] for d in out["deltas"]} == {1, 2, 4}
    _run(str(BASE), str(CAND))
    text = capsys.readouterr().out
    assert "only in base (not compared): [8]" in text and "only in candidate" in text


def test_few_trials_note_says_threshold_is_a_convention(capsys):
    _run(str(BASE), str(CAND))
    assert "convention, not statistical significance" in capsys.readouterr().out
