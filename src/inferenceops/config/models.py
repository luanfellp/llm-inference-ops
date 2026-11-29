"""Inventory schema (spec §7). Unknown fields are rejected; cross-field rules live in validators."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ID_PATTERN = r"^[a-z0-9][a-z0-9-]{0,62}$"
LABEL_VALUE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$"
_DURATION = re.compile(r"^(\d+)(ms|s|m|h|d)$")
_UNIT_SECONDS = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400}

Engine = Literal["llama_cpp", "vllm"]
Environment = Literal["demo", "lab", "production"]
SourceKind = Literal["native", "probe", "benchmark", "synthetic"]
ValidationLevel = Literal["planned", "synthetic", "fixture-tested", "lab-validated",
                          "production-observed"]
VALIDATION_ORDER = ["planned", "synthetic", "fixture-tested", "lab-validated",
                    "production-observed"]


def duration_seconds(value: str) -> float:
    match = _DURATION.match(value)
    if not match:
        raise ValueError(f"invalid duration {value!r}; use e.g. 15s, 5m, 7d")
    return int(match.group(1)) * _UNIT_SECONDS[match.group(2)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Monitoring(Strict):
    scrape_interval: str = "15s"
    scrape_timeout: str = "5s"
    evaluation_interval: str = "15s"
    retention_time: str = "7d"
    retention_size: str = "1GB"
    allowed_metric_hosts: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _timeouts(self) -> Monitoring:
        for name in ("scrape_interval", "scrape_timeout", "evaluation_interval", "retention_time"):
            duration_seconds(getattr(self, name))
        if duration_seconds(self.scrape_timeout) >= duration_seconds(self.scrape_interval):
            raise ValueError("scrape_timeout must be smaller than scrape_interval")
        return self


class Safety(Strict):
    allow_inference_requests: bool = False
    allow_model_loading: bool = False
    allow_runtime_mutations: bool = False


class Authentication(Strict):
    credentials_file: str  # path read by Prometheus; never inline secrets


class Tls(Strict):
    ca_file: str | None = None
    insecure_skip_verify: Literal[False] = False


class MetricsEndpoint(Strict):
    url: str
    format: Literal["prometheus_text"] = "prometheus_text"
    router_mode: bool = False
    autoload_allowed: bool = False
    authentication: Authentication | None = None
    tls: Tls | None = None

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https"):
            raise ValueError("metrics.url must be http or https")
        if parts.username or parts.password:
            raise ValueError("credentials must not be embedded in metrics.url; "
                             "use metrics.authentication.credentials_file")
        if parts.query or parts.fragment:
            raise ValueError("metrics.url must not carry query string or fragment")
        if not parts.hostname:
            raise ValueError("metrics.url must include a host")
        return value

    @model_validator(mode="after")
    def _router(self) -> MetricsEndpoint:
        if self.router_mode and self.autoload_allowed:
            raise ValueError("router_mode with autoload_allowed=true is refused: "
                             "scraping must never trigger model loading")
        return self


class GpuBinding(Strict):
    gpu_uuid: str
    device_partition_id: str | None = None
    relation: Literal["exclusive", "shared"]


class Alerting(Strict):
    queue_waiting_threshold: float = Field(default=10, gt=0)
    queue_for: str = "5m"
    missing_for: str = "2m"

    @model_validator(mode="after")
    def _durations(self) -> Alerting:
        duration_seconds(self.queue_for)
        duration_seconds(self.missing_for)
        return self


class Target(Strict):
    id: str = Field(pattern=ID_PATTERN)
    service_id: str = Field(pattern=ID_PATTERN)
    deployment_id: str = Field(pattern=ID_PATTERN)
    engine: Engine
    engine_instance_id: str = Field(pattern=ID_PATTERN)
    engine_revision: str
    model_alias: str = Field(pattern=LABEL_VALUE_PATTERN)
    model_revision: str | None = None
    quantization: str | None = None
    host_id: str = Field(pattern=ID_PATTERN)
    compatibility_profile: str = Field(pattern=ID_PATTERN)
    validation_level: ValidationLevel
    source_kind: SourceKind
    metric_scope: Literal["replica", "engine_instance", "service_aggregate"]
    metrics: MetricsEndpoint
    gpu_bindings: list[GpuBinding] = Field(default_factory=list)
    alerting: Alerting = Field(default_factory=Alerting)


class Toggle(Strict):
    enabled: Literal[False] = False  # P0: active load is not implemented


class Inventory(Strict):
    schema_version: Literal["1.0"]
    environment: Environment
    monitoring: Monitoring
    safety: Safety = Field(default_factory=Safety)
    targets: list[Target] = Field(min_length=1)
    active_probes: Toggle = Field(default_factory=Toggle)
    benchmarks: Toggle = Field(default_factory=Toggle)

    @model_validator(mode="after")
    def _cross_checks(self) -> Inventory:
        errors: list[str] = []
        seen: dict[str, set[str]] = {"id": set(), "engine_instance_id": set(), "url": set()}
        exclusive_gpus: dict[str, str] = {}
        shared_gpus: dict[str, str] = {}
        allowed = set(self.monitoring.allowed_metric_hosts)
        for t in self.targets:
            for key, value in (("id", t.id), ("engine_instance_id", t.engine_instance_id),
                               ("url", t.metrics.url.rstrip("/"))):
                if value in seen[key]:
                    errors.append(f"duplicate {key} {value!r}: one collection path per target")
                seen[key].add(value)
            host = urlsplit(t.metrics.url).hostname
            if host not in allowed:
                errors.append(f"target {t.id}: host {host!r} not in "
                              "monitoring.allowed_metric_hosts")
            if self.environment == "production" and (
                t.source_kind == "synthetic" or t.validation_level in ("planned", "synthetic")
            ):
                errors.append(f"target {t.id}: production cannot use synthetic source or profile")
            if self.environment != "demo" and t.source_kind == "synthetic":
                errors.append(f"target {t.id}: synthetic source_kind is only allowed in demo")
            for b in t.gpu_bindings:
                key = f"{b.gpu_uuid}/{b.device_partition_id or '-'}"
                if b.relation == "exclusive":
                    if key in exclusive_gpus or key in shared_gpus:
                        other = exclusive_gpus.get(key) or shared_gpus.get(key)
                        errors.append(f"gpu {key} exclusive to {t.id} but also bound to {other}")
                    exclusive_gpus[key] = t.id
                else:
                    if key in exclusive_gpus:
                        errors.append(f"gpu {key} shared by {t.id} but exclusive to "
                                      f"{exclusive_gpus[key]}")
                    shared_gpus.setdefault(key, t.id)
        if errors:
            raise ValueError("; ".join(errors))
        return self


def load_inventory(path: str | Path) -> Inventory:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return Inventory.model_validate(data)
