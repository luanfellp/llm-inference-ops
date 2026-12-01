"""BenchmarkRun schema (ADR-025). The console reads files in this shape; see config/schemas/."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from inferenceops.config.models import ID_PATTERN, LABEL_VALUE_PATTERN, Engine

SCHEMA_VERSION = "1.0"

# Closed allowlist of distribution metrics (AIPerf names) kept per point, with their unit.
METRICS: dict[str, str] = {
    "time_to_first_token": "ms",
    "inter_token_latency": "ms",
    "request_latency": "ms",
    "output_token_throughput_per_user": "tokens/sec/user",
    "time_to_first_output_token": "ms",
}
# Scalar metrics (AIPerf name -> unit) kept per point.
SCALARS: dict[str, str] = {
    "output_token_throughput": "tokens/sec",
    "request_throughput": "requests/sec",
    "request_error_rate": "%",
    "completed_request_count": "requests",
    "benchmark_duration": "sec",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Subject(Strict):
    """What was measured: taken from the inventory target, never from the AIPerf export."""

    target_id: str = Field(pattern=ID_PATTERN)
    engine: Engine
    engine_revision: str = Field(min_length=1, max_length=64)
    compatibility_profile: str = Field(pattern=ID_PATTERN)
    model_alias: str = Field(pattern=LABEL_VALUE_PATTERN)
    quantization: str | None = None
    gpu_count: int = Field(ge=0)
    gpu_relation: Literal["exclusive", "shared", "mixed", "none"]
    hardware_class: str | None = Field(default=None, max_length=64)


class Boundary(Strict):
    measured_from: Literal["same_host", "remote_host"]
    endpoint_type: str = Field(min_length=1, max_length=32)
    streaming: bool
    ttft_metric: Literal["time_to_first_token"] = "time_to_first_token"
    prefix_cache: Literal["enabled", "disabled", "unknown"]
    cache_isolation: Literal["fresh_seed_per_level", "same_seed", "server_restarted", "unknown"]


class Workload(Strict):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,62}$")
    dataset_type: str
    isl_mean: float | None
    isl_stddev: float | None
    osl_mean: float | None
    osl_stddev: float | None
    ignore_eos: bool | None
    random_seed: int | None
    fingerprint: str = Field(pattern=r"^[0-9a-f]{16}$")


class Tool(Strict):
    name: Literal["aiperf"]
    version: str
    export_schema_version: str


class Objectives(Strict):
    ttft_p95_seconds: float | None = Field(default=None, gt=0)
    min_output_tokens_per_second_per_user_p5: float | None = Field(default=None, gt=0)
    max_error_rate_pct: float = Field(default=0, ge=0, le=100)


class Stat(Strict):
    unit: str
    avg: float | None = None
    p5: float | None = None
    p50: float | None = None
    p90: float | None = None
    p95: float | None = None
    p99: float | None = None
    min: float | None = None
    max: float | None = None
    std: float | None = None
    count: int | None = None


class PhaseCounts(Strict):
    requests: int = Field(ge=0)
    successful: int = Field(ge=0)
    errors: int = Field(ge=0)


class ProfilingPhase(PhaseCounts):
    start_ns: int = Field(gt=0)
    end_ns: int = Field(gt=0)


class Phases(Strict):
    warmup: PhaseCounts | None
    profiling: ProfilingPhase


class EffectiveConcurrency(Strict):
    avg: float | None
    p50: float | None
    min: float | None
    max: float | None


class ErrorCount(Strict):
    """Error category and count only: messages can carry URLs or payload text and are dropped."""

    code: int | None
    type: str | None = Field(default=None, max_length=64)
    count: int = Field(ge=0)


class Source(Strict):
    file: Literal["profile_export_aiperf.json"] = "profile_export_aiperf.json"
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Point(Strict):
    concurrency: int = Field(ge=1)
    trial: int = Field(ge=0)
    aiperf_benchmark_id: str = Field(max_length=64)
    phases: Phases
    complete: bool
    cancelled: bool
    partial: bool
    invalid_reasons: list[str] = Field(default_factory=list)
    effective_concurrency: EffectiveConcurrency | None
    duration_seconds: float | None
    metrics: dict[str, Stat]
    scalars: dict[str, float | None]
    errors: list[ErrorCount] = Field(default_factory=list)
    source: Source

    @model_validator(mode="after")
    def _allowlist(self) -> Point:
        for name, stat in self.metrics.items():
            if name not in METRICS:
                raise ValueError(f"metric {name!r} is not in the allowlist")
            if stat.unit != METRICS[name]:
                raise ValueError(
                    f"metric {name!r} has unit {stat.unit!r}, expected {METRICS[name]!r}"
                )
        unknown = set(self.scalars) - set(SCALARS)
        if unknown:
            raise ValueError(f"scalars not in the allowlist: {sorted(unknown)}")
        return self


class BenchmarkRun(Strict):
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    run_id: str = Field(pattern=ID_PATTERN)
    source_kind: Literal["benchmark", "synthetic"]
    imported_at: datetime
    label: str | None = Field(default=None, max_length=120)
    subject: Subject
    boundary: Boundary
    workload: Workload
    tool: Tool
    objectives: Objectives | None = None
    points: list[Point] = Field(min_length=1)

    @model_validator(mode="after")
    def _points(self) -> BenchmarkRun:
        keys = [(p.concurrency, p.trial) for p in self.points]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate (concurrency, trial) point")
        if keys != sorted(keys):
            raise ValueError("points must be sorted by (concurrency, trial)")
        return self
