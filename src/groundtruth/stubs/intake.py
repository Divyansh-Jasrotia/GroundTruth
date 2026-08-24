"""Stub intake. Replaced by S3 (synthetic corpus) and S12 (live WhatsApp)."""

from __future__ import annotations

from groundtruth.contracts import Channel, EvidenceType
from groundtruth.stages.base import PipelineState, RawSubmission
from groundtruth.stubs import _scenario


def run(state: PipelineState) -> PipelineState:
    records = _scenario.build_records()
    state.submissions = [
        RawSubmission(
            submission_id=r.record_id.replace("rec", "sub"),
            received_at=r.received_at,
            channel=r.channel,
            evidence_type=r.evidence_type,
            citizen_ref=r.citizen_ref,
            raw_text=r.raw_text,
            declared_language=r.source_language,
            is_sample_data=True,
        )
        for r in records
    ]
    state.notes.append(f"intake[stub]: {len(state.submissions)} fixture submissions")
    return state
