#!/usr/bin/env python3
"""
Integrated username availability checker — two-tier system.

Tier 1: Fast HTTP checks (Rust binary, all platforms, sub-second per platform)
Tier 2: Playwright JS-rendered checks (for previously-UNKNOWN platforms only)

Both tiers read platforms.json (single source of truth). Playwright only
runs platforms with a verified "pw" block.

Usage:
    # Check one username across all platforms
    ./checker.py sweetbabe

    # Check multiple usernames, showing only social platforms
    ./checker.py sweetbabe sweetbabe2 --category social

    # Check one name, JSON output for scripts
    ./checker.py --json sweetbabe

    # Manual check for a specific platform
    ./checker.py --manual-only OnlyFans sweetbabe

    # Print the manual-checklist (UNKNOWN + SKIPPED) after the run
    ./checker.py --manual-list sweetbabe

Default delay: 3 seconds between HTTP checks, 5 seconds between Playwright checks.
"""

import argparse
import asyncio
import json
import subprocess
import sys
import os
import csv
from pathlib import Path

DECISIVE = {"AVAILABLE", "TAKEN"}


def load_pw_platforms() -> list[dict]:
    """Load platforms with a Playwright-verified 'pw' block from platforms.json."""
    here = Path(__file__).resolve().parent
    candidates = [here / "platforms.json", Path.cwd() / "platforms.json"]
    for path in candidates:
        if path.exists():
            data = json.loads(path.read_text())
            out = []
            for p in data:
                pw = p.get("pw")
                if not pw:
                    continue
                out.append(dict(
                    name=p["name"],
                    category=p.get("category", ""),
                    url=pw.get("url_override", p.get("url", "")),
                    markers_taken=pw.get("markers_taken", []),
                    markers_available=pw.get("markers_available", []),
                    title_taken=pw.get("title_taken", []),
                    title_available=pw.get("title_available", []),
                    empty_title_available=pw.get("empty_title_available", False),
                    notes=p.get("notes", ""),
                ))
            if out:
                return out
    raise SystemExit("error: platforms.json not found next to checker.py or in CWD")


# ─── Tier 1: HTTP checker ───────────────────────────────────────────────────

def run_http_checker(name: str, category: str | None = None, delay: int = 3000) -> list[dict]:
    """Run the Rust HTTP checker and return results as list of dicts."""
    binary = Path(__file__).parent / "target" / "release" / "username-checker"
    if not binary.exists():
        print("error: Rust binary not found at", binary)
        sys.exit(1)

    cmd = [str(binary), "--delay-ms", str(delay), "--json"]
    if category:
        cmd.extend(["--category", category])
    cmd.append(name)

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        print(f"HTTP checker error: {result.stderr}")
        return []

    data = json.loads(result.stdout)
    if not data:
        return []
    return data[0].get("results", [])


# ─── Tier 2: Playwright checker ─────────────────────────────────────────────

async def check_pw_one(platform: dict, username: str, timeout_ms: int = 12000) -> dict:
    """Check one platform using Playwright (markers read from platforms.json)."""
    url = platform["url"].replace("{username}", username)
    try:
        from playwright.async_api import async_playwright
        import glob

        pw_path = os.environ.get("CHROMIUM_PATH")
        if not pw_path or not Path(pw_path).exists():
            hits = sorted(glob.glob(
                os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome")
            ))
            pw_path = hits[-1] if hits else None
        if not pw_path:
            return {
                "platform": platform["name"], "category": platform["category"],
                "status": "UNKNOWN", "http_status": None,
                "title": "no cached chromium; run `python -m playwright install chromium`",
                "note": platform.get("notes", ""), "tier": "playwright",
            }

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, executable_path=pw_path)
            ctx = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            )
            page = await ctx.new_page()

            try:
                resp = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                http_status = resp.status if resp else 0
                title = await page.title()
                await page.wait_for_timeout(2500)
                body_text = await page.evaluate(
                    "() => document.body ? document.body.innerText.slice(0, 5000) : ''"
                )

                body_lower = body_text.lower()
                title_lower = title.lower()
                taken = platform.get("markers_taken", [])
                avail = platform.get("markers_available", [])
                title_taken = platform.get("title_taken", [])
                title_avail = platform.get("title_available", [])

                if any(m.lower() in body_lower for m in avail):
                    status = "AVAILABLE"
                elif any(m.lower() in body_lower for m in taken):
                    status = "TAKEN"
                elif any(m.lower() in title_lower for m in title_avail):
                    status = "AVAILABLE"
                elif any(m.lower() in title_lower for m in title_taken):
                    status = "TAKEN"
                elif platform.get("empty_title_available") and not title.strip():
                    status = "AVAILABLE"
                elif http_status == 404:
                    status = "AVAILABLE"
                else:
                    status = "UNKNOWN"

                await browser.close()
                return {
                    "platform": platform["name"], "category": platform["category"],
                    "status": status, "http_status": http_status,
                    "title": title[:100], "note": platform.get("notes", ""),
                    "tier": "playwright",
                }

            except Exception as e:
                try:
                    await browser.close()
                except Exception:
                    pass
                return {
                    "platform": platform["name"], "category": platform["category"],
                    "status": "UNKNOWN", "http_status": None,
                    "title": f"ERROR: {e}", "note": platform.get("notes", ""),
                    "tier": "playwright",
                }

    except ImportError:
        return {
            "platform": platform["name"], "category": platform["category"],
            "status": "UNKNOWN", "http_status": None,
            "title": "playwright not installed", "note": "",
            "tier": "playwright",
        }


async def check_many_pw(usernames: list[str], platforms: list[dict], delay_ms: int = 5000) -> dict:
    """Run Playwright checks for multiple usernames and platforms."""
    all_results = {}
    for uname in usernames:
        results = []
        for p in platforms:
            r = await check_pw_one(p, uname)
            results.append(r)
            if delay_ms > 0:
                await asyncio.sleep(delay_ms / 1000.0)
        all_results[uname] = results
    return all_results


# ─── Integration logic ──────────────────────────────────────────────────────

def merge_http_pw(http_results: list[dict], pw_results: dict, name: str) -> list[dict]:
    """Merge HTTP + Playwright results.

    Only a DECISIVE Playwright verdict (AVAILABLE/TAKEN) replaces the HTTP
    result. If Playwright returns UNKNOWN (timeout, CAPTCHA, error), the HTTP
    verdict is kept — a PW failure must never downgrade a solid HTTP result.
    """
    merged = list(http_results)
    pw_by_platform = {r["platform"]: r for r in pw_results.get(name, [])}
    for i, http_r in enumerate(merged):
        pw_r = pw_by_platform.get(http_r["platform"])
        if pw_r and pw_r["status"] in DECISIVE:
            merged[i] = pw_r
    return merged


def manual_checklist(results: list[dict]) -> list[dict]:
    """Platforms needing human eyes: UNKNOWN (ambiguous) + SKIPPED (no pattern)."""
    return [r for r in results if r.get("status") in ("UNKNOWN", "SKIPPED")]


def save_report(filepath: str, all_results: dict[str, list[dict]]):
    """Save full results to CSV (and a sidecar JSON)."""
    path = Path(filepath)
    if path.suffix.lower() == ".csv":
        with open(path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["username", "platform", "category", "status",
                             "http_status", "url", "note", "tier"])
            for name, results in all_results.items():
                for r in results:
                    writer.writerow([name, r.get("platform", ""), r.get("category", ""),
                                     r.get("status", ""), r.get("http_status", ""),
                                     r.get("url", ""), r.get("note", ""),
                                     r.get("tier", "http")])
        json_path = path.with_suffix(".json")
        json_path.write_text(json.dumps(all_results, indent=2))
        print(f"\n  Report saved to: {path} (+ {json_path.name})")
    else:
        path.write_text(json.dumps(all_results, indent=2))
        print(f"\n  Report saved to: {path}")


def main():
    parser = argparse.ArgumentParser(
        description="Integrated username checker: HTTP (fast) + Playwright (thorough)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  %(prog)s sweetbabe                          # Check one name across all platforms
  %(prog)s sweetbabe sweetbabe2               # Check multiple names
  %(prog)s --category social sweetbabe        # Only social platforms
  %(prog)s --tier http sweetbabe              # HTTP tier only (fast)
  %(prog)s --tier playwright sweetbabe        # Playwright tier only (slow, thorough)
  %(prog)s --manual-only OnlyFans sweetbabe   # Skip automated checks for specific platforms
  %(prog)s --manual-list sweetbabe            # Also print UNKNOWN/SKIPPED checklist
"""
    )
    parser.add_argument("usernames", nargs="+", help="Candidate usernames to check")
    parser.add_argument("--category", default=None,
                        help="Filter by category: social, premium, fetish (or comma-separated)")
    parser.add_argument("--tier", default="both", choices=["http", "playwright", "both"],
                        help="Which tier to use: http (fast), playwright (thorough), or both (default)")
    parser.add_argument("--manual-only", default="",
                        help="Comma-separated platforms to skip (e.g. OnlyFans,FetLife)")
    parser.add_argument("--http-delay", type=int, default=3000,
                        help="Delay between HTTP checks in ms (default: 3000)")
    parser.add_argument("--pw-delay", type=int, default=5000,
                        help="Delay between Playwright checks in ms (default: 5000)")
    parser.add_argument("--json", action="store_true", help="JSON output instead of table")
    parser.add_argument("--manual-list", action="store_true",
                        help="Print UNKNOWN/SKIPPED checklist for manual verification")
    parser.add_argument("--report", help="Save report to file (CSV or JSON)")

    args = parser.parse_args()

    manual_only = set(args.manual_only.split(",")) if args.manual_only else set()
    pw_platforms = load_pw_platforms()
    category_filter = args.category

    all_final: dict[str, list[dict]] = {}

    for name in args.usernames:
        if args.tier in ("http", "both"):
            results = run_http_checker(name, category_filter, args.http_delay)
        else:
            results = []

        if args.tier == "both":
            unknowns = [r for r in results
                        if r.get("status") == "UNKNOWN"
                        and r.get("platform") not in manual_only]
            unknown_names = {r["platform"] for r in unknowns}
            targets = [p for p in pw_platforms if p["name"] in unknown_names]

            # Playwright-only platforms (no HTTP URL) that aren't manual-only
            if not category_filter or category_filter in ("fetish",):
                http_names = {r.get("platform") for r in results}
                targets += [p for p in pw_platforms
                            if p["name"] not in http_names
                            and p["name"] not in manual_only]

            if targets:
                pw_results = asyncio.run(check_many_pw([name], targets, args.pw_delay))
                before = len([r for r in results if r.get("status") == "UNKNOWN"])
                results = merge_http_pw(results, pw_results, name)
                after = len([r for r in results if r.get("status") == "UNKNOWN"])
                print(f"  → Playwright resolved {before - after}/{len(targets)} UNKNOWNs on {name}")

        if args.json:
            all_final[name] = results
        else:
            print_table(name, results)
            if args.manual_list:
                print_manual_checklist(results)

    if args.report:
        save_report(args.report, all_final or {name: [] for name in args.usernames})

    if args.json:
        print(json.dumps([{"name": n, "results": r} for n, r in all_final.items()], indent=2))


def print_table(name: str, results: list[dict]):
    """Print formatted table."""
    print(f"\n{'='*60}")
    print(f"  {name}")
    print(f"{'='*60}")

    max_platform = max(len(r.get("platform", "")) for r in results) if results else 10
    max_platform = max(max_platform, 10)

    print(f"{'Platform':<{max_platform}s} {'Status':10s} {'HTTP':5s} {'Title':50s} {'Tier':10s}")
    print(f"{'-'*max_platform} {'-'*10} {'-'*5} {'-'*50} {'-'*10}")

    for r in results:
        platform = r.get("platform", "")
        status = r.get("status", "?")
        http = str(r.get("http_status", "N/A"))
        title = r.get("title", "")[:48]
        tier = r.get("tier", "http")
        note = r.get("note", "")

        display_title = title + (" (" + note + ")" if note else "")

        print(f"{platform:<{max_platform}s} {status:<10s} {http:<5s} {display_title:<50s} {tier:<10s}")

    counts = {}
    for r in results:
        s = r.get("status", "?")
        counts[s] = counts.get(s, 0) + 1

    summary_parts = []
    for s in ["AVAILABLE", "TAKEN", "UNKNOWN", "SKIPPED"]:
        if s in counts:
            summary_parts.append(f"{s}={counts[s]}")
    print(f"\n  Summary: {', '.join(summary_parts)}")

    available = [r["platform"] for r in results if r.get("status") == "AVAILABLE"]
    if available:
        print(f"\n  AVAILABLE on: {', '.join(available)}")


def print_manual_checklist(results: list[dict]):
    """Print the UNKNOWN/SKIPPED platforms as a manual-verification checklist."""
    manual = manual_checklist(results)
    if not manual:
        print("\n  Manual checklist: none — all platforms resolved.")
        return
    print("\n  ── MANUAL CHECKLIST (verify by hand) ──")
    for r in manual:
        url = r.get("url") or r.get("note") or r.get("title") or ""
        status = r.get("status", "?")
        print(f"    [{status:8s}] {r.get('platform', ''):16s} {url[:80]}")


if __name__ == "__main__":
    main()
