"""Regenerate fixtures/benchmarks/*.json (artificial, source_kind=synthetic) for tests and demo.

uv run python -m tests.make_bench_fixtures
"""

import tempfile
from datetime import UTC, datetime
from pathlib import Path

import yaml

from inferenceops.bench.aiperf import Declared, build_run, load_aiperf_dir
from inferenceops.bench.models import Objectives
from inferenceops.config.models import Inventory
from tests.aiperf_fixture import write_run

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "fixtures/benchmarks"
# (concurrency, ttft p95 ms, tokens/s per user p50, requests) — artificial curve with a knee.
BASELINE = [
    (1, 120, 60, 120),
    (2, 150, 57, 120),
    (4, 260, 52, 120),
    (8, 640, 41, 120),
    (16, 1900, 24, 120),
]
CANDIDATE = [
    (1, 125, 58, 120),
    (2, 170, 54, 120),
    (4, 420, 46, 120),
    (8, 1300, 33, 120),
    (16, 3100, 18, 16),
]


def make(name: str, curve, revision_suffix: str, start_ns: int) -> None:
    inv = Inventory.model_validate(yaml.safe_load((ROOT / "config/demo.yaml").read_text()))
    target = inv.targets[0]
    with tempfile.TemporaryDirectory() as tmp:
        raws = [
            load_aiperf_dir(
                write_run(
                    Path(tmp),
                    f"c{c}",
                    concurrency=c,
                    ttft_p95_ms=t,
                    tps_user_p50=u,
                    requests=n,
                    seed=1000 + c,
                    start_ns=start_ns + c * 60 * 10**9,
                )
            )
            for c, t, u, n in curve
        ]
        run, _ = build_run(
            raws,
            target,
            Declared(
                engine_revision=target.engine_revision + revision_suffix,
                measured_from="same_host",
                prefix_cache="disabled",
                cache_isolation="fresh_seed_per_level",
                workload_name="isl512-osl256",
                hardware_class="demo-gpu",
                source_kind="synthetic",
                label=f"synthetic {name}",
                objectives=Objectives(ttft_p95_seconds=1.0),
            ),
            now=datetime(2027, 1, 15, 12, tzinfo=UTC),
            allow_revision_mismatch=bool(revision_suffix),
        )
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"synthetic-{name}.json").write_text(run.model_dump_json(indent=2) + "\n")


if __name__ == "__main__":
    make("baseline", BASELINE, "", 1_800_000_000_000_000_000)
    make("candidate", CANDIDATE, "-next", 1_800_100_000_000_000_000)
    print(f"wrote {OUT}")
