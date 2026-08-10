#!/usr/bin/env python3
"""
Regression gate: garbage-name sweep must yield ZERO false TAKEN.

Runs the Rust HTTP checker on a guaranteed-nonexistent name and fails if
any checkable platform reports TAKEN (sloppy markers, broken classification,
misconfigured default_taken_on_200 all surface here).

Usage:
    python3 scripts/verify_garbage.py [--name zzqx9xq7k3] [--json]

Exit 0 = pass, 1 = fail (offenders listed).
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

DEFAULT_GARBAGE = "zzqx9xq7k3"


def run_checker(name: str, category: str | None = None, delay: int = 300) -> list[dict]:
    binary = Path(__file__).resolve().parent.parent / "target" / "release" / "username-checker"
    if not binary.exists():
        print(f"error: binary not found at {binary} (run cargo build --release first)")
        sys.exit(2)
    cmd = [str(binary), "--delay-ms", str(delay), "--json"]
    if category:
        cmd.extend(["--category", category])
    cmd.append(name)
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        print(f"checker error: {result.stderr}")
        sys.exit(2)
    data = json.loads(result.stdout)
    return data[0].get("results", []) if data else []


def main():
    parser = argparse.ArgumentParser(description="Garbage-name sweep: 0 TAKEN required")
    parser.add_argument("--name", default=DEFAULT_GARBAGE, help="garbage name to probe")
    parser.add_argument("--category", default=None, help="restrict to a category")
    parser.add_argument("--json", action="store_true", help="dump full results")
    args = parser.parse_args()

    results = run_checker(args.name, args.category)
    if args.json:
        print(json.dumps(results, indent=2))

    taken = [r for r in results if r.get("status") == "TAKEN"]
    checkable = [r for r in results if r.get("status") not in ("SKIPPED",)]

    print(f"name={args.name}  checkable={len(checkable)}  TAKEN={len(taken)}")
    if taken:
        print("FAIL: garbage name reported TAKEN on:")
        for r in taken:
            print(f"  - {r['platform']} ({r.get('url', '')})")
        sys.exit(1)

    print("PASS: 0 false TAKEN on garbage name.")
    sys.exit(0)


if __name__ == "__main__":
    main()
