"""S3 - synthetic demand corpus generator.

Spec section 11 is blunt about why this exists: "No open API gives real citizen grievance
text at scale." So the corpus is synthetic, it is labelled synthetic everywhere it surfaces,
and its shape is driven by a distribution whose provenance the config is REQUIRED to state.

Two properties make it more than fake data:

1. **It is seeded.** Same config, same corpus, every run. Tests can assert distributions.
2. **It is self-labelling.** The generator picks the category, language and severity before
   it picks the words, so it knows the truth for every message it emits. That makes the
   corpus double as S4's labelled golden set at no extra cost - which is the only honest way
   to measure extraction accuracy without hand-labelling hundreds of messages.

Realism choices that are defensible rather than decorative:
  - complaints are seasonal: drainage peaks in the monsoon, water supply in summer
  - citizens repeat: fewer distinct people than messages, which is what creates the
    persistence signal the ranking uses
  - message volume per ward is proportional to population, not uniform
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from groundtruth.config import DistrictConfig, WardConfig
from groundtruth.contracts import (
    Channel,
    DemandCategory,
    DemandRecord,
    EvidenceType,
    LocationRef,
    hash_citizen_ref,
)
from groundtruth.phrasebank import Phrase, phrases_for
from groundtruth.stages.base import RawSubmission

# Months are 1-12. Weights are relative, not probabilities.
# Monsoon in most of India is June-September; the summer water crunch is March-May.
FLAT = [1.0] * 12
SEASONALITY: dict[DemandCategory, list[float]] = {
    DemandCategory.DRAINAGE: [0.3, 0.3, 0.4, 0.5, 0.8, 3.0, 4.0, 3.5, 2.5, 0.8, 0.4, 0.3],
    DemandCategory.WATER_SUPPLY: [0.8, 1.0, 2.0, 3.0, 3.5, 1.5, 0.6, 0.6, 0.7, 0.9, 0.9, 0.8],
    DemandCategory.ROAD: [0.8, 0.8, 0.8, 0.8, 0.9, 1.5, 2.0, 1.8, 1.4, 0.9, 0.8, 0.8],
}

CHANNEL_WEIGHTS: list[tuple[Channel, float]] = [
    (Channel.WHATSAPP, 0.70),
    (Channel.WEB, 0.18),
    (Channel.IVR, 0.12),
]

# Voice matters: it is the accessibility argument in spec section 7 and the thing S4's
# multimodal extraction is actually for.
EVIDENCE_WEIGHTS: list[tuple[EvidenceType, float]] = [
    (EvidenceType.TEXT, 0.55),
    (EvidenceType.VOICE, 0.35),
    (EvidenceType.PHOTO, 0.10),
]

# How many messages one person sends, on average. Above 1.0 so persistence exists at all.
MESSAGES_PER_CITIZEN = 2.4

# How a citizen actually names their location. Real intake never arrives pre-normalised, so
# the corpus must not either - otherwise S4's location resolution is a dictionary lookup and
# the extraction accuracy number is meaningless.
LOCATION_NOISE = [
    ("{ward}", 0.34),                    # exact ward name
    ("{ward} area", 0.12),
    ("near {ward} bus stop", 0.10),
    ("{ward} main road", 0.09),
    ("behind {ward} market", 0.07),
    ("{typo}", 0.13),                    # misspelt
    ("{ward}, {district}", 0.08),
    ("{ward} ward no {n}", 0.07),
]


def _typo(rng: random.Random, name: str) -> str:
    """One plausible transcription slip - a dropped, doubled or swapped letter."""
    if len(name) < 4:
        return name
    i = rng.randrange(1, len(name) - 1)
    mode = rng.choice(("drop", "double", "swap"))
    if mode == "drop":
        return name[:i] + name[i + 1:]
    if mode == "double":
        return name[:i] + name[i] + name[i:]
    return name[:i] + name[i + 1] + name[i] + name[i + 2:]


def _reported_location(rng: random.Random, ward: str, district: str) -> str:
    template = rng.choices(
        [t for t, _ in LOCATION_NOISE], weights=[w for _, w in LOCATION_NOISE], k=1
    )[0]
    return template.format(
        ward=ward, district=district, typo=_typo(rng, ward), n=rng.randint(1, 40)
    )

WINDOW_MONTHS = 18


@dataclass
class CorpusBundle:
    """Submissions plus the ground truth the generator used to produce them."""

    submissions: list[RawSubmission] = field(default_factory=list)
    truth: dict[str, DemandRecord] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.submissions)


def _weighted_choice(rng: random.Random, options: list[tuple], weights: list[float]):
    return rng.choices(options, weights=weights, k=1)[0]


def _pick_month(rng: random.Random, category: DemandCategory) -> int:
    weights = SEASONALITY.get(category, FLAT)
    return rng.choices(range(1, 13), weights=weights, k=1)[0]


def _timestamp(rng: random.Random, category: DemandCategory, now: datetime) -> datetime:
    """A date in the trailing window whose month respects the category's seasonality."""
    target_month = _pick_month(rng, category)
    # Walk back through the window and collect months matching the seasonal draw.
    candidates = []
    for months_back in range(WINDOW_MONTHS):
        total = (now.year * 12 + now.month - 1) - months_back
        year, month = divmod(total, 12)
        month += 1
        if month == target_month:
            candidates.append((year, month))
    if not candidates:
        candidates = [(now.year, now.month)]
    year, month = rng.choice(candidates)
    day = rng.randint(1, 28)
    return datetime(year, month, day, rng.randint(6, 22), rng.randint(0, 59))


def _severity(rng: random.Random, phrase: Phrase) -> int:
    jitter = rng.choice([-1, 0, 0, 0, 1])
    return max(1, min(5, phrase.severity + jitter))


def generate_corpus(cfg: DistrictConfig, now: datetime | None = None) -> CorpusBundle:
    """Generate the district's synthetic demand corpus. Deterministic for a given seed."""
    if cfg.corpus is None:
        raise ValueError(
            f"district config {cfg.district_id!r} has no `corpus:` section - "
            "S3 needs size, seed, distribution_source and the two distributions"
        )
    if not cfg.wards:
        raise ValueError(
            f"district config {cfg.district_id!r} has no `wards:` - "
            "message volume is allocated proportional to ward population"
        )

    corpus_cfg = cfg.corpus
    rng = random.Random(corpus_cfg.seed)
    now = now or datetime(2026, 8, 21, 12, 0)

    wards: list[WardConfig] = cfg.wards
    ward_weights = [float(w.population) for w in wards]

    categories = [DemandCategory(c) for c in corpus_cfg.category_distribution]
    category_weights = list(corpus_cfg.category_distribution.values())

    languages = list(corpus_cfg.language_distribution)
    language_weights = list(corpus_cfg.language_distribution.values())

    n_citizens = max(1, int(corpus_cfg.size / MESSAGES_PER_CITIZEN))
    bundle = CorpusBundle()

    for i in range(corpus_cfg.size):
        ward = rng.choices(wards, weights=ward_weights, k=1)[0]
        category = rng.choices(categories, weights=category_weights, k=1)[0]
        language = rng.choices(languages, weights=language_weights, k=1)[0]

        phrase = rng.choice(phrases_for(language, category))
        severity = _severity(rng, phrase)
        received_at = _timestamp(rng, category, now)

        channel = _weighted_choice(
            rng, [c for c, _ in CHANNEL_WEIGHTS], [w for _, w in CHANNEL_WEIGHTS]
        )
        evidence = _weighted_choice(
            rng, [e for e, _ in EVIDENCE_WEIGHTS], [w for _, w in EVIDENCE_WEIGHTS]
        )
        # An IVR call is a voice call by definition; the corpus must not contradict itself.
        if channel is Channel.IVR:
            evidence = EvidenceType.VOICE

        citizen_ref = hash_citizen_ref(
            f"sample-citizen-{rng.randrange(n_citizens)}", cfg.citizen_ref_salt
        )

        submission_id = f"sub-{cfg.district_id}-{i:06d}"
        location = LocationRef(
            state=cfg.state,
            district=cfg.district,
            ward=ward.name,
            lat=ward.lat,
            lon=ward.lon,
            geo_confidence=1.0,       # the generator knows exactly where it put this
            location_uncertain=False,
        )

        bundle.submissions.append(
            RawSubmission(
                submission_id=submission_id,
                received_at=received_at,
                channel=channel,
                evidence_type=evidence,
                citizen_ref=citizen_ref,
                raw_text=phrase.text,
                declared_language=language,
                reported_location=_reported_location(rng, ward.name, cfg.district),
                is_sample_data=True,
            )
        )

        # Ground truth: what S4 should recover from that message. Note raw_text is carried
        # so the golden-set comparison can show the input beside the expected output.
        bundle.truth[submission_id] = DemandRecord(
            record_id=submission_id.replace("sub-", "rec-"),
            received_at=received_at,
            channel=channel,
            evidence_type=evidence,
            source_language=language,
            citizen_ref=citizen_ref,
            raw_text=phrase.text,
            text_normalised_en=phrase.gloss,
            category=category,
            severity=severity,
            location=location,
            extraction_confidence=1.0,
            extraction_model="ground-truth/synthetic",
            is_sample_data=True,
        )

    return bundle


def summarise(bundle: CorpusBundle) -> dict[str, dict[str, int]]:
    """Counts by category, language, ward and channel. Used by the S3 demo and tests."""
    out: dict[str, dict[str, int]] = {
        "category": {}, "language": {}, "ward": {}, "channel": {}, "evidence_type": {},
    }
    for rec in bundle.truth.values():
        out["category"][rec.category.value] = out["category"].get(rec.category.value, 0) + 1
        out["language"][rec.source_language] = out["language"].get(rec.source_language, 0) + 1
        ward = rec.location.ward or "?"
        out["ward"][ward] = out["ward"].get(ward, 0) + 1
        out["channel"][rec.channel.value] = out["channel"].get(rec.channel.value, 0) + 1
        ev = rec.evidence_type.value
        out["evidence_type"][ev] = out["evidence_type"].get(ev, 0) + 1
    return out
