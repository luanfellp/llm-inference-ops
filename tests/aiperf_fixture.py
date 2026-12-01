"""Writes artificial AIPerf 0.14.0 run directories (export schema 1.7) for import tests.

Structure mirrors the real export; every value is artificial. URL, model and tokenizer are
placeholders that the importer must drop.
"""

import json
from pathlib import Path

URL = "http://example.invalid:8000/v1"
MODEL = "model-placeholder"
TOKENIZER = "tokenizer-placeholder"


def dist(unit, p50, p95, count, **over):
    base = {
        "unit": unit,
        "avg": p50,
        "p1": p50 * 0.8,
        "p5": p50 * 0.85,
        "p10": p50 * 0.9,
        "p25": p50 * 0.95,
        "p50": p50,
        "p75": p50 * 1.05,
        "p90": p95 * 0.95,
        "p95": p95,
        "p99": p95 * 1.1,
        "min": p50 * 0.7,
        "max": p95 * 1.2,
        "std": p50 * 0.1,
        "count": count,
        "sum": p50 * count,
    }
    return {**base, **over}


def write_run(
    root: Path,
    name: str,
    *,
    concurrency: int,
    ttft_p95_ms: float,
    tps_user_p50: float,
    requests: int = 120,
    errors: int = 0,
    seed: int = 42,
    complete: bool = True,
    partial: bool = False,
    isl: float = 512.0,
    ec_avg: float | None = None,
    start_ns: int = 1_800_000_000_000_000_000,
    unit_ttft: str = "ms",
    schema: str = "1.7",
    error_summary: list | None = None,
) -> Path:
    d = root / name
    d.mkdir(parents=True)
    export = {
        "schema_version": schema,
        "aiperf_version": "0.14.0",
        "benchmark_id": f"bench-{name}",
        "request_throughput": {"unit": "requests/sec", "avg": concurrency * 0.5},
        "request_latency": dist("ms", 4000, 6000, requests),
        "time_to_first_token": dist(unit_ttft, ttft_p95_ms * 0.6, ttft_p95_ms, requests),
        "inter_token_latency": dist("ms", 1000 / tps_user_p50, 1300 / tps_user_p50, requests),
        "output_token_throughput": {"unit": "tokens/sec", "avg": tps_user_p50 * concurrency},
        "output_token_throughput_per_user": dist(
            "tokens/sec/user", tps_user_p50, tps_user_p50 * 1.1, requests, p5=tps_user_p50 * 0.8
        ),
        "time_to_first_output_token": dist("ms", ttft_p95_ms * 0.6, ttft_p95_ms, requests),
        "completed_request_count": {"unit": "requests", "avg": float(requests - errors)},
        "request_error_rate": {"unit": "%", "avg": 100.0 * errors / requests},
        "benchmark_duration": {"unit": "sec", "avg": 30.0},
        "effective_concurrency": {
            "unit": "requests",
            "avg": ec_avg if ec_avg is not None else concurrency * 0.98,
            "p50": concurrency,
            "p90": concurrency,
            "p95": concurrency,
            "p99": concurrency,
            "min": 1,
            "max": concurrency,
            "std": 0.5,
        },
        "run_info": {
            "benchmark_id": f"bench-{name}",
            "random_seed": seed,
            "trial": 0,
            "cli_command": f"aiperf profile --url {URL} --model {MODEL}",
        },
        "was_cancelled": False,
        "is_complete": complete,
        "runtime_submission_invalid_reasons": [],
        "error_summary": error_summary or [],
        "start_time": "2027-01-15T10:00:00.000000",
        "end_time": "2027-01-15T10:00:30.000000",
        "warmup_metrics": {"time_to_first_token": dist("ms", 424242.5, 424242.5, 4)},
        "input_config": {
            "models": {"items": [{"name": MODEL}]},
            "endpoint": {
                "urls": [URL],
                "type": "completions",
                "streaming": True,
                "extra": {"ignore_eos": True},
            },
            "datasets": [
                {
                    "type": "synthetic",
                    "entries": requests,
                    "random_seed": seed,
                    "prompts": {
                        "isl": {"mean": isl, "stddev": 0.0},
                        "osl": {"mean": 256.0, "stddev": 0.0},
                    },
                }
            ],
            "phases": [
                {
                    "name": "warmup",
                    "kind": "warmup",
                    "type": "concurrency",
                    "requests": 4,
                    "concurrency": concurrency,
                    "exclude_from_results": True,
                },
                {
                    "name": "profiling",
                    "kind": "profiling",
                    "type": "concurrency",
                    "requests": requests,
                    "concurrency": concurrency,
                },
            ],
            "tokenizer": {"name": TOKENIZER},
        },
    }
    manifest = {
        "schema_version": 1,
        "phases": [
            {
                "phase_index": 0,
                "phase_kind": "warmup",
                "phase_name": "warmup",
                "start_ns": start_ns,
                "end_ns": start_ns + 10**9,
                "total_request_count": 4,
                "successful_request_count": 4,
                "error_request_count": 0,
                "error_summary": [],
                "was_cancelled": False,
            },
            {
                "phase_index": 1,
                "phase_kind": "profiling",
                "phase_name": "profiling",
                "start_ns": start_ns + 2 * 10**9,
                "end_ns": start_ns + 32 * 10**9,
                "total_request_count": requests,
                "successful_request_count": requests - errors,
                "error_request_count": errors,
                "error_summary": [],
                "was_cancelled": False,
            },
        ],
    }
    (d / "profile_export_aiperf.json").write_text(json.dumps(export))
    (d / "phase_manifest.json").write_text(json.dumps(manifest))
    (d / ".aiperf_results_ready.json").write_text(
        json.dumps({"ready": True, "was_cancelled": False, "partial": partial})
    )
    (d / "inputs.json").write_text(json.dumps({"prompt": "never read by the importer"}))
    return d
