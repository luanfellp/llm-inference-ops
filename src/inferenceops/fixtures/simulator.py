"""Deterministic synthetic llama.cpp metrics (spec §16). Stdlib only.

State advances ONLY through `advance(dt)`; rendering never mutates state, so the simulated load
is independent of how often Prometheus scrapes. Values are SYNTHETIC and carry no performance
meaning for any real engine.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

SCENARIOS = (
    "healthy",
    "idle",
    "queue_pressure",
    "scrape_failure",
    "process_restart",
    "missing_metric",
)


@dataclass
class _Profile:
    gen_tps: float        # generated tokens / s
    prompt_tps: float     # prompt tokens / s
    processing: float
    queue_growth: float   # deferred requests added per second
    queue_cap: float


_PROFILES = {
    "healthy": _Profile(gen_tps=42.0, prompt_tps=180.0, processing=2, queue_growth=-1.0,
                        queue_cap=0),
    "idle": _Profile(gen_tps=0.0, prompt_tps=0.0, processing=0, queue_growth=-1.0, queue_cap=0),
    "queue_pressure": _Profile(gen_tps=48.0, prompt_tps=210.0, processing=4, queue_growth=0.1,
                               queue_cap=24),
}


class LlamaCppSimulator:
    """One simulated llama-server instance (single-model mode)."""

    def __init__(self, phase: float = 0.0) -> None:
        self.phase = phase  # deterministic per-instance offset for the sine variation
        self.sim_time = 0.0
        self.scenario = "healthy"
        self._reset_counters()

    def _reset_counters(self) -> None:
        self.tokens_predicted = 0.0
        self.prompt_tokens = 0.0
        self.prompt_seconds = 0.0
        self.predicted_seconds = 0.0
        self.deferred = 0.0
        self.processing = 0.0
        self.last_gen_tps = 0.0

    def set_scenario(self, name: str) -> None:
        if name not in SCENARIOS:
            raise ValueError(f"unknown scenario {name!r}; choose from {', '.join(SCENARIOS)}")
        if name == "process_restart":
            # A restart zeroes counters, then the process keeps serving normally.
            self._reset_counters()
            self.scenario = "healthy"
            return
        self.scenario = name

    def _effective_profile(self) -> _Profile:
        # scrape_failure / missing_metric keep the underlying process healthy.
        return _PROFILES.get(self.scenario, _PROFILES["healthy"])

    def advance(self, dt: float) -> None:
        if dt <= 0:
            return
        p = self._effective_profile()
        wave = 1.0 + 0.15 * math.sin((self.sim_time + self.phase) / 30.0)
        gen = p.gen_tps * wave
        prompt = p.prompt_tps * wave
        self.tokens_predicted += gen * dt
        self.prompt_tokens += prompt * dt
        if prompt:
            self.prompt_seconds += prompt * dt / 900.0
        if gen:
            self.predicted_seconds += dt * min(p.processing, 1.0)
        self.processing = p.processing
        self.deferred = min(max(self.deferred + p.queue_growth * dt, 0.0), p.queue_cap)
        self.last_gen_tps = gen / p.processing if p.processing else 0.0
        self.sim_time += dt

    @property
    def scrape_should_fail(self) -> bool:
        return self.scenario == "scrape_failure"

    def render(self) -> str:
        """Prometheus text exposition in the shape documented for llama-server [R01]."""
        families = [
            ("llamacpp:prompt_tokens_total", "counter", "Number of prompt tokens processed.",
             self.prompt_tokens),
            ("llamacpp:prompt_seconds_total", "counter", "Prompt process time",
             self.prompt_seconds),
            ("llamacpp:tokens_predicted_total", "counter", "Number of generation tokens processed.",
             self.tokens_predicted),
            ("llamacpp:tokens_predicted_seconds_total", "counter", "Predict process time",
             self.predicted_seconds),
            ("llamacpp:n_busy_slots_per_decode", "gauge", "Average number of busy slots per "
             "llama_decode() call", self.processing),
            ("llamacpp:predicted_tokens_seconds", "gauge", "Average generation throughput in "
             "tokens/s.", self.last_gen_tps),
            ("llamacpp:requests_processing", "gauge", "Number of requests processing.",
             self.processing),
            ("llamacpp:requests_deferred", "gauge", "Number of requests deferred.",
             math.floor(self.deferred)),
        ]
        lines = ["# SYNTHETIC FIXTURE - inferenceops demo, not a real llama-server"]
        for name, kind, help_text, value in families:
            if self.scenario == "missing_metric" and name == "llamacpp:tokens_predicted_total":
                continue
            lines += [f"# HELP {name} {help_text}", f"# TYPE {name} {kind}", f"{name} {value:.6g}"]
        return "\n".join(lines) + "\n"
