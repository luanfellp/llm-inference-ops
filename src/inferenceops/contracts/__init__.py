"""Metric contracts (spec §8) and offline checks of Prometheus text exposition."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from inferenceops.config.models import VALIDATION_ORDER, Inventory, ValidationLevel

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


class Capability(_Strict):
    id: str
    status: Literal["supported", "unsupported", "unknown"]
    source: str | None = None
    limitation: str | None = None


class Contract(_Strict):
    profile_id: str
    engine: Literal["llama_cpp", "vllm"]
    validation_level: ValidationLevel
    source_revision: str
    reference_revision: str
    fixture_kind: Literal["synthetic", "sanitized-observed", "official-example"]
    notes: list[str] = Field(default_factory=list)
    families: list[Family]
    capabilities: list[Capability]

    def family(self, metric_id: str) -> Family:
        return next(f for f in self.families if f.metric_id == metric_id)

    def required_names(self) -> list[str]:
        return [f.name for f in self.families if f.required]


def load_contract(profile_id: str, engine: str, root: Path = CONTRACTS_DIR) -> Contract:
    path = root / engine / f"{profile_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"contract {profile_id!r} not found at {path}")
    with open(path, encoding="utf-8") as fh:
        contract = Contract.model_validate(yaml.safe_load(fh))
    ids = {f.metric_id for f in contract.families}
    for cap in contract.capabilities:
        if cap.status == "supported" and cap.source not in ids:
            raise ValueError(f"{profile_id}: capability {cap.id} references unknown {cap.source}")
    return contract


def check_inventory_against_contracts(inv: Inventory, root: Path = CONTRACTS_DIR) -> list[str]:
    """Return human-readable errors; empty list means consistent."""
    errors = []
    for t in inv.targets:
        try:
            c = load_contract(t.compatibility_profile, t.engine, root)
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

_TYPE_LINE = re.compile(r"^# TYPE ([a-zA-Z_:][a-zA-Z0-9_:]*) (\w+)\s*$")
_SAMPLE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+(\S+)")


@dataclass
class Exposition:
    types: dict[str, str] = field(default_factory=dict)
    samples: dict[str, list[float]] = field(default_factory=dict)


def parse_exposition(text: str) -> Exposition:
    exp = Exposition()
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if m := _TYPE_LINE.match(line):
            exp.types[m.group(1)] = m.group(2)
            continue
        if line.startswith("#"):
            continue
        if m := _SAMPLE.match(line):
            exp.samples.setdefault(m.group(1), []).append(float(m.group(3)))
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


def check_exposition(contract: Contract, text: str) -> CheckResult:
    exp = parse_exposition(text)
    problems, present = [], []
    for fam in contract.families:
        if fam.name not in exp.samples:
            if fam.required:
                problems.append(f"required family missing: {fam.name}")
            continue
        present.append(fam.name)
        declared = _declared_type(exp, fam.name)
        if declared is None:
            problems.append(f"{fam.name}: no # TYPE declaration (type cannot be verified)")
        elif declared != fam.type:
            problems.append(f"{fam.name}: type {declared!r} differs from contract {fam.type!r}")
        if fam.type == "counter" and any(v < 0 for v in exp.samples[fam.name]):
            problems.append(f"{fam.name}: negative counter value")
    return CheckResult("incompatible" if problems else "compatible", problems, present)
