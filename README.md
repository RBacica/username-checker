# username-checker

Check username availability across social media, community and premium platforms, plus domains — built for the content creator launch workflow.

## Build

```bash
cargo build --release
# binary: target/release/username-checker
```

## Usage

```bash
# Single candidate
./target/release/username-checker sweetbabe

# Multiple candidates
./target/release/username-checker sweetbabe sweetbabe_x sweetbabe2

# Only domains, JSON output
./target/release/username-checker --category domain --json sweetbabe

# Faster (rate-limit risk on IG/TikTok)
./target/release/username-checker --parallel 4 --delay-ms 500 sweetbabe

# Only fetish/non-nude sites
./target/release/username-checker --category fetish sweetbabe

# Thorough check — HTTP fast tier + Playwright JS-rendered tier
python3 checker.py --tier both sweetbabe

# Manual checklist (UNKNOWN/SKIPPED platforms to verify by hand) + CSV report
python3 checker.py --tier both --manual-list --report out.csv sweetbabe

# Regression gates (run before release)
python3 scripts/verify_garbage.py   # garbage name must yield 0 TAKEN
python3 scripts/verify_taken.py     # definitely-taken names stay TAKEN
```

## Stage name generator

Generate candidates from niche + vibe, then auto-check availability:

```bash
python3 namegen.py --niche femdom --vibe dark            # niche + vibe
python3 namegen.py --niche feet --vibe cute --style alliterative
python3 namegen.py --roots rose,candy --style compound  # custom roots
python3 namegen.py --check --niche femdom --vibe dark   # generate + full availability sweep
python3 namegen.py --check --thorough --niche femdom    # two-tier (HTTP + Playwright)
```

Niches: `nonnude, fetish, femdom, feet, dance, fitness, cosplay, asmr, gaming, milf, alt`
Vibes: `cute, dark, elegant, bratty, soft, dominant, athletic, whimsical`
Styles: `adjective_noun, compound, alliterative, suffix, single`

Requires `pip install playwright` + `python -m playwright install chromium` for the Playwright tier (uses the cached Chromium at `~/.cache/ms-playwright/`).

## Status semantics

| Status | Meaning |
|---|---|
| `AVAILABLE` | Profile URL returns 404, or body contains the platform's "not found" marker |
| `TAKEN` | Profile URL returns 200 with no absence proof (default), or a taken marker matched |
| `UNKNOWN` | Bot-blocked (403/429), server error, or ambiguous body — **do not assume available** |
| `SKIPPED` | Platform has no public username URL (Discord, ManyVids, new platforms) — check manually |

## How it works

- Reads `platforms.json` (data-driven: add/edit platforms without touching code)
- Each platform has a URL template `{username}` plus optional body markers
- HTTP checks use a browser User-Agent, 20s timeout, limited redirects
- Domains use RDAP (`rdap.org/domain/<name>.<tld>`): 404 = available, 200 = registered

## Pitfalls handled

- **X/Twitter** returns HTTP 200 for missing accounts → relies on the
  "This account doesn't exist" body marker
- **Reddit** 403-blocks bots (about.json and profile page) → `UNKNOWN`, manual check
- **OnlyFans** has no public API (login-walled SPA) → `UNKNOWN`, never assumed free
- **Fansly/Mastodon/BlueSky/Telegram** use verified public APIs/markers (see platforms.json)
- **Instagram/TikTok** rate-limit aggressively → keep `--delay-ms >= 2000` sequential
- **Facebook** has a login wall → usually `UNKNOWN`, treat as manual check

## Add a platform

Append an entry to `platforms.json` (single source of truth for both tiers):

```json
{
  "name": "NewPlatform",
  "category": "premium",
  "url": "https://newplatform.com/{username}",
  "available_markers": ["page not found"],
  "default_taken_on_200": true
}
```

JSON APIs use `"method": "json"` with `json_available`/`json_taken` path rules
(e.g. Fansly: `{"path": "response", "empty_array": true}` = available).
Playwright-verified JS-shell platforms get a `"pw"` block (title/body markers).
Every addition must pass `scripts/verify_garbage.py` (0 TAKEN on garbage).

Legal note: this performs passive profile-existence checks (same data as a
browser visit) — no scraping, no logins, no API abuse.
