"""S0 exit criterion: prove the free-stack credentials actually work.

    python scripts/check_access.py

FREE SERVICES ONLY. Nothing checked here needs a billing account or a payment method.
The paid services this replaces (BigQuery, Cloud Run, Maps Platform, Maps Geocoding) are
logged in DEVIATIONS.md.

Deliberately dependency-light - stdlib urllib only - so it runs before
`pip install -r requirements.txt` finishes and tells you which account is the broken one.

PASS / FAIL / SKIP. SKIP means "not configured yet", which is the expected state for a
service a side plan has not reached.
"""

from __future__ import annotations

import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TIMEOUT = 20

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"

# Nominatim's usage policy requires a genuine identifying User-Agent, not a default one.
USER_AGENT = "GroundTruth/0.1 (civic budget prototype; contact via repo)"


def load_env() -> dict[str, str]:
    """Minimal .env parser. Avoids a python-dotenv dependency for one file."""
    env: dict[str, str] = {}
    path = REPO / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            env[key.strip()] = value.strip().strip('"').strip("'")
    for key, value in os.environ.items():
        env.setdefault(key, value)
    return env


def http_get(url: str, headers: dict[str, str] | None = None) -> tuple[int, str]:
    ctx = ssl.create_default_context()
    hdrs = {"User-Agent": USER_AGENT}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


# ---------------------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------------------

def check_env_file(env: dict[str, str]) -> tuple[str, str]:
    if not (REPO / ".env").exists():
        return SKIP, "no .env yet - copy .env.example to .env and add GEMINI_API_KEY"
    gitignore = (REPO / ".gitignore").read_text(encoding="utf-8")
    if "\n.env\n" not in "\n" + gitignore:
        return FAIL, "SECURITY: .env exists but .gitignore does not ignore it"
    return PASS, ".env present and gitignored"


def check_gemini(env: dict[str, str]) -> tuple[str, str]:
    """The one credential the prototype genuinely needs. Free, no card, no GCP project."""
    key = env.get("GEMINI_API_KEY")
    if not key:
        return SKIP, "GEMINI_API_KEY not set - get one free at aistudio.google.com"
    status, body = http_get(
        "https://generativelanguage.googleapis.com/v1beta/models?key="
        + urllib.parse.quote(key)
    )
    if status == 400:
        return FAIL, "key rejected (400) - check for stray whitespace or a truncated paste"
    if status == 403:
        return FAIL, "key forbidden (403) - the Generative Language API may not be enabled"
    if status != 200:
        return FAIL, f"HTTP {status}: {body[:140]}"
    try:
        models = json.loads(body).get("models", [])
    except json.JSONDecodeError:
        return FAIL, "unexpected response shape from the models endpoint"

    names = [m.get("name", "").split("/")[-1] for m in models]
    # S4 needs text+audio, S9 needs vision. Both are the same multimodal family.
    multimodal = [n for n in names if "gemini" in n and "embedding" not in n]
    if not multimodal:
        return FAIL, f"key works but no gemini models visible ({len(names)} total)"
    return PASS, f"{len(multimodal)} gemini models reachable (S4 extraction, S9 vision)"


def check_nominatim(env: dict[str, str]) -> tuple[str, str]:
    """Free OSM geocoder. Replaces Maps Geocoding for S5 - no key, no billing."""
    query = urllib.parse.urlencode(
        {"q": "Kasba Peth, Pune, Maharashtra, India", "format": "json", "limit": 1}
    )
    status, body = http_get(f"https://nominatim.openstreetmap.org/search?{query}")
    if status == 403:
        return FAIL, "blocked (403) - User-Agent is likely rejected by the usage policy"
    if status == 429:
        return FAIL, "rate limited (429) - back off, cache results to disk"
    if status != 200:
        return FAIL, f"HTTP {status}: {body[:140]}"
    try:
        results = json.loads(body)
    except json.JSONDecodeError:
        return FAIL, "unexpected response shape"
    if not results:
        return FAIL, "reachable but returned no result for a known place"
    hit = results[0]
    return PASS, f"geocoded Kasba Peth to {float(hit['lat']):.4f},{float(hit['lon']):.4f}"


def check_gemini_free_tier_note(env: dict[str, str]) -> tuple[str, str]:
    """Not a live check - a standing reminder about the design constraint."""
    if not env.get("GEMINI_API_KEY"):
        return SKIP, "n/a until a key exists"
    return PASS, (
        "free tier is rate limited - the pipeline caches results and only "
        "/api/extract calls Gemini live (see DEVIATIONS)"
    )


def check_huggingface(env: dict[str, str]) -> tuple[str, str]:
    """Deploy target for S11. A token is only needed to push, not to browse."""
    token = env.get("HF_TOKEN")
    if not token:
        return SKIP, "HF_TOKEN not set - only needed at S11 deploy, free account at huggingface.co"
    status, body = http_get(
        "https://huggingface.co/api/whoami-v2",
        headers={"Authorization": f"Bearer {token}"},
    )
    if status == 401:
        return FAIL, "token rejected (401)"
    if status != 200:
        return FAIL, f"HTTP {status}: {body[:140]}"
    who = json.loads(body)
    return PASS, f"authenticated as {who.get('name', 'unknown')}"


def check_spine_runs_without_any_key(env: dict[str, str]) -> tuple[str, str]:
    """The property that makes this prototype safe: no credential can break the demo."""
    try:
        from groundtruth.run import run_pipeline
    except ImportError as exc:
        return SKIP, f"package not installed yet ({exc.name}) - run: pip install -e ."
    try:
        state = run_pipeline("configs/demo.yaml", force_stub=True)
    except Exception as exc:
        return FAIL, f"{type(exc).__name__}: {str(exc)[:140]}"
    if not state.recommendations:
        return FAIL, "pipeline ran but produced no recommendations"
    return PASS, f"{len(state.recommendations)} recommendations with zero credentials"


CHECKS = [
    (".env file", check_env_file),
    ("Gemini API (free)", check_gemini),
    ("Gemini rate limits", check_gemini_free_tier_note),
    ("Nominatim geocoder", check_nominatim),
    ("Hugging Face", check_huggingface),
    ("Spine (no creds)", check_spine_runs_without_any_key),
]

# Services deliberately NOT checked, because they need a billing account.
SKIPPED_BY_DESIGN = [
    ("BigQuery", "replaced by DuckDB (S7)"),
    ("Cloud Run", "replaced by Hugging Face Spaces (S11)"),
    ("Maps Platform", "replaced by Leaflet + OpenStreetMap (S10)"),
    ("Maps Geocoding", "replaced by Nominatim (S5)"),
    ("Vertex AI", "replaced by deterministic ranking (S8)"),
    ("Earth Engine", "deferred to S16; register now for September"),
]


def main() -> int:
    env = load_env()
    print()
    print("  S0 - access check (free services only, no billing)")
    print("  " + "-" * 74)

    results = []
    for label, fn in CHECKS:
        try:
            status, detail = fn(env)
        except Exception as exc:  # a broken check must not hide the others
            status, detail = FAIL, f"check raised {type(exc).__name__}: {exc}"
        results.append((label, status, detail))
        print(f"  [{status}]  {label:<20} {detail}")

    print()
    print("  Not checked - needs billing, substituted per DEVIATIONS.md:")
    for label, why in SKIPPED_BY_DESIGN:
        print(f"          {label:<20} {why}")

    failed = [r for r in results if r[1] == FAIL]
    skipped = [r for r in results if r[1] == SKIP]
    passed = [r for r in results if r[1] == PASS]

    print("  " + "-" * 74)
    print(f"  {len(passed)} pass, {len(failed)} fail, {len(skipped)} not configured yet")
    if failed:
        print()
        print("  FAILURES - configured but broken, fix before relying on them:")
        for label, _s, detail in failed:
            print(f"    - {label}: {detail}")
    print()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
