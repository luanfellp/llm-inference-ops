import pytest

from inferenceops.contracts import parse_exposition
from inferenceops.fixtures.simulator import SCENARIOS, LlamaCppSimulator


def value(sim, name):
    return parse_exposition(sim.render()).samples[name][0]


def test_reading_metrics_does_not_advance_state():
    sim = LlamaCppSimulator()
    sim.advance(30)
    first = sim.render()
    for _ in range(50):
        sim.render()
    assert sim.render() == first


def test_deterministic_for_same_steps():
    a, b = LlamaCppSimulator(), LlamaCppSimulator()
    for sim in (a, b):
        for _ in range(100):
            sim.advance(1.0)
    assert a.render() == b.render()


def test_healthy_counters_grow():
    sim = LlamaCppSimulator()
    sim.advance(60)
    assert value(sim, "llamacpp:tokens_predicted_total") > 0
    assert value(sim, "llamacpp:requests_deferred") == 0


def test_idle_is_a_valid_zero():
    sim = LlamaCppSimulator()
    sim.advance(10)
    before = value(sim, "llamacpp:tokens_predicted_total")
    sim.set_scenario("idle")
    sim.advance(60)
    assert value(sim, "llamacpp:tokens_predicted_total") == before
    assert value(sim, "llamacpp:requests_processing") == 0


def test_queue_pressure_grows_and_caps():
    sim = LlamaCppSimulator()
    sim.set_scenario("queue_pressure")
    sim.advance(60)
    assert value(sim, "llamacpp:requests_deferred") == 6
    for _ in range(600):
        sim.advance(1)
    assert value(sim, "llamacpp:requests_deferred") == 24


def test_process_restart_resets_counters_then_continues():
    sim = LlamaCppSimulator()
    sim.advance(120)
    sim.set_scenario("process_restart")
    assert value(sim, "llamacpp:tokens_predicted_total") == 0
    assert sim.scenario == "healthy"
    sim.advance(10)
    assert value(sim, "llamacpp:tokens_predicted_total") > 0


def test_scrape_failure_flag():
    sim = LlamaCppSimulator()
    sim.set_scenario("scrape_failure")
    assert sim.scrape_should_fail


def test_unknown_scenario():
    with pytest.raises(ValueError):
        LlamaCppSimulator().set_scenario("nope")


def test_all_scenarios_accepted():
    for name in SCENARIOS:
        LlamaCppSimulator().set_scenario(name)
