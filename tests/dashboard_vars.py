"""Substitute dashboard template variables so panel expressions can be sent to Prometheus."""

from __future__ import annotations

# Grafana built-ins resolved at query time (not dashboard variables).
GRAFANA_BUILTINS = {"$__range": "1h", "$__rate_interval": "1m", "$__interval": "15s"}
WILDCARD_VARS = ("service_id", "deployment_id", "engine_instance_id", "engine", "model_alias",
                 "gpu_uuid")


def substitute(expr: str, *, environment: str = "demo", source_kind: str = "synthetic",
               host_id: str = "demo-host") -> str:
    out = expr.replace('"$source_kind"', f'"{source_kind}"')
    out = out.replace('"$environment"', f'"{environment}"').replace('"$host_id"', f'"{host_id}"')
    for var in WILDCARD_VARS:
        out = out.replace(f'"${var}"', '".*"')
    for builtin, value in GRAFANA_BUILTINS.items():
        out = out.replace(builtin, value)
    return out


def unresolved(expr: str) -> bool:
    return "$" in expr.replace("$value", "")
