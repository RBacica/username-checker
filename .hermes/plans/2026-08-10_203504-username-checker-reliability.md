# Username Checker & Generator — Reliability Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** Make every platform check either reliably automated or honestly manual — with zero false AVAILABLE/TAKEN — focusing on the sites currently failing (OnlyFans, Reddit, FetLife, Threads, Telegram, Fansly, Mastodon, BlueSky, JustFor.Fans, Snapchat, Discord, Passes/Exclu.at/Vylit).

**Architecture:** Keep the data-driven philosophy — all platform knowledge lives in `platforms.json` (status codes, markers, JSON paths, Playwright overrides). The Rust binary gains a `json` method for API endpoints (Fansly, Mastodon, BlueSky). The Python tiers read the same config instead of duplicating platform lists, and only let a decisive Playwright verdict override the HTTP tier. A regression script enforces the core discipline: **garbage name → 0 TAKEN, known-taken name → correct TAKENs**.

**Tech Stack:** Rust (reqwest + serde_json), Python 3 + Playwright (cached Chromium), platforms.json config, namegen.py.

---

## Current state (probed live 2026-08-10)

### Verified working API endpoints (new probes this session)

| Platform | Endpoint | Taken | Available | Status |
|---|---|---|---|---|
| Mastodon | `mastodon.social/api/v1/accounts/lookup?acct={u}` | 200 + account JSON | 404 `{"error":"Record not found"}` | ✅ config-only fix |
| BlueSky | `public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor={u}.bsky.social` | 200 + profile JSON | 400 `{"error":"InvalidRequest","message":"Profile not found"}` | ✅ config-only fix |
| Fansly | `apiv3.fansly.com/api/v1/account?usernames={u}` | 200 `{"response":[{...}]}` | 200 `{"response":[]}` | ⚠️ needs JSON method (200 both ways) |
| Telegram | `t.me/{u}` plain page title | title `Telegram: View @{u}` | title `Telegram: Contact @{u}` | ✅ verified marker pair |

### Confirmed dead ends (do NOT retry these paths)

- **Reddit `about.json`** → 403 for BOTH taken and garbage (Reddit blocks bot API access). Reddit stays UNKNOWN/manual.
- **X syndication `followbutton/info.json`** → 200 empty for both. X stays marker-based.
- **YouTube oembed for `@handle`** → 404 for both (oembed doesn't resolve @handles). Keep page 404/200.
- **BlueSky `resolveHandle`** → 501 MethodNotImplemented. Use `getProfile` instead.
- **Threads / JustFor.Fans plain curl** → identical shells taken vs garbage. Playwright only.

### Bugs found in the Python tier (root cause of many "unreliable" results)

1. **`checker.py:integrate_results()` is dead code with a `break` placeholder** — never called, but main() has its own merge that has the worse bug:
2. **PW verdict replaces HTTP verdict unconditionally** (`checker.py` main loop: `merged.append(pw_r)` even when PW returns UNKNOWN/ERROR). A Playwright timeout downgrades a solid HTTP TAKEN → UNKNOWN. **Fix: only override when PW is decisive (AVAILABLE/TAKEN).**
3. **`pw_checker.py` markers are sloppy → false TAKEN on garbage**: TikTok `markers_taken=["@"]`, X `["X"]`, Reddit `["user"]`, Threads `["Threads"]` match any page. Violates the garbage-run discipline.
4. **`checker.py --report` is a stub** (prints, saves nothing).
5. **`pw_checker.py` hardcodes `chromium-1223` path** — breaks on browser update. Auto-detect.
6. **Python tiers duplicate platform lists** instead of reading `platforms.json` → drift (Rust has 46 platforms, Python lists 28 with different markers).
7. **`namegen.py --check` only checks domains** (`--category domain`) — never runs the full sweep.

---

## Proposed approach

### Phase 1 — Rust: JSON method + API config flips (the big reliability win)

**Task 1.1: Add `Method::Json` to the Rust checker**

- Modify `src/config.rs:5-11` — add `Json` to the `Method` enum; add fields:
  ```rust
  #[serde(default)] pub json_available: Option<JsonRule>,  // e.g. path "response" empty_array
  #[serde(default)] pub json_taken: Option<JsonRule>,
  ```
  ```rust
  #[derive(Debug, Clone, Deserialize)]
  pub struct JsonRule { pub path: String, pub empty_array: bool, pub nonempty: bool }
  ```
- Modify `src/checker.rs:build_url()` (line 38) and `check_platform` (line 109) — same URL substitution as Http; add `classify_json(status, body, p)`:
  - non-2xx → delegate to `classify_http` (so 404/400/429/5xx rules stay identical)
  - 2xx → `serde_json::from_str::<serde_json::Value>(body)`; walk dot-separated `path`;
    `empty_array` → empty array = AVAILABLE, else fall through; `nonempty` → non-empty = TAKEN, else UNKNOWN; parse failure → UNKNOWN (never guess).
- **Tests** (`src/checker.rs` tests): Fansly-style 200-with-`"response":[]` → Available; 200-with-populated-response → Taken; 200-with-malformed-JSON → Unknown; 404 → Available; 429 → Unknown.

**Task 1.2: Flip Mastodon to lookup API (config-only)**

`platforms.json` Mastodon (line 69):
```json
{
  "name": "Mastodon", "category": "social",
  "url": "https://mastodon.social/api/v1/accounts/lookup?acct={username}",
  "available_status": [404], "default_taken_on_200": true,
  "notes": "API lookup: 404 = available, 200 = taken. Faster + no HTML parsing."
}
```

**Task 1.3: Flip BlueSky to public API (config-only)**

`platforms.json` BlueSky (line 61):
```json
{
  "name": "BlueSky", "category": "social",
  "url": "https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor={username}.bsky.social",
  "available_status": [400], "default_taken_on_200": true,
  "notes": "getProfile: 400 'Profile not found' = available, 200 = taken. Custom-domain handles not covered."
}
```

**Task 1.4: Flip Fansly to API (JSON method)**

`platforms.json` Fansly (line 132):
```json
{
  "name": "Fansly", "category": "premium", "method": "json",
  "url": "https://apiv3.fansly.com/api/v1/account?usernames={username}",
  "json_available": { "path": "response", "empty_array": true },
  "json_taken": { "path": "response", "nonempty": true },
  "notes": "API: response [] = available, populated = taken. Login-wall-free."
}
```

**Task 1.5: Telegram via plain-page title markers (verified 2026-08-10, no open question)**

`platforms.json` Telegram (line 109):
```json
{
  "name": "Telegram", "category": "community",
  "url": "https://t.me/{username}",
  "available_markers": ["telegram: contact @"],
  "taken_markers": ["telegram: view @"],
  "default_taken_on_200": false,
  "notes": "Plain t.me title: 'View @u' = taken, 'Contact @u' = missing (probed live). Private/reserved channels resolve as 'View' = TAKEN (name claimed, not publicly visible)."
}
```
- Verified: `t.me/durov` → 200 title `Telegram: View @durov`; `t.me/telegram` → `View @telegram`; garbage `t.me/zzqx9xq7k3` → `Contact @zzqx9xq7k3`. Markers live in the HTML title so body matching works.
- Private channels: Telegram's web preview for a resolvable-but-private username still shows the "View" state (its own reserved `t.me/username` placeholder page confirms the View state exists for non-public usernames) → TAKEN, which is the safe direction for availability (name is claimed even if hidden).
- Embed endpoint `t.me/s/{u}?embed=1` (real title vs `Contact @`) is a documented fallback if the plain page ever changes.

**Task 1.6: Update stale notes & honesty labels**

- Reddit: note "about.json 403-blocked (probed 2026-08-10); manual check required" — stays UNKNOWN-prone.
- OnlyFans / FetLife / LoyalFans / Snapchat / Discord / ManyVids / FeetFinder / AdmireMe.vip / PocketStars / Slushy / Stepfy / Truliki.de / HushLink / Passes / Exclu.at / Vylit: confirm `checkable:false` + manual-check notes are current.

### Phase 2 — Python tiers: one config, honest markers

**Task 2.1: Move Playwright markers into platforms.json**

- Add optional `"pw": { "markers_taken": [...], "markers_available": [...], "title_taken": [...], "title_available": [...], "url_override": "..." }` blocks to platforms.json for the ~20 platforms the PW tier can genuinely resolve (verified from skill: Fansly, Threads, Pinterest, BlueSky, Mastodon, Ko-fi, DeviantArt, Gumroad, Clips4Sale, iWantClips, FanCentro, AllThingsWorn, Streamate, JustFor.Fans candidates...).
- **Delete** `PW_PLATFORMS` from `pw_checker.py` and `get_pw_platforms()` from `checker.py`; both load platforms.json instead. Unknown-name match → platform not in config → SKIPPED with note.
- **Fix markers** while moving them (from verified table in username-availability-checking skill):
  - TikTok PW: only `couldn't find this account` available-marker; no `["@"]` taken marker.
  - X PW: `this account doesn't exist` only; no `["X"]`.
  - Reddit: `nobody on reddit goes by that name` / `prove your humanity` → UNKNOWN; no `["user"]`.
  - Threads: title `• Threads, say more` = taken, `Threads • Log in` = available; drop body `["Threads"]`.
  - Pinterest: title `– Profile | Pinterest`; BlueSky: title `on Bluesky`; Mastodon: 404 = avail.
- `pw_checker.py` chromium path: auto-detect via `glob("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome")` (fallback: env var `CHROMIUM_PATH`).

**Task 2.2: Fix the two-tier merge logic in `checker.py`**

- In main() (lines ~374-385): only replace an HTTP result when the PW result is `AVAILABLE` or `TAKEN`:
  ```python
  for pw_r in pw_results[name]:
      if pw_r["status"] in ("AVAILABLE", "TAKEN"):
          merged = [m for m in merged if m["platform"] != pw_r["platform"]]
          merged.append(pw_r)
  ```
- Delete the dead `integrate_results()` placeholder (lines 255-274).
- Count "resolved" as PW decisive only; print honest count: `Resolved N via Playwright, M still UNKNOWN`.

**Task 2.3: Make `--report` real**

- Collect final merged results per name; write CSV (name,platform,category,status,http_status,url,note,tier) and JSON. Default `checker-report-<name>.csv`.

**Task 2.4: Add `--manual-list` output**

- After a run, print a checklist of UNKNOWN + SKIPPED platforms with their URLs/notes — the "what needs human eyes" summary that makes manual checking reliable and repeatable. (This directly serves the goal: we can't automate everything, but we can make the manual step deterministic.)

### Phase 3 — Regression gate

**Task 3.1: `scripts/verify_garbage.py`**

- Load platforms.json; run `username-checker --json zzqx9xq7k3`; assert **0 TAKEN** and **0 AVAILABLE with http_status 2xx-no-marker** across all checkable platforms. Exit 1 listing offenders. (Catches sloppy markers like `["X"]`, `["@"]`.)

**Task 3.2: `scripts/verify_taken.py`**

- Known-taken names (instagram, youtube, twitter) → assert expected platforms report TAKEN; assert no platform reports AVAILABLE for a definitely-taken name.

**Task 3.3: Wire into `cargo test` + CI note**

- `scripts/verify_garbage.py` invoked from `tests/` or documented in Makefile/README; run before every release build. (Rust unit tests already cover classify_http; add classify_json tests in Task 1.1.)

### Phase 4 — namegen.py generator improvements

**Task 4.1: `--check` runs the full sweep, not just domains**

- Replace `--category domain` (line 394) with a full `username-checker --json` run (or `checker.py --tier both --json` when Python/Playwright present).
- Print per-candidate: AVAILABLE count, TAKEN list (core social+community first), and UNKNOWN/SKIPPED platforms → feed into `--manual-list`.

**Task 4.2: Availability score in candidate ranking**

- When `--check` runs, re-rank candidates by (quality score, then available-platform count, then fewer core-taken). Print the final ordered table.

### Phase 5 — Docs, skill update, Windows rebuild

**Task 5.1: Update both skills**

- `username-availability-checker` skill: add verified API endpoints table (Mastodon lookup, BlueSky getProfile, Fansly API, Telegram embed), note Reddit about.json 403 dead end, note JSON method in platforms.json schema.
- `username-availability-checking` skill: same signal table updates; fix the Playwright marker guidance (no `["@"]`/`["X"]` style markers).

**Task 5.2: Rebuild + repackage Windows exe**

- `cargo build --release --target x86_64-pc-windows-gnu`; rezip exe + platforms.json + scripts into HermesOutput/ (per rust-windows-cross-compile skill); verify under Wine (RDAP + one API check).

---

## Files likely to change

- `~/Projects/username-checker/src/config.rs` — Method::Json, JsonRule, fields
- `~/Projects/username-checker/src/checker.rs` — build_url, classify_json, tests
- `~/Projects/username-checker/platforms.json` — Mastodon/BlueSky/Fansly/Telegram flips, pw blocks, notes
- `~/Projects/username-checker/checker.py` — merge fix, config loading, report, manual-list
- `~/Projects/username-checker/pw_checker.py` — config loading, marker fixes, chromium autodetect
- `~/Projects/username-checker/namegen.py` — --check full sweep, ranking
- `~/Projects/username-checker/scripts/verify_garbage.py`, `scripts/verify_taken.py` (new)
- Skills: `username-availability-checker`, `username-availability-checking`

## Validation

1. `cargo test` — all existing + new classify_json tests pass.
2. `./target/release/username-checker zzqx9xq7k3 --json` → 0 TAKEN, 0 false AVAILABLE.
3. `./target/release/username-checker instagram --json` → Instagram/Mastodon/BlueSky/Fansly/Telegram correct.
4. `python3 scripts/verify_garbage.py` and `scripts/verify_taken.py` → exit 0.
5. `python3 checker.py --tier both <name>` → PW only upgrades UNKNOWN→decisive; HTTP verdicts preserved on PW error.
6. `python3 namegen.py --niche femdom --vibe dark --check` → full sweep + availability-ranked output.
7. Windows exe under Wine: RDAP + Mastodon API check correct.

## Risks & tradeoffs

- **Fansly API could add auth or rate-limit later** → JSON method falls back to UNKNOWN (never wrong).
- **BlueSky custom-domain handles** (`alice.com` instead of `alice.bsky.social`) → getProfile on the `.bsky.social` form reports available even if the person exists under a domain handle; acceptable for *claiming* the handle, noted in platforms.json.
- **Telegram private channels** may not be distinguishable from missing → keep UNKNOWN if probe is ambiguous (Task 1.5 decides).
- **PW tier is slow** (browser per check) → unchanged: only run on HTTP UNKNOWNs.
- **Search engines remain unusable** (DDG/Bing/Mojeek all captcha) → no search fallback, per skill.

## Open questions

1. Telegram private-channel embed behavior — resolve in Task 1.5 with a probe before enabling.
2. Do you want `namegen.py --check` to require the slow two-tier by default, or keep a `--fast` (Rust-only) flag as default? (Proposal: Rust-only default, `--thorough` for two-tier.)

---
