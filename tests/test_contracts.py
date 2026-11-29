from inferenceops.contracts import check_exposition, load_contract, parse_exposition
from inferenceops.fixtures.simulator import LlamaCppSimulator
from tests.conftest import ROOT


def contract():
    return load_contract("llama-cpp-demo-v1", "llama_cpp")


def test_contract_declares_semantics_for_every_family():
    c = contract()
    for f in c.families:
        assert f.unit and f.population and f.scope and f.aggregation and f.description
    caps = {cap.id: cap.status for cap in c.capabilities}
    assert caps["server_ttft"] == "unsupported"  # never invented for llama.cpp demo
    assert caps["output_throughput"] == "supported"


def test_simulator_output_is_compatible():
    sim = LlamaCppSimulator()
    sim.advance(10)
    result = check_exposition(contract(), sim.render())
    assert result.status == "compatible", result.problems


def test_missing_required_family_is_incompatible():
    sim = LlamaCppSimulator()
    sim.set_scenario("missing_metric")
    result = check_exposition(contract(), sim.render())
    assert result.status == "incompatible"
    assert "required family missing: llamacpp:tokens_predicted_total" in result.problems


def test_divergent_type_is_incompatible():
    text = (ROOT / "fixtures/synthetic/incompatible_type.prom").read_text()
    result = check_exposition(contract(), text)
    assert result.status == "incompatible"
    assert any("type 'gauge' differs" in p for p in result.problems)


def test_total_suffix_declared_on_family_base_name():
    # prometheus_client exposes `# TYPE x counter` with samples `x_total` [R05]
    text = "# TYPE llamacpp:tokens_predicted counter\nllamacpp:tokens_predicted_total 5\n"
    c = contract()
    fam = next(f for f in c.families if f.name == "llamacpp:tokens_predicted_total")
    result = check_exposition(c.model_copy(update={"families": [fam]}), text)
    assert result.status == "compatible"


def test_parser_handles_labels():
    exp = parse_exposition('llamacpp:requests_deferred{model="m"} 3\n')
    assert exp.samples["llamacpp:requests_deferred"] == [3.0]
