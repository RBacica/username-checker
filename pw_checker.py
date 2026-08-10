#!/usr/bin/env python3
"""
Playwright-based username checker — the "slow but honest" tier.
Runs after the HTTP checker, targets only UNKNOWN results.

Platform definitions now live in platforms.json (single source of truth).
Only platforms with a "pw" block are checkable here — each pw block was
verified live (taken + garbage) before shipping.

Usage:
    python pw_checker.py --username sweetbabe [username2 ...]
    python pw_checker.py --username sweetbabe --platforms fansly,threads

Output: same status set as HTTP checker (AVAILABLE/TAKEN/UNKNOWN/SKIPPED).
"""

import asyncio
import glob
import json
import os
import sys
import argparse
from pathlib import Path

STATUS = {"AVAILABLE", "TAKEN", "UNKNOWN", "SKIPPED"}


def load_pw_platforms() -> list[dict]:
    """Load platforms that have a Playwright-verified 'pw' block."""
    # platforms.json: next to this script first, then CWD (mirrors Rust exe logic)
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
                out.append({
                    "name": p["name"],
                    "category": p.get("category", ""),
                    "url": pw.get("url_override", p.get("url", "")),
                    "markers_taken": pw.get("markers_taken", []),
                    "markers_available": pw.get("markers_available", []),
                    "title_taken": pw.get("title_taken", []),
                    "title_available": pw.get("title_available", []),
                    "empty_title_available": pw.get("empty_title_available", False),
                    "notes": p.get("notes", ""),
                })
            if out:
                return out
    raise SystemExit("error: platforms.json not found next to pw_checker.py or in CWD")


def find_chromium() -> str:
    """Locate the ms-playwright cached Chromium (auto-detect, no hardcoded version)."""
    env = os.environ.get("CHROMIUM_PATH")
    if env and Path(env).exists():
        return env
    hits = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome")))
    if hits:
        return hits[-1]  # newest
    raise SystemExit(
        "error: no cached Chromium found. Set CHROMIUM_PATH or run "
        "`python -m playwright install chromium`."
    )


async def check_pw(platform: dict, username: str, timeout_ms: int = 15000) -> dict:
    """Single Playwright check. Returns status + metadata."""
    url = platform["url"].replace("{username}", username)
    try:
        from playwright.async_api import async_playwright

        pw_path = find_chromium()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, executable_path=pw_path
            )
            ctx = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            )
            page = await ctx.new_page()

            try:
                resp = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                http_status = resp.status if resp else 0
                title = await page.title()
                await page.wait_for_timeout(2500)  # let SPA hydrate
                body_text = await page.evaluate("() => document.body ? document.body.innerText.slice(0, 5000) : ''")

                status = classify_pw(platform, http_status, title, body_text)

                await browser.close()
                return {
                    "platform": platform["name"],
                    "category": platform["cat"] if "cat" in platform else platform["category"],
                    "status": status,
                    "http_status": http_status,
                    "title": title[:100],
                    "note": platform.get("notes", ""),
                    "tier": "playwright",
                }

            except Exception as e:
                try:
                    await browser.close()
                except Exception:
                    pass
                return {
                    "platform": platform["name"],
                    "category": platform["category"],
                    "status": "UNKNOWN",
                    "http_status": None,
                    "title": f"ERROR: {e}",
                    "note": platform.get("notes", ""),
                    "tier": "playwright",
                }

    except ImportError:
        return {
            "platform": platform["name"],
            "category": platform["category"],
            "status": "UNKNOWN",
            "http_status": None,
            "title": "playwright not installed",
            "note": "",
            "tier": "playwright",
        }


def classify_pw(platform: dict, http_status: int, title: str, body_text: str) -> str:
    """Classify a hydrated page. Body markers first, then title markers,
    then the verified per-platform fallbacks."""
    body_lower = body_text.lower()
    title_lower = title.lower()

    taken = platform.get("markers_taken", [])
    avail = platform.get("markers_available", [])
    title_taken = platform.get("title_taken", [])
    title_avail = platform.get("title_available", [])

    # Body markers (most reliable — hydrated innerText)
    if any(m.lower() in body_lower for m in avail):
        return "AVAILABLE"
    if any(m.lower() in body_lower for m in taken):
        return "TAKEN"
    # Title markers second
    if any(m.lower() in title_lower for m in title_avail):
        return "AVAILABLE"
    if any(m.lower() in title_lower for m in title_taken):
        return "TAKEN"
    # Empty title = missing (verified for Pinterest)
    if platform.get("empty_title_available") and not title.strip():
        return "AVAILABLE"
    # HTTP status tiebreak
    if http_status == 404:
        return "AVAILABLE"
    return "UNKNOWN"


async def check_many(usernames: list[str], platforms: list[dict], delay_ms: int = 3000):
    """Sequential checks with rate-limit delay."""
    all_results: dict[str, list[dict]] = {}
    for uname in usernames:
        results = []
        for p in platforms:
            r = await check_pw(p, uname)
            results.append(r)
            if delay_ms > 0:
                await asyncio.sleep(delay_ms / 1000.0)
        all_results[uname] = results
    return all_results


def print_results(results: dict[str, list[dict]]):
    """Table output."""
    for uname, res_list in results.items():
        print(f"\n{'='*60}")
        print(f"  {uname}")
        print(f"{'='*60}")
        print(f"{'Platform':14s} {'Status':10s} {'HTTP':5s} Title")
        print(f"{'-'*14}  {'-'*10}  {'-'*5}  {'-'*50}")
        for r in res_list:
            print(f"{r['platform']:14s} {r['status']:10s} {str(r.get('http_status','')):5s} {r['title'][:50]}")

        counts = {}
        for r in res_list:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        parts = []
        for s in ("AVAILABLE", "TAKEN", "UNKNOWN", "SKIPPED"):
            if s in counts:
                parts.append(f"{s}={counts[s]}")
        print(f"  Summary: {', '.join(parts)}")


async def main():
    parser = argparse.ArgumentParser(description="Playwright username checker (slow but honest)")
    parser.add_argument("usernames", nargs="+", help="Usernames to check")
    parser.add_argument("--platforms", default=None, help="Comma-separated platform names to check (default: all with pw blocks)")
    parser.add_argument("--delay", type=int, default=3000, help="Delay between checks in ms (default: 3000)")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()

    platforms = load_pw_platforms()
    if args.platforms:
        wanted = set(args.platforms.split(","))
        platforms = [p for p in platforms if p["name"] in wanted]
        if not platforms:
            print("Error: no matching platforms with pw blocks")
            sys.exit(1)

    print(f"note: {len(platforms)} Playwright-verified platforms loaded from platforms.json")
    results = await check_many(args.usernames, platforms, args.delay)

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print_results(results)


if __name__ == "__main__":
    asyncio.run(main())
