"""`inferenceops` CLI: validate, render, dashboards, inspect-fixture, demo scenario."""

from __future__ import annotations

import argparse
import difflib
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
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
