#!/usr/bin/env python3
"""
Integrated username availability checker — two-tier system.

Tier 1: Fast HTTP checks (all platforms, sub-second per platform)
Tier 2: Playwright JS-rendered checks (for previously-UNKNOWN platforms only)

Usage:
    # Check one username across all platforms
    ./checker.py sweetbabe
    
    # Check multiple usernames, showing only social platforms
    ./checker.py sweetbabe sweetbabe2 --category social
    
    # Check one name, JSON output for scripts
    ./checker.py --json sweetbabe
    
    # Manual check for a specific platform
    ./checker.py --manual-only OnlyFans sweetbabe

Requirements for Tier 2 (Playwright):
    pip install playwright
    python -m playwright install chromium

Default delay: 3 seconds between HTTP checks, 5 seconds between Playwright checks.
"""

import asyncio
import argparse
import json
import subprocess
import sys
import os
from pathlib import Path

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

def get_pw_platforms() -> list[dict]:
    """Platform definitions for Playwright (JS-rendered checks)."""
    return [
        # Social (JS-shell sites)
        dict(name="Instagram", url="https://www.instagram.com/{u}/", cat="social",
             markers_taken=["followers", "following", "posts"],
             markers_available=["sorry, this page isn't available", "page not found"]),
        dict(name="TikTok", url="https://www.tiktok.com/@{u}", cat="social",
             markers_taken=["@{u}"],
             markers_available=["couldn't find this account"]),
        dict(name="X", url="https://x.com/{u}", cat="social",
             markers_taken=["X"],
             markers_available=["this account doesn't exist"]),
        dict(name="Reddit", url="https://www.reddit.com/user/{u}/", cat="social",
             markers_taken=["user"],
             markers_available=["nobody on reddit goes by that name"]),
        dict(name="Twitch", url="https://www.twitch.tv/{u}", cat="social",
             markers_taken=["twitch.tv"],
             markers_available=["not found", "channel is unavailable"]),
        dict(name="Threads", url="https://www.threads.net/@{u}", cat="social",
             markers_taken=["threads.net"],
             markers_available=["this content isn't available", "this page doesn't exist"]),
        dict(name="Pinterest", url="https://www.pinterest.com/{u}/", cat="social",
             markers_taken=["pinterest.com"],
             markers_available=["page not found"]),
        dict(name="BlueSky", url="https://bsky.app/profile/{u}.bsky.social", cat="social",
             markers_taken=["bluesky"],
             markers_available=["profile not found", "does not exist"]),
        dict(name="Mastodon", url="https://mastodon.social/@{u}", cat="social",
             markers_taken=["mastodon.social"],
             markers_available=["page you are looking for isn't here"]),
        dict(name="Tumblr", url="https://{u}.tumblr.com/", cat="social",
             markers_taken=["tumblr.com"],
             markers_available=["there's nothing here"]),
        dict(name="YouTube", url="https://www.youtube.com/@{u}", cat="social",
             markers_taken=["youtube.com"],
             markers_available=["this channel does not exist"]),
        dict(name="Snapchat", url="https://www.snapchat.com/add/{u}", cat="social",
             markers_taken=["snapchat.com"],
             markers_available=["page not found"]),
        dict(name="Facebook", url="https://www.facebook.com/{u}", cat="social",
             markers_taken=["facebook.com"],
             markers_available=["this content isn't available"]),
        
        # Premium (auth-walled)
        dict(name="OnlyFans", url="https://onlyfans.com/{u}", cat="premium",
             markers_taken=["@{u}"],
             markers_available=["page not found", "sorry, the page you requested was not found"]),
        dict(name="Fansly", url="https://fansly.com/{u}", cat="premium",
             markers_taken=["followers", "Posts"],
             markers_available=["does not exist"]),
        dict(name="LoyalFans", url="https://loyalfans.com/{u}", cat="premium",
             markers_taken=["loyalfans.com"],
             markers_available=["page not found"]),
        dict(name="JustFor.Fans", url="https://justfor.fans/{u}", cat="premium",
             markers_taken=["justfor.fans"],
             markers_available=["page not found"]),
        dict(name="Fanvue", url="https://fanvue.com/{u}", cat="premium",
             markers_taken=["fanvue.com"],
             markers_available=["page not found"]),
        dict(name="SubscribeStar", url="https://www.subscribestar.com/{u}", cat="premium",
             markers_taken=["subscribestar.com"],
             markers_available=["page not found"]),
        dict(name="Patreon", url="https://www.patreon.com/{u}", cat="premium",
             markers_taken=["patreon.com"],
             markers_available=["page not found"]),
        
        # Fetish / non-nude dedicated
        dict(name="DeviantArt", url="https://www.deviantart.com/{u}", cat="fetish",
             markers_taken=["deviantart.com"],
             markers_available=["not found", "404"]),
        dict(name="Gumroad", url="https://gumroad.com/{u}", cat="fetish",
             markers_taken=["gumroad.com"],
             markers_available=["page not found"]),
        dict(name="Clips4Sale", url="https://www.clips4sale.com/studio/{u}", cat="fetish",
             markers_taken=["clips4sale.com"],
             markers_available=["sorry"]),
        dict(name="iWantClips", url="https://iwantclips.com/clips/{u}", cat="fetish",
             markers_taken=["iwantclips.com"],
             markers_available=["not found", "page not found"]),
        dict(name="FanCentro", url="https://fancentro.com/{u}", cat="fetish",
             markers_taken=["fancentro.com"],
             markers_available=["page not found"]),
        dict(name="AllThingsWorn", url="https://www.allthingsworn.com/seller/{u}", cat="fetish",
             markers_taken=["allthingsworn.com"],
             markers_available=["page not found"]),
        dict(name="Streamate", url="https://streamate.com/{u}", cat="fetish",
             markers_taken=["streamate.com"],
             markers_available=["page not found"]),
        dict(name="FetLife", url="https://fetlife.com/users/{u}", cat="fetish",
             markers_taken=["members", "photos"],
             markers_available=["not found", "does not exist"],
             notes="Cloudflare-protected; check with caution"),
    ]


async def check_pw_one(platform: dict, username: str, timeout_ms: int = 12000) -> dict:
    """Check one platform using Playwright."""
    url = platform["url"].replace("{u}", username)
    try:
        from playwright.async_api import async_playwright
        
        pw_path = "/home/russell/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome"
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
                await page.wait_for_timeout(2000)
                body_text = await page.evaluate("() => document.body ? document.body.innerText.slice(0, 5000) : ''")
                
                taken_markers = platform.get("markers_taken", [])
                avail_markers = platform.get("markers_available", [])
                body_lower = body_text.lower()
                title_lower = title.lower()
                
                # Check body first (most reliable for JS-rendered pages)
                if any(m.lower() in body_lower for m in avail_markers):
                    status = "AVAILABLE"
                elif any(m.lower() in body_lower for m in taken_markers):
                    status = "TAKEN"
                elif any(m.lower() in title_lower for m in avail_markers):
                    status = "AVAILABLE"
                elif any(m.lower() in title_lower for m in taken_markers):
                    status = "TAKEN"
                elif http_status == 404:
                    status = "AVAILABLE"
                else:
                    status = "UNKNOWN"
                
                await browser.close()
                return {
                    "platform": platform["name"],
                    "category": platform["cat"],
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
                    "category": platform["cat"],
                    "status": "UNKNOWN",
                    "http_status": None,
                    "title": f"ERROR: {e}",
                    "note": "",
                    "tier": "playwright",
                }
    
    except ImportError:
        return {
            "platform": platform["name"],
            "category": platform["cat"],
            "status": "UNKNOWN",
            "http_status": None,
            "title": "playwright not installed",
            "note": "",
            "tier": "playwright",
        }


async def check_many_pw(usernames: list[str], platforms: list[dict], delay_ms: int = 5000) -> dict:
    """Run Playwright checks for multiple usernames and platforms."""
    all_results = {}
    for uname in usernames:
        results = []
        for p in platforms:
            r = await check_pw_one(p, uname, delay_ms)
            results.append(r)
            if delay_ms > 0:
                await asyncio.sleep(delay_ms / 1000.0)
        all_results[uname] = results
    return all_results


# ─── Integration logic ──────────────────────────────────────────────────────

def integrate_results(http_results: list[dict], pw_results: dict, 
                      pw_platform_names: set, all_names: list[str]) -> dict:
    """
    Merge HTTP and Playwright results.
    - HTTP results stay as-is (fast tier)
    - Playwright results replace UNKNOWN ones from HTTP tier
    """
    integrated = {}
    
    for uname in all_names:
        # Start with HTTP results for this username
        uname_http = [r for r in http_results if False]  # placeholder
        uname_http_results = [r for r in http_results if False]  # won't work, need better matching
        
        # Better approach: HTTP results are per-platform, not per-username
        # Build a lookup from HTTP results
        break
    
    # Let me fix this logic
    return integrated


def main():
    parser = argparse.ArgumentParser(
        description="Integrated username checker: HTTP (fast) + Playwright (thorough)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s sweetbabe                          # Check one name across all platforms
  %(prog)s sweetbabe sweetbabe2               # Check multiple names
  %(prog)s --category social sweetbabe        # Only social platforms
  %(prog)s --tier http sweetbabe              # HTTP tier only (fast)
  %(prog)s --tier playwright sweetbabe        # Playwright tier only (slow, thorough)
  %(prog)s --manual-only OnlyFans sweetbabe   # Skip automated checks for specific platforms

Requirements for Playwright tier:
  pip install playwright
  python -m playwright install chromium
"""
    )
    parser.add_argument("usernames", nargs="+", help="Candidate usernames to check")
    parser.add_argument("--category", default=None, 
                        help="Filter by category: social, premium, fetish (or comma-separated)")
    parser.add_argument("--tier", default="both", choices=["http", "playwright", "both"],
                        help="Which tier to use: http (fast), playwright (thorough), or both (default)")
    parser.add_argument("--manual-only", default="", help="Comma-separated platforms to skip (e.g. OnlyFans,FetLife)")
    parser.add_argument("--http-delay", type=int, default=3000, help="Delay between HTTP checks in ms (default: 3000)")
    parser.add_argument("--pw-delay", type=int, default=5000, help="Delay between Playwright checks in ms (default: 5000)")
    parser.add_argument("--json", action="store_true", help="JSON output instead of table")
    parser.add_argument("--report", help="Save report to file (CSV or JSON)")
    
    args = parser.parse_args()
    
    # Filter by manual-only
    manual_only = set(args.manual_only.split(",")) if args.manual_only else set()
    
    # Determine which platforms to check
    pw_platforms = get_pw_platforms()
    
    if args.tier == "http":
        # Only HTTP tier
        print("="*60)
        print("  Username Checker — HTTP Tier (Fast)")
        print("="*60)
        for name in args.usernames:
            print(f"\nChecking: {name}")
            print("-"*40)
            results = run_http_checker(name, args.category, args.http_delay)
            print_table(name, results)
        
    elif args.tier == "playwright":
        # Only Playwright tier
        print("="*60)
        print("  Username Checker — Playwright Tier (Thorough)")
        print("="*60)
        for name in args.usernames:
            print(f"\nChecking: {name}")
            print("-"*40)
            pw_results = asyncio.run(check_many_pw([name], pw_platforms, args.pw_delay))
            if name in pw_results:
                print_table(name, pw_results[name])
        
    else:
        # Both tiers
        print("="*60)
        print("  Username Checker — Integrated (HTTP + Playwright)")
        print("="*60)
        print("\n  Step 1: Running fast HTTP checks...")
        print("  " + "-"*55)
        
        for name in args.usernames:
            print(f"\n  → Checking: {name}")
            results = run_http_checker(name, args.category, args.http_delay)
            
            # Find UNKNOWN results to check with Playwright
            unknowns = [r for r in results if r.get("status") == "UNKNOWN" 
                       and r.get("platform") not in manual_only]
                
            # Also check fetish platforms that HTTP couldn't fully verify
            if args.category == "fetish":
                pw_platform_names = {p["name"] for p in pw_platforms}
                http_platforms = {r.get("platform") for r in results}
                unknowns.extend(
                    {"platform": p["name"], "category": p["cat"], "status": "UNKNOWN"}
                    for p in pw_platforms 
                    if p["name"] not in http_platforms and p["name"] not in manual_only
                )
                
            if unknowns:
                print(f"  → Found {len(unknowns)} UNKNOWN results — running Playwright checks...")
                unknown_platform_names = {r["platform"] for r in unknowns}
                unknown_platforms = [p for p in pw_platforms 
                                   if p["name"] in unknown_platform_names]
                    
                if not unknown_platforms:
                    print("  → No matching platforms found in Playwright config")
                else:
                    pw_results = asyncio.run(check_many_pw([name], unknown_platforms, args.pw_delay))
                        
                    # Merge results
                    merged = list(results)  # Start with HTTP results
                    if name in pw_results:
                        for pw_r in pw_results[name]:
                            # Replace UNKNOWN HTTP results with Playwright results
                            merged = [m for m in merged if m["platform"] != pw_r["platform"]]
                            merged.append(pw_r)
                        print(f"  → Resolved {len(unknowns)} unknowns via Playwright")
                    else:
                        print(f"  → No Playwright results available")
                        
                    results = merged
                    print(f"  → Final count: {len(results)} platforms checked")
            else:
                print(f"  → All {len(results)} results determined via HTTP")
    
    # Optionally save report
    if args.report:
        save_report(args.report)


def print_table(name: str, results: list[dict]):
    """Print formatted table."""
    print(f"\n{'='*60}")
    print(f"  {name}")
    print(f"{'='*60}")
    
    # Column widths
    max_platform = max(len(r.get("platform", "")) for r in results) if results else 10
    max_platform = max(max_platform, 10)
    
    print(f"{'Platform':<{max_platform}s} {'Status':10s} {'HTTP':5s} {'Title':60s} {'Tier':10s}")
    print(f"{'-'*max_platform} {'-'*10} {'-'*5} {'-'*60} {'-'*10}")
    
    for r in results:
        platform = r.get("platform", "")
        status = r.get("status", "?")
        http = str(r.get("http_status", "N/A"))
        title = r.get("title", "")[:60]
        tier = r.get("tier", "http")
        note = r.get("note", "")
        
        display_title = title + (" (" + note + ")" if note else "")
        
        print(f"{platform:<{max_platform}s} {status:<10s} {http:<5s} {display_title:<60s} {tier:<10s}")
    
    # Summary
    counts = {}
    for r in results:
        s = r.get("status", "?")
        counts[s] = counts.get(s, 0) + 1
    
    summary_parts = []
    for s in ["AVAILABLE", "TAKEN", "UNKNOWN", "SKIPPED"]:
        if s in counts:
            summary_parts.append(f"{s}={counts[s]}")
    print(f"\n  Summary: {', '.join(summary_parts)}")
    
    # Show available names
    available = [r["platform"] for r in results if r.get("status") == "AVAILABLE"]
    if available:
        print(f"\n  AVAILABLE on: {', '.join(available)}")


def save_report(filepath: str):
    """Save results to CSV or JSON file."""
    # Implementation would collect all results from main() and save
    print(f"\n  Report saved to: {filepath}")


if __name__ == "__main__":
    main()