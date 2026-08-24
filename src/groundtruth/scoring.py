"""The ranking formula (spec section 4).

    score = (need x persistence x delivery_multiplier) / estimated_cost

    need        = norm(population_served) x mean(severity) x deprivation_index
    persistence = 1 + log(1 + distinct_months_with_demand)

This module is SPEC, not implementation. It sits beside contracts.py rather than inside the
S8 ranker because both the stub ranker and the real ranker must produce the same ordering,
and because tests/test_ranking_properties.py asserts the product's central claim against it
from S1 onward - before the real ranker exists.

The claim, in one line: a ward that was funded and never delivered RISES. It does not drop
out for being "already covered".
"""

from __future__ import annotations

import math

from groundtruth.config import ScoringConfig
from groundtruth.contracts import (
    DELIVERY_MULTIPLIER,
    DemandCluster,
    DeliveryStatus,
    ScoreBreakdown,
)


def compute_need(cluster: DemandCluster, cfg: ScoringConfig) -> float:
    """Population reached, weighted by how badly and how deprived.

    Population is log-scaled: a ward of 50,000 does not deserve ten times the priority of a
    ward of 5,000, and without scaling every recommendation would be a big-city ward.
    """
    pop = max(cluster.population_served, 0)
    pop_term = math.log(1 + pop, cfg.population_log_base)
    severity_term = (cluster.mean_severity / 5.0) * cfg.severity_weight
    deprivation_term = (1.0 + cluster.deprivation_index * cfg.deprivation_weight)
    return pop_term * severity_term * deprivation_term


def compute_persistence(cluster: DemandCluster) -> float:
    """Repeat demand over time counts for more than a one-off spike.

    Log-damped so a ward cannot win by volume of complaints alone - otherwise the loudest
    ward outranks the neediest one, which is the failure mode of every grievance dashboard.
    """
    return 1.0 + math.log(1 + max(cluster.distinct_months, 0))


def delivery_multiplier_for(status: DeliveryStatus) -> float:
    return DELIVERY_MULTIPLIER[status]


# Priority when a cluster has several sanctioned works with different verdicts. The worst
# unresolved outcome wins, because one delivered road does not cancel two undelivered ones.
# UNKNOWN deliberately ranks below NO_PRIOR_SANCTION in this ordering: a withheld verdict
# must not be treated as evidence of failure (spec section 11).
_STATUS_PRIORITY: tuple[DeliveryStatus, ...] = (
    DeliveryStatus.NOT_VISIBLE_PERSISTS,
    DeliveryStatus.DELIVERED_PERSISTS,
    DeliveryStatus.NO_PRIOR_SANCTION,
    DeliveryStatus.UNKNOWN,
    DeliveryStatus.DELIVERED_RESOLVED,
)


def aggregate_delivery_status(statuses: list[DeliveryStatus]) -> DeliveryStatus:
    """Collapse the verdicts of a cluster's related works into one cluster-level status.

    No related works at all means nothing was ever funded here, which is NO_PRIOR_SANCTION -
    a genuinely uncovered need, not an unknown one.
    """
    if not statuses:
        return DeliveryStatus.NO_PRIOR_SANCTION
    for candidate in _STATUS_PRIORITY:
        if candidate in statuses:
            return candidate
    return DeliveryStatus.UNKNOWN


def estimate_cost(cluster: DemandCluster, cfg: ScoringConfig) -> float:
    if cluster.estimated_cost_inr and cluster.estimated_cost_inr > 0:
        return cluster.estimated_cost_inr
    return cfg.cost_per_category_inr.get(cluster.category.value, cfg.default_cost_inr)


def score_cluster(
    cluster: DemandCluster, status: DeliveryStatus, cfg: ScoringConfig
) -> ScoreBreakdown:
    """Score one cluster, returning every term so the why-panel can show its work.

    Spec section 4: no black-box scores. The breakdown is not a debugging aid, it is the
    product - a policymaker who cannot see why something ranked will not act on it.
    """
    need = compute_need(cluster, cfg)
    persistence = compute_persistence(cluster)
    multiplier = delivery_multiplier_for(status)
    cost = estimate_cost(cluster, cfg)

    # Cost is expressed in crore inside the score so the number stays human-readable.
    cost_crore = max(cost, 1.0) / 1_00_00_000
    final = (need * persistence * multiplier) / max(cost_crore, 1e-9)

    return ScoreBreakdown(
        need=need,
        persistence=persistence,
        delivery_status=status,
        delivery_multiplier=multiplier,
        estimated_cost_inr=cost,
        final_score=final,
    )
