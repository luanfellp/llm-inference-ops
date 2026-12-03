"""Offline checks of the demo compose file: the console joins the demo without real data."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = yaml.safe_load((ROOT / "compose.yaml").read_text())
CONSOLE = COMPOSE["services"]["console"]


def _env() -> dict[str, str]:
    return {k: str(v) for k, v in CONSOLE["environment"].items()}


def test_console_binds_to_localhost_only():
    assert CONSOLE["ports"], "console must publish a port for the quickstart"
    for port in CONSOLE["ports"]:
        assert str(port).startswith("127.0.0.1:"), port


def test_console_reads_the_demo_prometheus_and_defaults_to_synthetic():
    env = _env()
    assert env["PROMETHEUS_URL"] == "http://prometheus:9090"
    assert env["CONSOLE_DEFAULT_SOURCE_KIND"] == "synthetic"
    assert "prometheus" in CONSOLE["depends_on"]


def test_console_requires_login_and_never_disables_auth():
    env = _env()
    assert env["CONSOLE_USERNAME"]
    assert env["CONSOLE_PASSWORD_SHA256"]
    assert "CONSOLE_AUTH_DISABLED" not in env


def test_console_gets_no_openai_key_and_no_cost_declarations():
    forbidden = ("OPENAI_", "LOCAL_ENERGY", "LOCAL_FIXED", "PROMETHEUS_PASSWORD")
    assert not [k for k in _env() if k.startswith(forbidden)]


def test_console_mounts_only_synthetic_benchmarks_read_only():
    assert _env()["BENCHMARK_RESULTS_DIR"] == "/data/benchmarks"
    volumes = CONSOLE["volumes"]
    assert len(volumes) == 2
    for volume in volumes:
        src, dst, mode = volume.split(":")
        assert mode == "ro"
        assert src.startswith("./fixtures/benchmarks/")
        run = json.loads((ROOT / src).read_text())
        assert run["source_kind"] == "synthetic"
        # the console only lists files named after their run_id
        assert dst == f"/data/benchmarks/{run['run_id']}.json"


def test_console_container_is_hardened():
    assert CONSOLE["read_only"] is True
    assert "no-new-privileges:true" in CONSOLE["security_opt"]
    assert CONSOLE["mem_limit"]


def test_console_image_build_never_sees_env_files():
    assert CONSOLE["build"] == {"context": "./web", "dockerfile": "../Dockerfile.console"}
    ignore = (ROOT / "web/.dockerignore").read_text().splitlines()
    for pattern in (".env*", "node_modules", ".next"):
        assert pattern in ignore


def test_console_dockerfile_pins_base_image_and_runs_as_non_root():
    text = (ROOT / "Dockerfile.console").read_text()
    froms = [line for line in text.splitlines() if line.startswith("FROM ")]
    assert froms and all("@sha256:" in line for line in froms)
    assert "\nUSER " in text
    assert "USER root" not in text
