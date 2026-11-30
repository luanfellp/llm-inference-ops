"""Deterministic synthetic vLLM V1 metrics (upstream v0.11.2 reference). Stdlib only.

State advances ONLY through `advance(dt)`; rendering never mutates state, so simulated load
is independent of scrape frequency. Values are SYNTHETIC and carry no performance meaning
for any real vLLM deployment.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Exact finite upper bounds from vllm v0.11.2 (vllm/v1/metrics/loggers.py). +Inf is implicit.
TTFT_BUCKETS: tuple[float, ...] = (
    0.001, 0.005, 0.01, 0.02, 0.04, 0.06, 0.08, 0.1,
    0.25, 0.5, 0.75, 1.0, 2.5, 5.0, 7.5, 10.0,
    20.0, 40.0, 80.0, 160.0, 640.0, 2560.0,
)
ITL_BUCKETS: tuple[float, ...] = (
    0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3,
    0.4, 0.5, 0.75, 1.0, 2.5, 5.0, 7.5, 10.0,
    20.0, 40.0, 80.0,
)
TPOT_BUCKETS: tuple[float, ...] = ITL_BUCKETS
REQUEST_LATENCY_BUCKETS: tuple[float, ...] = (
    0.3, 0.5, 0.8, 1.0, 1.5, 2.0, 2.5, 5.0, 10.0, 15.0,
    20.0, 30.0, 40.0, 50.0, 60.0, 120.0, 240.0, 480.0, 960.0, 1920.0, 7680.0,
)

FINISH_REASONS: tuple[str, ...] = ("stop", "length", "abort")

SCENARIOS: tuple[str, ...] = (
    "healthy",
    "idle",
    "queue_pressure",
    "scrape_failure",
    "process_restart",
    "missing_metric",
    "incomplete_histogram",
)


@dataclass(frozen=True)
class _Profile:
    gen_tps: float
    prompt_tps: float
    prefix_hit_ratio: float
    running: float
    queue_growth: float
    queue_cap: float
    kv_cache_ratio: float
    req_rate: float
    preempt_rate: float
    ttft_samples: tuple[float, ...]
    itl_samples: tuple[float, ...]
    tpot_samples: tuple[float, ...]
    e2e_samples: tuple[float, ...]
    queue_time_samples: tuple[float, ...]
    prefill_time_samples: tuple[float, ...]
    decode_time_samples: tuple[float, ...]


_PROFILES: dict[str, _Profile] = {
    "healthy": _Profile(
        gen_tps=65.0,
        prompt_tps=320.0,
        prefix_hit_ratio=0.65,
        running=3.0,
        queue_growth=-1.0,
        queue_cap=0.0,
        kv_cache_ratio=0.42,
        req_rate=0.8,
        preempt_rate=0.0,
        ttft_samples=(0.06, 0.09, 0.14, 0.22, 0.35),
        itl_samples=(0.018, 0.022, 0.028, 0.036, 0.048),
        tpot_samples=(0.020, 0.025, 0.030, 0.040, 0.052),
        e2e_samples=(0.9, 1.3, 1.8, 2.2, 3.1),
        queue_time_samples=(0.05, 0.08, 0.12, 0.18, 0.25),
        prefill_time_samples=(0.06, 0.09, 0.14, 0.20, 0.30),
        decode_time_samples=(0.7, 1.1, 1.5, 1.9, 2.6),
    ),
    "idle": _Profile(
        gen_tps=0.0,
        prompt_tps=0.0,
        prefix_hit_ratio=0.0,
        running=0.0,
        queue_growth=-1.0,
        queue_cap=0.0,
        kv_cache_ratio=0.04,
        req_rate=0.0,
        preempt_rate=0.0,
        ttft_samples=(),
        itl_samples=(),
        tpot_samples=(),
        e2e_samples=(),
        queue_time_samples=(),
        prefill_time_samples=(),
        decode_time_samples=(),
    ),
    "queue_pressure": _Profile(
        gen_tps=78.0,
        prompt_tps=410.0,
        prefix_hit_ratio=0.35,
        running=8.0,
        queue_growth=0.25,
        queue_cap=24.0,
        kv_cache_ratio=0.94,
        req_rate=0.5,
        preempt_rate=0.08,
        ttft_samples=(1.2, 2.1, 3.4, 4.8, 6.2),
        itl_samples=(0.09, 0.13, 0.18, 0.24, 0.32),
        tpot_samples=(0.10, 0.14, 0.19, 0.26, 0.34),
        e2e_samples=(8.0, 12.0, 18.0, 25.0, 36.0),
        queue_time_samples=(1.0, 2.2, 4.0, 6.5, 9.0),
        prefill_time_samples=(0.4, 0.7, 1.1, 1.6, 2.2),
        decode_time_samples=(5.5, 8.0, 11.5, 16.0, 23.0),
    ),
}


class _HistogramState:
    """Cumulative Prometheus classic histogram state (integer counts, finite non-negative sum)."""

    def __init__(self, buckets: tuple[float, ...]) -> None:
        self.buckets = buckets
        self.reset()

    def reset(self) -> None:
        self.bucket_counts = [0] * len(self.buckets)
        self.count = 0
        self.total_sum = 0.0

    def observe(self, value: float, times: int = 1) -> None:
        if times <= 0 or value < 0 or not math.isfinite(value):
            return
        for idx, bound in enumerate(self.buckets):
            if value <= bound:
                self.bucket_counts[idx] += times
        self.count += times
        self.total_sum += value * times

    def render(
        self,
        name: str,
        help_text: str,
        labels: str,
        *,
        omit_count: bool = False,
    ) -> list[str]:
        lines = [f"# HELP {name} {help_text}", f"# TYPE {name} histogram"]
        for bound, c in zip(self.buckets, self.bucket_counts, strict=True):
            lines.append(f'{name}_bucket{{{labels},le="{bound}"}} {c}')
        lines.append(f'{name}_bucket{{{labels},le="+Inf"}} {self.count}')
        if not omit_count:
            lines.append(f"{name}_count{{{labels}}} {self.count}")
        lines.append(f"{name}_sum{{{labels}}} {self.total_sum:.6f}")
        return lines


class VllmSimulator:
    """One simulated vLLM V1 API-server instance (single collection path per instance)."""

    def __init__(
        self,
        phase: float = 0.0,
        *,
        model_name: str = "demo-vllm-model",
        engine_index: str = "0",
    ) -> None:
        self.phase = phase
        self.model_name = model_name
        self.engine_index = engine_index
        self.sim_time = 0.0
        self.scenario = "healthy"
        self._ttft = _HistogramState(TTFT_BUCKETS)
        self._itl = _HistogramState(ITL_BUCKETS)
        self._tpot = _HistogramState(TPOT_BUCKETS)
        self._e2e = _HistogramState(REQUEST_LATENCY_BUCKETS)
        self._queue_time = _HistogramState(REQUEST_LATENCY_BUCKETS)
        self._prefill_time = _HistogramState(REQUEST_LATENCY_BUCKETS)
        self._decode_time = _HistogramState(REQUEST_LATENCY_BUCKETS)
        self._reset_counters()

    def _reset_counters(self) -> None:
        self.generation_tokens = 0.0
        self.prompt_tokens = 0.0
        self.prefix_cache_queries = 0.0
        self.prefix_cache_hits = 0.0
        self.preemptions = 0.0
        self.requests_running = 0.0
        self.requests_waiting = 0.0
        self.kv_cache_usage = 0.0
        self._req_carry = 0.0
        self._itl_carry = 0.0
        self._obs_cursor = 0
        self.request_success: dict[str, int] = {r: 0 for r in FINISH_REASONS}
        for hist in (
            self._ttft,
            self._itl,
            self._tpot,
            self._e2e,
            self._queue_time,
            self._prefill_time,
            self._decode_time,
        ):
            hist.reset()

    def set_scenario(self, name: str) -> None:
        if name not in SCENARIOS:
            raise ValueError(f"unknown scenario {name!r}; choose from {', '.join(SCENARIOS)}")
        if name == "process_restart":
            self._reset_counters()
            self.scenario = "healthy"
            return
        self.scenario = name

    def _effective_profile(self) -> _Profile:
        return _PROFILES.get(self.scenario, _PROFILES["healthy"])

    def advance(self, dt: float) -> None:
        if dt <= 0:
            return
        p = self._effective_profile()
        wave = 1.0 + 0.12 * math.sin((self.sim_time + self.phase) / 30.0)
        gen = p.gen_tps * wave
        prompt = p.prompt_tps * wave
        self.generation_tokens += gen * dt
        self.prompt_tokens += prompt * dt
        self.prefix_cache_queries += prompt * dt
        self.prefix_cache_hits += prompt * dt * p.prefix_hit_ratio
        self.preemptions += p.preempt_rate * dt
        self.requests_running = p.running
        self.requests_waiting = min(
            max(self.requests_waiting + p.queue_growth * dt, 0.0), p.queue_cap
        )
        kv_wave = 0.02 * math.sin((self.sim_time + self.phase) / 45.0)
        self.kv_cache_usage = min(max(p.kv_cache_ratio + kv_wave, 0.0), 1.0)

        self._req_carry += p.req_rate * dt
        completed = int(math.floor(self._req_carry))
        self._req_carry -= completed
        for _ in range(completed):
            idx = self._obs_cursor
            self._obs_cursor += 1
            if p.ttft_samples:
                self._ttft.observe(p.ttft_samples[idx % len(p.ttft_samples)])
                self._tpot.observe(p.tpot_samples[idx % len(p.tpot_samples)])
                self._e2e.observe(p.e2e_samples[idx % len(p.e2e_samples)])
                self._queue_time.observe(p.queue_time_samples[idx % len(p.queue_time_samples)])
                self._prefill_time.observe(
                    p.prefill_time_samples[idx % len(p.prefill_time_samples)]
                )
                self._decode_time.observe(p.decode_time_samples[idx % len(p.decode_time_samples)])
            if idx % 10 == 9:
                self.request_success["length"] += 1
            elif idx % 25 == 24:
                self.request_success["abort"] += 1
            else:
                self.request_success["stop"] += 1

        if p.itl_samples and gen > 0:
            self._itl_carry += gen * dt
            itl_obs = int(math.floor(self._itl_carry))
            self._itl_carry -= itl_obs
            n = len(p.itl_samples)
            base_each, rem = divmod(itl_obs, n)
            for i, val in enumerate(p.itl_samples):
                count = base_each + (1 if i < rem else 0)
                if count:
                    self._itl.observe(val, count)

        self.sim_time += dt

    @property
    def scrape_should_fail(self) -> bool:
        return self.scenario == "scrape_failure"

    def render(self) -> str:
        """Prometheus text exposition in the shape of vLLM V1 v0.11.2."""
        labels = f'engine="{self.engine_index}",model_name="{self.model_name}"'
        lines = ["# SYNTHETIC FIXTURE - inferenceops demo, not a real vLLM server"]

        scalars = [
            (
                "vllm:num_requests_running",
                "gauge",
                "Number of requests in model execution batches.",
                self.requests_running,
            ),
            (
                "vllm:num_requests_waiting",
                "gauge",
                "Number of requests waiting for execution.",
                math.floor(self.requests_waiting),
            ),
            (
                "vllm:kv_cache_usage_perc",
                "gauge",
                "KV-cache usage. 1 means 100 percent usage.",
                self.kv_cache_usage,
            ),
            (
                "vllm:prompt_tokens_total",
                "counter",
                "Number of prefill tokens processed.",
                math.floor(self.prompt_tokens),
            ),
            (
                "vllm:generation_tokens_total",
                "counter",
                "Number of generation tokens processed.",
                math.floor(self.generation_tokens),
            ),
            (
                "vllm:prefix_cache_queries_total",
                "counter",
                "Prefix cache queries, in terms of number of queried tokens.",
                math.floor(self.prefix_cache_queries),
            ),
            (
                "vllm:prefix_cache_hits_total",
                "counter",
                "Prefix cache hits, in terms of number of cached tokens.",
                math.floor(self.prefix_cache_hits),
            ),
            (
                "vllm:num_preemptions_total",
                "counter",
                "Cumulative number of preemption from the engine.",
                math.floor(self.preemptions),
            ),
        ]

        for name, kind, help_text, value in scalars:
            if self.scenario == "missing_metric" and name == "vllm:generation_tokens_total":
                continue
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} {kind}")
            lines.append(f"{name}{{{labels}}} {value:.6g}")

        lines.append("# HELP vllm:request_success_total Count of successfully processed requests.")
        lines.append("# TYPE vllm:request_success_total counter")
        for reason in FINISH_REASONS:
            lines.append(
                f'vllm:request_success_total{{{labels},finished_reason="{reason}"}} '
                f"{self.request_success[reason]}"
            )

        histograms = [
            (
                "vllm:time_to_first_token_seconds",
                "Histogram of time to first token in seconds.",
                self._ttft,
                self.scenario == "incomplete_histogram",
            ),
            (
                "vllm:inter_token_latency_seconds",
                "Histogram of inter-token latency in seconds.",
                self._itl,
                False,
            ),
            (
                "vllm:request_time_per_output_token_seconds",
                "Histogram of time_per_output_token_seconds per request.",
                self._tpot,
                False,
            ),
            (
                "vllm:e2e_request_latency_seconds",
                "Histogram of e2e request latency in seconds.",
                self._e2e,
                False,
            ),
            (
                "vllm:request_queue_time_seconds",
                "Histogram of time spent in WAITING phase for request.",
                self._queue_time,
                False,
            ),
            (
                "vllm:request_prefill_time_seconds",
                "Histogram of time spent in PREFILL phase for request.",
                self._prefill_time,
                False,
            ),
            (
                "vllm:request_decode_time_seconds",
                "Histogram of time spent in DECODE phase for request.",
                self._decode_time,
                False,
            ),
        ]
        for name, help_text, hist, omit_count in histograms:
            lines.extend(hist.render(name, help_text, labels, omit_count=omit_count))

        return "\n".join(lines) + "\n"
