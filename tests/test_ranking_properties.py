"""Property tests for the ranking formula.

This is the most important test file in the project. It encodes the product's central claim
(spec sections 1 and 4) as executable assertions:

    "a platform that turns citizen voices into a funded project list, and refuses to
     recommend building something that was already paid for and never delivered"

If these tests fail, the pitch is false. They test groundtruth.scoring directly, so they are
meaningful from S1 onward - before the real S8 ranker exists.
"""

from __future__ import annotations

import pytest

from groundtruth.config import ScoringConfig
from groundtruth.contracts import (
    DELIVERY_MULTIPLIER,
    DemandCategory,
    DemandCluster,
    DeliveryStatus,
    LocationRef,
)
from groundtruth.scoring import (
    aggregate_delivery_status,
    compute_need,
    compute_persistence,
    score_cluster,
)

CFG = ScoringConfig()


def make_cluster(
    population: int = 40_000,
    deprivation: float = 0.5,
    severity: float = 4.0,
    months: int = 6,
    cost: float | None = 4_500_000.0,
    category: DemandCategory = DemandCategory.DRAINAGE,
) -> DemandCluster:
    return DemandCluster(
        cluster_id="t",
        location=LocationRef(state="S", district="D", ward="W"),
        category=category,
        record_ids=["r1"],
        demand_count=50,
        mean_severity=severity,
        distinct_months=months,
        population_served=population,
        deprivation_index=deprivation,
        estimated_cost_inr=cost,
    )


# ---------------------------------------------------------------------------------------
# THE CENTRAL CLAIM
# ---------------------------------------------------------------------------------------

def test_funded_but_undelivered_outranks_never_funded_at_identical_need():
    """Spec section 1: the ward that was paid for and never delivered RISES.

    Two structurally identical wards. The only difference is delivery evidence. The one
    with three sanctioned works and a persistent problem must rank ABOVE the one that was
    never funded - not below it for being "already covered".
    """
    twin = make_cluster()

    undelivered = score_cluster(twin, DeliveryStatus.NOT_VISIBLE_PERSISTS, CFG)
    never_funded = score_cluster(twin, DeliveryStatus.NO_PRIOR_SANCTION, CFG)

    assert undelivered.final_score > never_funded.final_score, (
        "funded-but-undelivered must outrank never-funded at equal need. "
        "This is the product's entire differentiator."
    )


def test_genuinely_delivered_work_is_suppressed():
    """A ward whose problem was actually solved should drop, not persist in the list."""
    twin = make_cluster()

    resolved = score_cluster(twin, DeliveryStatus.DELIVERED_RESOLVED, CFG)
    never_funded = score_cluster(twin, DeliveryStatus.NO_PRIOR_SANCTION, CFG)

    assert resolved.final_score < never_funded.final_score


def test_delivered_but_problem_persists_still_outranks_never_funded():
    """Built badly is still a live need - a quality failure, not a solved problem."""
    twin = make_cluster()

    persists = score_cluster(twin, DeliveryStatus.DELIVERED_PERSISTS, CFG)
    never_funded = score_cluster(twin, DeliveryStatus.NO_PRIOR_SANCTION, CFG)

    assert persists.final_score > never_funded.final_score


def test_unknown_verdict_is_neutral_not_punitive():
    """Spec section 11: a withheld verdict is not evidence of failure.

    When the work class is not visually verifiable (a drain, a pipeline), we refuse to
    guess. That refusal must not silently penalise or boost the ward.
    """
    twin = make_cluster()

    unknown = score_cluster(twin, DeliveryStatus.UNKNOWN, CFG)
    never_funded = score_cluster(twin, DeliveryStatus.NO_PRIOR_SANCTION, CFG)

    assert unknown.final_score == pytest.approx(never_funded.final_score)


def test_delivery_multiplier_ordering_is_total_and_intentional():
    """The whole ordering, asserted at once, so a future edit cannot quietly invert it."""
    m = DELIVERY_MULTIPLIER
    assert m[DeliveryStatus.NOT_VISIBLE_PERSISTS] > m[DeliveryStatus.DELIVERED_PERSISTS]
    assert m[DeliveryStatus.DELIVERED_PERSISTS] > m[DeliveryStatus.NO_PRIOR_SANCTION]
    assert m[DeliveryStatus.NO_PRIOR_SANCTION] == m[DeliveryStatus.UNKNOWN]
    assert m[DeliveryStatus.UNKNOWN] > m[DeliveryStatus.DELIVERED_RESOLVED]


# ---------------------------------------------------------------------------------------
# MONOTONICITY - the score must move the way a policymaker expects
# ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("status", list(DeliveryStatus))
def test_more_population_never_lowers_the_score(status: DeliveryStatus):
    small = score_cluster(make_cluster(population=10_000), status, CFG)
    large = score_cluster(make_cluster(population=80_000), status, CFG)
    assert large.final_score >= small.final_score


@pytest.mark.parametrize("status", list(DeliveryStatus))
def test_higher_severity_never_lowers_the_score(status: DeliveryStatus):
    mild = score_cluster(make_cluster(severity=2.0), status, CFG)
    severe = score_cluster(make_cluster(severity=5.0), status, CFG)
    assert severe.final_score >= mild.final_score


@pytest.mark.parametrize("status", list(DeliveryStatus))
def test_higher_deprivation_never_lowers_the_score(status: DeliveryStatus):
    well_off = score_cluster(make_cluster(deprivation=0.1), status, CFG)
    deprived = score_cluster(make_cluster(deprivation=0.9), status, CFG)
    assert deprived.final_score >= well_off.final_score


def test_repeat_demand_over_more_months_raises_persistence():
    one_off = compute_persistence(make_cluster(months=1))
    chronic = compute_persistence(make_cluster(months=12))
    assert chronic > one_off


def test_persistence_is_damped_not_linear():
    """A ward must not win on complaint volume alone - that is the grievance-dashboard trap."""
    p1 = compute_persistence(make_cluster(months=1))
    p12 = compute_persistence(make_cluster(months=12))
    assert p12 < p1 * 12, "persistence must be log-damped, not linear"


def test_higher_cost_lowers_the_score():
    cheap = score_cluster(make_cluster(cost=1_000_000.0), DeliveryStatus.NO_PRIOR_SANCTION, CFG)
    dear = score_cluster(make_cluster(cost=50_000_000.0), DeliveryStatus.NO_PRIOR_SANCTION, CFG)
    assert dear.final_score < cheap.final_score


def test_population_is_log_scaled_not_linear():
    """Otherwise every recommendation is a big-city ward and rural need never surfaces."""
    n_small = compute_need(make_cluster(population=5_000), CFG)
    n_large = compute_need(make_cluster(population=50_000), CFG)
    assert n_large < n_small * 10


# ---------------------------------------------------------------------------------------
# STATUS AGGREGATION - several works, one cluster verdict
# ---------------------------------------------------------------------------------------

def test_no_related_works_means_never_funded_not_unknown():
    assert aggregate_delivery_status([]) is DeliveryStatus.NO_PRIOR_SANCTION


def test_one_undelivered_work_dominates_several_delivered_ones():
    """One delivered road does not cancel an undelivered drain in the same ward."""
    statuses = [
        DeliveryStatus.DELIVERED_RESOLVED,
        DeliveryStatus.DELIVERED_RESOLVED,
        DeliveryStatus.NOT_VISIBLE_PERSISTS,
    ]
    assert aggregate_delivery_status(statuses) is DeliveryStatus.NOT_VISIBLE_PERSISTS


def test_withheld_verdict_does_not_outrank_a_real_finding():
    statuses = [DeliveryStatus.UNKNOWN, DeliveryStatus.DELIVERED_PERSISTS]
    assert aggregate_delivery_status(statuses) is DeliveryStatus.DELIVERED_PERSISTS


def test_all_delivered_and_resolved_aggregates_to_suppression():
    statuses = [DeliveryStatus.DELIVERED_RESOLVED, DeliveryStatus.DELIVERED_RESOLVED]
    assert aggregate_delivery_status(statuses) is DeliveryStatus.DELIVERED_RESOLVED


# ---------------------------------------------------------------------------------------
# TRANSPARENCY - spec section 4: no black-box scores
# ---------------------------------------------------------------------------------------

def test_score_breakdown_reproduces_the_final_score():
    """Every term is exposed, and the exposed terms must actually produce the number shown."""
    cluster = make_cluster()
    b = score_cluster(cluster, DeliveryStatus.NOT_VISIBLE_PERSISTS, CFG)
    cost_crore = b.estimated_cost_inr / 1_00_00_000
    recomputed = (b.need * b.persistence * b.delivery_multiplier) / cost_crore
    assert b.final_score == pytest.approx(recomputed)


def test_breakdown_reports_the_status_it_was_scored_with():
    b = score_cluster(make_cluster(), DeliveryStatus.DELIVERED_PERSISTS, CFG)
    assert b.delivery_status is DeliveryStatus.DELIVERED_PERSISTS
    assert b.delivery_multiplier == DELIVERY_MULTIPLIER[DeliveryStatus.DELIVERED_PERSISTS]
