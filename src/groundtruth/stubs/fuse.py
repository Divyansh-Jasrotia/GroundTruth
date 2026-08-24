"""Stub fusion. Replaced by S7 (BigQuery join with Census/SECC and infra indices).

Two jobs, both structural rather than analytical:

  1. link each cluster to the sanctioned works in its ward
  2. attach ward demographics to any cluster that arrived without them

Job 2 exists because of a real break found when S6 landed. Fixture clusters carried baked-in
demographics, so this stub used to skip the step entirely. Real S6 clusters correctly leave
`population_served` and `deprivation_index` at zero - those are S7's join, not S6's contract -
and `compute_need` multiplies by log(1 + population), so every score in the pipeline silently
collapsed to 0.00. A stub whose fixture assumptions die the moment an upstream stage becomes
real is not standing in for anything.

What it fills in is the district config's ward table, which is honestly labelled SAMPLE
FIGURES, NOT CENSUS DATA. That is the same shape S7 will fill from Census/SECC, so nothing
downstream has to change when the real join lands.
"""

from __future__ import annotations

from groundtruth.contracts import was_actually_sanctioned
from groundtruth.stages.base import PipelineState


def run(state: PipelineState) -> PipelineState:
    wards = {w.name: w for w in state.config.wards}

    linked = 0
    enriched = 0
    unmatched: set[str] = set()

    for cluster in state.clusters:
        work_ids = [
            w.work_id
            for w in state.works
            if w.location.ward == cluster.location.ward
            and was_actually_sanctioned(w.reported_status)
        ]
        cluster.related_work_ids = work_ids
        linked += len(work_ids)

        # Only fill what is missing. A cluster that already carries demographics got them
        # from a fixture or from a real S7 run, and neither should be overwritten here.
        if cluster.population_served:
            continue
        ward_cfg = wards.get(cluster.location.ward or "")
        if ward_cfg is None:
            if cluster.location.ward:
                unmatched.add(cluster.location.ward)
            continue
        # Ward population, NOT a catchment estimate. Several clusters in one ward each claim
        # the whole ward, which over-counts. S7 replaces this with a real catchment.
        cluster.population_served = ward_cfg.population
        cluster.deprivation_index = ward_cfg.deprivation_index
        cluster.infra_indicator = ward_cfg.infra_indicator
        enriched += 1

    note = (
        f"fuse[stub]: {linked} work links across {len(state.clusters)} clusters "
        f"(ward match, unsanctioned proposals excluded); "
        f"{enriched} cluster(s) given demographics from the config ward table "
        f"(SAMPLE FIGURES, not a Census join - and ward population, not a catchment)"
    )
    if unmatched:
        note += f" | no ward row for: {', '.join(sorted(unmatched)[:5])}"
    state.notes.append(note)
    return state
