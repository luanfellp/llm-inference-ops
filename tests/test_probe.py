"""PROBE-01: SSE parsing, result classification, metrics and config — against a local stub."""

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pydantic import ValidationError

from inferenceops.config.models import Inventory
from inferenceops.probe.runner import PROMPT, Attempt, Metrics, SseParser, run_attempt
from inferenceops.render import render_all, render_probe_config

ROLE = {"choices": [{"index": 0, "delta": {"role": "assistant"}}]}
REASON = {"choices": [{"index": 0, "delta": {"reasoning_content": "thinking"}}]}
TEXT = {"choices": [{"index": 0, "delta": {"content": "OK"}}]}
FINISH = {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
USAGE = {"choices": [], "usage": {"completion_tokens": 1}}


def sse(obj) -> bytes:
    return f"data: {json.dumps(obj)}\n\n".encode()


SCRIPTS = {
    # role-only and keepalive first, content split across network chunks, CRLF line endings
    "ok": [
        b": keepalive\n\n",
        sse(ROLE),
        b'data: {"choices":[{"index":0,"delta":{"con',
        b'tent":"OK"}}]}\r\n\r\n',
        sse(FINISH),
        sse(USAGE),
        b"data: [DONE]\n\n",
    ],
    "reasoning_only": [sse(ROLE), sse(REASON), sse(FINISH), b"data: [DONE]\n\n"],
    "whitespace_only": [
        sse({"choices": [{"index": 0, "delta": {"content": "\n\n"}}]}),
        b"data: [DONE]\n\n",
    ],
    "broken": [sse(ROLE), sse(TEXT)],
    "error_event": [sse({"error": {"message": "overloaded"}})],
    "garbage": [b"data: not json\n\n"],
    "slow": [sse(ROLE), ("sleep", 3)],
    "slow_after_content": [sse(TEXT), ("sleep", 3)],
}
SEEN: list[dict] = []


class Stub(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        SEEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        name = self.path.strip("/").split("/")[0]
        if name == "http500":
            self.send_response(500)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for part in SCRIPTS[name]:
            if isinstance(part, tuple):
                time.sleep(part[1])
                continue
            self.wfile.write(part)
            self.wfile.flush()
            time.sleep(0.02)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def stub():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def probe(url, **over):
    return {
        "id": "p1",
        "url": url,
        "model": "m",
        "max_output_tokens": 8,
        "timeouts": {"connect": 1, "read": 1, "total": 1.5},
        "first_content_objective_seconds": 1.0,
        "slo_target_ratio": 0.99,
        "interval_seconds": 300,
        "labels": {
            "model_alias": "a",
            "engine": "vllm",
            "workload": "chat-short",
            "probed_target_id": "t",
        },
        **over,
    }


@pytest.mark.parametrize(
    ("script", "result", "has_first"),
    [
        ("ok", "success", True),
        ("reasoning_only", "no_content", False),
        ("whitespace_only", "no_content", False),
        ("broken", "stream_interrupted", True),
        ("error_event", "stream_error", False),
        ("garbage", "invalid_protocol", False),
        ("http500", "http_error", False),
        ("slow", "timeout", False),
        ("slow_after_content", "timeout", True),
    ],
)
def test_results_are_classified(stub, script, result, has_first):
    a = run_attempt(probe(f"{stub}/{script}/v1/chat/completions"))
    assert a.result == result
    assert (a.first_content_s is not None) == has_first
    assert a.duration_s < 2.5  # the total budget holds


def test_connection_refused():
    assert run_attempt(probe("http://127.0.0.1:1/v1/chat/completions")).result == "connection_error"


def test_request_is_the_public_bounded_workload(stub):
    SEEN.clear()
    run_attempt(
        probe(f"{stub}/ok/v1/chat/completions", chat_template_kwargs={"enable_thinking": False})
    )
    body = SEEN[-1]
    assert body["messages"] == [{"role": "user", "content": PROMPT}]
    assert body["max_tokens"] == 8 and body["stream"] is True
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


def test_sse_parser_handles_fragments_and_comments():
    p = SseParser()
    assert p.feed(b": ping\n\ndata: a") == []
    assert p.feed(b"\ndata: b\n") == []
    assert p.feed(b"\n") == ["a\nb"]


def test_metrics_never_put_failures_in_first_content_and_count_slo():
    m = Metrics([probe("http://x/v1/chat/completions")])
    p = m.probes[0]
    m.record(p, Attempt("success", 0.8, 0.5), 1000)  # good
    m.record(p, Attempt("success", 2.0, 1.5), 1100)  # slow first content: bad
    m.record(p, Attempt("timeout", 1.5, None), 1200)  # bad, no first-content observation
    text = m.render()
    assert (
        'inferenceops_probe_slo_events_total{probe_id="p1",model_alias="a",engine="vllm",'
        'workload="chat-short",probed_target_id="t",outcome="good"} 1' in text
    )
    assert re.search(r'slo_events_total\{[^}]*outcome="bad"\} 2', text)
    assert re.search(r'first_content_seconds_count\{[^}]*result="success"\} 2', text)
    assert not re.search(r'first_content_seconds_count\{[^}]*result="timeout"', text)
    assert re.search(r"consecutive_failures\{[^}]*\} 1", text)
    assert re.search(r"last_success_timestamp_seconds\{[^}]*\} 1100", text)
    assert PROMPT not in text


# ---------------------------------------------------------------- config and render


def probes_cfg(demo_data, **over):
    target = demo_data["targets"][0]
    host = demo_data["monitoring"]["allowed_metric_hosts"][0]
    return {
        "enabled": True,
        "host_id": target["host_id"],
        "listen": f"{host}:9095",
        "probes": [
            {
                "id": "chat-short-1",
                "target_id": target["id"],
                "url": f"http://{host}:8080/v1/chat/completions",
                "model": "demo-model",
                "first_content_objective_seconds": 2,
                **over,
            }
        ],
    }


def test_enabled_probes_require_inference_permission(demo_data):
    demo_data["active_probes"] = probes_cfg(demo_data)
    with pytest.raises(ValidationError, match="allow_inference_requests"):
        Inventory.model_validate(demo_data)


@pytest.mark.parametrize(
    ("over", "error"),
    [
        ({"target_id": "nope"}, "unknown target_id"),
        ({"interval": "30s"}, "at least 1m"),
        ({"url": "http://fixture-server:8080/v1/completions"}, "chat/completions"),
        ({"url": "http://elsewhere.example/v1/chat/completions"}, "allowed_metric_hosts"),
        ({"first_content_objective_seconds": 40}, "below timeouts.total"),
        ({"max_output_tokens": 4096}, "less than or equal"),
        ({"prompt": "custom"}, "Extra inputs"),
    ],
)
def test_probe_validation(demo_data, over, error):
    demo_data["safety"]["allow_inference_requests"] = True
    demo_data["active_probes"] = probes_cfg(demo_data, **over)
    with pytest.raises(ValidationError, match=error):
        Inventory.model_validate(demo_data)


def test_render_probe_job_and_runner_config(demo_data):
    demo_data["safety"]["allow_inference_requests"] = True
    demo_data["active_probes"] = probes_cfg(
        demo_data, chat_template_kwargs={"enable_thinking": False}
    )
    inv = Inventory.model_validate(demo_data)
    files = render_all(inv, "test")
    assert "inferenceops-probe-runner" in files["prometheus.yml"]
    assert "source_kind: probe" in files["prometheus.yml"]
    cfg = json.loads(files["probe/probe.json"])
    assert cfg == {
        "enabled": True,
        **{k: v for k, v in render_probe_config(inv).items() if k != "enabled"},
    }
    p = cfg["probes"][0]
    assert p["interval_seconds"] == 300 and p["max_output_tokens"] == 32
    assert p["labels"]["model_alias"] == demo_data["targets"][0]["model_alias"]


def test_disabled_probes_render_nothing(demo_data):
    files = render_all(Inventory.model_validate(demo_data), "test")
    assert "probe/probe.json" not in files
    assert "probe-runner" not in files["prometheus.yml"]
