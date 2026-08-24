"""District configuration.

Spec section 3 (Depth and Reach): "Nothing in the system is district-specific." Every value
that varies between districts lives in `configs/<district>.yaml` and nowhere else. S13 proves
this mechanically by running a second district and asserting `git diff --stat src/` is empty.

If you ever find yourself writing a district name inside src/, that is the bug.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator

StageMode = Literal["real", "stub"]

# The Spine, in order. Each name maps to a module in stages/ (real) and stubs/ (fixtures).
STAGE_ORDER: tuple[str, ...] = (
    "intake",     # S3 synthetic corpus / S12 WhatsApp
    "extract",    # S4 Gemini multimodal -> DemandRecord
    "cluster",    # S6 geospatial + semantic
    "works",      # S2 load MPLADS sanctioned works
    "works_geo",  # S5 Gemini parse + Maps geocode (MPLADS has no coordinates)
    "fuse",       # S7 BigQuery join with demographics and sanctions
    "verify",     # S9 imagery + Gemini vision -> delivery status
    "rank",       # S8 deterministic scoring + why-panel
)


class ScoringConfig(BaseModel):
    """Weights for S8. Deliberately NOT the delivery multipliers.

    The delivery multipliers live in contracts.py because they are a spec commitment
    (section 4), not a tunable. Making them config would let a future session quietly
    tune away the product's whole thesis.
    """

    severity_weight: float = 1.0
    deprivation_weight: float = 1.0
    population_log_base: float = 10.0
    default_cost_inr: float = Field(
        default=2_500_000.0, description="Fallback project cost when no estimate is available."
    )
    cost_per_category_inr: dict[str, float] = Field(default_factory=dict)
    min_cluster_demand: int = Field(
        default=3, description="Clusters below this are not recommendable."
    )


class ClusterConfig(BaseModel):
    """S6: how demand records become place-and-problem clusters.

    `min_cluster_demand` is NOT duplicated here - it already lives in ScoringConfig and one
    threshold with two homes is a threshold that will eventually disagree with itself.
    """

    radius_m: float = Field(
        default=400.0,
        gt=0,
        description=(
            "Single-link cutoff. Two demands closer than this in the same ward and category "
            "are the same problem site. Urban default; a rural district should raise it."
        ),
    )
    semantic_split_threshold: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description=(
            "Cosine above which two co-located records are the SAME problem. null disables "
            "the semantic pass. Off by default because it is measured to shatter correct "
            "clusters on paraphrase - see scripts/eval_clustering.py."
        ),
    )
    min_shared_tokens: int = Field(
        default=2,
        ge=1,
        description="Guard on the cosine: short texts can score 1.0 on a single shared word.",
    )


class GeocodeConfig(BaseModel):
    """S5: how far a geocode may be trusted before it is refused.

    These are guards, not tuning knobs. Nominatim will answer a bare Indian village name with
    a confident match on another continent, so a result has to clear all of them before it
    becomes a map pin that S9 will point imagery at.
    """

    min_confidence: float = Field(
        default=0.6,
        ge=0.0,
        le=1.0,
        description="Below this, the work is location_uncertain and excluded from S9.",
    )
    max_km_from_centroid: float = Field(
        default=60.0,
        gt=0,
        description="A work farther than this from the constituency centroid is not this work.",
    )
    expect_districts: tuple[str, ...] = Field(
        default=(),
        description=(
            "District names that may legitimately appear in an OSM result. Defaults to the "
            "config's own district; set explicitly where a constituency spans two."
        ),
    )


class ImageryConfig(BaseModel):
    """S9: where before/after imagery comes from, and at what resolution.

    Defaults to `none` on purpose. With no manifest curated, S9 must decline to assess
    anything rather than invent evidence - and the Spine must still run.
    """

    provider: str = Field(
        default="none",
        description="none | curated | earthengine (S16). Unknown names fail loudly.",
    )
    manifest_path: str = Field(
        default="data/imagery/manifest.json",
        description="Curated provider only. See data/imagery/README.md.",
    )


class DataConfig(BaseModel):
    """Where the data lives. Filled in by S2 once we know what actually downloads.

    No BigQuery fields: the fusion join runs on DuckDB over local files, because BigQuery
    requires a billing account (see DEVIATIONS.md).
    """

    mplads_file: str | None = None
    census_file: str | None = None
    infra_file: str | None = None
    rainfall_file: str | None = None
    local_cache_dir: str = "data/cache"
    duckdb_path: str = "data/cache/groundtruth.duckdb"


class WardConfig(BaseModel):
    """One ward. District-specific, so it lives in config and never in src/."""

    name: str
    population: int = Field(gt=0)
    deprivation_index: float = Field(ge=0.0, le=1.0)
    lat: float
    lon: float
    infra_indicator: float | None = None


class CorpusConfig(BaseModel):
    """S3: how the synthetic demand corpus is shaped.

    `distribution_source` is REQUIRED and has no default. Spec section 11 says to ground the
    distribution in published grievance statistics and to label sample data plainly; making
    the provenance a mandatory field means nobody can generate a corpus without stating where
    its shape came from - including stating that it is an assumption.
    """

    size: int = Field(default=5000, gt=0)
    seed: int = 20260821
    distribution_source: str = Field(min_length=10)
    category_distribution: dict[str, float]
    language_distribution: dict[str, float]

    @field_validator("category_distribution", "language_distribution")
    @classmethod
    def _must_sum_to_one(cls, v: dict[str, float]) -> dict[str, float]:
        total = sum(v.values())
        if not 0.99 <= total <= 1.01:
            raise ValueError(f"distribution must sum to 1.0, got {total:.4f}")
        return v


class DistrictConfig(BaseModel):
    """Everything district-specific. The only place such values may exist."""

    district_id: str
    display_name: str
    state: str
    district: str
    profile: Literal["urban", "rural", "mixed"] = "mixed"

    languages: list[str] = Field(
        default_factory=lambda: ["hi", "en"],
        description="BCP-47 codes expected from citizens here. Drives S3 and S4.",
    )
    primary_language: str = "hi"

    wards: list[WardConfig] = Field(default_factory=list)
    wards_source: str = Field(
        default="unstated",
        description="Where the ward populations came from. 'unstated' is a smell, not a default.",
    )
    centroid_lat: float | None = None
    centroid_lon: float | None = None

    citizen_ref_salt: str = Field(
        default="CHANGE-ME",
        description="Salt for hashing citizen identifiers. Real value belongs in .env, not here.",
    )

    stages: dict[str, StageMode] = Field(default_factory=dict)
    scoring: ScoringConfig = Field(default_factory=ScoringConfig)
    cluster: ClusterConfig = Field(default_factory=ClusterConfig)
    geocode: GeocodeConfig = Field(default_factory=GeocodeConfig)
    imagery: ImageryConfig = Field(default_factory=ImageryConfig)
    data: DataConfig = Field(default_factory=DataConfig)
    corpus: CorpusConfig | None = None

    sample_data: bool = Field(
        default=True,
        description="True while demand is synthetic. Spec section 11: must surface downstream.",
    )

    def ward(self, name: str) -> WardConfig | None:
        return next((w for w in self.wards if w.name == name), None)

    def stage_mode(self, stage: str, force_stub: bool = False) -> StageMode:
        if force_stub:
            return "stub"
        return self.stages.get(stage, "stub")

    def stub_count(self, force_stub: bool = False) -> int:
        """How many stages are still fixtures. This is the build's progress metric."""
        return sum(1 for s in STAGE_ORDER if self.stage_mode(s, force_stub) == "stub")


def load_config(path: str | Path) -> DistrictConfig:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"District config not found: {p}")
    raw: dict[str, Any] = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    cfg = DistrictConfig(**raw)
    unknown = set(cfg.stages) - set(STAGE_ORDER)
    if unknown:
        raise ValueError(f"Unknown stage(s) in {p}: {sorted(unknown)}. Valid: {list(STAGE_ORDER)}")
    return cfg
