#!/usr/bin/env python3
"""InferenceOps probe runner (PROBE-01, ADR-024). Standard library only: deployable as one file.

Sends one controlled, OpenAI-compatible streaming chat request per probe at a fixed interval
(concurrency 1, no retries) and exposes Prometheus metrics on /metrics. Prompts and responses are
never stored or logged; labels carry only configured identifiers.

    runner.py --config probe.json            serve metrics and run probes on schedule
    runner.py --config probe.json --once     run every probe once and print the results
    runner.py --config probe.json --check    validate the config without sending requests
"""

from __future__ import annotations

import argparse
import http.client
import json
import signal
import ssl
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

# Public, artificial workload "chat-short". Never production text.
PROMPT = "Reply with exactly one word: OK"
RESULTS = (
    "success",
    "http_error",
    "timeout",
    "connection_error",
    "stream_interrupted",
    "stream_error",
    "invalid_protocol",
    "no_content",
)
FIRST_CONTENT_BUCKETS = (0.1, 0.25, 0.5, 1, 2, 3, 5, 10, 20, 30, 60)
DURATION_BUCKETS = (0.25, 0.5, 1, 2, 5, 10, 20, 30, 60, 120)
MAX_EVENT_BYTES = 1 << 20  # a single SSE event larger than this is a protocol error


class ProtocolError(Exception):
    pass


class SseParser:
    """Incremental SSE parser: network chunks do not align with lines or events."""

    def __init__(self) -> None:
        self._buf = b""
        self._data: list[str] = []

    def feed(self, chunk: bytes) -> list[str]:
        self._buf += chunk
        events: list[str] = []
        while True:
            idx = self._buf.find(b"\n")
            if idx < 0:
                if len(self._buf) > MAX_EVENT_BYTES:
                    raise ProtocolError("sse line too long")
                return events
            raw, self._buf = self._buf[:idx], self._buf[idx + 1 :]
            line = raw[:-1] if raw.endswith(b"\r") else raw
            if not line:  # blank line dispatches the event
                if self._data:
                    events.append("\n".join(self._data))
                    self._data = []
                continue
            if line.startswith(b":"):  # comment / keepalive
                continue
            name, _, value = line.partition(b":")
            if value.startswith(b" "):
                value = value[1:]
            if name == b"data":
                self._data.append(value.decode("utf-8", errors="strict"))
            # event:, id:, retry: carry nothing this profile measures


@dataclass(frozen=True)
class Attempt:
    result: str
    duration_s: float
    first_content_s: float | None  # only when visible content arrived
    http_status: int | None = None


def _visible_content(event: dict) -> tuple[bool, bool]:
    """(has visible text in choice 0, has finish_reason). Role-only, usage-only, reasoning and
    tool-call deltas are not visible content for the chat-short profile."""
    visible = finished = False
    for choice in event.get("choices") or []:
        if not isinstance(choice, dict) or choice.get("index", 0) != 0:
            continue
        delta = choice.get("delta") or {}
        content = delta.get("content") if isinstance(delta, dict) else None
        if isinstance(content, str) and content.strip():
            visible = True
        if choice.get("finish_reason"):
            finished = True
    return visible, finished


def request_body(probe: dict) -> bytes:
    body = {
        "model": probe["model"],
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": probe["max_output_tokens"],
        "temperature": 0,
        "stream": True,
    }
    if probe.get("chat_template_kwargs"):
        body["chat_template_kwargs"] = probe["chat_template_kwargs"]
    return json.dumps(body).encode()


def run_attempt(probe: dict, clock=time.monotonic) -> Attempt:
    url = urlsplit(probe["url"])
    t = probe["timeouts"]
    host = url.hostname or ""
    port = url.port or (443 if url.scheme == "https" else 80)
    if url.scheme == "https":
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(
            host, port, timeout=t["connect"], context=ssl.create_default_context()
        )
    else:
        conn = http.client.HTTPConnection(host, port, timeout=t["connect"])
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if probe.get("credentials_file"):
        with open(probe["credentials_file"], encoding="utf-8") as fh:
            headers["Authorization"] = f"Bearer {fh.read().strip()}"
    body = request_body(probe)
    t0 = clock()
    elapsed = lambda: clock() - t0  # noqa: E731
    first: float | None = None
    status: int | None = None
    try:
        try:
            conn.connect()
        except TimeoutError:
            return Attempt("timeout", elapsed(), None)
        except OSError:
            return Attempt("connection_error", elapsed(), None)
        sock = conn.sock  # kept: http.client detaches it from conn when the response closes
        sock.settimeout(max(0.01, min(t["read"], t["total"] - elapsed())))
        try:
            conn.request("POST", url.path or "/", body=body, headers=headers)
            resp = conn.getresponse()
        except TimeoutError:
            return Attempt("timeout", elapsed(), None)
        except OSError:
            return Attempt("connection_error", elapsed(), None)
        status = resp.status
        if status != 200:
            return Attempt("http_error", elapsed(), None, status)
        parser, done = SseParser(), False
        while not done:
            remaining = t["total"] - elapsed()
            if remaining <= 0:
                return Attempt("timeout", elapsed(), first, status)
            sock.settimeout(max(0.01, min(t["read"], remaining)))
            try:
                chunk = resp.read1(65536)
            except TimeoutError:
                return Attempt("timeout", elapsed(), first, status)
            except (OSError, http.client.HTTPException):
                return Attempt("stream_interrupted", elapsed(), first, status)
            if not chunk:
                return Attempt("stream_interrupted", elapsed(), first, status)  # EOF before [DONE]
            try:
                events = parser.feed(chunk)
            except (ProtocolError, UnicodeDecodeError):
                return Attempt("invalid_protocol", elapsed(), first, status)
            for data in events:
                if data.strip() == "[DONE]":
                    done = True
                    break
                try:
                    event = json.loads(data)
                except ValueError:
                    return Attempt("invalid_protocol", elapsed(), first, status)
                if not isinstance(event, dict):
                    return Attempt("invalid_protocol", elapsed(), first, status)
                if "error" in event:
                    return Attempt("stream_error", elapsed(), first, status)
                visible, _ = _visible_content(event)
                if visible and first is None:
                    first = elapsed()
        if first is None:
            return Attempt("no_content", elapsed(), None, status)
        return Attempt("success", elapsed(), first, status)
    finally:
        conn.close()


# --------------------------------------------------------------------------- metrics


def _esc(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(pairs: dict[str, str]) -> str:
    return "{" + ",".join(f'{k}="{_esc(v)}"' for k, v in pairs.items()) + "}"


def _num(v: float) -> str:
    return repr(float(v)) if v != int(v) else str(int(v))


class Histogram:
    def __init__(self, buckets: tuple[float, ...]) -> None:
        self.buckets = buckets
        self.counts = [0] * len(buckets)
        self.count = 0
        self.sum = 0.0

    def observe(self, v: float) -> None:
        self.count += 1
        self.sum += v
        for i, b in enumerate(self.buckets):
            if v <= b:
                self.counts[i] += 1


class Metrics:
    def __init__(self, probes: list[dict]) -> None:
        self.lock = threading.Lock()
        self.probes = probes
        # Counters start at a real 0: nothing happened since the process started.
        self.attempts = {(p["id"], r): 0 for p in probes for r in RESULTS}
        self.slo = {(p["id"], o): 0 for p in probes for o in ("good", "bad")}
        self.first_content: dict[tuple[str, str], Histogram] = {}
        self.duration: dict[tuple[str, str], Histogram] = {}
        self.last_run: dict[str, float] = {}
        self.last_success: dict[str, float] = {}
        self.consecutive_failures = {p["id"]: 0 for p in probes}

    def record(self, probe: dict, a: Attempt, now_unix: float) -> None:
        pid = probe["id"]
        good = (
            a.result == "success"
            and a.first_content_s is not None
            and a.first_content_s <= probe["first_content_objective_seconds"]
        )
        with self.lock:
            self.attempts[(pid, a.result)] += 1
            self.slo[(pid, "good" if good else "bad")] += 1
            self.duration.setdefault((pid, a.result), Histogram(DURATION_BUCKETS)).observe(
                a.duration_s
            )
            if a.first_content_s is not None:  # never a zero or the timeout for failed attempts
                self.first_content.setdefault(
                    (pid, a.result), Histogram(FIRST_CONTENT_BUCKETS)
                ).observe(a.first_content_s)
            self.last_run[pid] = now_unix
            if a.result == "success":
                self.last_success[pid] = now_unix
                self.consecutive_failures[pid] = 0
            else:
                self.consecutive_failures[pid] += 1

    def render(self) -> str:
        out: list[str] = []
        base = {p["id"]: {"probe_id": p["id"], **p["labels"]} for p in self.probes}

        def family(name: str, kind: str, help_: str) -> None:
            out.extend([f"# HELP {name} {help_}", f"# TYPE {name} {kind}"])

        def hist(name: str, help_: str, data: dict[tuple[str, str], Histogram]) -> None:
            family(name, "histogram", help_)
            for (pid, result), h in sorted(data.items()):
                lab = {**base[pid], "result": result}
                for b, c in zip(h.buckets, h.counts, strict=True):
                    out.append(f"{name}_bucket{_labels({**lab, 'le': _num(b)})} {c}")
                out.append(f"{name}_bucket{_labels({**lab, 'le': '+Inf'})} {h.count}")
                out.append(f"{name}_sum{_labels(lab)} {_num(h.sum)}")
                out.append(f"{name}_count{_labels(lab)} {h.count}")

        with self.lock:
            family("inferenceops_probe_attempts_total", "counter", "Probe attempts by result.")
            for (pid, r), v in sorted(self.attempts.items()):
                out.append(
                    f"inferenceops_probe_attempts_total{_labels({**base[pid], 'result': r})} {v}"
                )
            family(
                "inferenceops_probe_slo_events_total",
                "counter",
                "Attempts that succeeded with first content within the objective (good) or not.",
            )
            for (pid, o), v in sorted(self.slo.items()):
                out.append(
                    f"inferenceops_probe_slo_events_total{_labels({**base[pid], 'outcome': o})} {v}"
                )
            hist(
                "inferenceops_probe_first_content_seconds",
                "Client time to first visible content; only attempts that produced content.",
                self.first_content,
            )
            hist(
                "inferenceops_probe_duration_seconds",
                "Client duration of the attempt.",
                self.duration,
            )
            family(
                "inferenceops_probe_consecutive_failures",
                "gauge",
                "Failed attempts since the last success.",
            )
            for pid, v in sorted(self.consecutive_failures.items()):
                out.append(f"inferenceops_probe_consecutive_failures{_labels(base[pid])} {v}")
            for name, data, help_ in (
                (
                    "inferenceops_probe_last_run_timestamp_seconds",
                    self.last_run,
                    "Unix time of the last attempt.",
                ),
                (
                    "inferenceops_probe_last_success_timestamp_seconds",
                    self.last_success,
                    "Unix time of the last successful attempt.",
                ),
            ):
                family(name, "gauge", help_)
                out.extend(
                    f"{name}{_labels(base[pid])} {_num(v)}" for pid, v in sorted(data.items())
                )
            for name, key, help_ in (
                (
                    "inferenceops_probe_interval_seconds",
                    "interval_seconds",
                    "Configured probe interval.",
                ),
                (
                    "inferenceops_probe_first_content_objective_seconds",
                    "first_content_objective_seconds",
                    "Declared first-content objective of the SLO.",
                ),
                ("inferenceops_probe_slo_target_ratio", "slo_target_ratio", "Declared SLO target."),
            ):
                family(name, "gauge", help_)
                out.extend(f"{name}{_labels(base[p['id']])} {_num(p[key])}" for p in self.probes)
        return "\n".join(out) + "\n"


# --------------------------------------------------------------------------- runtime


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    if not cfg.get("enabled"):
        raise SystemExit("probes are disabled in the config: refusing to run (fail closed)")
    if not cfg.get("probes"):
        raise SystemExit("no probes configured: refusing to run")
    return cfg


def serve_metrics(metrics: Metrics, listen: str) -> ThreadingHTTPServer:
    host, _, port = listen.rpartition(":")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path.split("?")[0] != "/metrics":
                self.send_error(404)
                return
            body = metrics.render().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer((host.strip("[]"), int(port)), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def run_forever(cfg: dict, metrics: Metrics, stop: threading.Event) -> None:
    probes = cfg["probes"]
    start = time.monotonic()
    # Stagger first runs so probes never overlap at startup; concurrency stays 1 anyway.
    next_run = {p["id"]: start + 5 + i * 10 for i, p in enumerate(probes)}
    while not stop.is_set():
        pid = min(next_run, key=next_run.get)
        wait = next_run[pid] - time.monotonic()
        if wait > 0 and stop.wait(wait):
            return
        probe = next(p for p in probes if p["id"] == pid)
        attempt = run_attempt(probe)
        metrics.record(probe, attempt, time.time())
        fc = "-" if attempt.first_content_s is None else f"{attempt.first_content_s:.3f}s"
        print(  # journal line: identifiers and timings only, never prompt or response text
            f"probe={pid} result={attempt.result} duration={attempt.duration_s:.3f}s "
            f"first_content={fc} status={attempt.http_status or '-'}",
            flush=True,
        )
        next_run[pid] += probe["interval_seconds"]
        if next_run[pid] < time.monotonic():  # fell behind: skip, never burst to catch up
            next_run[pid] = time.monotonic() + probe["interval_seconds"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    if args.check:
        print(f"ok: {len(cfg['probes'])} probe(s), metrics on {cfg['listen']}")
        return 0
    if args.once:
        for probe in cfg["probes"]:
            a = run_attempt(probe)
            print(
                json.dumps(
                    {
                        "probe_id": probe["id"],
                        "result": a.result,
                        "duration_s": round(a.duration_s, 3),
                        "http_status": a.http_status,
                        "first_content_s": None
                        if a.first_content_s is None
                        else round(a.first_content_s, 3),
                    }
                )
            )
        return 0
    metrics = Metrics(cfg["probes"])
    serve_metrics(metrics, cfg["listen"])
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    run_forever(cfg, metrics, stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
