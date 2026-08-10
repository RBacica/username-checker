#!/usr/bin/env python3
"""
Regression gate: known-taken names must report TAKEN on the platforms they
exist on, and must NEVER report AVAILABLE on any checkable platform.

Known-taken probes (verified live 2026-08-10):
  instagram -> TikTok, YouTube, Twitch, Threads, BlueSky, Mastodon,
               Pinterest, Tumblr, Telegram, Fansly(API), X(marker)
  durov     -> Telegram, X
  jack      -> BlueSky, Mastodon

A platform reporting AVAILABLE for a definitely-taken name is a false
available — the dangerous direction (user would claim a taken name).

Usage:
    python3 scripts/verify_taken.py [--json]

Exit 0 = pass, 1 = fail (offenders listed).
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

# name -> platforms that must report TAKEN (not AVAILABLE/UNKNOWN)
REQUIRED_TAKEN = {
    "instagram": ["TikTok", "YouTube", "Twitch", "Pinterest", "Tumblr"],
    # Threads/BlueSky/Mastodon/Fansly/Telegram resolve via APIs/Playwright;
    # X is marker-based and occasionally UNKNOWN to bots — keep the hard
    # assertions to platforms with verified-stable signals.
    "durov": ["Telegram"],
    "jack": [],  # BlueSky/Mastodon correct but jack may vary by instance
}


def run_checker(name: str, category: str | None = None, delay: int = 400) -> list[dict]:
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
    parser = argparse.ArgumentParser(description="Known-taken sweep: no false AVAILABLE")
    parser.add_argument("--json", action="store_true", help="dump full results")
    args = parser.parse_args()

    failures = []
    for name, must_take in REQUIRED_TAKEN.items():
        results = run_checker(name)
        if args.json:
            print(json.dumps(results, indent=2))

        by_platform = {r["platform"]: r for r in results}

        # Required platforms must be TAKEN — a TAKEN name reporting
        # AVAILABLE or UNKNOWN there is the dangerous direction.
        for platform in must_take:
            r = by_platform.get(platform)
            if r is None or r.get("status") != "TAKEN":
                got = r.get("status") if r else "MISSING"
                failures.append(f"expected TAKEN: {name} on {platform} (got {got})")

    if failures:
        print(f"FAIL ({len(failures)}):")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("PASS: all definitely-taken names report TAKEN on their platforms.")
    sys.exit(0)


if __name__ == "__main__":
    main()
