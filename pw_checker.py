#!/usr/bin/env python3
"""
Playwright-based username checker — the "slow but honest" tier.
Runs after the HTTP checker, targets only UNKNOWN results.
Uses cached Chromium (ms-playwright) for JS-SPA and auth-walled platforms.

Usage:
    python pw_checker.py --username sweetbabe [username2 ...]
    python pw_checker.py --username sweetbabe --platforms fansly,threads,reddit

Output: same status set as HTTP checker (AVAILABLE/TAKEN/UNKNOWN/SKIPPED).
"""

import asyncio
import json
import sys
import argparse
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Platform definitions (sites that Playwright can actually check)
# ---------------------------------------------------------------------------
PW_PLATFORMS = [
    # --- social media (JS-shell sites) ---
    dict(name="Instagram", url="https://www.instagram.com/{u}/", cat="social",
         markers_taken=["profile", "followers", "\"username\""],
         markers_available=["sorry, this page isn't available", "page not found", "content isn't available"]),
    dict(name="TikTok", url="https://www.tiktok.com/@{u}", cat="social",
         markers_available=["couldn't find this account"],
         markers_taken=["@"]),
    dict(name="X", url="https://x.com/{u}", cat="social",
         markers_taken=["X"],
         markers_available=["this account doesn't exist", "this account does not exist"]),
    dict(name="Reddit", url="https://www.reddit.com/user/{u}/", cat="social",
         markers_taken=["user"],
         markers_available=["nobody on reddit goes by that name", "page not found"]),
    dict(name="Twitch", url="https://www.twitch.tv/{u}", cat="social",
         markers_taken=["- Twitch", "Twitch"],
         markers_available=["not found", "channel is unavailable"]),
    dict(name="Threads", url="https://www.threads.net/@{u}", cat="social",
         markers_taken=["• Threads, say more", "Threads"],
         markers_available=["this content isn't available", "this page doesn't exist"]),
    dict(name="Pinterest", url="https://www.pinterest.com/{u}/", cat="social",
         markers_taken=["Profile | Pinterest", "- Pinterest"],
         markers_available=["page not found"]),
    dict(name="BlueSky", url="https://bsky.app/profile/{u}.bsky.social", cat="social",
         markers_taken=["on bluesky"],
         markers_available=["profile not found", "does not exist"]),
    dict(name="Mastodon", url="https://mastodon.social/@{u}", cat="social",
         markers_taken=["@mastodon.social", "mastodon"],
         markers_available=["page you are looking for isn't here", "no profiles found"]),
    dict(name="Tumblr", url="https://{u}.tumblr.com/", cat="social",
         markers_taken=["@{u}", "posts", "followers"],
         markers_available=["there's nothing here", "page not found"]),
    dict(name="YouTube", url="https://www.youtube.com/@{u}", cat="social",
         markers_taken=["youtube.com/@{u}"],
         markers_available=["this channel does not exist"]),
    dict(name="Snapchat", url="https://www.snapchat.com/add/{u}", cat="social",
         markers_taken=["chat", "snap", "story"],
         markers_available=["page not found", "not found"]),
    dict(name="Facebook", url="https://www.facebook.com/{u}", cat="social",
         markers_taken=["Facebook"],
         markers_available=["this content isn't available", "the link you followed may be broken"]),

    # --- premium (auth-walled / JS-shell) ---
    dict(name="OnlyFans", url="https://onlyfans.com/{u}", cat="premium",
         markers_taken=["@{u}", "onlyfans", "posts", "photos"],
         markers_available=["page not found", "sorry, the page you requested was not found"]),
    dict(name="Fansly", url="https://fansly.com/{u}", cat="premium",
         markers_taken=["followers", "Posts", "Media"],
         markers_available=["does not exist"]),
    dict(name="LoyalFans", url="https://loyalfans.com/{u}", cat="premium",
         markers_taken=["@{u}", "loyalfans", "posts"],
         markers_available=["page not found"]),
    dict(name="JustFor.Fans", url="https://justfor.fans/{u}", cat="premium",
         markers_taken=["@{u}", "justfor"],
         markers_available=["page not found", "does not exist"]),
    dict(name="Fanvue", url="https://fanvue.com/{u}", cat="premium",
         markers_taken=["fanvue.com/@{u}", "followers"],
         markers_available=["page not found", "doesn't exist"]),
    dict(name="SubscribeStar", url="https://www.subscribestar.com/{u}", cat="premium",
         markers_taken=["SubscribeStar", "posts"],
         markers_available=["page not found", "does not exist"]),
    dict(name="Patreon", url="https://www.patreon.com/{u}", cat="premium",
         markers_taken=["patreon.com/@{u}", "posts"],
         markers_available=["page not found", "this page could not be found"]),

    # --- fetish / non-nude dedicated ---
    dict(name="DeviantArt", url="https://www.deviantart.com/{u}", cat="fetish",
         markers_taken=["DeviantArt", "posts", "follower"],
         markers_available=["not found", "404"]),
    dict(name="Gumroad", url="https://gumroad.com/{u}", cat="fetish",
         markers_taken=["gumroad", "products", "followers"],
         markers_available=["page not found", "doesn't exist"]),
    dict(name="Clips4Sale", url="https://www.clips4sale.com/studio/{u}", cat="fetish",
         markers_taken=["clips4sale", "studio"],
         markers_available=["sorry"]),
    dict(name="iWantClips", url="https://iwantclips.com/clips/{u}", cat="fetish",
         markers_taken=["IWantClips", "clips"],
         markers_available=["not found", "page not found"]),
    dict(name="FanCentro", url="https://fancentro.com/{u}", cat="fetish",
         markers_taken=["fancentro", "photos", "posts"],
         markers_available=["page not found", "not found"]),
    dict(name="AllThingsWorn", url="https://www.allthingsworn.com/seller/{u}", cat="fetish",
         markers_taken=["AllThingsWorn", "seller"],
         markers_available=["page not found", "not found"]),
    dict(name="Streamate", url="https://streamate.com/{u}", cat="fetish",
         markers_taken=["Streamate", "stream"],
         markers_available=["page not found"]),
    dict(name="FetLife", url="https://fetlife.com/users/{u}", cat="fetish",
         markers_taken=["members", "photos", "check-ins", "groups"],
         markers_available=["not found", "does not exist"],
         # Note: Cloudflare-protected; may return UNKNOWN even if taken. Manual check recommended.
         notes="Cloudflare-protected; check with caution"),
]

# ---------------------------------------------------------------------------
# Check logic
# ---------------------------------------------------------------------------

async def check_pw(platform: dict, username: str, timeout_ms: int = 15000) -> dict:
    """Single Playwright check. Returns status + metadata."""
    url = platform["url"].replace("{u}", username)
    try:
        from playwright.async_api import async_playwright

        # Use cached Chromium from ms-playwright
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
                await page.wait_for_timeout(2000)  # let SPA hydrate
                body_text = await page.evaluate("() => document.body ? document.body.innerText.slice(0, 5000) : ''")

                taken_markers = platform.get("markers_taken", [])
                avail_markers = platform.get("markers_available", [])

                # Check body text for markers (case-insensitive)
                body_lower = body_text.lower()
                title_lower = title.lower()

                # Body markers win (most reliable)
                if any(m.lower() in body_lower for m in avail_markers):
                    status = "AVAILABLE"
                elif any(m.lower() in body_lower for m in taken_markers):
                    status = "TAKEN"
                # Title markers second
                elif any(m.lower() in title_lower for m in avail_markers):
                    status = "AVAILABLE"
                elif any(m.lower() in title_lower for m in taken_markers):
                    status = "TAKEN"
                # HTTP status as tiebreak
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
                    "body_preview": body_text[:200].replace("\n", " "),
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
                    "body_preview": "",
                }

    except ImportError:
        return {
            "platform": platform["name"],
            "category": platform["cat"],
            "status": "UNKNOWN",
            "http_status": None,
            "title": "playwright not installed",
            "body_preview": "",
        }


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

        # Summary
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
    parser.add_argument("--platforms", default=None, help="Comma-separated platform names to check (default: all)")
    parser.add_argument("--delay", type=int, default=3000, help="Delay between checks in ms (default: 3000)")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()

    # Load all platform definitions
    platforms = PW_PLATFORMS
    if args.platforms:
        wanted = set(args.platforms.split(","))
        platforms = [p for p in platforms if p["name"] in wanted]
        if not platforms:
            print("Error: no matching platforms")
            sys.exit(1)

    results = await check_many(args.usernames, platforms, args.delay)

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print_results(results)


if __name__ == "__main__":
    asyncio.run(main())
