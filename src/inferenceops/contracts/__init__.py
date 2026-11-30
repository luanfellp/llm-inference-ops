"""Metric contracts (spec §8) and offline checks of Prometheus text exposition."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from inferenceops.config.models import (
    VALIDATION_ORDER,
    GpuProvider,
    Inventory,
    ValidationLevel,
)

CONTRACTS_DIR = Path(__file__).resolve().parents[3] / "contracts"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Aggregation(_Strict):
    operation: Literal["rate_before_sum", "sum", "none", "bucket_sum"]
    allowed_across: Literal["independent_replicas", "none"]


class Family(_Strict):
    metric_id: str
    name: str = Field(pattern=r"^[a-zA-Z_:][a-zA-Z0-9_:]*$")
    type: Literal["counter", "gauge", "histogram"]
    unit: str
    measurement_point: Literal["server", "client", "device"]
    population: str
    scope: Literal["engine_instance", "replica", "device", "request"]
    required: bool
    aggregation: Aggregation
    description: str
    buckets: list[float] | None = None

    @model_validator(mode="after")
    def _buckets(self) -> Family:
        if self.buckets is None:
            return self
        if self.type != "histogram" or not self.buckets:
            raise ValueError("buckets must describe a histogram with at least one finite limit")
        if any(not math.isfinite(b) for b in self.buckets):
            raise ValueError("buckets do not include +Inf; it is implicit")
        if self.buckets != sorted(set(self.buckets)):
            raise ValueError("buckets must be unique and increasing")
        return self

    def sample_names(self) -> tuple[str, ...]:
        if self.type == "histogram":
            return tuple(f"{self.name}_{suffix}" for suffix in ("bucket", "sum", "count"))
        return (self.name,)


class Capability(_Strict):
    id: str
    status: Literal["supported", "unsupported", "unknown"]
    source: str | None = None
    limitation: str | None = None


class Contract(_Strict):
    profile_id: str
    engine: Literal["llama_cpp", "vllm"] | None = None
    exporter: GpuProvider | None = None
    validation_level: ValidationLevel
    source_revision: str
    reference_revision: str
    fixture_kind: Literal["synthetic", "sanitized-observed", "official-example"]
    notes: list[str] = Field(default_factory=list)
    families: list[Family]
    capabilities: list[Capability]

    @model_validator(mode="after")
    def _identity(self) -> Contract:
        if (self.engine is None) == (self.exporter is None):
            raise ValueError("declare one of engine or exporter")
        for values in ([f.metric_id for f in self.families], [f.name for f in self.families],
                       [c.id for c in self.capabilities]):
            if len(values) != len(set(values)):
                raise ValueError("duplicate family or capability")
        names = [sample for family in self.families for sample in family.sample_names()]
        if len(names) != len(set(names)):
            raise ValueError("metric families overlap in exposition")
        return self

    def family(self, metric_id: str) -> Family:
        return next(f for f in self.families if f.metric_id == metric_id)

    def required_names(self) -> list[str]:
        return [f.name for f in self.families if f.required]


def find_contract_collection(profile_id: str, root: Path = CONTRACTS_DIR) -> str:
    """Return the engine/exporter directory that holds `profile_id` (profile ids are unique)."""
    matches = sorted(p.parent.name for p in root.glob(f"*/{profile_id}.yaml"))
    if len(matches) != 1:
        found = "not found" if not matches else f"ambiguous: {', '.join(matches)}"
        raise FileNotFoundError(f"contract {profile_id!r} {found} under {root}")
    return matches[0]


def load_contract(profile_id: str, engine: str, root: Path = CONTRACTS_DIR) -> Contract:
    path = root / engine / f"{profile_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"contract {profile_id!r} not found at {path}")
    with open(path, encoding="utf-8") as fh:
        contract = Contract.model_validate(yaml.safe_load(fh))
    if contract.profile_id != profile_id or (contract.engine or contract.exporter) != engine:
        raise ValueError(f"{profile_id}: profile identity does not match the contract path")
    ids = {f.metric_id for f in contract.families}
    for cap in contract.capabilities:
        if (cap.status == "supported" or cap.source is not None) and cap.source not in ids:
            raise ValueError(f"{profile_id}: capability {cap.id} references unknown {cap.source}")
    return contract


def check_inventory_against_contracts(inv: Inventory, root: Path = CONTRACTS_DIR) -> list[str]:
    """Return human-readable errors; empty list means consistent."""
    errors = []
    targets = [(t, t.engine) for t in inv.targets]
    targets.extend((t, t.provider) for t in inv.gpu_exporters)
    for t, collection in targets:
        try:
            c = load_contract(t.compatibility_profile, collection, root)
        except (FileNotFoundError, ValueError) as exc:
            errors.append(f"target {t.id}: {exc}")
            continue
        if VALIDATION_ORDER.index(t.validation_level) > VALIDATION_ORDER.index(c.validation_level):
            errors.append(f"target {t.id}: claims {t.validation_level} but profile "
                          f"{c.profile_id} is only {c.validation_level}")
        if t.source_kind == "synthetic" and c.fixture_kind != "synthetic":
            errors.append(f"target {t.id}: synthetic target must use a synthetic profile")
        if t.source_kind == "native" and c.fixture_kind == "synthetic":
            errors.append(f"target {t.id}: native target cannot use synthetic profile "
                          f"{c.profile_id}")
    return errors


# ---------------------------------------------------------------- exposition parsing

_METRIC_NAME = r"[a-zA-Z_:][a-zA-Z0-9_:]*"
_TYPE_LINE = re.compile(rf"^# TYPE ({_METRIC_NAME}) (\w+)\s*$")
_SAMPLE = re.compile(
    rf'^({_METRIC_NAME})(?:\{{((?:"(?:[^"\\]|\\.)*"|[^"}}])*)\}})?'
    r'\s+(\S+)(?:\s+[+-]?\d+)?$'
)
_LABEL = re.compile(r'\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*"((?:[^"\\]|\\["\\n])*)"\s*')
_UNESCAPE = re.compile(r'\\(["\\n])')


def _labels(text: str) -> tuple[tuple[str, str], ...]:
    labels: dict[str, str] = {}
    offset = 0
    while offset < len(text):
        match = _LABEL.match(text, offset)
        if not match:
            raise ValueError("invalid metric labels")
        key, value = match.groups()
        if key in labels:
            raise ValueError(f"duplicate label {key}")
        labels[key] = _UNESCAPE.sub(lambda m: "\n" if m[1] == "n" else m[1], value)
        offset = match.end()
        if offset == len(text):
            break
        if text[offset] != ",":
            raise ValueError("expected comma between labels")
        offset += 1
    return tuple(sorted(labels.items()))


@dataclass(frozen=True)
class Sample:
    labels: tuple[tuple[str, str], ...]
    value: float


@dataclass
class Exposition:
    types: dict[str, str] = field(default_factory=dict)
    series: dict[str, list[Sample]] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    @property
    def samples(self) -> dict[str, list[float]]:
        return {name: [sample.value for sample in values] for name, values in self.series.items()}


def parse_exposition(text: str) -> Exposition:
    exp = Exposition()
    seen = set()
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if m := _TYPE_LINE.fullmatch(line):
            if m[1] in exp.types:
                exp.problems.append(f"line {line_no}: duplicate TYPE for {m[1]}")
            exp.types[m[1]] = m[2]
            continue
        if line.startswith("#"):
            continue
        try:
            match = _SAMPLE.fullmatch(line)
            if match is None:
                raise ValueError("invalid metric sample")
            name, label_text, value = match.groups()
            labels = _labels((label_text or "").strip())
            if (name, labels) in seen:
                raise ValueError(f"{name}: duplicate series")
            sample = Sample(labels, float(value))
            seen.add((name, labels))
            exp.series.setdefault(name, []).append(sample)
        except ValueError as exc:
            exp.problems.append(f"line {line_no}: {exc}")
    return exp


def _declared_type(exp: Exposition, name: str) -> str | None:
    # Exposition may declare the family with or without the _total suffix [R05].
    if name in exp.types:
        return exp.types[name]
    if name.endswith("_total"):
        return exp.types.get(name.removesuffix("_total"))
    return None


@dataclass
class CheckResult:
    status: Literal["compatible", "incompatible"]
    problems: list[str]
    present: list[str]


@dataclass
class Histogram:
    buckets: dict[float, float] = field(default_factory=dict)
    count: float | None = None
    total: float | None = None


def _count(value: float) -> bool:
    return math.isfinite(value) and value >= 0 and value.is_integer()


def _check_histogram(family: Family, exp: Exposition) -> list[str]:
    problems = []
    groups: dict[tuple[tuple[str, str], ...], Histogram] = {}
    if family.name in exp.series:
        problems.append(f"{family.name}: unexpected unsuffixed histogram sample")
    for component, name in zip(("bucket", "sum", "count"), family.sample_names(), strict=True):
        for sample in exp.series.get(name, []):
            labels = dict(sample.labels)
            bound = labels.pop("le", None)
            identity = tuple(sorted(labels.items()))
            hist = groups.setdefault(identity, Histogram())
            prefix = f"{family.name}{dict(identity)}"
            if component == "bucket":
                try:
                    upper = float(bound) if bound is not None else math.nan
                except ValueError:
                    upper = math.nan
                if not (math.isfinite(upper) or bound == "+Inf"):
                    problems.append(f"{prefix}: invalid or missing le")
                elif upper in hist.buckets:
                    problems.append(f"{prefix}: duplicate bucket boundary {bound}")
                else:
                    hist.buckets[upper] = sample.value
            elif bound is not None:
                problems.append(f"{prefix}: {component} cannot have le")
            elif component == "sum":
                hist.total = sample.value
            else:
                hist.count = sample.value
    for identity, hist in groups.items():
        prefix = f"{family.name}{dict(identity)}"
        if hist.count is None or hist.total is None or math.inf not in hist.buckets:
            problems.append(f"{prefix}: histogram must include _sum, _count and +Inf bucket")
        counts = list(hist.buckets.values())
        if list(hist.buckets) != sorted(hist.buckets):
            problems.append(f"{prefix}: bucket boundaries must be ordered")
        if (any(not _count(value) for value in counts)
                or (hist.count is not None and not _count(hist.count))):
            problems.append(f"{prefix}: counts must be finite nonnegative integers")
        if any(left > right for left, right in zip(counts, counts[1:], strict=False)):
            problems.append(f"{prefix}: bucket counts must be cumulative")
        if hist.count is not None and hist.buckets.get(math.inf) != hist.count:
            problems.append(f"{prefix}: +Inf bucket must equal _count")
        if hist.total is not None and (
            not math.isfinite(hist.total) or (family.unit == "seconds" and hist.total < 0)
        ):
            problems.append(f"{prefix}: invalid histogram sum")
        if family.buckets is not None and list(hist.buckets) != [*family.buckets, math.inf]:
            problems.append(f"{prefix}: bucket boundaries differ from contract")
    return problems


def check_exposition(contract: Contract, text: str) -> CheckResult:
    exp = parse_exposition(text)
    problems, present = list(exp.problems), []
    for fam in contract.families:
        if not any(name in exp.series for name in (*fam.sample_names(), fam.name)):
            if fam.required:
                problems.append(f"required family missing: {fam.name}")
            continue
        present.append(fam.name)
        declared = _declared_type(exp, fam.name)
        if declared is None:
            problems.append(f"{fam.name}: no # TYPE declaration (type cannot be verified)")
        elif declared != fam.type:
            problems.append(f"{fam.name}: type {declared!r} differs from contract {fam.type!r}")
        if fam.type == "histogram":
            problems.extend(_check_histogram(fam, exp))
        if fam.type == "counter" and any(
            not math.isfinite(sample.value) or sample.value < 0 for sample in exp.series[fam.name]
        ):
            problems.append(f"{fam.name}: nonfinite or negative counter value")
    return CheckResult("incompatible" if problems else "compatible", problems, present)
