"""Stub extraction. Replaced by S4 (Gemini multimodal).

The stub returns pre-structured fixture records rather than parsing the submissions - that
parsing IS S4's entire job.

When real intake (S3) has already run, the stub is DISCARDING thousands of real submissions
and substituting a handful of fixtures. That discontinuity is stated in the notes rather than
left for someone to spot, because a pipeline that silently drops its input is exactly the kind
of thing that survives all the way into a demo.
"""

from __future__ import annotations

from groundtruth.stages.base import PipelineState
from groundtruth.stubs import _scenario


def run(state: PipelineState) -> PipelineState:
    incoming = len(state.submissions)
    state.records = _scenario.build_records()

    note = f"extract[stub]: {len(state.records)} fixture records, no model called"
    if incoming > len(state.records):
        note += (
            f" | WARNING: discarded {incoming} real submissions from intake - "
            "S4 replaces this and will extract from them"
        )
    state.notes.append(note)
    return state
