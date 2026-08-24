"""Stage protocol and resolution.

Every stage is a module exposing one function:

    def run(state: PipelineState) -> PipelineState

Uniform signature so that (a) each stage runs standalone from the CLI before it is wired in,
(b) a stub is a drop-in for the real thing, and (c) the Spine never breaks.

Resolution order per stage: the mode in the district config ("real" or "stub"). A stage
configured "real" whose module does not exist yet falls back to its stub and says so loudly.
That fallback is the mechanism that lets 16 side plans be built in any order.
"""

from __future__ import annotations

import importlib
from datetime import datetime
from typing import Callable, Protocol

from pydantic import BaseModel, Field

from groundtruth.config import STAGE_ORDER, DistrictConfig, StageMode
from groundtruth.contracts import (
    Channel,
    DeliveryEvidence,
    DemandCluster,
    DemandRecord,
    EvidenceType,
    Recommendation,
    SanctionedWork,
)


class RawSubmission(BaseModel):
    """What arrives before extraction. Deliberately unstructured - that is the point."""

    submission_id: str
    received_at: datetime
    channel: Channel
    evidence_type: EvidenceType
    citizen_ref: str = Field(description="Already hashed at intake - never a raw phone number.")
    raw_text: str | None = None
    media_uri: str | None = None
    declared_language: str | None = None

    reported_location: str | None = Field(
        default=None,
        description=(
            "Where the citizen SAYS they are, in their own words - a shared pin label, a "
            "landmark, a misspelt ward name. Resolving this to an actual ward is part of "
            "S4's job, not a lookup: real intake never arrives pre-normalised."
        ),
    )
    is_sample_data: bool = False


class PipelineState(BaseModel):
    """Everything the Spine carries. Each stage reads what it needs and adds its output."""

    config: DistrictConfig
    submissions: list[RawSubmission] = Field(default_factory=list)
    records: list[DemandRecord] = Field(default_factory=list)
    clusters: list[DemandCluster] = Field(default_factory=list)
    works: list[SanctionedWork] = Field(default_factory=list)
    evidence: dict[str, DeliveryEvidence] = Field(default_factory=dict)
    recommendations: list[Recommendation] = Field(default_factory=list)

    # S3 scaffolding: the labels the generator used when it produced `submissions`.
    # This is what lets S4 measure extraction accuracy without hand-labelling hundreds of
    # messages. It is build-time only and must never be serialised to a public endpoint.
    corpus_truth: dict[str, DemandRecord] = Field(default_factory=dict)

    # Provenance: which stages ran real vs stub. Surfaces in output so a demo can never
    # silently imply a stubbed layer was real.
    stage_modes: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


StageFn = Callable[[PipelineState], PipelineState]


class Stage(Protocol):
    def run(self, state: PipelineState) -> PipelineState: ...


class StageResolution(BaseModel):
    stage: str
    requested: str
    actual: str
    fell_back: bool = False
    reason: str | None = None


def resolve(stage: str, mode: StageMode) -> tuple[StageFn, StageResolution]:
    """Return the callable for a stage, falling back to the stub if the real one is absent."""
    if stage not in STAGE_ORDER:
        raise ValueError(f"Unknown stage {stage!r}. Valid: {list(STAGE_ORDER)}")

    if mode == "real":
        try:
            mod = importlib.import_module(f"groundtruth.stages.{stage}")
            return mod.run, StageResolution(stage=stage, requested="real", actual="real")
        except ModuleNotFoundError as exc:
            reason = f"real implementation not built yet ({exc.name})"
        except Exception as exc:  # a real stage that imports but is broken must not kill the Spine
            reason = f"real implementation failed to import: {type(exc).__name__}: {exc}"
        stub = importlib.import_module(f"groundtruth.stubs.{stage}")
        return stub.run, StageResolution(
            stage=stage, requested="real", actual="stub", fell_back=True, reason=reason
        )

    stub = importlib.import_module(f"groundtruth.stubs.{stage}")
    return stub.run, StageResolution(stage=stage, requested="stub", actual="stub")


def build_pipeline(
    config: DistrictConfig, force_stub: bool = False
) -> list[tuple[str, StageFn, StageResolution]]:
    """Resolve every stage in order. Returns (name, fn, resolution) triples."""
    out = []
    for stage in STAGE_ORDER:
        fn, res = resolve(stage, config.stage_mode(stage, force_stub))
        out.append((stage, fn, res))
    return out
