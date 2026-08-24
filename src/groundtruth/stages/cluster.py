"""S6 - real clustering. Replaces stubs/cluster.py.

The Spine's job here is only wiring: read the district's cluster settings, run the pure
algorithm in `groundtruth.clustering`, and write an honest note about what happened. All the
logic lives in the pure module so it can be evaluated and tested without a pipeline.
"""

from __future__ import annotations

from groundtruth.clustering import cluster_records
from groundtruth.stages.base import PipelineState


def run(state: PipelineState) -> PipelineState:
    cfg = state.config
    outcome = cluster_records(
        state.records,
        radius_m=cfg.cluster.radius_m,
        min_demand=cfg.scoring.min_cluster_demand,
        semantic_split_threshold=cfg.cluster.semantic_split_threshold,
        min_shared_tokens=cfg.cluster.min_shared_tokens,
        id_prefix=cfg.district_id,
    )
    state.clusters = outcome.clusters

    semantic = (
        f"cosine>={cfg.cluster.semantic_split_threshold}"
        if cfg.cluster.semantic_split_threshold is not None
        else "off"
    )
    dropped = ", ".join(f"{k} {v}" for k, v in outcome.dropped_unplaced.items() if v)
    state.notes.append(
        f"cluster[real S6]: {len(outcome.clusters)} clusters from {len(state.records)} records "
        f"| single-link {cfg.cluster.radius_m:.0f}m, ward-bounded, semantic {semantic} "
        f"| unplaced dropped: {dropped or 'none'} "
        f"| below min demand {cfg.scoring.min_cluster_demand}: {outcome.dropped_below_min} "
        f"clusters / {outcome.dropped_below_min_records} records"
    )

    # This is the honesty line, and it is not optional. If the input has no sub-ward geometry
    # the spatial pass cannot have done anything, and the demo must not imply that it did.
    if outcome.groups_degenerate:
        scope = "every" if outcome.all_coords_degenerate else f"{outcome.groups_degenerate} of"
        tail = "" if outcome.all_coords_degenerate else f" {outcome.groups_total}"
        state.notes.append(
            f"cluster[real S6]: NO SUB-WARD GEOMETRY in {scope}{tail} ward-category group"
            f"{'' if outcome.groups_total == 1 else 's'} - S4 assigns every record its ward "
            f"centroid, so the spatial pass had nothing to separate and these clusters are "
            f"ward x category groupings. ARI is measured on scripts/eval_clustering.py, "
            f"never on this corpus."
        )
    return state
