"""HTTP server for synthetic fixtures. Stdlib only; runs inside the demo compose stack.

Routes:
  GET  /<kind>/<instance>/metrics       synthetic collection endpoint
  GET  /control/state                   current scenario per instance (JSON)
  POST /control/scenario?name=X[&instance=01]   switch scenario (llama unless prefixed)
  GET  /healthz
"""

from __future__ import annotations

import argparse
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Protocol
from urllib.parse import parse_qs, urlsplit

from inferenceops.fixtures.dcgm import DcgmSimulator
from inferenceops.fixtures.simulator import LlamaCppSimulator
from inferenceops.fixtures.vllm import VllmSimulator

log = logging.getLogger("fixture-server")


class Simulator(Protocol):
    scenario: str
    scrape_should_fail: bool

    def advance(self, dt: float) -> None: ...
    def set_scenario(self, name: str) -> None: ...
    def render(self) -> str: ...


class FixtureState:
    def __init__(
        self, instances: list[str], tick: float = 1.0, *,
        extra_sims: dict[tuple[str, str], Simulator] | None = None,
    ) -> None:
        self.lock = threading.Lock()
        self.sims: dict[tuple[str, str], Simulator] = {
            ("llama", name): LlamaCppSimulator(phase=i * 17.0)
            for i, name in enumerate(instances)
        }
        self.sims.update(extra_sims or {})
        self.tick = tick

    def control_targets(self, instance: str) -> list[Simulator]:
        kind, _, name = instance.rpartition("/")
        kind = kind or "llama"
        return [sim for (group, key), sim in self.sims.items()
                if group == kind and (name == "all" or key == name)]

    def scenarios(self) -> dict[str, str]:
        return {key if kind == "llama" else f"{kind}/{key}": sim.scenario
                for (kind, key), sim in self.sims.items()}

    def run_clock(self, stop: threading.Event) -> None:
        last = time.monotonic()
        while not stop.wait(self.tick):
            now = time.monotonic()
            with self.lock:
                for sim in self.sims.values():
                    sim.advance(now - last)
            last = now


def make_handler(state: FixtureState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: object) -> None:  # keep logs terse
            log.debug(fmt, *args)

        def _send(self, code: int, body: str, ctype: str = "text/plain; version=0.0.4") -> None:
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            parts = urlsplit(self.path).path.strip("/").split("/")
            if parts == ["healthz"]:
                return self._send(200, "ok\n")
            if parts == ["control", "state"]:
                with state.lock:
                    body = state.scenarios()
                return self._send(200, json.dumps(body) + "\n", "application/json")
            if len(parts) == 3 and parts[2] == "metrics":
                with state.lock:
                    sim = state.sims.get((parts[0], parts[1]))
                    if sim is None:
                        return self._send(404, "unknown instance\n")
                    if sim.scrape_should_fail:
                        return self._send(503, "synthetic scrape failure\n")
                    body = sim.render()
                return self._send(200, body)
            return self._send(404, "not found\n")

        def do_POST(self) -> None:  # noqa: N802
            url = urlsplit(self.path)
            if url.path != "/control/scenario":
                return self._send(404, "not found\n")
            q = parse_qs(url.query)
            name = q.get("name", [""])[0]
            instance = q.get("instance", ["all"])[0]
            with state.lock:
                targets = state.control_targets(instance)
                if not targets:
                    return self._send(404, "unknown instance\n")
                try:
                    for sim in targets:
                        sim.set_scenario(name)
                except ValueError as exc:
                    return self._send(400, f"{exc}\n")
            log.info("scenario=%s instance=%s", name, instance)
            return self._send(200, f"scenario {name} applied to {instance}\n")

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="InferenceOps synthetic fixture server")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--instances", default="01,02")
    ap.add_argument("--scenario", default="healthy")
    ap.add_argument("--vllm-instances", default="")
    ap.add_argument("--dcgm", metavar="ID:VERSION:UUID_LABEL:UUIDS", action="append", default=[])
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    vllm_ids = args.vllm_instances.split(",") if args.vllm_instances else []
    if "" in vllm_ids or len(vllm_ids) != len(set(vllm_ids)):
        ap.error("--vllm-instances must contain distinct, non-empty IDs")
    extra_sims: dict[tuple[str, str], Simulator] = {
        ("vllm", name): VllmSimulator(phase=i * 17.0)
        for i, name in enumerate(vllm_ids)
    }
    for endpoint in args.dcgm:
        try:
            name, version, uuid_label, uuids = endpoint.split(":", maxsplit=3)
            key = ("dcgm", name)
            if not name or key in extra_sims:
                raise ValueError("missing or duplicate fixture instance")
            extra_sims[key] = DcgmSimulator(version, uuids.split(","), uuid_label=uuid_label)
        except ValueError as exc:
            ap.error(f"invalid --dcgm endpoint: {exc}")
    state = FixtureState(args.instances.split(","), extra_sims=extra_sims)
    for sim in state.control_targets("all"):
        sim.set_scenario(args.scenario)
    stop = threading.Event()
    threading.Thread(target=state.run_clock, args=(stop,), daemon=True).start()
    server = ThreadingHTTPServer((args.host, args.port), make_handler(state))
    log.info("listening on %s:%s instances=%s", args.host, args.port, args.instances)
    try:
        server.serve_forever()
    finally:
        stop.set()


if __name__ == "__main__":
    main()
