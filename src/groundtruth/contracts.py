"""Typed contracts for GroundTruth.

These are the interfaces between side plans. Changing one is a DEVIATIONS-worthy event.

`DemandRecord` is the Digital Public Good asset (spec section 6): the open schema another
state can adopt to publish or ingest citizen demand. It is designed as a public standard,
not an internal type.

Privacy by design (spec section 6):
  - citizen identifiers are hashed at intake and never stored raw
  - public output is generalised to ward level; coordinates are stripped
  - `public_view()` on each model is the ONLY thing a public endpoint may serialise
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator

SCHEMA_VERSION = "0.1.0"


# --------------------------------------------------------------------------------------
# Enumerations
# --------------------------------------------------------------------------------------

class Channel(str, Enum):
    WHATSAPP = "whatsapp"
    IVR = "ivr"
    WEB = "web"
    PHOTO_UPLOAD = "photo_upload"


class EvidenceType(str, Enum):
    TEXT = "text"
    VOICE = "voice"
    PHOTO = "photo"


class DemandCategory(str, Enum):
    DRAINAGE = "drainage"
    ROAD = "road"
    WATER_SUPPLY = "water_supply"
    SANITATION = "sanitation"
    STREET_LIGHTING = "street_lighting"
    HEALTH = "health"
    EDUCATION = "education"
    ELECTRICITY = "electricity"
    PUBLIC_TRANSPORT = "public_transport"
    OTHER = "other"


class DeliveryStatus(str, Enum):
    """Outcome of the delivery-evidence layer (spec section 4).

    The distinction that IS the product: a ward whose problem persists AFTER money was
    sanctioned is not "already covered". It is funded-but-undelivered, and it rises.
    """

    NO_PRIOR_SANCTION = "no_prior_sanction"
    DELIVERED_RESOLVED = "delivered_resolved"
    DELIVERED_PERSISTS = "delivered_persists"
    NOT_VISIBLE_PERSISTS = "not_visible_persists"
    UNKNOWN = "unknown"


# --------------------------------------------------------------------------------------
# Scoring constants - the thesis, as data
# --------------------------------------------------------------------------------------
#
# Spec section 1: the platform "refuses to recommend building something that was already paid
# for and never delivered". Spec section 4: "delivery_gap (funded but undelivered -> boost,
# not suppress)". These constants are the executable form of that claim, and
# tests/test_ranking_properties.py asserts the ordering holds.
#
# They live in contracts, not in the ranker, because the ordering is a SPEC commitment. The
# ranker may only implement it.

DELIVERY_MULTIPLIER: dict[DeliveryStatus, float] = {
    DeliveryStatus.NO_PRIOR_SANCTION: 1.0,
    DeliveryStatus.DELIVERED_RESOLVED: 0.2,    # genuinely covered -> suppress
    DeliveryStatus.DELIVERED_PERSISTS: 1.6,    # built, still broken -> quality/design failure
    DeliveryStatus.NOT_VISIBLE_PERSISTS: 2.5,  # FUNDED BUT UNDELIVERED -> boost
    DeliveryStatus.UNKNOWN: 1.0,               # absence of evidence changes nothing
}

DELIVERY_LABEL: dict[DeliveryStatus, str] = {
    DeliveryStatus.NO_PRIOR_SANCTION: "No prior sanction",
    DeliveryStatus.DELIVERED_RESOLVED: "Delivered",
    DeliveryStatus.DELIVERED_PERSISTS: "Delivered, problem persists",
    DeliveryStatus.NOT_VISIBLE_PERSISTS: "FUNDED BUT UNDELIVERED",
    DeliveryStatus.UNKNOWN: "Not assessed",
}

# Spec section 11: satellite change detection is genuinely hard for small works. State which
# classes it works for; never claim the rest. S9 must refuse to emit a delivery verdict for a
# work class outside this set.
VERIFIABLE_WORK_CLASSES: frozenset[str] = frozenset(
    {"road", "building", "waterlogging_extent", "open_ground_structure"}
)
UNVERIFIABLE_WORK_CLASSES: frozenset[str] = frozenset(
    {"drain", "culvert", "pipeline", "borewell", "street_light"}
)


def hash_citizen_ref(raw_identifier: str, salt: str) -> str:
    """Hash a phone number or sender ID at intake. The raw value is never persisted."""
    return hashlib.sha256(f"{salt}:{raw_identifier}".encode()).hexdigest()[:32]


# --------------------------------------------------------------------------------------
# Core models
# --------------------------------------------------------------------------------------

class LocationRef(BaseModel):
    """Where something is. Ward is the public granularity ceiling (spec section 6)."""

    state: str
    district: str
    block: str | None = None
    ward: str | None = None
    locality_text: str | None = None
    lat: float | None = None
    lon: float | None = None
    geo_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    location_uncertain: bool = False

    def public_view(self) -> dict[str, Any]:
        """Ward-level only. Coordinates and free-text locality are stripped."""
        return {
            "state": self.state,
            "district": self.district,
            "block": self.block,
            "ward": self.ward,
        }


class DemandRecord(BaseModel):
    """THE open schema (spec section 6). One citizen request, structured.

    Any state should be able to publish demand data in this format without adopting our code.
    """

    schema_version: str = SCHEMA_VERSION
    record_id: str
    received_at: datetime
    channel: Channel
    evidence_type: EvidenceType
    source_language: str = Field(description="BCP-47 / ISO 639 code, for example mr, hi, ta")

    citizen_ref: str = Field(description="HASHED. Raw phone numbers must never appear here.")
    raw_text: str | None = None
    text_normalised_en: str | None = None
    media_uri: str | None = None

    category: DemandCategory
    severity: int = Field(ge=1, le=5)
    location: LocationRef
    extraction_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    extraction_model: str | None = None

    is_sample_data: bool = Field(
        default=False,
        description="Spec section 11: synthetic corpus MUST be labelled wherever it surfaces.",
    )

    @field_validator("citizen_ref")
    @classmethod
    def _reject_raw_phone_numbers(cls, v: str) -> str:
        # Strip the separators people actually type, then reject only if what remains is
        # ALL digits at phone length. Counting digits anywhere would false-positive on our
        # own hex hashes, which contain plenty of 0-9 characters.
        stripped = v.strip().lstrip("+")
        for sep in (" ", "-", "(", ")", "."):
            stripped = stripped.replace(sep, "")
        if stripped.isdigit() and 7 <= len(stripped) <= 15:
            raise ValueError(
                "citizen_ref looks like a raw phone number. Hash it with hash_citizen_ref()."
            )
        return v

    def public_view(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "received_at": self.received_at.isoformat(),
            "category": self.category.value,
            "severity": self.severity,
            "source_language": self.source_language,
            "location": self.location.public_view(),
            "is_sample_data": self.is_sample_data,
        }


class SanctionedWork(BaseModel):
    """One MPLADS (or comparable scheme) work record.

    MPLADS publishes work name, work number, district, agency, sanctioned amount and status,
    but NO coordinates - location exists only as free text inside `work_name_raw`. S5 parses
    and geocodes it; until then `location.location_uncertain` stays True.
    """

    work_id: str
    scheme: str = "MPLADS"
    work_name_raw: str
    district: str
    implementing_agency: str | None = None
    sanctioned_amount_inr: float | None = None
    sanction_date: date | None = None
    reported_status: str | None = Field(
        default=None, description="Status as CLAIMED by the portal - not verified."
    )
    work_class: str | None = None
    work_class_basis: str | None = Field(
        default=None,
        description=(
            "Why this work was given this class. Surfaces in the why-panel because the class "
            "decides whether a delivery verdict may be claimed at all (spec section 11)."
        ),
    )
    location: LocationRef

    @property
    def is_verifiable_class(self) -> bool:
        """Spec section 11: only claim delivery verdicts for visually detectable classes."""
        return self.work_class in VERIFIABLE_WORK_CLASSES


# Statuses that mean "money was never committed to this". MPLADS registers are dominated by
# them: 235 of Nalgonda's 288 rows are Unsanctioned, i.e. proposals an MP recommended that were
# never funded.
#
# This distinction is not a detail, it is the difference between a true claim and a libel. The
# product says "this was already paid for and not delivered". Saying that about a work nobody
# ever funded is an accusation about money that was never spent. An unsanctioned proposal is
# also not evidence that a need is covered - if anything it is evidence of the opposite.
UNSANCTIONED_STATUSES: frozenset[str] = frozenset(
    {"unsanctioned", "not sanctioned", "rejected", "cancelled", "withdrawn",
     "action pending", "pending", "proposed", "recommended", ""}
)


def was_actually_sanctioned(reported_status: str | None) -> bool:
    """Did public money actually get committed to this work, per the portal's own status?

    Conservative by design: an unrecognised status counts as sanctioned only if it is not in
    the deny-list, because the alternative - silently dropping real sanctions - would understate
    prior spending and make wards look needier than they are.
    """
    return (reported_status or "").strip().lower() not in UNSANCTIONED_STATUSES


class DeliveryEvidence(BaseModel):
    """Output of S9. Why we believe a sanctioned work was or was not delivered."""

    work_id: str
    class_supported: bool = Field(
        description="False for drains/culverts etc. If False, status MUST be UNKNOWN."
    )
    status: DeliveryStatus
    work_class: str | None = None
    imagery_before_uri: str | None = None
    imagery_after_uri: str | None = None
    imagery_before_date: date | None = None
    imagery_after_date: date | None = None
    imagery_provider: str | None = None
    vision_model: str | None = None
    reasoning: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    citizen_photo_record_ids: list[str] = Field(default_factory=list)

    @field_validator("status")
    @classmethod
    def _unsupported_class_cannot_have_a_verdict(
        cls, v: DeliveryStatus, info: Any
    ) -> DeliveryStatus:
        # `class_supported` is declared BEFORE `status` so it is already validated and
        # present in info.data by the time this runs. Pydantic v2 validates in field order.
        if info.data.get("class_supported") is False and v != DeliveryStatus.UNKNOWN:
            raise ValueError(
                "Work class is not visually verifiable (spec section 11). "
                "status must be UNKNOWN - do not claim a verdict."
            )
        return v


class DemandCluster(BaseModel):
    """Output of S6, enriched by S7. A place-and-problem with demand behind it."""

    cluster_id: str
    location: LocationRef
    category: DemandCategory
    record_ids: list[str] = Field(default_factory=list)
    demand_count: int = 0
    mean_severity: float = 0.0
    distinct_months: int = Field(default=0, description="Months with 1+ demand - persistence.")

    population_served: int = 0
    deprivation_index: float = Field(default=0.0, ge=0.0, le=1.0)
    infra_indicator: float | None = None

    related_work_ids: list[str] = Field(default_factory=list)
    estimated_cost_inr: float | None = None
    is_sample_data: bool = False


class ScoreBreakdown(BaseModel):
    """Every term in the score, exposed. Spec section 4: no black-box scores."""

    need: float
    persistence: float
    delivery_status: DeliveryStatus
    delivery_multiplier: float
    estimated_cost_inr: float
    final_score: float


class WhyPanel(BaseModel):
    """Spec section 7 view 3, and the product's credibility.

    Not a nice-to-have. Every recommendation must be traceable to the citizen evidence that
    produced it - `citizen_evidence` being non-empty is asserted in the S8 property tests.
    """

    citizen_evidence: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Anonymised excerpts: record_id, excerpt, language, received_at",
    )
    demographic_weighting: dict[str, Any] = Field(default_factory=dict)
    past_sanctions: list[dict[str, Any]] = Field(default_factory=list)
    delivery_evidence: DeliveryEvidence | None = None
    score_breakdown: ScoreBreakdown
    justification_text: str | None = Field(
        default=None, description="Gemini-generated plain-language justification."
    )
    caveats: list[str] = Field(
        default_factory=list,
        description="Honesty surface: sample data, unverifiable work class, low geo confidence.",
    )


class Recommendation(BaseModel):
    """Output of S8. One costed, ranked, justified project."""

    recommendation_id: str
    rank: int
    cluster_id: str
    project_title: str
    category: DemandCategory
    location: LocationRef
    estimated_cost_inr: float
    population_served: int
    delivery_status: DeliveryStatus
    delivery_label: str = ""
    score: float
    why: WhyPanel
    is_sample_data: bool = False

    def model_post_init(self, _ctx: Any) -> None:
        if not self.delivery_label:
            self.delivery_label = DELIVERY_LABEL[self.delivery_status]

    def public_view(self) -> dict[str, Any]:
        """What a public endpoint may serialise. No citizen refs, no coordinates."""
        return {
            "recommendation_id": self.recommendation_id,
            "rank": self.rank,
            "project_title": self.project_title,
            "category": self.category.value,
            "location": self.location.public_view(),
            "estimated_cost_inr": self.estimated_cost_inr,
            "population_served": self.population_served,
            "delivery_status": self.delivery_status.value,
            "delivery_label": self.delivery_label,
            "score": self.score,
            "justification": self.why.justification_text,
            "caveats": self.why.caveats,
            "is_sample_data": self.is_sample_data,
        }
