"""HTTP server for synthetic fixtures. Stdlib only; runs inside the demo compose stack.

Routes:
  GET  /llama/<instance>/metrics        synthetic llama-server exposition
  GET  /control/state                   current scenario per instance (JSON)
  POST /control/scenario?name=X[&instance=01]   switch scenario (all instances by default)
  GET  /healthz
"""

from __future__ import annotations

import argparse
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from inferenceops.fixtures.simulator import LlamaCppSimulator

log = logging.getLogger("fixture-server")


class FixtureState:
    def __init__(self, instances: list[str], tick: float = 1.0) -> None:
        self.lock = threading.Lock()
        self.sims = {name: LlamaCppSimulator(phase=i * 17.0) for i, name in enumerate(instances)}
        self.tick = tick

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
                    body = {k: s.scenario for k, s in state.sims.items()}
                return self._send(200, json.dumps(body) + "\n", "application/json")
            if len(parts) == 3 and parts[0] == "llama" and parts[2] == "metrics":
                with state.lock:
                    sim = state.sims.get(parts[1])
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
                targets = state.sims if instance == "all" else {
                    k: v for k, v in state.sims.items() if k == instance}
                if not targets:
                    return self._send(404, "unknown instance\n")
                try:
                    for sim in targets.values():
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
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    state = FixtureState(args.instances.split(","))
    for sim in state.sims.values():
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
