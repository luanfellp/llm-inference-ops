"""LIVE-01: profiles derived from observed (sanitized) expositions of real engine builds."""

import re
from pathlib import Path

import pytest

from inferenceops.cli import main
from inferenceops.contracts import check_exposition, find_contract_collection, load_contract

ROOT = Path(__file__).resolve().parents[1]
SANITIZED = ROOT / "fixtures/sanitized"

OBSERVED = [
    ("llama-cpp-b10864-v1", "llama_cpp", SANITIZED / "llama_cpp/b10864-single-model.prom"),
    ("vllm-v1-0-21-0-v1", "vllm", SANITIZED / "vllm/v0-21-0-pooling.prom"),
    ("vllm-v1-0-33-0-v1", "vllm", SANITIZED / "vllm/v0-33-0-generate-tp2.prom"),
    ("dcgm-4-9-0-v1", "nvidia_dcgm", SANITIZED / "nvidia_dcgm/4-9-0-xid-counters-8gpu.prom"),
]


def test_dcgm_fixture_hides_hardware_identity():
    text = (SANITIZED / "nvidia_dcgm/4-9-0-xid-counters-8gpu.prom").read_text(encoding="utf-8")
    uuids = {u for u in re.findall(r'UUID="([^"]+)"', text)}
    assert uuids and all(u.startswith("GPU-00000000-0000-4000-8000-") for u in uuids)
    assert set(re.findall(r'modelName="([^"]+)"', text)) == {"NVIDIA GPU"}


def test_dcgm_observed_profile_does_not_require_families_absent_by_default():
    contract = load_contract("dcgm-4-9-0-v1", "nvidia_dcgm")
    assert "DCGM_FI_DEV_XID_ERROR" not in contract.required_names()


def test_vllm_0_33_admission_rejections_has_no_engine_label():
    text = (SANITIZED / "vllm/v0-33-0-generate-tp2.prom").read_text(encoding="utf-8")
    samples = [ln for ln in text.splitlines() if ln.startswith("vllm:admission_rejections_total")]
    assert samples and all('engine="' not in ln for ln in samples)


@pytest.mark.parametrize(("profile", "engine", "fixture"), OBSERVED)
def test_observed_profile_matches_its_sanitized_fixture(profile, engine, fixture):
    contract = load_contract(profile, engine)
    result = check_exposition(contract, fixture.read_text(encoding="utf-8"))
    assert result.status == "compatible", result.problems
    assert contract.validation_level == "production-observed"
    assert contract.fixture_kind == "sanitized-observed"


@pytest.mark.parametrize(("profile", "engine", "fixture"), OBSERVED)
def test_sanitized_fixture_carries_no_observed_values(profile, engine, fixture):
    text = fixture.read_text(encoding="utf-8")
    assert text.startswith("# SANITIZED")
    for line in text.splitlines():
        if line.startswith("#"):
            continue
        name, value = line.rsplit(" ", 1)
        expected = "1.7e+09" if name.split("{")[0].endswith("_created") else "0"
        assert value == expected, line
    assert 'model_name="' not in text or set(
        part.split('"')[1] for part in text.split('model_name=')[1:]
    ) == {"model-a"}


def test_llama_b10864_prompt_tokens_exclude_cache():
    contract = load_contract("llama-cpp-b10864-v1", "llama_cpp")
    fixture = (SANITIZED / "llama_cpp/b10864-single-model.prom").read_text(encoding="utf-8")
    assert "Number of prompt tokens processed, excluding cached tokens" in fixture
    assert contract.family("prompt_processed_tokens").population == (
        "prompt_tokens_computed_excluding_cache"
    )
    assert contract.family("prompt_cached_tokens").name == "llamacpp:prompt_tokens_cached_total"


def test_llama_high_water_mark_is_never_rated():
    family = load_contract("llama-cpp-b10864-v1", "llama_cpp").family("max_sequence_length_seen")
    assert family.aggregation.operation == "none"


def test_demo_fixture_lacks_b10864_cached_family_but_stays_compatible():
    # Optional families must not break an older exposition of the same engine.
    contract = load_contract("llama-cpp-b10864-v1", "llama_cpp")
    from inferenceops.fixtures.simulator import LlamaCppSimulator

    result = check_exposition(contract, LlamaCppSimulator().render())
    assert result.status == "compatible", result.problems


@pytest.mark.parametrize(
    ("profile", "expected"),
    [("llama-cpp-b10864-v1", "llama_cpp"), ("vllm-v1-0-21-0-v1", "vllm"),
     ("dcgm-4-9-0-demo-v1", "nvidia_dcgm")],
)
def test_contract_collection_is_found_from_profile_id(profile, expected):
    assert find_contract_collection(profile) == expected


def test_unknown_profile_has_no_collection():
    with pytest.raises(FileNotFoundError):
        find_contract_collection("does-not-exist-v1")


def test_inspect_fixture_infers_engine_from_profile(capsys):
    fixture = SANITIZED / "vllm/v0-21-0-pooling.prom"
    assert main(["inspect-fixture", str(fixture), "--profile", "vllm-v1-0-21-0-v1"]) == 0
    assert "compatible: profile=vllm-v1-0-21-0-v1" in capsys.readouterr().out


def test_inspect_fixture_reports_unknown_profile_without_traceback(capsys):
    fixture = SANITIZED / "vllm/v0-21-0-pooling.prom"
    assert main(["inspect-fixture", str(fixture), "--profile", "nope-v1"]) == 2
    assert "nope-v1" in capsys.readouterr().err
