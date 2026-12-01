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
GpuProvider = Literal["nvidia_dcgm"]
GPU_UUID_PATTERN = r"^GPU-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$"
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
    # container: paths for the demo compose stack (/etc/prometheus/...).
    # bundle: self-contained directory (relative rule paths) for a standalone Prometheus.
    layout: Literal["container", "bundle"] = "container"
    # host:port of Alertmanagers; None = layout default (compose service, or none for bundle).
    alertmanagers: list[str] | None = None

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
        if parts.port == 0:  # urlsplit rejects ports above 65535
            raise ValueError("metrics.url port must be positive")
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
    gpu_uuid: str = Field(pattern=LABEL_VALUE_PATTERN)
    device_partition_id: str | None = Field(default=None, pattern=LABEL_VALUE_PATTERN)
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


class GpuAlerting(Strict):
    missing_for: str = "2m"
    temperature_celsius: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    memory_pressure_ratio: float | None = Field(default=None, gt=0, le=1)

    @field_validator("missing_for")
    @classmethod
    def _duration(cls, value: str) -> str:
        duration_seconds(value)
        return value


class UnmanagedGpuUsage(Strict):
    """Known use of a GPU by something the inventory does not scrape (no /metrics), so the
    allocation view and GpuMemoryWithoutBinding can tell it apart from unexplained usage."""
    gpu_uuid: str
    owner: str = Field(pattern=ID_PATTERN)  # short label only, e.g. "legacy-llama"; no free text


class GpuExporter(Strict):
    id: str = Field(pattern=ID_PATTERN)
    host_id: str = Field(pattern=ID_PATTERN)
    provider: GpuProvider = "nvidia_dcgm"
    exporter_revision: str
    compatibility_profile: str = Field(pattern=ID_PATTERN)
    validation_level: ValidationLevel
    source_kind: Literal["native", "synthetic"]
    metrics: MetricsEndpoint
    expected_gpus: list[str] = Field(default_factory=list)
    unmanaged_usage: list[UnmanagedGpuUsage] = Field(default_factory=list)
    alerting: GpuAlerting = Field(default_factory=GpuAlerting)

    @model_validator(mode="after")
    def _exporter(self) -> GpuExporter:
        if self.metrics.router_mode or self.metrics.autoload_allowed:
            raise ValueError("GPU exporter does not accept router or autoload flags")
        if any(not re.fullmatch(GPU_UUID_PATTERN, uuid) for uuid in self.expected_gpus):
            raise ValueError("expected_gpus must contain canonical physical GPU UUIDs")
        if len(self.expected_gpus) != len(set(self.expected_gpus)):
            raise ValueError("duplicate GPU UUID in expected_gpus")
        used = [u.gpu_uuid for u in self.unmanaged_usage]
        if len(used) != len(set(used)):
            raise ValueError("duplicate GPU UUID in unmanaged_usage")
        missing = [uuid for uuid in used if uuid not in self.expected_gpus]
        if missing:
            raise ValueError(f"unmanaged_usage GPU {missing[0]} not in expected_gpus")
        return self


class BasicAuth(Strict):
    username: str = Field(min_length=1)
    password_file: str  # path read by Prometheus; never inline secrets


class CostExporter(Strict):
    """Cost metrics served by the web console (/api/metrics), e.g. the OpenAI monthly budget."""
    id: str = Field(pattern=ID_PATTERN)
    host_id: str = Field(pattern=ID_PATTERN)
    provider: Literal["openai"] = "openai"
    source_kind: Literal["native"] = "native"
    metrics: MetricsEndpoint
    basic_auth: BasicAuth | None = None
    # The upstream Costs API is daily-bucketed and rate limited: scrape slowly.
    scrape_interval: str = "5m"
    scrape_timeout: str = "1m"

    @model_validator(mode="after")
    def _exporter(self) -> CostExporter:
        if self.metrics.router_mode or self.metrics.autoload_allowed or self.metrics.authentication:
            raise ValueError("cost exporter uses basic_auth and accepts no router/autoload flags")
        if duration_seconds(self.scrape_timeout) >= duration_seconds(self.scrape_interval):
            raise ValueError("cost exporter scrape_timeout must be smaller than scrape_interval")
        return self


def metrics_address(url: str) -> tuple[str, int, str]:
    parts = urlsplit(url)
    return (parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80),
            (parts.path or "/metrics").rstrip("/") or "/")


class ProbeTimeouts(Strict):
    connect: float = Field(default=5, gt=0, le=30)
    read: float = Field(default=30, gt=0, le=120)  # max silence between bytes
    total: float = Field(default=30, gt=0, le=120)  # duration budget of one attempt


ChatTemplateValue = bool | int | str


class Probe(Strict):
    """One controlled request profile (PROBE-01). The prompt is a fixed public artificial text."""
    id: str = Field(pattern=ID_PATTERN)
    target_id: str = Field(pattern=ID_PATTERN)  # serving target this probe exercises
    url: str  # OpenAI-compatible /v1/chat/completions endpoint
    model: str = Field(min_length=1, max_length=200, pattern=r"^[^\s]+$")  # request body only
    workload: Literal["chat-short"] = "chat-short"
    max_output_tokens: int = Field(default=32, ge=1, le=128)
    interval: str = "5m"
    timeouts: ProbeTimeouts = Field(default_factory=ProbeTimeouts)
    credentials_file: str | None = None  # bearer token file, never inline
    chat_template_kwargs: dict[str, ChatTemplateValue] | None = None  # e.g. disable thinking
    first_content_objective_seconds: float = Field(gt=0, le=60)
    slo_target_ratio: float = Field(default=0.99, ge=0.5, lt=1)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("probe url must be http(s) with a host")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("probe url must not carry credentials, query or fragment")
        if not parts.path.rstrip("/").endswith("/chat/completions"):
            raise ValueError("probe url must be an OpenAI-compatible /chat/completions endpoint")
        return value

    @model_validator(mode="after")
    def _limits(self) -> Probe:
        if duration_seconds(self.interval) < 60:
            raise ValueError("probe interval must be at least 1m")
        if self.timeouts.total >= duration_seconds(self.interval):
            raise ValueError("probe timeouts.total must be shorter than its interval")
        if self.first_content_objective_seconds >= self.timeouts.total:
            raise ValueError("first_content_objective_seconds must be below timeouts.total")
        return self


class ActiveProbes(Strict):
    """Disabled by default; fails closed (ADR-024). Concurrency is fixed at 1, retries are off."""
    enabled: bool = False
    id: str = Field(default="probe-runner", pattern=ID_PATTERN)
    host_id: str | None = Field(default=None, pattern=ID_PATTERN)
    listen: str = "127.0.0.1:9095"  # /metrics of the runner, scraped by Prometheus
    probes: list[Probe] = Field(default_factory=list)

    @field_validator("listen")
    @classmethod
    def _listen(cls, value: str) -> str:
        host, _, port = value.rpartition(":")
        if not host or not port.isdigit() or not 0 < int(port) < 65536:
            raise ValueError("active_probes.listen must be host:port")
        return value

    @model_validator(mode="after")
    def _enabled(self) -> ActiveProbes:
        if self.enabled and (not self.probes or not self.host_id):
            raise ValueError("enabled active_probes need host_id and at least one probe")
        ids = [p.id for p in self.probes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate probe id")
        return self


class Toggle(Strict):
    enabled: Literal[False] = False  # P0: active load is not implemented


class Inventory(Strict):
    schema_version: Literal["1.0"]
    environment: Environment
    monitoring: Monitoring
    safety: Safety = Field(default_factory=Safety)
    targets: list[Target] = Field(min_length=1)
    gpu_exporters: list[GpuExporter] = Field(default_factory=list)
    cost_exporters: list[CostExporter] = Field(default_factory=list)
    active_probes: ActiveProbes = Field(default_factory=ActiveProbes)
    benchmarks: Toggle = Field(default_factory=Toggle)

    @model_validator(mode="after")
    def _cross_checks(self) -> Inventory:
        errors: list[str] = []
        ids, endpoints, engine_instances = set(), set(), set()
        allowed = set(self.monitoring.allowed_metric_hosts)
        for target in [*self.targets, *self.gpu_exporters, *self.cost_exporters]:
            if target.id in ids:
                errors.append(f"duplicate id {target.id!r}: one collection path per target")
            ids.add(target.id)
            endpoint = metrics_address(target.metrics.url)
            if endpoint in endpoints:
                errors.append(f"duplicate url {target.metrics.url!r}: one collection path per "
                              "target")
            endpoints.add(endpoint)
            if endpoint[0] not in allowed:
                errors.append(f"target {target.id}: host {endpoint[0]!r} not in "
                              "monitoring.allowed_metric_hosts")
            if self.environment == "production" and (
                target.source_kind == "synthetic"
                or getattr(target, "validation_level", None) in ("planned", "synthetic")
            ):
                errors.append(f"target {target.id}: production cannot use synthetic source or "
                              "profile")
            if self.environment != "demo" and target.source_kind == "synthetic":
                errors.append(f"target {target.id}: synthetic source_kind is only allowed in demo")

        targets_by_id = {t.id: t for t in self.targets}
        if self.active_probes.enabled and not self.safety.allow_inference_requests:
            errors.append("active_probes are enabled but safety.allow_inference_requests is false")
        for probe in self.active_probes.probes:
            target = targets_by_id.get(probe.target_id)
            if target is None:
                errors.append(f"probe {probe.id}: unknown target_id {probe.target_id!r}")
            host = urlsplit(probe.url).hostname or ""
            if host not in allowed:
                errors.append(f"probe {probe.id}: host {host!r} not in "
                              "monitoring.allowed_metric_hosts")
        if self.active_probes.enabled:
            listen_host = self.active_probes.listen.rpartition(":")[0].strip("[]")
            if listen_host not in allowed:
                errors.append(f"active_probes.listen host {listen_host!r} not in "
                              "monitoring.allowed_metric_hosts")

        exporters = {}
        for exporter in self.gpu_exporters:
            key = (exporter.host_id, exporter.source_kind)
            if key in exporters:
                errors.append(f"duplicate GPU exporter for host and source {key}")
            exporters[key] = exporter

        bindings: dict[tuple[str, str, str | None], tuple[str, str]] = {}
        uuid_hosts: dict[tuple[str, str], str] = {}
        for exporter in self.gpu_exporters:
            for uuid in exporter.expected_gpus:
                key = (exporter.source_kind, uuid)
                host = uuid_hosts.setdefault(key, exporter.host_id)
                if host != exporter.host_id:
                    errors.append(f"GPU {uuid} is declared on multiple hosts for {key[0]}")
        for target in self.targets:
            if target.engine_instance_id in engine_instances:
                errors.append(f"duplicate engine_instance_id {target.engine_instance_id!r}")
            engine_instances.add(target.engine_instance_id)
            exporter = exporters.get((target.host_id, target.source_kind))
            seen_bindings = set()
            for binding in target.gpu_bindings:
                device = (target.source_kind, binding.gpu_uuid, binding.device_partition_id)
                if device in seen_bindings:
                    errors.append(f"target {target.id}: duplicate GPU binding {binding.gpu_uuid}")
                seen_bindings.add(device)
                host_key = (target.source_kind, binding.gpu_uuid)
                known_host = uuid_hosts.get(host_key)
                if known_host and known_host != target.host_id:
                    errors.append(f"target {target.id}: GPU {binding.gpu_uuid} belongs to "
                                  "another host")
                if (exporter and exporter.expected_gpus and binding.device_partition_id is None
                        and binding.gpu_uuid not in exporter.expected_gpus):
                    errors.append(f"target {target.id}: GPU {binding.gpu_uuid} not in "
                                  "expected_gpus")
                previous = bindings.get(device)
                if previous and "exclusive" in (previous[1], binding.relation):
                    errors.append(f"gpu {binding.gpu_uuid} exclusive to {previous[0]} "
                                  f"but also bound to {target.id}")
                bindings.setdefault(device, (target.id, binding.relation))
                unmanaged = ({u.gpu_uuid: u.owner for u in exporter.unmanaged_usage}
                             if exporter else {})
                if binding.gpu_uuid in unmanaged:
                    errors.append(f"gpu {binding.gpu_uuid} is both bound to {target.id} and "
                                  f"declared unmanaged ({unmanaged[binding.gpu_uuid]})")
        if errors:
            raise ValueError("; ".join(errors))
        return self


def load_inventory(path: str | Path) -> Inventory:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return Inventory.model_validate(data)
