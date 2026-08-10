#!/usr/bin/env python3
"""
Stage name generator for the creator launch.

Rules-based generation from niche + vibe + optional roots, producing
candidates that pass the checklist: short, memorable, spellable,
URL-handle-safe, no real-name link.

Usage:
    python3 namegen.py --niche femdom --vibe dark
    python3 namegen.py --niche feet --vibe cute --style alliterative --count 20
    python3 namegen.py --roots rose,candy --style compound
    python3 namegen.py --all

Then pipe winners into the username checker:
    ./target/release/username-checker <name>

Windows: copies username-checker.exe to same folder as namegen.py
"""

import argparse
import itertools
import random
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Word banks — organized by niche and vibe
# ---------------------------------------------------------------------------

NICHES = {
    "nonnude": {
        "adjectives": ["sweet", "petite", "sunny", "peachy", "honey", "soft",
                       "rosy", "golden", "dreamy", "lucky", "cozy", "velvet"],
        "nouns": ["rose", "peach", "cloud", "daisy", "luna", "stella", "nora",
                  "mia", "lily", "bella", "gigi", "kiki", "lola", "sasha"],
        "suffixes": ["babe", "girl", "kiss", "xox", "love", "bunny", "cake"],
    },
    "fetish": {
        "adjectives": ["secret", "dark", "velvet", "silken", "forbidden",
                       "whisper", "midnight", "crimson", "ivory", "obsidian"],
        "nouns": ["veil", "lace", "silk", "velvet", "leather", "latex",
                  "chain", "cage", "mask", "key", "bond", "kink", "fetish"],
        "suffixes": ["kitten", "doll", "angel", "bunny", "pet", "slut",
                     "goddess", "dom", "sub", "brat"],
    },
    "femdom": {
        "adjectives": ["supreme", "wicked", "iron", "royal", "primal",
                       "eternal", "wicked", "fierce", "brutal", "sweet"],
        "nouns": ["queen", "mistress", "goddess", "domme", "empress",
                  "lady", "madam", "duchess", "overlord", "tyrant"],
        "suffixes": ["domme", "mistress", "queen", "royale", "ess", "ara"],
    },
    "feet": {
        "adjectives": ["dainty", "petite", "velvet", "silky", "rosy", "soft",
                       "sweet", "bare", "dewy", "satin"],
        "nouns": ["sole", "toes", "arch", "heel", "foot", "step", "dance"],
        "suffixes": ["feet", "toes", "soles", "steps", "bare", "land"],
    },
    "dance": {
        "adjectives": ["electric", "midnight", "velvet", "golden", "wild",
                       "neon", "silver", "crimson", "lunar"],
        "nouns": ["dancer", "rhythm", "beat", "groove", "muse", "pole",
                  "stiletto", "heel", "tempo", "sway"],
        "suffixes": ["dancer", "muse", "beat", "rhythm", "groove", "ette"],
    },
    "fitness": {
        "adjectives": ["iron", "golden", "primal", "hard", "sweat", "muscle",
                       "strong", "fit", "lean", "toned"],
        "nouns": ["goddess", "barbell", "sweat", "strength", "flex", "core"],
        "suffixes": ["fit", "gym", "strong", "lift", "sweat", "core"],
    },
    "cosplay": {
        "adjectives": ["neon", "midnight", "cherry", "phantom", "cosmic",
                       "velvet", "glitch", "lunar", "solar"],
        "nouns": ["pixie", "kitsune", "valkyrie", "phantom", "neko", "cosplay",
                  "sakura", "oni", "mage", "rune"],
        "suffixes": ["cosplay", "neko", "chan", "san", "kitsune", "sakura"],
    },
    "asmr": {
        "adjectives": ["velvet", "silken", "whisper", "soft", "hush", "lunar",
                       "gentle", "dreamy", "misty"],
        "nouns": ["whisper", "hush", "echo", "murmur", "tingle", "soft"],
        "suffixes": ["asmr", "whisper", "hush", "tingles", "soft"],
    },
    "gaming": {
        "adjectives": ["neon", "ghost", "cyber", "pixel", "frost", "venom",
                       "shadow", "nova", "quantum"],
        "nouns": ["pixel", "nova", "phantom", "glitch", "frost", "reaper",
                  "rogue", "siren", "hex"],
        "suffixes": ["gaming", "plays", "gg", "pxl", "byte", "kitty"],
    },
    "milf": {
        "adjectives": ["sweet", "naughty", "sassy", "honey", "soft", "curvy",
                       "tempting", "luscious", "peachy"],
        "nouns": ["mama", "milf", "cougar", "madame", "temptress", "blossom"],
        "suffixes": ["milf", "mama", "cougar", "babe", "lush"],
    },
    "alt": {
        "adjectives": ["glitch", "neon", "toxic", "midnight", "velvet", "razor",
                       "static", "bitter", "frost", "hollow"],
        "nouns": ["pixie", "vamp", "witch", "bat", "ghoul", "doll", "riot"],
        "suffixes": ["riot", "witch", "vamp", "pixie", "ghoul", "bat"],
    },
}

VIBES = {
    "cute": {
        "adjectives": ["sweet", "petite", "sunny", "peachy", "honey", "tiny",
                       "bubbly", "gigi", "kiki"],
        "nouns": ["bunny", "kitty", "dolly", "peach", "cookie", "candy"],
        "suffixes": ["bunny", "kitty", "doll", "bear", "cake", "pop"],
    },
    "dark": {
        "adjectives": ["midnight", "obsidian", "velvet", "crimson", "shadow",
                       "noir", "wicked", "ghostly", "phantom"],
        "nouns": ["vamp", "raven", "witch", "shadow", "noir", "hex"],
        "suffixes": ["vamp", "witch", "noir", "hex", "moon", "fae"],
    },
    "elegant": {
        "adjectives": ["velvet", "ivory", "golden", "royal", "silken", "lunar",
                       "divine", "opulent", "serene"],
        "nouns": ["luna", "stella", "seraph", "muse", "queen", "ivory"],
        "suffixes": ["elle", "ette", "a", "ara", "ia", "ine"],
    },
    "bratty": {
        "adjectives": ["sassy", "bratty", "spicy", "wild", "feisty", "wicked",
                       "naughty", "cheeky", "fiery"],
        "nouns": ["brat", "pixie", "imp", "minx", "vixen", "spark"],
        "suffixes": ["brat", "pix", "minx", "vix", "spark", "pop"],
    },
    "soft": {
        "adjectives": ["soft", "gentle", "dreamy", "velvet", "honey", "rosy",
                       "misty", "peachy", "cloudy"],
        "nouns": ["cloud", "whisper", "marshmallow", "peach", "daisy", "lullaby"],
        "suffixes": ["soft", "cloud", "dream", "whisper", "petal", "bean"],
    },
    "dominant": {
        "adjectives": ["iron", "royal", "supreme", "primal", "fierce", "total",
                       "absolute", "wicked", "untouchable"],
        "nouns": ["queen", "mistress", "goddess", "empress", "domme", "sovereign"],
        "suffixes": ["domme", "queen", "mistress", "ara", "ess", "x"],
    },
    "athletic": {
        "adjectives": ["iron", "golden", "primal", "hard", "strong", "lean",
                       "toned", "swift", "fierce"],
        "nouns": ["goddess", "strength", "flex", "power", "drive", "core"],
        "suffixes": ["fit", "strong", "lift", "sweat", "core", "x"],
    },
    "whimsical": {
        "adjectives": ["fairy", "moon", "stardust", "dreamy", "lucky", "magic",
                       "celestial", "doodle", "rainbow"],
        "nouns": ["fae", "moon", "star", "sparkle", "wisp", "doodle"],
        "suffixes": ["fae", "wisp", "moon", "star", "doodle", "bean"],
    },
}

# ---------------------------------------------------------------------------
# Name builder
# ---------------------------------------------------------------------------

STYLES = ["adjective_noun", "compound", "alliterative", "single", "suffix"]

@dataclass
class NameCandidate:
    name: str
    pattern: str
    why: str
    # Filled by --check: platform -> status dict
    avail: dict = field(default_factory=dict)


def sanitize(word: str) -> str:
    """Keep only lowercase ASCII letters (handle-safe)."""
    return re.sub(r"[^a-z]", "", word.lower())


def nice(s: str) -> str:
    """Title-case for display."""
    return s[0].upper() + s[1:] if s else s


def gen_adjective_noun(pool_a: list[str], pool_n: list[str]) -> list[NameCandidate]:
    out = []
    for a, n in itertools.product(pool_a, pool_n):
        name = a + n
        if len(name) > 12:
            continue
        out.append(NameCandidate(name, "adj+noun", f"{nice(a)} {nice(n)}"))
    return out


def gen_alliterative(pool_a: list[str], pool_n: list[str]) -> list[NameCandidate]:
    out = []
    for a, n in itertools.product(pool_a, pool_n):
        if a[0] != n[0]:
            continue
        name = a + n
        if len(name) > 12:
            continue
        out.append(NameCandidate(name, "alliterative", f"{nice(a)} {nice(n)}"))
    return out


def gen_compound(pool_n: list[str], pool_s: list[str]) -> list[NameCandidate]:
    out = []
    for n, s in itertools.product(pool_n, pool_s):
        name = n + s
        if len(name) > 12:
            continue
        out.append(NameCandidate(name, "compound", f"{nice(n)} + {nice(s)}"))
    return out


def gen_suffix(pool_n: list[str], pool_s: list[str]) -> list[NameCandidate]:
    """noun + feminizing suffix (a/ia/elle/ette/ine)."""
    feminine = ["a", "ia", "elle", "ette", "ine", "ara", "essa"]
    out = []
    for n, s in itertools.product(pool_n, feminine):
        name = n + s
        if len(name) > 12:
            continue
        out.append(NameCandidate(name, "feminine suffix", f"{nice(n)} + {s}"))
    return out


def gen_single(pool_a: list[str], pool_n: list[str], pool_s: list[str]) -> list[NameCandidate]:
    out = []
    for w in pool_a + pool_n + pool_s:
        if len(w) < 4 or len(w) > 8:
            continue
        out.append(NameCandidate(w, "single", f"single evocative word: {nice(w)}"))
    return out


# ---------------------------------------------------------------------------
# Quality filters
# ---------------------------------------------------------------------------

BANNED_SUBSTRINGS = [
    # no accidental real-name links or awkward spellings
    "ass", "fuk", "cuck", "dick", "fagg", "nigg", "retard",
    # common words that make handles look accidental
    "shit", "piss", "damn", "hell",
]


def passes_filters(name: str) -> bool:
    if len(name) < 4:
        return False
    if any(b in name for b in BANNED_SUBSTRINGS):
        return False
    # avoid triple repeats (awkward)
    if re.search(r"(.)\1\1", name):
        return False
    return True


def score(name: str) -> int:
    """Heuristic quality score (higher = better)."""
    s = 0
    if len(name) <= 8:
        s += 3
    elif len(name) <= 10:
        s += 1
    # nice sound: consonant-vowel alternation bonus
    if re.search(r"(?:[aeiou][^aeiou]){2,}", name):
        s += 1
    # avoid pure consonant clusters
    if re.search(r"[^aeiou]{4,}", name):
        s -= 2
    return s


CORE_SOCIAL = ("TikTok", "Instagram", "X", "YouTube", "Twitch", "Threads",
               "BlueSky", "Mastodon", "Pinterest", "Tumblr", "Telegram")


def avail_count(c: NameCandidate) -> int:
    """Number of platforms reporting AVAILABLE."""
    return sum(1 for s in c.avail.values() if s == "AVAILABLE")


def core_taken_count(c: NameCandidate) -> int:
    """Number of core social/community platforms where the name is taken."""
    return sum(1 for p, s in c.avail.items() if p in CORE_SOCIAL and s == "TAKEN")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def build_pool(niches: list[str], vibes: list[str], roots: list[str]) -> dict:
    pool = {"adjectives": set(), "nouns": set(), "suffixes": set()}
    for n in niches:
        if n in NICHES:
            for k in ("adjectives", "nouns", "suffixes"):
                pool[k].update(NICHES[n][k])
    for v in vibes:
        if v in VIBES:
            for k in ("adjectives", "nouns", "suffixes"):
                pool[k].update(VIBES[v][k])
    if roots:
        for r in roots:
            pool["nouns"].add(sanitize(r))
    return {k: sorted(v) for k, v in pool.items()}


def generate(pool: dict, styles: list[str], count: int, seed: int | None = None) -> list[NameCandidate]:
    rng = random.Random(seed)
    candidates: list[NameCandidate] = []
    for style in styles:
        if style == "adjective_noun":
            candidates += gen_adjective_noun(pool["adjectives"], pool["nouns"])
        elif style == "alliterative":
            candidates += gen_alliterative(pool["adjectives"], pool["nouns"])
        elif style == "compound":
            candidates += gen_compound(pool["nouns"], pool["suffixes"])
        elif style == "suffix":
            candidates += gen_suffix(pool["nouns"], pool["suffixes"])
        elif style == "single":
            candidates += gen_single(pool["adjectives"], pool["nouns"], pool["suffixes"])

    # filter + score + dedupe
    seen: set[str] = set()
    filtered = []
    for c in candidates:
        if c.name in seen or not passes_filters(c.name):
            continue
        seen.add(c.name)
        c.why += f" | quality {score(c.name):+d}"
        filtered.append(c)

    # sort: best quality first, then shuffle within quality band
    filtered.sort(key=lambda c: score(c.name), reverse=True)
    if seed is not None:
        rng.shuffle(filtered[: max(count * 3, 20)])
    return filtered[:count]


def main():
    parser = argparse.ArgumentParser(
        description="Stage name generator for creator launch",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""examples:
  %(prog)s --niche femdom --vibe dark
  %(prog)s --niche feet --vibe cute --style alliterative --count 20
  %(prog)s --roots rose,candy --style compound
  %(prog)s --all
""",
    )
    parser.add_argument("--niche", default="", help="comma-separated niches: " + ", ".join(NICHES))
    parser.add_argument("--vibe", default="", help="comma-separated vibes: " + ", ".join(VIBES))
    parser.add_argument("--roots", default="", help="comma-separated word roots to include")
    parser.add_argument("--styles", default="adjective_noun,compound,suffix,single",
                        help="comma-separated: adjective_noun,compound,alliterative,suffix,single")
    parser.add_argument("--count", type=int, default=15, help="how many candidates (default 15)")
    parser.add_argument("--seed", type=int, default=None, help="random seed for reproducible output")
    parser.add_argument("--all", action="store_true", help="use every niche and vibe")
    parser.add_argument("--check", action="store_true",
                        help="auto-run the username checker on top candidates")
    parser.add_argument("--thorough", action="store_true",
                        help="with --check: use two-tier (HTTP + Playwright) instead of fast Rust-only")
    parser.add_argument("--verbose", action="store_true",
                        help="with --check: print manual-check lists for all candidates")
    args = parser.parse_args()

    niches = [n.strip().lower() for n in args.niche.split(",") if n.strip()]
    vibes = [v.strip().lower() for v in args.vibe.split(",") if v.strip()]
    roots = [r.strip().lower() for r in args.roots.split(",") if r.strip()]

    if args.all:
        niches, vibes = list(NICHES), list(VIBES)

    if not niches and not vibes and not roots:
        parser.print_help()
        print("\nNo niche/vibe/roots given. Example:\n  python3 namegen.py --niche femdom --vibe dark")
        sys.exit(1)

    styles = [s.strip() for s in args.styles.split(",") if s.strip()]
    pool = build_pool(niches, vibes, roots)
    candidates = generate(pool, styles, args.count, args.seed)

    print("=" * 60)
    print("  STAGE NAME CANDIDATES")
    print(f"  niche={niches or 'any'} vibe={vibes or 'any'} roots={roots or '-'}")
    print("=" * 60)
    print(f"\n{'#':>3}  {'Name':<14} {'Pattern':<16} Why")
    print("-" * 60)

    for i, c in enumerate(candidates, 1):
        print(f"{i:>3}  {c.name:<14} {c.pattern:<16} {c.why}")

    print("\nNext: check availability")
    print("  python3 namegen.py --niche femdom --vibe dark --check            # fast full sweep")
    print("  python3 namegen.py --niche femdom --vibe dark --check --thorough # two-tier (Playwright)")
    print("  ./target/release/username-checker <name> --category domain       # domains only")
    print("  python3 checker.py --tier both <name>           # thorough (Playwright)")
    print("\nRules: must be available on top-3 free platforms, domain available,")
    print("       say-it-out-loud test, no real-name link, not trademarked.")

    if args.check:
        import json
        import subprocess

        # Windows ships username-checker.exe next to namegen.py; Linux uses
        # the cargo release binary. Default: fast Rust-only sweep. Use the
        # two-tier (Playwright) only with --thorough.
        if sys.platform.startswith("win"):
            binary = Path(__file__).parent / "username-checker.exe"
        else:
            binary = Path(__file__).parent / "target" / "release" / "username-checker"

        names = [c.name for c in candidates]
        # Parallel 4: a sweep is the "in a hurry" case; delay-ms still applies
        # between chunks so per-platform rate limits are respected-ish.
        cmd = [str(binary), "--delay-ms", "200", "--parallel", "4", "--json", *names]
        if args.thorough:
            print("\n--- Auto-checking (two-tier: HTTP + Playwright) ---")
            checker_py = Path(__file__).parent / "checker.py"
            subprocess.run([sys.executable, str(checker_py), "--tier", "both",
                            "--http-delay", "300", "--pw-delay", "3000",
                            "--report", f"namegen-check-{names[0]}.csv", *names])
            return
        print(f"\n--- Auto-checking {len(names)} candidates (full sweep) ---")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if result.returncode == 0:
            data = json.loads(result.stdout)
            # data: [{"name": ..., "results": [{platform, status, ...}]}]
            for entry in data:
                c = next((c for c in candidates if c.name == entry["name"]), None)
                if c:
                    c.avail = {r["platform"]: r["status"] for r in entry.get("results", [])}
        else:
            print(f"  checker error: {result.stderr}")

        print(f"\n  {'#':>3}  {'Name':<14} {'Avail':>6} {'Taken (core)':<28} Why")
        print("  " + "-" * 72)
        ranked = sorted(
            candidates,
            key=lambda c: (
                avail_count(c),
                -core_taken_count(c),
                score(c.name),
            ),
            reverse=True,
        )
        for i, c in enumerate(ranked, 1):
            taken_core = [p for p, s in c.avail.items()
                          if s == "TAKEN" and p in ("TikTok", "Instagram", "X", "YouTube",
                                                    "Twitch", "Threads", "BlueSky",
                                                    "Mastodon", "Pinterest", "Tumblr",
                                                    "Telegram")]
            manual = [p for p, s in c.avail.items() if s in ("UNKNOWN", "SKIPPED")]
            print(f"  {i:>3}  {c.name:<14} {avail_count(c):>4}/{len(c.avail):<3} "
                  f"{', '.join(taken_core)[:28]:<28} {c.why}")
            if manual and (i <= 5 or args.verbose):
                print(f"         manual check: {', '.join(manual)}")


if __name__ == "__main__":
    main()
