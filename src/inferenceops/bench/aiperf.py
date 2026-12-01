"""Import AIPerf results into a sanitized BenchmarkRun (BENCH-01, ADR-025).

Reads only `profile_export_aiperf.json`, `phase_manifest.json` and `.aiperf_results_ready.json` of
each run directory (one concurrency level each). Never reads `inputs.json` or logs. Everything that
identifies the environment (endpoint URLs, CLI command, served model name, tokenizer) is dropped,
and the result is refused if any URL, IP address or those strings survive.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from inferenceops.bench.models import (
    METRICS,
    SCALARS,
    BenchmarkRun,
    Boundary,
    EffectiveConcurrency,
    ErrorCount,
    Objectives,
    PhaseCounts,
    Phases,
    Point,
    ProfilingPhase,
    Source,
    Stat,
    Subject,
    Tool,
    Workload,
)
from inferenceops.config.models import Target

SUPPORTED_EXPORT_SCHEMAS = {"1.7"}  # verified with AIPerf 0.14.0; others need a fixture first
LOW_CONFIDENCE_COUNT = 100
EXPORT = "profile_export_aiperf.json"
_URL = re.compile(r"https?://", re.I)
_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
# Full (8 groups) or "::"-compressed IPv6; plain "hh:mm:ss" timestamps must not match.
_IPV6 = re.compile(
    r"(?<![0-9a-f:])(?:(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}|"
    r"(?:[0-9a-f]{1,4}:){1,6}:(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4}){0,5})?)(?![0-9a-f:])",
    re.I,
)


class ImportRefused(ValueError):
    pass


@dataclass(frozen=True)
class RawRun:
    path: Path
    export: dict
    manifest: dict
    ready: dict
    sha256: str


@dataclass(frozen=True)
class Declared:
    """Facts AIPerf does not record; the operator declares them at import time."""

    engine_revision: str
    measured_from: str
    prefix_cache: str
    cache_isolation: str
    workload_name: str
    hardware_class: str | None = None
    label: str | None = None
    objectives: Objectives | None = None
    source_kind: str = "benchmark"
    gpu_count: int | None = None  # when the measured instance differs from the inventory binding


def load_aiperf_dir(path: Path) -> RawRun:
    export_path = path / EXPORT
    if not export_path.is_file():
        raise ImportRefused(f"{path}: {EXPORT} not found")
    data = export_path.read_bytes()
    export = json.loads(data)
    schema = str(export.get("schema_version"))
    if schema not in SUPPORTED_EXPORT_SCHEMAS:
        raise ImportRefused(
            f"{path}: AIPerf export schema {schema!r} is not verified "
            f"(supported: {sorted(SUPPORTED_EXPORT_SCHEMAS)})"
        )
    manifest = (
        json.loads((path / "phase_manifest.json").read_text())
        if (path / "phase_manifest.json").is_file()
        else {}
    )
    ready = (
        json.loads((path / ".aiperf_results_ready.json").read_text())
        if (path / ".aiperf_results_ready.json").is_file()
        else {}
    )
    return RawRun(path, export, manifest, ready, hashlib.sha256(data).hexdigest())


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _stat(name: str, raw: dict) -> Stat:
    unit = raw.get("unit")
    if unit != METRICS[name]:
        raise ImportRefused(f"metric {name}: unit {unit!r}, expected {METRICS[name]!r}")
    count = raw.get("count")
    return Stat(
        unit=unit,
        count=int(count) if isinstance(count, int) else None,
        **{
            k: _num(raw.get(k))
            for k in ("avg", "p5", "p50", "p90", "p95", "p99", "min", "max", "std")
        },
    )


def _phase(manifest: dict, kind: str) -> dict | None:
    found = [p for p in manifest.get("phases", []) if p.get("phase_kind") == kind]
    if len(found) > 1:
        raise ImportRefused(f"more than one {kind} phase in one run is not supported")
    return found[0] if found else None


def _profiling_concurrency(export: dict) -> int:
    phases = [
        p for p in export.get("input_config", {}).get("phases", []) if p.get("kind") == "profiling"
    ]
    if len(phases) != 1 or not isinstance(phases[0].get("concurrency"), int):
        raise ImportRefused("expected exactly one profiling phase with an integer concurrency")
    return phases[0]["concurrency"]


def point_from_raw(raw: RawRun) -> Point:
    e, m = raw.export, raw.manifest
    prof = _phase(m, "profiling")
    if prof is None:
        raise ImportRefused(f"{raw.path}: phase_manifest.json has no profiling phase")
    warm = _phase(m, "warmup")
    metrics = {name: _stat(name, e[name]) for name in METRICS if isinstance(e.get(name), dict)}
    scalars: dict[str, float | None] = {}
    for name, unit in SCALARS.items():
        item = e.get(name)
        if isinstance(item, dict):
            if item.get("unit") != unit:
                raise ImportRefused(f"scalar {name}: unit {item.get('unit')!r}, expected {unit!r}")
            scalars[name] = _num(item.get("avg"))
        else:
            scalars[name] = None
    ec = e.get("effective_concurrency")
    errors = [
        ErrorCount(
            code=(d := item.get("error_details") or {}).get("code"),
            type=(str(d.get("type"))[:64] if d.get("type") is not None else None),
            count=int(item.get("count", 0)),
        )
        for item in e.get("error_summary") or []
    ]
    return Point(
        concurrency=_profiling_concurrency(e),
        trial=int((e.get("run_info") or {}).get("trial") or 0),
        aiperf_benchmark_id=str(e.get("benchmark_id", ""))[:64],
        phases=Phases(
            warmup=None
            if warm is None
            else PhaseCounts(
                requests=warm["total_request_count"],
                successful=warm["successful_request_count"],
                errors=warm["error_request_count"],
            ),
            profiling=ProfilingPhase(
                requests=prof["total_request_count"],
                successful=prof["successful_request_count"],
                errors=prof["error_request_count"],
                start_ns=prof["start_ns"],
                end_ns=prof["end_ns"],
            ),
        ),
        complete=bool(e.get("is_complete")),
        cancelled=bool(
            e.get("was_cancelled") or raw.ready.get("was_cancelled") or prof.get("was_cancelled")
        ),
        partial=bool(raw.ready.get("partial")),
        invalid_reasons=[str(r)[:200] for r in (e.get("runtime_submission_invalid_reasons") or [])][
            :10
        ],
        effective_concurrency=None
        if not isinstance(ec, dict)
        else EffectiveConcurrency(
            avg=_num(ec.get("avg")),
            p50=_num(ec.get("p50")),
            min=_num(ec.get("min")),
            max=_num(ec.get("max")),
        ),
        duration_seconds=scalars.get("benchmark_duration"),
        metrics=metrics,
        scalars=scalars,
        errors=errors,
        source=Source(sha256=raw.sha256),
    )


def _workload_facts(export: dict) -> dict:
    ic = export.get("input_config", {})
    ep = ic.get("endpoint", {})
    ds = (ic.get("datasets") or [{}])[0]
    prompts = ds.get("prompts") or {}
    extra = ep.get("extra")
    ignore = extra.get("ignore_eos") if isinstance(extra, dict) else None
    return {
        "endpoint_type": str(ep.get("type", "unknown")),
        "streaming": bool(ep.get("streaming")),
        "dataset_type": str(ds.get("type", "unknown")),
        "isl_mean": _num((prompts.get("isl") or {}).get("mean")),
        "isl_stddev": _num((prompts.get("isl") or {}).get("stddev")),
        "osl_mean": _num((prompts.get("osl") or {}).get("mean")),
        "osl_stddev": _num((prompts.get("osl") or {}).get("stddev")),
        "ignore_eos": ignore if isinstance(ignore, bool) else None,
    }


def _forbidden_strings(export: dict) -> set[str]:
    ic = export.get("input_config", {})
    out: set[str] = set()
    for url in ic.get("endpoint", {}).get("urls") or []:
        out.add(str(url))
        host = urlsplit(str(url)).hostname
        if host:
            out.add(host)
    for model in (ic.get("models") or {}).get("items") or []:
        out.add(str(model.get("name") if isinstance(model, dict) else model))
    tok = (ic.get("tokenizer") or {}).get("name")
    if tok:
        out.add(str(tok))
    return {s for s in out if len(s) >= 3}


def assert_sanitized(text: str, forbidden: set[str]) -> None:
    """Fail closed if the normalized record still carries anything environment-identifying."""
    if _URL.search(text):
        raise ImportRefused("refusing to write: a URL survived normalization")
    if _IPV4.search(text) or _IPV6.search(text):
        raise ImportRefused("refusing to write: an IP address survived normalization")
    for s in forbidden:
        if s in text:
            raise ImportRefused("refusing to write: an endpoint, model or tokenizer name survived")


def _subject(target: Target, declared: Declared) -> Subject:
    relations = {b.relation for b in target.gpu_bindings}
    relation = "none" if not relations else relations.pop() if len(relations) == 1 else "mixed"
    gpu_count = len(target.gpu_bindings)
    if declared.gpu_count is not None:
        gpu_count = declared.gpu_count
        relation = "exclusive" if gpu_count else "none"
    return Subject(
        target_id=target.id,
        engine=target.engine,
        engine_revision=declared.engine_revision,
        compatibility_profile=target.compatibility_profile,
        model_alias=target.model_alias,
        quantization=target.quantization,
        gpu_count=gpu_count,
        gpu_relation=relation,
        hardware_class=declared.hardware_class,
    )


def build_run(
    raws: list[RawRun],
    target: Target,
    declared: Declared,
    *,
    now: datetime,
    allow_partial: bool = False,
    allow_revision_mismatch: bool = False,
) -> tuple[BenchmarkRun, list[str]]:
    if not raws:
        raise ImportRefused("no AIPerf run directories given")
    warnings: list[str] = []
    if declared.engine_revision != target.engine_revision:
        if not allow_revision_mismatch:
            raise ImportRefused(
                f"engine revision {declared.engine_revision!r} differs from the "
                f"inventory ({target.engine_revision!r}); "
                "pass --allow-revision-mismatch to record it anyway"
            )
        warnings.append("engine revision differs from the inventory (recorded as declared)")
    facts = [_workload_facts(r.export) for r in raws]
    if any(f != facts[0] for f in facts):
        raise ImportRefused("run directories use different workloads or endpoints")
    versions = {(r.export.get("aiperf_version"), r.export.get("schema_version")) for r in raws}
    if len(versions) != 1:
        raise ImportRefused("run directories come from different AIPerf versions")
    points = []
    for raw in raws:
        p = point_from_raw(raw)
        if (not p.complete or p.cancelled or p.partial) and not allow_partial:
            raise ImportRefused(
                f"{raw.path}: incomplete, cancelled or partial run "
                "(pass --allow-partial to keep it as non-evaluable)"
            )
        points.append(p)
    points.sort(key=lambda p: (p.concurrency, p.trial))
    seeds = {
        (r.export.get("input_config", {}).get("datasets") or [{}])[0].get("random_seed")
        for r in raws
    }
    f = facts[0]
    fingerprint = hashlib.sha256(json.dumps(f, sort_keys=True).encode()).hexdigest()[:16]
    workload = Workload(
        name=declared.workload_name,
        dataset_type=f["dataset_type"],
        isl_mean=f["isl_mean"],
        isl_stddev=f["isl_stddev"],
        osl_mean=f["osl_mean"],
        osl_stddev=f["osl_stddev"],
        ignore_eos=f["ignore_eos"],
        random_seed=next(iter(seeds))
        if len(seeds) == 1 and isinstance(next(iter(seeds)), int)
        else None,
        fingerprint=fingerprint,
    )
    boundary = Boundary(
        measured_from=declared.measured_from,
        endpoint_type=f["endpoint_type"],
        streaming=f["streaming"],
        prefix_cache=declared.prefix_cache,
        cache_isolation=declared.cache_isolation,
    )
    for p in points:
        ttft = p.metrics.get("time_to_first_token")
        if ttft is None or ttft.count is None or ttft.count < LOW_CONFIDENCE_COUNT:
            warnings.append(
                f"c={p.concurrency}: {ttft.count if ttft else 0} requests measured; "
                f"p95 has low confidence (< {LOW_CONFIDENCE_COUNT})"
            )
        ec = p.effective_concurrency
        if ec and ec.avg is not None and ec.avg < 0.9 * p.concurrency:
            warnings.append(
                f"c={p.concurrency}: effective concurrency {ec.avg:.1f} is below 90% "
                "of the requested level"
            )
    if len(points) > 1 and len(seeds) == 1 and declared.prefix_cache != "disabled":
        warnings.append(
            "every level used the same random seed with prefix cache not disabled: "
            "later levels may have hit cached prefixes"
        )
    first_ns = min(p.phases.profiling.start_ns for p in points)
    digest = hashlib.sha256(("|".join(sorted(r.sha256 for r in raws)) + target.id).encode())
    day = datetime.fromtimestamp(first_ns / 1e9, tz=UTC).strftime("%Y%m%d")
    run_id = f"{day}-{digest.hexdigest()[:8]}-{target.id}"[:63].rstrip("-")
    export0 = raws[0].export
    run = BenchmarkRun(
        run_id=run_id,
        source_kind=declared.source_kind,
        imported_at=now,
        label=declared.label,
        subject=_subject(target, declared),
        boundary=boundary,
        workload=workload,
        tool=Tool(
            name="aiperf",
            version=str(export0.get("aiperf_version")),
            export_schema_version=str(export0.get("schema_version")),
        ),
        objectives=declared.objectives,
        points=points,
    )
    forbidden: set[str] = set()
    for r in raws:
        forbidden |= _forbidden_strings(r.export)
    assert_sanitized(run.model_dump_json(), forbidden)
    return run, warnings


def write_run(run: BenchmarkRun, out_dir: Path) -> tuple[Path, bool]:
    """Write `<run_id>.json` (mode 600). Re-importing the same sources is a no-op."""
    out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = out_dir / f"{run.run_id}.json"
    if path.exists():
        return path, False
    path.write_text(run.model_dump_json(indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path, True
