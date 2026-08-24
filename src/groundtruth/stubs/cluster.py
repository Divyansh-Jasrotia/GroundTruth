"""Stub clustering. Replaced by S6 (geospatial + semantic)."""

from __future__ import annotations

from groundtruth.stages.base import PipelineState
from groundtruth.stubs import _scenario


def run(state: PipelineState) -> PipelineState:
    state.clusters = _scenario.build_clusters(state.records)
    state.notes.append(f"cluster[stub]: {len(state.clusters)} clusters grouped by fixture ward")
    return state
