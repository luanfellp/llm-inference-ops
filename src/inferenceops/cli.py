"""`inferenceops` CLI: validate, render, dashboards, inspect-fixture, demo, bench."""

from __future__ import annotations

import argparse
import difflib
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from pydantic import ValidationError

from inferenceops.config.models import load_inventory
from inferenceops.contracts import (
    check_exposition,
    check_inventory_against_contracts,
    find_contract_collection,
    load_contract,
)
from inferenceops.render import render_all, write_all
from inferenceops.render.dashboards import OUT_DIR, render_dashboards


def _load(path: str):
    try:
        inv = load_inventory(path)
    except ValidationError as exc:
        print(f"INVALID {path}:\n{exc}", file=sys.stderr)
        raise SystemExit(1) from None
    errors = check_inventory_against_contracts(inv)
    if errors:
        print(f"INVALID {path}:\n  " + "\n  ".join(errors), file=sys.stderr)
        raise SystemExit(1)
    return inv


def cmd_validate(args) -> int:
    inv = _load(args.config)
    print(f"OK {args.config}: environment={inv.environment} targets={len(inv.targets)} "
          f"gpu_exporters={len(inv.gpu_exporters)}")
    return 0


def _diff(files: dict[str, str], out: Path) -> list[str]:
    lines = []
    for rel, new in sorted(files.items()):
        path = out / rel
        old = path.read_text(encoding="utf-8") if path.exists() else ""
        lines += difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                      f"a/{rel}", f"b/{rel}")
    return lines


def cmd_render(args) -> int:
    inv = _load(args.config)
    files = render_all(inv, args.config)
    out = Path(args.output)
    diff = _diff(files, out)
    if args.check:
        if diff:
            sys.stdout.writelines(diff)
            print("rendered output differs from disk", file=sys.stderr)
            return 1
        print(f"OK {out} up to date")
        return 0
    if args.diff:
        sys.stdout.writelines(diff or ["(no changes)\n"])
    for path in write_all(files, out):
        print(f"wrote {path}")
    return 0


def cmd_dashboards(args) -> int:
    files = render_dashboards()
    if args.check:
        diff = _diff(files, OUT_DIR)
        if diff:
            print("dashboards out of date: run `make dashboards`", file=sys.stderr)
            return 1
        print("OK dashboards up to date")
        return 0
    for path in write_all(files, OUT_DIR):
        print(f"wrote {path}")
    return 0


def cmd_inspect(args) -> int:
    try:
        collection = args.exporter or args.engine or find_contract_collection(args.profile)
        contract = load_contract(args.profile, collection)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    result = check_exposition(contract, Path(args.fixture).read_text(encoding="utf-8"))
    print(f"{result.status}: profile={contract.profile_id} present={len(result.present)}")
    for p in result.problems:
        print(f"  - {p}")
    return 0 if result.status == "compatible" else 1


def cmd_scenario(args) -> int:
    query = {"name": args.name}
    if args.instance:
        query["instance"] = args.instance
    q = urllib.parse.urlencode(query)
    req = urllib.request.Request(f"{args.url}/control/scenario?{q}", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            print(resp.read().decode().strip())
    except urllib.error.HTTPError as exc:
        print(exc.read().decode().strip(), file=sys.stderr)
        return 1
    return 0


SCHEMA_PATH = Path(__file__).resolve().parents[2] / "config/schemas/benchmark-run.schema.json"


def benchmark_schema_text() -> str:
    from inferenceops.bench.models import BenchmarkRun

    return json.dumps(BenchmarkRun.model_json_schema(), indent=2, sort_keys=True) + "\n"


def cmd_bench_schema(args) -> int:
    text = benchmark_schema_text()
    if args.check:
        current = SCHEMA_PATH.read_text() if SCHEMA_PATH.exists() else ""
        if current != text:
            print(f"{SCHEMA_PATH} is stale: run `inferenceops bench schema`", file=sys.stderr)
            return 1
        print("benchmark schema is current")
        return 0
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(text)
    print(f"wrote {SCHEMA_PATH}")
    return 0


def cmd_bench_import(args) -> int:
    from datetime import UTC, datetime

    from inferenceops.bench.aiperf import (
        Declared,
        ImportRefused,
        build_run,
        load_aiperf_dir,
        write_run,
    )
    from inferenceops.bench.models import Objectives

    inv = _load(args.config)
    target = next((t for t in inv.targets if t.id == args.target), None)
    if target is None:
        print(f"unknown target {args.target!r} in {args.config}", file=sys.stderr)
        return 2
    objectives = None
    if args.ttft_p95_objective or args.min_tps_per_user_p5:
        objectives = Objectives(ttft_p95_seconds=args.ttft_p95_objective,
                                min_output_tokens_per_second_per_user_p5=args.min_tps_per_user_p5)
    declared = Declared(
        engine_revision=args.engine_revision, measured_from=args.measured_from,
        prefix_cache=args.prefix_cache, cache_isolation=args.cache_isolation,
        workload_name=args.workload, hardware_class=args.hardware_class, label=args.label,
        objectives=objectives, gpu_count=args.gpu_count)
    try:
        raws = [load_aiperf_dir(Path(d)) for d in args.dirs]
        run, warnings = build_run(raws, target, declared, now=datetime.now(UTC),
                                  allow_partial=args.allow_partial,
                                  allow_revision_mismatch=args.allow_revision_mismatch)
    except (ImportRefused, ValidationError, KeyError, json.JSONDecodeError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    for p in run.points:
        prof = p.phases.profiling
        ec = p.effective_concurrency.avg if p.effective_concurrency else None
        print(f"c={p.concurrency:<4} trial={p.trial} requests={prof.requests} errors={prof.errors} "
              f"effective_concurrency={'-' if ec is None else f'{ec:.1f}'} "
              f"complete={p.complete}")
    for w in warnings:
        print(f"WARNING: {w}")
    path, created = write_run(run, Path(args.out).expanduser())
    print(f"{'wrote' if created else 'already imported'}: {path}")
    return 0


EXIT_INPUT_ERROR = 3


def _load_run(path: str):
    from inferenceops.bench.models import BenchmarkRun

    try:
        return BenchmarkRun.model_validate_json(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        print(f"error: cannot read {path}: {exc.strerror or exc}", file=sys.stderr)
    except ValidationError as exc:
        print(f"error: {path} is not a valid BenchmarkRun:", file=sys.stderr)
        for err in exc.errors()[:5]:
            print(f"  {'.'.join(str(x) for x in err['loc']) or '<file>'}: {err['msg']}",
                  file=sys.stderr)
    except ValueError as exc:  # undecodable bytes
        print(f"error: {path} is not readable text: {exc}", file=sys.stderr)
    return None


def cmd_bench_compare(args) -> int:
    from inferenceops.bench.compare import METRICS, compare_runs, format_text, to_json_dict

    metrics = [m for m in args.metrics.split(",") if m] if args.metrics else None
    unknown = sorted(set(metrics or []) - set(METRICS))
    if unknown:
        print(f"error: unknown metrics {unknown}; choose from {', '.join(METRICS)}",
              file=sys.stderr)
        return EXIT_INPUT_ERROR
    if not args.threshold_pct >= 0:  # also rejects NaN
        print("error: --threshold-pct must be a non-negative number", file=sys.stderr)
        return EXIT_INPUT_ERROR
    base, cand = _load_run(args.base), _load_run(args.candidate)
    if base is None or cand is None:
        return EXIT_INPUT_ERROR
    comp = compare_runs(base, cand, args.threshold_pct, metrics)
    if args.format == "json":
        print(json.dumps(to_json_dict(comp), indent=2))
    else:
        sys.stdout.write(format_text(comp))
    return comp.exit_code


def _usage_error_exits_3(status: int = 0, message: str | None = None):
    # Exit 2 means "not comparable" for this command, so usage errors use the input-error code.
    if message:
        print(message, file=sys.stderr)
    raise SystemExit(EXIT_INPUT_ERROR if status == 2 else status)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="inferenceops")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="validate inventory + contracts (offline)")
    v.add_argument("--config", required=True)
    v.set_defaults(fn=cmd_validate)
    r = sub.add_parser("render", help="render Prometheus config and inventory rules")
    r.add_argument("--config", required=True)
    r.add_argument("--output", required=True)
    r.add_argument("--diff", action="store_true", help="print diff before writing")
    r.add_argument("--check", action="store_true", help="fail if output on disk differs")
    r.set_defaults(fn=cmd_render)
    d = sub.add_parser("dashboards", help="generate Grafana dashboard JSON")
    d.add_argument("--check", action="store_true")
    d.set_defaults(fn=cmd_dashboards)
    i = sub.add_parser("inspect-fixture", help="check a /metrics snapshot against a contract")
    i.add_argument("fixture")
    i.add_argument("--profile", required=True)
    provider = i.add_mutually_exclusive_group()
    provider.add_argument("--engine", choices=("llama_cpp", "vllm"))
    provider.add_argument("--exporter", choices=("nvidia_dcgm",))
    i.set_defaults(fn=cmd_inspect)
    demo = sub.add_parser("demo", help="control the local demo")
    dsub = demo.add_subparsers(dest="demo_cmd", required=True)
    s = dsub.add_parser("scenario")
    s.add_argument("name")
    s.add_argument("--instance", help="01, 02 ... (default: all)")
    s.add_argument("--url", default="http://127.0.0.1:18080")
    s.set_defaults(fn=cmd_scenario)
    bench = sub.add_parser("bench", help="benchmark results (AIPerf import, schema, compare)")
    bsub = bench.add_subparsers(dest="bench_cmd", required=True)
    bs = bsub.add_parser("schema", help="export the BenchmarkRun JSON Schema")
    bs.add_argument("--check", action="store_true")
    bs.set_defaults(fn=cmd_bench_schema)
    bi = bsub.add_parser("import", help="normalize AIPerf run directories into one BenchmarkRun")
    bi.add_argument("dirs", nargs="+", help="AIPerf artifact directories, one per concurrency")
    bi.add_argument("--config", required=True, help="inventory with the measured target")
    bi.add_argument("--target", required=True)
    bi.add_argument("--engine-revision", required=True)
    bi.add_argument("--workload", required=True, help="short name, e.g. isl512-osl256")
    bi.add_argument("--measured-from", choices=("same_host", "remote_host"), required=True)
    bi.add_argument("--prefix-cache", choices=("enabled", "disabled", "unknown"), required=True)
    bi.add_argument("--cache-isolation", default="unknown",
                    choices=("fresh_seed_per_level", "same_seed", "server_restarted", "unknown"))
    bi.add_argument("--hardware-class")
    bi.add_argument("--gpu-count", type=int,
                    help="GPUs of the measured instance, when it differs from the inventory")
    bi.add_argument("--label")
    bi.add_argument("--ttft-p95-objective", type=float, help="seconds")
    bi.add_argument("--min-tps-per-user-p5", type=float, help="tokens/s per user, p5")
    bi.add_argument("--allow-partial", action="store_true")
    bi.add_argument("--allow-revision-mismatch", action="store_true")
    bi.add_argument("--out", default="~/.local/share/inferenceops/benchmarks")
    bi.set_defaults(fn=cmd_bench_import)
    bc = bsub.add_parser("compare", help="regression gate between two BenchmarkRun files",
                         description="Exit: 0 no flagged regression, 1 flagged regression, "
                                     "2 no regression verdict possible, 3 input error.")
    bc.add_argument("base", help="BenchmarkRun JSON of the reference run")
    bc.add_argument("candidate", help="BenchmarkRun JSON of the run under test")
    bc.add_argument("--threshold-pct", type=float, default=10.0)
    bc.add_argument("--metrics", help="comma-separated subset (default: all)")
    bc.add_argument("--format", choices=("text", "json"), default="text")
    bc.exit = _usage_error_exits_3
    bc.set_defaults(fn=cmd_bench_compare)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
