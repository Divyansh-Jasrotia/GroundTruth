"""Stub ranking. Replaced by S8.

This stub calls the REAL scoring functions in groundtruth.scoring, because the formula and
the delivery-multiplier ordering are spec commitments (section 4), not implementation
details. What S8 adds on top: real fused inputs, real cost estimates, and the Gemini-written
justification text.

The consequence worth noting: the S8 property tests are meaningful from S1 onward, because
the thing they assert already exists.
"""

from __future__ import annotations

from groundtruth.contracts import (
    DeliveryStatus,
    Recommendation,
    WhyPanel,
)
from groundtruth.scoring import aggregate_delivery_status, score_cluster
from groundtruth.stages.base import PipelineState
from groundtruth.workclass import satisfies_category

TITLE_TEMPLATE = {
    "drainage": "Storm water drainage works",
    "road": "Road resurfacing and widening",
    "water_supply": "Water supply augmentation",
    "sanitation": "Sanitation and waste collection",
    "street_lighting": "Street lighting restoration",
    "health": "Primary health facility upgrade",
    "education": "School infrastructure upgrade",
    "electricity": "Electricity distribution works",
    "public_transport": "Public transport access works",
    "other": "Civic works",
}


def _build_why(state: PipelineState, cluster, status, breakdown) -> WhyPanel:
    """Assemble the evidence chain. Spec section 4: every recommendation traces to citizens."""
    by_id = {r.record_id: r for r in state.records}
    evidence_excerpts = []
    for rid in cluster.record_ids[:5]:
        rec = by_id.get(rid)
        if rec is None:
            continue
        evidence_excerpts.append(
            {
                "record_id": rec.record_id,
                "excerpt": rec.raw_text,
                "excerpt_en": rec.text_normalised_en,
                "language": rec.source_language,
                "received_at": rec.received_at.isoformat(),
                "channel": rec.channel.value,
            }
        )

    works_by_id = {w.work_id: w for w in state.works}
    past = []
    for wid in cluster.related_work_ids:
        w = works_by_id.get(wid)
        if w is None:
            continue
        ev = state.evidence.get(wid)
        past.append(
            {
                "work_id": w.work_id,
                "work_name": w.work_name_raw,
                "sanctioned_amount_inr": w.sanctioned_amount_inr,
                "sanction_date": w.sanction_date.isoformat() if w.sanction_date else None,
                "portal_claimed_status": w.reported_status,
                "assessed_delivery_status": ev.status.value if ev else "unknown",
                "assessment_withheld": (ev is not None and not ev.class_supported),
            }
        )

    caveats: list[str] = []
    if cluster.is_sample_data:
        caveats.append(
            "Demand data is synthetic sample data, clearly labelled (spec section 11)."
        )
    withheld = [p for p in past if p["assessment_withheld"]]
    if withheld:
        caveats.append(
            f"{len(withheld)} sanctioned work(s) here are not visually verifiable "
            "(drain/pipeline class) - no delivery verdict is claimed for them."
        )
    if cluster.location.location_uncertain:
        caveats.append("Cluster location confidence is low; treat ward assignment as indicative.")
    if status == DeliveryStatus.UNKNOWN:
        caveats.append("Delivery status could not be assessed; ranked as if unassessed.")
    caveats.append("Ranking produced by the stub pipeline - no model was called.")

    lead = state.evidence.get(cluster.related_work_ids[0]) if cluster.related_work_ids else None

    return WhyPanel(
        citizen_evidence=evidence_excerpts,
        demographic_weighting={
            "population_served": cluster.population_served,
            "deprivation_index": cluster.deprivation_index,
            "mean_severity": cluster.mean_severity,
            "distinct_months_with_demand": cluster.distinct_months,
            "demand_count": cluster.demand_count,
        },
        past_sanctions=past,
        delivery_evidence=lead,
        score_breakdown=breakdown,
        justification_text=None,  # S8 fills this with Gemini
        caveats=caveats,
    )


def run(state: PipelineState) -> PipelineState:
    cfg = state.config.scoring
    scored = []

    for cluster in state.clusters:
        if cluster.demand_count < cfg.min_cluster_demand:
            continue
        # A road sanction is not evidence that a DRAINAGE complaint was already funded.
        # `related_work_ids` is every sanction in the ward - that is the transparency view,
        # and it stays complete in the why-panel. The delivery VERDICT is narrower: only
        # works that could plausibly have answered this demand may say whether it was met.
        works_by_id = {w.work_id: w for w in state.works}
        relevant = [
            wid for wid in cluster.related_work_ids
            if wid in works_by_id
            and satisfies_category(works_by_id[wid].work_name_raw, cluster.category.value)
        ]
        statuses = [
            state.evidence[wid].status
            for wid in relevant
            if wid in state.evidence
        ]
        status = aggregate_delivery_status(statuses)
        breakdown = score_cluster(cluster, status, cfg)
        scored.append((cluster, status, breakdown))

    scored.sort(key=lambda t: t[2].final_score, reverse=True)

    recommendations = []
    for rank, (cluster, status, breakdown) in enumerate(scored, start=1):
        recommendations.append(
            Recommendation(
                recommendation_id=f"rec-{cluster.cluster_id}",
                rank=rank,
                cluster_id=cluster.cluster_id,
                project_title=(
                    f"{TITLE_TEMPLATE.get(cluster.category.value, 'Civic works')} - "
                    f"{cluster.location.ward}"
                ),
                category=cluster.category,
                location=cluster.location,
                estimated_cost_inr=breakdown.estimated_cost_inr,
                population_served=cluster.population_served,
                delivery_status=status,
                score=breakdown.final_score,
                why=_build_why(state, cluster, status, breakdown),
                is_sample_data=cluster.is_sample_data,
            )
        )

    state.recommendations = recommendations
    flagged = sum(
        1 for r in recommendations if r.delivery_status == DeliveryStatus.NOT_VISIBLE_PERSISTS
    )
    state.notes.append(
        f"rank[stub]: {len(recommendations)} recommendations, {flagged} flagged "
        "FUNDED BUT UNDELIVERED"
    )
    return state
