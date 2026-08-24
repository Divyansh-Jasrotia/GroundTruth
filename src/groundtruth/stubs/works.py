"""Stub works loader. Replaced by S2 (real MPLADS records in BigQuery)."""

from __future__ import annotations

from groundtruth.stages.base import PipelineState
from groundtruth.stubs import _scenario


def run(state: PipelineState) -> PipelineState:
    state.works = _scenario.build_works()
    state.notes.append(f"works[stub]: {len(state.works)} fixture MPLADS works")
    return state
