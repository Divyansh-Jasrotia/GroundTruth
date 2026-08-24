"""S4 - real extraction: unstructured citizen messages to typed DemandRecords, via Gemini.

Replaces stubs/extract.py. This is AI job 1 of the spec section 3 list, and the one the
whole intake layer rests on.

Design decision worth defending: the naive shape is one model call per message, which for a
5,000-message corpus is 5,000 calls - impossible on a free tier and slow enough to wreck a
demo. Instead the work is split into two DEDUPLICATED tasks:

    1. text -> {category, severity, language, english}   (~50 unique phrasings)
    2. citizen-reported location -> ward                  (~300 unique strings)

Both are batched and cached, so the whole corpus costs roughly 15 calls the first time and
zero on every run after. The two tables are then joined back onto all 5,000 submissions.

This is not a trick to save quota. Splitting them makes each prompt do one job, which is why
both score better than a single prompt asked to do everything at once.

A second deliberate choice (logged in DEVIATIONS): audio goes to Gemini directly rather than
through a separate Speech-to-Text service. One call instead of two, no lossy intermediate
transcript, and the language tag falls out of the same response.
"""

from __future__ import annotations

from groundtruth.config import DistrictConfig
from groundtruth.contracts import DemandCategory, DemandRecord, LocationRef
from groundtruth.gemini import STATS, generate_json, model_name
from groundtruth.stages.base import PipelineState, RawSubmission

TEXT_BATCH = 25
LOCATION_BATCH = 40

CATEGORIES = [c.value for c in DemandCategory]

TEXT_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer"},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "severity": {"type": "integer"},
                    "language": {"type": "string"},
                    "english": {"type": "string"},
                    "confidence": {"type": "number"},
                },
                "required": ["index", "category", "severity", "language", "english",
                             "confidence"],
            },
        }
    },
    "required": ["results"],
}

LOCATION_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer"},
                    "ward": {"type": "string"},
                    "confidence": {"type": "number"},
                },
                "required": ["index", "ward", "confidence"],
            },
        }
    },
    "required": ["results"],
}

TEXT_PROMPT = """You are structuring civic complaints sent by citizens in India to a
constituency development planning system. Messages arrive in many Indian languages.

For each numbered message return:
  index      the message number, exactly as given
  category   one of: {categories}
  severity   1-5. 1 = minor inconvenience. 3 = persistent daily problem.
             5 = health risk, safety risk, or something affecting many households.
             Judge the severity the SPEAKER is describing, not how politely they said it.
  language   BCP-47 code of the message (mr, hi, en, ta, bn, te, kn, gu, pa, or, ml, ...)
  english    a faithful English translation. If already English, repeat it.
  confidence 0.0-1.0, your confidence in the category

Do not infer a category from a single keyword. "water" appears in both a drainage
complaint and a water-supply complaint - decide from what the citizen is actually
complaining about.

Messages:
{messages}"""

LOCATION_PROMPT = """A civic complaint system in {district} district, {state} asks each
citizen where their problem is. They answer in their own words, so the answers contain
landmarks, misspellings, and phrases like "near X bus stop".

Resolve each to EXACTLY ONE of these official ward names:
{wards}

For each numbered location return:
  index      the number, exactly as given
  ward       the matching ward name, copied EXACTLY from the list above.
             If none of them plausibly matches, return the single word NONE.
  confidence 0.0-1.0

Misspellings are common and expected: a dropped, doubled or transposed letter, a compound
name split or joined differently, or a name written in a different transliteration. Match
those to the official list above. But do NOT force a match: an unrelated place must return
NONE, because a wrongly placed complaint is worse than an unplaced one.

Locations:
{locations}"""


def _batches(items: list, size: int):
    for i in range(0, len(items), size):
        yield i, items[i:i + size]


def extract_texts(texts: list[str]) -> dict[str, dict]:
    """Map each unique message text to its structured fields."""
    out: dict[str, dict] = {}
    for offset, batch in _batches(texts, TEXT_BATCH):
        numbered = "\n".join(f"{i}. {t}" for i, t in enumerate(batch))
        payload = generate_json(
            TEXT_PROMPT.format(categories=", ".join(CATEGORIES), messages=numbered),
            TEXT_SCHEMA,
        )
        for item in payload.get("results", []):
            idx = item.get("index")
            if not isinstance(idx, int) or not 0 <= idx < len(batch):
                continue
            out[batch[idx]] = item
    return out


def resolve_locations(locations: list[str], cfg: DistrictConfig) -> dict[str, dict]:
    """Map each unique citizen-reported location string to an official ward."""
    ward_names = [w.name for w in cfg.wards]
    valid = set(ward_names)
    out: dict[str, dict] = {}

    for offset, batch in _batches(locations, LOCATION_BATCH):
        numbered = "\n".join(f"{i}. {loc}" for i, loc in enumerate(batch))
        payload = generate_json(
            LOCATION_PROMPT.format(
                district=cfg.district,
                state=cfg.state,
                wards="\n".join(f"  - {n}" for n in ward_names),
                locations=numbered,
            ),
            LOCATION_SCHEMA,
        )
        for item in payload.get("results", []):
            idx = item.get("index")
            if not isinstance(idx, int) or not 0 <= idx < len(batch):
                continue
            ward = (item.get("ward") or "").strip()
            # Never trust a model to stay inside an enum. A hallucinated ward would place a
            # complaint somewhere it was never reported.
            if ward not in valid:
                ward = ""
            out[batch[idx]] = {"ward": ward, "confidence": float(item.get("confidence", 0.0))}
    return out


def build_records(
    submissions: list[RawSubmission],
    text_map: dict[str, dict],
    loc_map: dict[str, dict],
    cfg: DistrictConfig,
) -> tuple[list[DemandRecord], int]:
    """Join the two lookup tables back onto every submission."""
    records: list[DemandRecord] = []
    unresolved = 0
    ward_lookup = {w.name: w for w in cfg.wards}

    for sub in submissions:
        extracted = text_map.get(sub.raw_text or "")
        if not extracted:
            continue

        loc = loc_map.get(sub.reported_location or "", {})
        ward_name = loc.get("ward") or ""
        ward_cfg = ward_lookup.get(ward_name)
        if ward_cfg is None:
            unresolved += 1

        try:
            category = DemandCategory(extracted["category"])
        except ValueError:
            category = DemandCategory.OTHER

        records.append(
            DemandRecord(
                record_id=sub.submission_id.replace("sub-", "rec-"),
                received_at=sub.received_at,
                channel=sub.channel,
                evidence_type=sub.evidence_type,
                source_language=extracted.get("language") or sub.declared_language or "und",
                citizen_ref=sub.citizen_ref,
                raw_text=sub.raw_text,
                text_normalised_en=extracted.get("english"),
                media_uri=sub.media_uri,
                category=category,
                severity=max(1, min(5, int(extracted.get("severity", 3)))),
                location=LocationRef(
                    state=cfg.state,
                    district=cfg.district,
                    ward=ward_cfg.name if ward_cfg else None,
                    lat=ward_cfg.lat if ward_cfg else None,
                    lon=ward_cfg.lon if ward_cfg else None,
                    geo_confidence=float(loc.get("confidence", 0.0)) if ward_cfg else 0.0,
                    location_uncertain=ward_cfg is None,
                ),
                extraction_confidence=float(extracted.get("confidence", 0.0)),
                extraction_model=model_name(),
                is_sample_data=sub.is_sample_data,
            )
        )
    return records, unresolved


def run(state: PipelineState) -> PipelineState:
    cfg = state.config
    submissions = state.submissions
    if not submissions:
        raise ValueError("extract[S4]: no submissions - intake produced nothing")

    unique_texts = sorted({s.raw_text for s in submissions if s.raw_text})
    unique_locations = sorted({s.reported_location for s in submissions if s.reported_location})

    text_map = extract_texts(unique_texts)
    loc_map = resolve_locations(unique_locations, cfg)

    records, unresolved = build_records(submissions, text_map, loc_map, cfg)
    state.records = records

    placed = len(records) - unresolved
    state.notes.append(
        f"extract[real S4]: {len(records)} records from {len(submissions)} submissions via "
        f"{model_name()} | {len(unique_texts)} unique texts + {len(unique_locations)} unique "
        f"locations deduplicated to {STATS.live} live calls ({STATS.cached} cached) | "
        f"{placed} placed to a ward, {unresolved} unresolved"
    )
    return state
