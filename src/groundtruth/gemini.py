"""Thin Gemini client.

Deliberately stdlib-only (urllib, no SDK). Three reasons: the prototype must install in
seconds on a Hugging Face Space, the REST surface for structured output is small enough that
a wrapper is clearer than a dependency, and it keeps the failure modes ours.

Two properties that matter more than they look:

  1. **Disk cache, keyed by (model, prompt, schema).** The free tier is rate limited, and a
     demo that re-bills the API on every run is a demo that eventually fails on stage. Cached
     calls are also what make the pipeline reproducible - the same corpus produces the same
     extraction every time.

  2. **Batching.** The synthetic corpus is 5,000 messages drawn from ~50 distinct phrasings.
     Sending them one at a time would be thousands of calls; batching 25 per request and
     caching by content collapses that to a handful.

Nothing here raises on a missing key at import time - S4 must be able to fall back to its
stub so the Spine keeps running (CLAUDE.md).
"""

from __future__ import annotations

import hashlib
import json
import os
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent.parent
CACHE_DIR = REPO / "data" / "cache" / "gemini"

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"

# Flash is the right default: extraction and classification are easy tasks, and the free tier
# is far more generous with flash than pro. Override with GEMINI_MODEL in .env.
DEFAULT_MODEL = "gemini-3.7-flash"

# Free-tier models return 503 UNAVAILABLE ("high demand") often enough that retrying one
# model is not enough - during a spike it stays unavailable for minutes. Falling back to a
# sibling model is far more likely to succeed than waiting, and for extraction and
# classification the quality difference is immaterial.
#
# The demo cannot afford to be hostage to one model's load. Which model actually answered is
# recorded on every DemandRecord, so the fallback is visible rather than silent.
# The LITE models are last on purpose rather than absent: they carry their own quota, so when
# the standard flash models are all returning 429 the lite tier is often still answering. For
# extraction and classification the quality difference is immaterial, and which model answered
# is recorded on every record.
#
# `gemini-2.5-flash` was REMOVED after a real failure. It is still listed by the models
# endpoint but returns 404 "no longer available to new users" on generateContent, so it was a
# dead rung in the ladder: a run that fell that far wasted a request and then reported a
# confusing 404 instead of the 429 that was the real cause.
FALLBACK_MODELS = [
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-flash-latest",
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
]

# Transient: this model is busy right now. Worth retrying, then worth switching.
OVERLOAD_CODES = (429, 500, 503)
# Permanent for this model, not for the request: "not available to you". Switch immediately -
# retrying with backoff just burns wall-clock waiting for an answer that cannot change.
UNAVAILABLE_CODES = (404,)

TIMEOUT = 120
MAX_RETRIES = 4
RETRY_BACKOFF = 4.0     # seconds, multiplied by attempt number
PACING_SECONDS = 1.0    # gap between live calls, to stay under free-tier RPM


class GeminiError(RuntimeError):
    pass


class GeminiKeyMissing(GeminiError):
    pass


def load_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        return key.strip()
    env_file = REPO / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("GEMINI_API_KEY="):
                value = line.partition("=")[2].strip().strip('"').strip("'")
                if value:
                    return value
    raise GeminiKeyMissing(
        "GEMINI_API_KEY not set. Get a free key (no card) at https://aistudio.google.com "
        "and put it in .env"
    )


def model_name() -> str:
    return os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)


def _cache_key(model: str, payload: dict[str, Any]) -> str:
    blob = json.dumps({"model": model, "payload": payload}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:40]


def _cache_read(key: str) -> dict[str, Any] | None:
    path = CACHE_DIR / f"{key}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _cache_write(key: str, value: dict[str, Any]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (CACHE_DIR / f"{key}.json").write_text(
        json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
    )


class CallStats:
    """How many calls actually hit the network. Surfaces in the pipeline notes."""

    def __init__(self) -> None:
        self.live = 0
        self.cached = 0
        self.retries = 0
        self.model_switches = 0
        self.models_used: set[str] = set()

    def __repr__(self) -> str:
        used = ", ".join(sorted(self.models_used)) or "none"
        return (
            f"{self.live} live, {self.cached} cached, {self.retries} retries, "
            f"{self.model_switches} model switches [{used}]"
        )


STATS = CallStats()

# Once the daily quota is spent, EVERY further call in this process is futile - and each one
# costs 6 models x 4 retries x backoff, which is minutes of wall clock per call to learn
# nothing. A run with 15 calls left spends the better part of an hour discovering the same
# fact fifteen times. The breaker turns that into one honest failure.
#
# Deliberately NOT reset on its own: quota resets on Google's schedule, not on a timer we can
# guess at, and a breaker that reopens optimistically just re-enters the grind. Restart the
# process (or call reset_quota_breaker()) once the quota is back.
_QUOTA_EXHAUSTED = False


def quota_exhausted() -> bool:
    return _QUOTA_EXHAUSTED


def reset_quota_breaker() -> None:
    """Clear the breaker - for tests, and for a long-lived process after a quota reset."""
    global _QUOTA_EXHAUSTED
    _QUOTA_EXHAUSTED = False


def _post(url: str, body: dict[str, Any]) -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(
        req, timeout=TIMEOUT, context=ssl.create_default_context()
    ) as resp:
        return json.loads(resp.read().decode("utf-8"))


def generate_json(
    prompt: str,
    schema: dict[str, Any],
    *,
    model: str | None = None,
    inline_data: list[tuple[str, bytes]] | None = None,
    temperature: float = 0.0,
    use_cache: bool = True,
) -> Any:
    """Call Gemini and return parsed JSON matching `schema`.

    `inline_data` carries (mime_type, raw_bytes) parts - audio for voice notes (S4) or
    images for change detection (S9). The same code path serves both, which is the whole
    argument for using multimodal Gemini instead of a separate speech-to-text service.

    temperature=0.0 by default: extraction is a parsing task, not a creative one, and a
    reproducible demo is worth more than variety.
    """
    import base64

    global _QUOTA_EXHAUSTED     # declared here: Python requires it before any use below

    mdl = model or model_name()
    parts: list[dict[str, Any]] = [{"text": prompt}]
    for mime, blob in inline_data or []:
        parts.append(
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(blob).decode()}}
        )

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
            "responseSchema": schema,
        },
    }

    key = _cache_key(mdl, payload)
    if use_cache:
        hit = _cache_read(key)
        if hit is not None:
            STATS.cached += 1
            STATS.models_used.add(hit.get("model", mdl))
            return hit["parsed"]

    api_key = load_api_key()

    if _QUOTA_EXHAUSTED:
        raise GeminiError(
            "FREE-TIER QUOTA EXHAUSTED earlier in this run; not retrying. This is a daily "
            "limit, not a bug. Cached results are unaffected - a demo served from "
            "data/cache/gemini still works. Restart the process after the quota resets."
        )

    # Try the requested model first, then siblings. A 503 "high demand" can persist for
    # minutes, so switching model beats waiting.
    candidates = [mdl] + [m for m in FALLBACK_MODELS if m != mdl]

    raw: dict[str, Any] | None = None
    used_model = mdl
    last_error: Exception | None = None
    quota_hits = 0

    for candidate in candidates:
        url = f"{API_ROOT}/{candidate}:generateContent?key={api_key}"
        overloaded = False

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                if STATS.live:
                    time.sleep(PACING_SECONDS)
                raw = _post(url, payload)
                STATS.live += 1
                used_model = candidate
                break
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")[:300]
                last_error = GeminiError(f"HTTP {exc.code} from {candidate}: {body}")
                if exc.code in UNAVAILABLE_CODES:
                    # This model will never answer us. Do not retry it four times first.
                    overloaded = True
                    break
                if exc.code in OVERLOAD_CODES:
                    if exc.code == 429:
                        quota_hits += 1
                    if attempt < MAX_RETRIES:
                        STATS.retries += 1
                        time.sleep(RETRY_BACKOFF * attempt)
                        continue
                    overloaded = True   # this model is saturated; try the next one
                    break
                # 4xx that is not rate limiting means our request is wrong. Fail fast -
                # trying another model would just produce the same bad request.
                raise last_error from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = GeminiError(f"network failure calling {candidate}: {exc}")
                if attempt < MAX_RETRIES:
                    STATS.retries += 1
                    time.sleep(RETRY_BACKOFF * attempt)
                    continue
                overloaded = True
                break

        if raw is not None:
            break
        if not overloaded:
            break
        STATS.model_switches += 1

    if raw is None:
        if quota_hits:
            # Every candidate model refused on quota. Trip the breaker so the rest of the run
            # fails in milliseconds instead of grinding through the same ladder again.
            _QUOTA_EXHAUSTED = True
            # Distinguish "the free tier is spent for today" from "something is broken".
            # They need completely different responses from whoever is reading the log, and
            # the raw last_error - often a 404 from the final rung - actively misleads.
            raise GeminiError(
                "FREE-TIER QUOTA EXHAUSTED: every model returned 429. This is a daily limit, "
                "not a bug - it resets on Google's schedule. Cached results still work, so a "
                "demo running from data/cache is unaffected. Last error: "
                f"{last_error}"
            )
        raise GeminiError(
            f"every model was unavailable ({', '.join(candidates)}). Last error: {last_error}"
        )
    mdl = used_model

    try:
        candidate = raw["candidates"][0]
        text = "".join(p.get("text", "") for p in candidate["content"]["parts"])
    except (KeyError, IndexError) as exc:
        finish = (raw.get("candidates") or [{}])[0].get("finishReason")
        raise GeminiError(
            f"unexpected response shape from {mdl} (finishReason={finish}): "
            f"{json.dumps(raw)[:300]}"
        ) from exc

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GeminiError(f"{mdl} returned non-JSON despite responseSchema: {text[:300]}") from exc

    STATS.models_used.add(mdl)
    if use_cache:
        _cache_write(key, {"model": mdl, "parsed": parsed})
    return parsed


def cache_size() -> int:
    return len(list(CACHE_DIR.glob("*.json"))) if CACHE_DIR.exists() else 0
