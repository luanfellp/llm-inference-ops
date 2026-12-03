"""Compare two BenchmarkRun files (ADR-025).

A port of web/src/lib/benchcompare.ts: the CLI and the console must reach the same verdict, so
change one only together with the other (tests/test_bench_compare.py and
web/src/lib/__tests__/benchcompare.test.ts share a fixture pair and the same expected flags).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict

from inferenceops.bench.models import BenchmarkRun, Point

DEFAULT_THRESHOLD_PCT = 10.0
# Fewer trials per level than this and the threshold is a convention, not a significance test.
MIN_TRIALS_FOR_NOISE = 3


def _scalar(name: str) -> Callable[[Point], float | None]:
    return lambda p: p.scalars.get(name)


def _stat(metric: str, field: str) -> Callable[[Point], float | None]:
    def get(p: Point) -> float | None:
        stat = p.metrics.get(metric)
        return getattr(stat, field) if stat else None

    return get


# metric id -> (value of a point, higher is better); same ids as the console.
METRICS: dict[str, tuple[Callable[[Point], float | None], bool]] = {
    "output_token_throughput": (_scalar("output_token_throughput"), True),
    "tps_per_user_p50": (_stat("output_token_throughput_per_user", "p50"), True),
    "tps_per_user_p5": (_stat("output_token_throughput_per_user", "p5"), True),
    "ttft_p95": (_stat("time_to_first_token", "p95"), False),
    "itl_p95": (_stat("inter_token_latency", "p95"), False),
    "error_rate": (_scalar("request_error_rate"), False),
}


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Comparability(Frozen):
    comparable: bool
    regression_allowed: bool
    blocking: list[str]
    warnings: list[str]


class Delta(Frozen):
    concurrency: int
    metric: str
    base: float | None
    cand: float | None
    delta_pct: float | None
    worse: bool
    flagged: bool
    noise_estimate: bool


class Comparison(Frozen):
    comparability: Comparability
    kind: Literal["regression", "engines", "environments"]
    threshold_pct: float
    levels: list[int]
    base_only_levels: list[int]
    cand_only_levels: list[int]
    deltas: list[Delta]

    @property
    def flagged(self) -> list[Delta]:
        return [d for d in self.deltas if d.flagged]

    @property
    def threshold_is_convention(self) -> bool:
        """True when some compared value rests on fewer than 3 trials on either side."""
        return any(d.base is not None and d.cand is not None and not d.noise_estimate
                   for d in self.deltas)

    @property
    def exit_code(self) -> int:
        # Only a regression comparison can produce a verdict: engines or environments that
        # differ must not look like a pass.
        if self.kind != "regression":
            return 2
        return 1 if self.flagged else 0


def comparability(a: BenchmarkRun, b: BenchmarkRun) -> Comparability:
    blocking: list[str] = []
    warnings: list[str] = []
    if a.workload.fingerprint != b.workload.fingerprint:
        blocking.append("workload")
    if (a.boundary.endpoint_type != b.boundary.endpoint_type
            or a.boundary.streaming != b.boundary.streaming):
        blocking.append("endpoint")
    if a.boundary.ttft_metric != b.boundary.ttft_metric:
        blocking.append("ttft_metric")
    if a.boundary.measured_from != b.boundary.measured_from:
        blocking.append("client_side")
    if a.tool.version != b.tool.version:
        warnings.append("tool_version")
    hardware = (a.subject.gpu_count != b.subject.gpu_count
                or a.subject.hardware_class != b.subject.hardware_class)
    if hardware:
        warnings.append("hardware")
    if (a.boundary.prefix_cache != b.boundary.prefix_cache
            or "unknown" in (a.boundary.prefix_cache, b.boundary.prefix_cache)):
        warnings.append("prefix_cache")
    return Comparability(comparable=not blocking, regression_allowed=not blocking and not hardware,
                         blocking=blocking, warnings=warnings)


def _values(run: BenchmarkRun, level: int, metric: str) -> list[float]:
    get = METRICS[metric][0]
    values = (get(p) for p in run.points if p.concurrency == level)
    return [v for v in values if v is not None]


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs)


def _delta(level: int, metric: str, bv: list[float], cv: list[float], threshold_pct: float,
           regression: bool) -> Delta:
    if not bv or not cv:
        # Missing stays missing: never 0, never a pass.
        return Delta(concurrency=level, metric=metric, base=_mean(bv) if bv else None,
                     cand=_mean(cv) if cv else None, delta_pct=None, worse=False, flagged=False,
                     noise_estimate=False)
    b, x = _mean(bv), _mean(cv)
    delta_pct = (0.0 if x == 0 else None) if b == 0 else (x - b) / abs(b) * 100
    higher_is_better = METRICS[metric][1]
    if metric == "error_rate":
        worse = beyond = x > b  # any new error counts, whatever the threshold
    else:
        worse = x < b if higher_is_better else x > b
        beyond = delta_pct is not None and abs(delta_pct) > threshold_pct
    noise_estimate = len(bv) >= MIN_TRIALS_FOR_NOISE and len(cv) >= MIN_TRIALS_FOR_NOISE
    # With enough trials the ranges must also be separated, not just the means.
    separated = (not noise_estimate
                 or (max(cv) < min(bv) if higher_is_better else min(cv) > max(bv)))
    return Delta(concurrency=level, metric=metric, base=b, cand=x, delta_pct=delta_pct,
                 worse=worse, flagged=regression and worse and beyond and separated,
                 noise_estimate=noise_estimate)


def compare_runs(base: BenchmarkRun, cand: BenchmarkRun,
                 threshold_pct: float = DEFAULT_THRESHOLD_PCT,
                 metrics: list[str] | None = None) -> Comparison:
    c = comparability(base, cand)
    same_subject = (base.subject.engine == cand.subject.engine
                    and base.subject.model_alias == cand.subject.model_alias)
    if not c.regression_allowed:
        kind = "environments"
    else:
        kind = "regression" if same_subject else "engines"
    base_levels = {p.concurrency for p in base.points}
    cand_levels = {p.concurrency for p in cand.points}
    levels = sorted(base_levels & cand_levels)
    deltas = [_delta(level, m, _values(base, level, m), _values(cand, level, m), threshold_pct,
                     kind == "regression")
              for level in levels for m in (metrics or METRICS)]
    return Comparison(comparability=c, kind=kind, threshold_pct=threshold_pct, levels=levels,
                      base_only_levels=sorted(base_levels - cand_levels),
                      cand_only_levels=sorted(cand_levels - base_levels), deltas=deltas)


def _fmt(v: float | None) -> str:
    return "no data" if v is None else f"{v:.4g}"


def _status(d: Delta) -> str:
    if d.flagged:
        return "REGRESSION"
    if d.base is None or d.cand is None:
        return "no data"
    return "worse" if d.worse else "ok"


def format_text(comp: Comparison) -> str:
    c = comp.comparability
    lines = [f"kind: {comp.kind}  comparable: {str(c.comparable).lower()}  "
             f"regression verdict allowed: {str(c.regression_allowed).lower()}"]
    if c.blocking:
        lines.append(f"blocking differences: {', '.join(c.blocking)}")
    if c.warnings:
        lines.append(f"warnings: {', '.join(c.warnings)}")
    if comp.kind == "engines":
        lines.append("different engine or model: deltas are informational, no regression verdict")
    if comp.base_only_levels:
        lines.append(f"levels only in base (not compared): {comp.base_only_levels}")
    if comp.cand_only_levels:
        lines.append(f"levels only in candidate (not compared): {comp.cand_only_levels}")
    if comp.deltas:
        head = f"{'c':>4}  {'metric':<24} {'base':>10} {'candidate':>10} {'delta%':>8}  status"
        lines += ["", head]
        for d in comp.deltas:
            status = _status(d)
            pct = "-" if d.delta_pct is None else f"{d.delta_pct:+.1f}"
            lines.append(f"{d.concurrency:>4}  {d.metric:<24} {_fmt(d.base):>10} "
                         f"{_fmt(d.cand):>10} {pct:>8}  {status}")
    if comp.threshold_is_convention:
        lines.append(f"\nNote: with fewer than {MIN_TRIALS_FOR_NOISE} trials per level the "
                     f"{comp.threshold_pct:g}% threshold is a convention, not statistical "
                     "significance.")
    verdict = {
        0: "PASS: no flagged regression",
        1: f"FAIL: {len(comp.flagged)} flagged regression(s)",
        2: "NO VERDICT: runs not comparable for regression",
    }[comp.exit_code]
    lines.append(f"\n{verdict}")
    return "\n".join(lines) + "\n"


def to_json_dict(comp: Comparison) -> dict:
    out = comp.model_dump(mode="json")
    out["flagged"] = [{"concurrency": d.concurrency, "metric": d.metric} for d in comp.flagged]
    out["threshold_is_convention"] = comp.threshold_is_convention
    out["exit_code"] = comp.exit_code
    return out
