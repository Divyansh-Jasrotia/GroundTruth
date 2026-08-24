"""Spine tests: the pipeline runs end to end on stubs, and the demo beat actually lands.

S1's exit criteria live here. The second half of this file asserts the spec section 9 video
beat (1:50-2:40) - "two clusters look equally hot; one has three funded works and a
persistent problem" - so the demo cannot silently stop working while we build the real stages.
"""

from __future__ import annotations

import time

import pytest

from groundtruth.config import STAGE_ORDER, load_config
from groundtruth.contracts import DeliveryStatus
from groundtruth.run import run_pipeline
from groundtruth.stages.base import build_pipeline

CONFIG = "configs/demo.yaml"


@pytest.fixture(scope="module")
def state():
    return run_pipeline(CONFIG, force_stub=True)


# ---------------------------------------------------------------------------------------
# S1 EXIT CRITERIA
# ---------------------------------------------------------------------------------------

def test_spine_produces_recommendations(state):
    assert state.recommendations, "the Spine must always produce a ranked list"


def test_spine_runs_every_stage(state):
    assert set(state.stage_modes) == set(STAGE_ORDER)


def test_spine_completes_quickly():
    """S1 exit criterion: under 5 seconds. It should be milliseconds on stubs."""
    started = time.perf_counter()
    run_pipeline(CONFIG, force_stub=True)
    assert time.perf_counter() - started < 5.0


def test_ranks_are_dense_and_ordered(state):
    assert [r.rank for r in state.recommendations] == list(
        range(1, len(state.recommendations) + 1)
    )
    scores = [r.score for r in state.recommendations]
    assert scores == sorted(scores, reverse=True)


def test_every_stage_resolves_even_when_config_requests_real():
    """The fallback that makes side plans buildable in any order.

    A config asking for "real" on a stage whose module does not exist yet must fall back
    rather than crash - otherwise one unfinished side plan blocks the whole build.

    This test has to keep passing as side plans land, so it asserts the INVARIANT (every
    stage resolves to something callable, and every fallback states a reason) rather than
    counting how many stubs happen to remain today.
    """
    cfg = load_config(CONFIG)
    for stage in STAGE_ORDER:
        cfg.stages[stage] = "real"
    resolved = build_pipeline(cfg, force_stub=False)

    assert len(resolved) == len(STAGE_ORDER)
    for name, fn, resolution in resolved:
        assert callable(fn), f"{name} did not resolve to anything runnable"
        assert resolution.actual in ("real", "stub")
        if resolution.actual == "stub":
            assert resolution.fell_back is True
            assert resolution.reason, f"{name} fell back without saying why"
        else:
            assert resolution.fell_back is False


def test_force_stub_overrides_a_config_that_asks_for_real():
    """--stub must be absolute, so a demo can always be forced onto known-good fixtures."""
    cfg = load_config(CONFIG)
    for stage in STAGE_ORDER:
        cfg.stages[stage] = "real"
    for name, _fn, resolution in build_pipeline(cfg, force_stub=True):
        assert resolution.actual == "stub", f"{name} ignored force_stub"


# ---------------------------------------------------------------------------------------
# TRACEABILITY - spec section 4: no black-box scores
# ---------------------------------------------------------------------------------------

def test_every_recommendation_traces_to_at_least_one_citizen_record(state):
    """The design rule of the whole system, enforced instead of hoped for."""
    for rec in state.recommendations:
        assert rec.why.citizen_evidence, (
            f"{rec.recommendation_id} has no citizen evidence behind it"
        )


def test_every_recommendation_exposes_its_full_score_breakdown(state):
    for rec in state.recommendations:
        b = rec.why.score_breakdown
        assert b.need > 0 and b.persistence > 0 and b.estimated_cost_inr > 0
        assert b.delivery_status is rec.delivery_status


def test_sample_data_is_labelled_on_every_recommendation(state):
    """Spec section 11: never let synthetic data pass as real."""
    for rec in state.recommendations:
        assert rec.is_sample_data is True
        assert any("sample data" in c.lower() for c in rec.why.caveats)


def test_stub_output_admits_it_is_stubbed(state):
    """A demo that cannot tell you what was stubbed will eventually mislead someone."""
    assert any("no model was called" in c for c in state.recommendations[0].why.caveats)


# ---------------------------------------------------------------------------------------
# PRIVACY AT THE OUTPUT BOUNDARY (spec section 6)
# ---------------------------------------------------------------------------------------

FORBIDDEN_PUBLIC_KEYS = {
    "citizen_ref", "lat", "lon", "raw_text", "locality_text", "media_uri",
}


def _all_keys(obj) -> set[str]:
    """Every key anywhere in a nested structure. Substring matching on a repr is not
    good enough - 'lat' appears inside 'population_served'."""
    found: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(k)
            found |= _all_keys(v)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            found |= _all_keys(item)
    return found


def test_public_view_never_leaks_citizen_identifiers_or_coordinates(state):
    for rec in state.recommendations:
        leaked = _all_keys(rec.public_view()) & FORBIDDEN_PUBLIC_KEYS
        assert not leaked, f"{rec.recommendation_id} leaks {sorted(leaked)} in public_view"


def test_public_view_keeps_the_delivery_flag_and_caveats(state):
    """Transparency must survive the privacy filter, not be stripped along with it."""
    top = state.recommendations[0].public_view()
    assert top["delivery_status"]
    assert top["delivery_label"]
    assert top["caveats"]


# ---------------------------------------------------------------------------------------
# THE DEMO BEAT (spec section 9, 1:50-2:40)
# ---------------------------------------------------------------------------------------

def _by_ward(state, needle: str):
    for rec in state.recommendations:
        if needle in (rec.location.ward or ""):
            return rec
    raise AssertionError(f"no recommendation for ward matching {needle!r}")


def test_the_funded_but_undelivered_ward_ranks_first(state):
    top = state.recommendations[0]
    assert top.delivery_status is DeliveryStatus.NOT_VISIBLE_PERSISTS
    assert top.delivery_label == "FUNDED BUT UNDELIVERED"


def test_undelivered_ward_outranks_its_near_identical_twin(state):
    """The money shot. Kasba Peth and Yerwada differ only in delivery evidence."""
    flagged = _by_ward(state, "Kasba Peth")
    twin = _by_ward(state, "Yerwada")

    assert flagged.category is twin.category
    assert abs(flagged.population_served - twin.population_served) < 2_000
    assert abs(flagged.why.score_breakdown.need - twin.why.score_breakdown.need) < 0.5
    assert flagged.rank < twin.rank, (
        "the ward with three funded works and a persistent problem must outrank its twin"
    )


def test_the_delivered_ward_is_pushed_to_the_bottom(state):
    """A genuinely solved problem should not keep consuming budget."""
    delivered = _by_ward(state, "Aundh")
    assert delivered.delivery_status is DeliveryStatus.DELIVERED_RESOLVED
    assert delivered.rank == len(state.recommendations)


def test_unverifiable_work_classes_are_reported_as_withheld_not_guessed(state):
    """Spec section 11 in the output surface, not just in the type system."""
    kothrud = _by_ward(state, "Kothrud")
    withheld = [s for s in kothrud.why.past_sanctions if s["assessment_withheld"]]
    assert withheld, "the unverifiable-class work in Kothrud must be reported as withheld"
    assert kothrud.delivery_status is DeliveryStatus.UNKNOWN
    assert any("not visually verifiable" in c for c in kothrud.why.caveats)


def test_flagged_ward_shows_the_money_that_was_already_spent(state):
    """The policymaker-facing fact: this ward already received N sanctions worth Rs X."""
    flagged = _by_ward(state, "Kasba Peth")
    assert len(flagged.why.past_sanctions) == 3
    total = sum(s["sanctioned_amount_inr"] for s in flagged.why.past_sanctions)
    assert total > 10_000_000
    for sanction in flagged.why.past_sanctions:
        assert sanction["portal_claimed_status"] == "Completed"
        assert sanction["assessed_delivery_status"] == "not_visible_persists"
