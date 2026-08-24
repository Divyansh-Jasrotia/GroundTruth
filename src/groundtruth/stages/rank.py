"""S8 - real ranking and the why-panel. AI job 4. Replaces stubs/rank.py.

Spec §8 marks this NEVER CUT, and spec §4 says why: "no black-box scores". The ranking itself
is deliberately boring - the same deterministic formula the stub already used, because the
formula is a spec commitment and tuning it to make a demo look good is the one thing the S8
NOT-list forbids. What this stage adds is everything that makes a number actionable: real
fused inputs from S7, real costs from the constituency's own MPLADS record, and a
plain-language justification a policymaker can read.

THE FORMULA IS UNCHANGED FROM SPEC §4, deliberately. An earlier session was authorised to
remove the cost divisor after the ranked list came out stratified by category. Then the real
MPLADS cost table was computed and the diagnosis collapsed: the stratification came from a
placeholder cost table we had invented, not from the spec. Real costs are near-flat, so the
divisor changes almost nothing. The deviation was withdrawn (DEVIATIONS.md) and the data was
fixed instead.

THE JUSTIFICATION IS GROUNDED, NOT GENERATED. Gemini receives only facts already computed by
earlier stages and is forbidden from adding any. Its output is then CHECKED before use: if it
asserts a delivery finding the evidence does not support - saying a work was never built when
no imagery was ever analysed - the text is discarded and a deterministic sentence is used
instead. A justification that can invent an accusation about public money is worse than no
justification at all.
"""

from __future__ import annotations

import re
from typing import Any

from groundtruth.contracts import (
    DELIVERY_LABEL,
    DeliveryStatus,
    DemandCluster,
    Recommendation,
    ScoreBreakdown,
    WhyPanel,
)
from groundtruth.gemini import GeminiError, GeminiKeyMissing, generate_json, model_name
from groundtruth.scoring import aggregate_delivery_status, score_cluster
from groundtruth.stages.base import PipelineState
from groundtruth.workclass import satisfies_category

# How many recommendations get a model-written justification. The rest get a deterministic
# sentence. A constituency produces dozens of clusters and nobody reads past the top of the
# list, so spending tokens on rank 58 is waste, not thoroughness. The note says how many.
JUSTIFY_TOP = 10
JUSTIFY_BATCH = 5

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

JUSTIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "justifications": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer"},
                    "text": {"type": "string"},
                },
                "required": ["index", "text"],
            },
        }
    },
    "required": ["justifications"],
}

JUSTIFY_PROMPT = """You are writing one short justification per proposed public works project,
for a constituency budget planning document read by an elected representative and their staff.

Use ONLY the facts given for each project. Do not add context, do not estimate, do not infer
impact, and do not introduce any number that is not listed. If a fact is absent, do not
mention the subject at all.

Each justification: two or three sentences, plain English, no adjectives of praise or alarm.
State what citizens reported, over what period, and what the record shows about previous
spending. Do not recommend, do not editorialise, do not use the word "urgent".

CRITICAL: {delivery_rule}

Projects:
{projects}
"""

DELIVERY_RULE_ASSESSED = (
    "Where a delivery finding is given, you may state it. Attribute it to imagery analysis."
)
DELIVERY_RULE_UNASSESSED = (
    "NO delivery finding exists for any project here. No imagery has been analysed. You must "
    "NOT say or imply that anything was or was not built, delivered, completed or missing. "
    "Refer only to what was SANCTIONED according to the government record."
)

# Words that assert a delivery finding. If none was made, none of these may appear.
#
# WIDENED AFTER A REAL FAILURE. The first version listed "imagery shows" but not "imagery
# analysis indicates", and on a run where verify was a STUB and no imagery existed at all, the
# model wrote: "Imagery analysis indicates that the project was funded but undelivered."
# That sentence went into the output. It is the precise failure this whole project exists to
# prevent - a data gap turned into a public accusation about spent money - so the guard now
# refuses any mention of imagery, satellites or built/not-built when no verdict was reached.
_DELIVERY_CLAIMS = re.compile(
    r"(not built|never built|was not built|undelivered|not delivered|no construction|"
    r"nothing was built|failed to deliver|absent on the ground|imagery|satellite|"
    r"aerial|remote sensing|was built|has been built|verified on the ground)",
    re.IGNORECASE,
)


def has_real_verdict(evidence) -> bool:
    """Did a VISION MODEL actually look at imagery and reach this verdict?

    `class_supported` is not sufficient, and trusting it was the bug above. The verify STUB
    sets it True while emitting deterministic placeholders at confidence 0.0 - so to this
    stage a stubbed run looked exactly like one backed by satellite analysis.

    `vision_model` is the honest signal: only the real S9 sets it, because only the real S9
    calls a model. No model, no finding.
    """
    return bool(evidence is not None and evidence.class_supported and evidence.vision_model)


def _relevant_work_ids(state: PipelineState, cluster: DemandCluster) -> list[str]:
    """Sanctions that could actually have answered THIS demand.

    `related_work_ids` is the transparency view - everything the ward received. The delivery
    verdict is narrower, because a road sanction is not evidence a drainage complaint was met.
    """
    by_id = {w.work_id: w for w in state.works}
    return [
        wid for wid in cluster.related_work_ids
        if wid in by_id and satisfies_category(by_id[wid].work_name_raw, cluster.category.value)
    ]


def _facts(state: PipelineState, cluster: DemandCluster, status: DeliveryStatus,
           breakdown: ScoreBreakdown) -> dict[str, Any]:
    """Everything the model is allowed to know. Nothing else reaches the prompt."""
    by_id = {w.work_id: w for w in state.works}
    relevant = _relevant_work_ids(state, cluster)
    total = sum(by_id[w].sanctioned_amount_inr or 0.0 for w in relevant)
    assessed = any(has_real_verdict(state.evidence.get(w)) for w in relevant)
    return {
        "ward": cluster.location.ward,
        "problem": cluster.category.value.replace("_", " "),
        "citizen_reports": cluster.demand_count,
        "months_with_reports": cluster.distinct_months,
        "mean_severity_out_of_5": round(cluster.mean_severity, 1),
        "population_of_ward": cluster.population_served,
        "prior_sanctions_for_this_problem": len(relevant),
        "prior_sanctioned_rupees": int(total),
        "estimated_cost_rupees": int(breakdown.estimated_cost_inr),
        "delivery_finding": DELIVERY_LABEL.get(status) if assessed else None,
    }


def _template(facts: dict[str, Any]) -> str:
    """The deterministic fallback. Also what ranks below JUSTIFY_TOP receive."""
    parts = [
        f"{facts['citizen_reports']} citizen reports about {facts['problem']} in "
        f"{facts['ward']}, across {facts['months_with_reports']} separate months, at a mean "
        f"severity of {facts['mean_severity_out_of_5']} out of 5."
    ]
    if facts["prior_sanctions_for_this_problem"]:
        parts.append(
            f"The government record shows {facts['prior_sanctions_for_this_problem']} prior "
            f"sanction(s) for this problem in this ward, totalling "
            f"Rs {facts['prior_sanctioned_rupees']:,}."
        )
    else:
        parts.append("The government record shows no prior sanction for this problem here.")
    return " ".join(parts)


def _acceptable(text: str, facts: dict[str, Any]) -> bool:
    """Reject a justification that claims more than the evidence supports."""
    if not text or len(text) < 20:
        return False
    if facts["delivery_finding"] is None and _DELIVERY_CLAIMS.search(text):
        # The model asserted a delivery outcome when nothing was ever assessed. This is the
        # exact failure that would turn a data gap into an accusation.
        return False
    return True


def justify(items: list[tuple[int, dict[str, Any]]], any_assessed: bool) -> dict[int, str]:
    """One Gemini call per batch. Returns index -> text for the ones that passed checking."""
    out: dict[int, str] = {}
    rule = DELIVERY_RULE_ASSESSED if any_assessed else DELIVERY_RULE_UNASSESSED
    for start in range(0, len(items), JUSTIFY_BATCH):
        batch = items[start : start + JUSTIFY_BATCH]
        listing = "\n".join(
            f"  {i}. " + ", ".join(
                f"{k}={v}" for k, v in facts.items() if v is not None
            )
            for i, (_, facts) in enumerate(batch)
        )
        data = generate_json(
            JUSTIFY_PROMPT.format(delivery_rule=rule, projects=listing), JUSTIFY_SCHEMA
        )
        for item in data.get("justifications", []):
            idx = item.get("index")
            if not isinstance(idx, int) or not 0 <= idx < len(batch):
                continue
            rec_index, facts = batch[idx]
            text = (item.get("text") or "").strip()
            if _acceptable(text, facts):
                out[rec_index] = text
    return out


def _build_why(state: PipelineState, cluster: DemandCluster, status: DeliveryStatus,
               breakdown: ScoreBreakdown) -> WhyPanel:
    by_record = {r.record_id: r for r in state.records}
    excerpts = []
    for rid in cluster.record_ids[:5]:
        rec = by_record.get(rid)
        if rec is None:
            continue
        excerpts.append({
            "record_id": rec.record_id,
            "excerpt": rec.raw_text,
            "excerpt_en": rec.text_normalised_en,
            "language": rec.source_language,
            "received_at": rec.received_at.isoformat(),
            "channel": rec.channel.value,
        })

    by_work = {w.work_id: w for w in state.works}
    relevant = set(_relevant_work_ids(state, cluster))
    past = []
    for wid in cluster.related_work_ids:
        w = by_work.get(wid)
        if w is None:
            continue
        ev = state.evidence.get(wid)
        past.append({
            "work_id": w.work_id,
            "work_name": w.work_name_raw,
            "sanctioned_amount_inr": w.sanctioned_amount_inr,
            "sanction_date": w.sanction_date.isoformat() if w.sanction_date else None,
            "portal_claimed_status": w.reported_status,
            "assessed_delivery_status": ev.status.value if ev else "unknown",
            "assessment_withheld": (ev is not None and not ev.class_supported),
            "answers_this_demand": wid in relevant,
        })

    caveats: list[str] = []
    if cluster.is_sample_data:
        caveats.append(
            "Demand data is synthetic sample data, clearly labelled (spec section 11)."
        )
    withheld = [p for p in past if p["assessment_withheld"]]
    if withheld:
        caveats.append(
            f"{len(withheld)} sanctioned work(s) here received no delivery verdict - the work "
            f"class is not visually verifiable, or the work is too small to resolve in the "
            f"available imagery."
        )
    if state.stage_modes.get("verify") == "stub":
        # The single most important caveat in the product. Without it, a stubbed run is
        # indistinguishable from a verified one to anyone reading the output.
        caveats.append(
            "DELIVERY VERDICTS ARE STUB PLACEHOLDERS. No imagery was analysed on this run. "
            "The delivery status shown is not evidence and must not be reported as a finding."
        )
    assessed = [
        p for p in past
        if p["answers_this_demand"] and has_real_verdict(state.evidence.get(p["work_id"]))
    ]
    if not assessed:
        caveats.append(
            "No delivery verdict was reached for this recommendation. Nothing here claims a "
            "work was or was not built."
        )
    context_only = [p for p in past if not p["answers_this_demand"]]
    if context_only:
        caveats.append(
            f"{len(context_only)} prior sanction(s) are listed for ward context but answer a "
            f"different need, and did not affect the delivery status."
        )
    if cluster.population_served == 0:
        caveats.append("No population figure was available for this ward.")
    else:
        caveats.append(
            "Population is the WARD population used as a catchment, not a surveyed "
            "beneficiary count, and must not be summed across recommendations."
        )

    return WhyPanel(
        citizen_evidence=excerpts,
        demographic_weighting={
            "population_served": cluster.population_served,
            "deprivation_index": cluster.deprivation_index,
            "mean_severity": cluster.mean_severity,
            "distinct_months_with_demand": cluster.distinct_months,
            "demand_count": cluster.demand_count,
        },
        past_sanctions=past,
        delivery_evidence=next(
            (state.evidence[w] for w in cluster.related_work_ids if w in state.evidence), None
        ),
        score_breakdown=breakdown,
        justification_text=None,          # filled below, only if it passes checking
        caveats=caveats,
    )


def run(state: PipelineState) -> PipelineState:
    cfg = state.config.scoring
    scored: list[tuple[DemandCluster, DeliveryStatus, ScoreBreakdown]] = []

    for cluster in state.clusters:
        if cluster.demand_count < cfg.min_cluster_demand:
            continue
        statuses = [
            state.evidence[wid].status
            for wid in _relevant_work_ids(state, cluster)
            if wid in state.evidence
        ]
        status = aggregate_delivery_status(statuses)
        scored.append((cluster, status, score_cluster(cluster, status, cfg)))

    scored.sort(key=lambda t: (-t[2].final_score, t[0].cluster_id))

    recommendations: list[Recommendation] = []
    facts_by_index: list[tuple[int, dict[str, Any]]] = []
    for rank, (cluster, status, breakdown) in enumerate(scored, start=1):
        why = _build_why(state, cluster, status, breakdown)
        facts = _facts(state, cluster, status, breakdown)
        why.justification_text = _template(facts)
        if rank <= JUSTIFY_TOP:
            facts_by_index.append((rank - 1, facts))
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
                why=why,
                is_sample_data=cluster.is_sample_data,
            )
        )

    written = 0
    rejected = 0
    model = None
    if facts_by_index:
        any_assessed = any(has_real_verdict(ev) for ev in state.evidence.values())
        try:
            texts = justify(facts_by_index, any_assessed)
            model = model_name()
            for index, text in texts.items():
                recommendations[index].why.justification_text = text
            written = len(texts)
            rejected = len(facts_by_index) - written
        except (GeminiKeyMissing, GeminiError) as exc:
            # Every recommendation already carries the deterministic sentence, so the list is
            # complete either way. Losing the prose is a degradation, not a failure.
            state.notes.append(
                f"rank[real S8]: justification unavailable ({type(exc).__name__}); "
                f"all {len(recommendations)} use the deterministic template"
            )

    flagged = sum(
        1 for r in recommendations if r.delivery_status is DeliveryStatus.NOT_VISIBLE_PERSISTS
    )
    state.recommendations = recommendations
    state.notes.append(
        f"rank[real S8]: {len(recommendations)} recommendations, {flagged} flagged "
        f"FUNDED BUT UNDELIVERED | spec section 4 formula unchanged | "
        f"{written} justifications written by {model or 'no model'} "
        f"({rejected} rejected as unsupported by the evidence, "
        f"{len(recommendations) - written} deterministic)"
    )
    return state
