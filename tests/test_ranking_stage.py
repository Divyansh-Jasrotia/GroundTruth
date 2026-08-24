"""S8 ranking: the property tests, and the guard against inventing a delivery finding.

The exit criteria are here: funded-undelivered outranks no-prior-sanction at equal need,
ranking is monotonic in population and severity, and EVERY recommendation traces to at least
one citizen record. Spec §4 calls that last one the product's credibility, so it is asserted
for every recommendation rather than sampled.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from groundtruth.config import load_config
from groundtruth.contracts import (
    Channel,
    DeliveryEvidence,
    DeliveryStatus,
    DemandCategory,
    DemandCluster,
    DemandRecord,
    EvidenceType,
    LocationRef,
    SanctionedWork,
)
from groundtruth.stages import rank
from groundtruth.stages.base import PipelineState
from tests.test_verification import REPO

WARD = "Kodad"


@pytest.fixture
def cfg():
    return load_config(REPO / "configs" / "nalgonda.yaml")


def record(rid: str, ward: str = WARD, severity: int = 3, month: int = 6):
    return DemandRecord(
        record_id=rid, received_at=datetime(2024, month, 10),
        channel=Channel.WHATSAPP, evidence_type=EvidenceType.TEXT, source_language="te",
        citizen_ref="hashed-abc123", raw_text="రోడ్డు లేదు",
        text_normalised_en="there is no road", category=DemandCategory.ROAD,
        severity=severity,
        location=LocationRef(state="Telangana", district="Suryapet", ward=ward,
                             lat=17.0, lon=79.9),
        is_sample_data=True,
    )


def cluster(cid: str, *, ward: str = WARD, population: int = 40_000, severity: float = 3.0,
            months: int = 6, n: int = 12, works: list[str] | None = None):
    return DemandCluster(
        cluster_id=cid,
        location=LocationRef(state="Telangana", district="Suryapet", ward=ward,
                             lat=17.0, lon=79.9),
        category=DemandCategory.ROAD,
        record_ids=[f"{cid}-r{i}" for i in range(n)],
        demand_count=n, mean_severity=severity, distinct_months=months,
        population_served=population, deprivation_index=0.5,
        related_work_ids=works or [],
        is_sample_data=True,
    )


def work(wid: str, ward: str = WARD):
    return SanctionedWork(
        work_id=wid, work_name_raw="Construction of roads, link roads and pathways",
        district="Suryapet", sanctioned_amount_inr=400_000.0, sanction_date=date(2023, 6, 1),
        reported_status="Completed", work_class="road", work_class_basis="test",
        location=LocationRef(state="Telangana", district="Suryapet", ward=ward,
                             lat=17.0, lon=79.9, location_uncertain=False),
    )


def stub_evidence(wid: str, status=DeliveryStatus.NOT_VISIBLE_PERSISTS):
    """What the verify STUB emits: a verdict-shaped object with no model behind it."""
    return DeliveryEvidence(
        work_id=wid, class_supported=True, status=status, work_class="road",
        imagery_provider="stub", reasoning="STUB VERDICT", confidence=0.0,
    )


def real_evidence(wid: str, status=DeliveryStatus.NOT_VISIBLE_PERSISTS):
    return DeliveryEvidence(
        work_id=wid, class_supported=True, status=status, work_class="road",
        imagery_provider="curated", vision_model="gemini-3.7-flash",
        imagery_before_date=date(2023, 1, 1), imagery_after_date=date(2024, 6, 1),
        reasoning="no new carriageway visible", confidence=0.8,
    )


def _run(cfg, clusters, works=(), evidence=None, records=None, verify_mode="stub",
         monkeypatch=None):
    state = PipelineState(config=cfg)
    state.clusters = list(clusters)
    state.works = list(works)
    state.evidence = dict(evidence or {})
    state.stage_modes = {"verify": verify_mode}
    state.records = records if records is not None else [
        record(rid) for c in clusters for rid in c.record_ids
    ]
    if monkeypatch is not None:
        monkeypatch.setattr(rank, "generate_json", lambda *a, **k: {"justifications": []})
    return rank.run(state)


# ---------------------------------------------------------------------------------------
# The bug that reached the output
# ---------------------------------------------------------------------------------------
def test_a_stub_verdict_is_not_a_real_verdict():
    """The root cause: class_supported is True on stub evidence, so it cannot be the test."""
    assert rank.has_real_verdict(stub_evidence("w1")) is False
    assert rank.has_real_verdict(real_evidence("w1")) is True
    assert rank.has_real_verdict(None) is False


def test_the_exact_sentence_that_escaped_is_now_rejected():
    """Regression. This was written for a run where no imagery existed at all."""
    bad = ("Citizens filed 57 reports regarding drainage. Imagery analysis indicates that the "
           "project was funded but undelivered.")
    assert rank._acceptable(bad, {"delivery_finding": None}) is False


@pytest.mark.parametrize("text", [
    "Satellite imagery shows nothing was built at the site.",
    "The work was never built according to remote sensing.",
    "Aerial comparison confirms the road was built.",
    "The project remains undelivered.",
])
def test_no_delivery_language_survives_when_nothing_was_assessed(text):
    assert rank._acceptable(text, {"delivery_finding": None}) is False


def test_delivery_language_is_allowed_when_a_real_verdict_exists():
    text = "Imagery analysis indicates no construction at the site."
    assert rank._acceptable(text, {"delivery_finding": "funded but undelivered"}) is True


def test_a_stubbed_verify_forces_the_placeholder_caveat(cfg, monkeypatch):
    out = _run(cfg, [cluster("c1", works=["w1"])], [work("w1")],
               {"w1": stub_evidence("w1")}, verify_mode="stub", monkeypatch=monkeypatch)
    caveats = " ".join(out.recommendations[0].why.caveats)
    assert "STUB PLACEHOLDERS" in caveats
    assert "must not be reported as a finding" in caveats


def test_a_stub_verdict_does_not_licence_the_model_to_mention_imagery(cfg, monkeypatch):
    """The prompt rule, not just the output filter, has to flip."""
    captured = {}

    def fake(prompt, schema, **kw):
        captured["prompt"] = prompt
        return {"justifications": []}

    monkeypatch.setattr(rank, "generate_json", fake)
    _run(cfg, [cluster("c1", works=["w1"])], [work("w1")], {"w1": stub_evidence("w1")})
    assert "NO delivery finding exists" in captured["prompt"]


# ---------------------------------------------------------------------------------------
# The exit-criterion properties
# ---------------------------------------------------------------------------------------
def test_funded_but_undelivered_outranks_no_prior_sanction_at_equal_need(cfg, monkeypatch):
    """The product's whole thesis, as an assertion."""
    flagged = cluster("flagged", works=["w1"])
    clean = cluster("clean")
    out = _run(cfg, [flagged, clean], [work("w1")],
               {"w1": real_evidence("w1")}, verify_mode="real", monkeypatch=monkeypatch)
    ranks = {r.cluster_id: r.rank for r in out.recommendations}
    assert ranks["flagged"] < ranks["clean"]
    top = next(r for r in out.recommendations if r.cluster_id == "flagged")
    assert top.delivery_status is DeliveryStatus.NOT_VISIBLE_PERSISTS


def test_ranking_is_monotonic_in_population(cfg, monkeypatch):
    small = cluster("small", ward="Mothey", population=20_000)
    big = cluster("big", ward=WARD, population=45_000)
    out = _run(cfg, [small, big], monkeypatch=monkeypatch)
    ranks = {r.cluster_id: r.rank for r in out.recommendations}
    assert ranks["big"] < ranks["small"]


def test_ranking_is_monotonic_in_severity(cfg, monkeypatch):
    mild = cluster("mild", severity=1.5)
    severe = cluster("severe", severity=4.8)
    out = _run(cfg, [mild, severe], monkeypatch=monkeypatch)
    ranks = {r.cluster_id: r.rank for r in out.recommendations}
    assert ranks["severe"] < ranks["mild"]


def test_every_recommendation_traces_to_at_least_one_citizen_record(cfg, monkeypatch):
    """Spec §4: no black-box scores. This is the product's credibility, so it is universal."""
    clusters = [cluster(f"c{i}", severity=1.0 + i) for i in range(6)]
    out = _run(cfg, clusters, monkeypatch=monkeypatch)
    assert len(out.recommendations) == 6
    for rec in out.recommendations:
        assert rec.why.citizen_evidence, f"{rec.recommendation_id} has no citizen evidence"
        assert rec.why.citizen_evidence[0]["record_id"]


def test_every_recommendation_has_a_justification(cfg, monkeypatch):
    """Even with the model returning nothing, the deterministic sentence is always present."""
    out = _run(cfg, [cluster(f"c{i}") for i in range(3)], monkeypatch=monkeypatch)
    for rec in out.recommendations:
        assert rec.why.justification_text
        assert len(rec.why.justification_text) > 20


def test_the_score_breakdown_matches_the_spec_formula(cfg, monkeypatch):
    from groundtruth.scoring import score_cluster

    c = cluster("c1")
    out = _run(cfg, [c], monkeypatch=monkeypatch)
    rec = out.recommendations[0]
    expected = score_cluster(c, DeliveryStatus.NO_PRIOR_SANCTION, cfg.scoring)
    assert rec.score == pytest.approx(expected.final_score)
    assert rec.why.score_breakdown.need == pytest.approx(expected.need)


def test_clusters_below_the_demand_floor_are_not_recommendable(cfg, monkeypatch):
    out = _run(cfg, [cluster("tiny", n=1), cluster("ok", n=12)], monkeypatch=monkeypatch)
    assert [r.cluster_id for r in out.recommendations] == ["ok"]


def test_ranking_is_deterministic(cfg, monkeypatch):
    clusters = [cluster(f"c{i}", severity=3.0) for i in range(5)]
    first = _run(cfg, clusters, monkeypatch=monkeypatch)
    second = _run(cfg, list(reversed(clusters)), monkeypatch=monkeypatch)
    assert [r.cluster_id for r in first.recommendations] == \
           [r.cluster_id for r in second.recommendations]


# ---------------------------------------------------------------------------------------
# Degradation
# ---------------------------------------------------------------------------------------
def test_the_list_survives_the_model_being_unavailable(cfg, monkeypatch):
    from groundtruth.gemini import GeminiKeyMissing

    def boom(*a, **k):
        raise GeminiKeyMissing("no key")

    monkeypatch.setattr(rank, "generate_json", boom)
    out = _run(cfg, [cluster("c1"), cluster("c2")])
    assert len(out.recommendations) == 2
    assert all(r.why.justification_text for r in out.recommendations)
    assert any("justification unavailable" in n for n in out.notes)


def test_a_work_answering_a_different_need_is_context_not_a_verdict(cfg, monkeypatch):
    """A pipeline sanction must not decide a road cluster's delivery status."""
    pipe = SanctionedWork(
        work_id="w9", work_name_raw="Laying of water supply pipeline",
        district="Suryapet", sanctioned_amount_inr=400_000.0,
        sanction_date=date(2023, 6, 1), reported_status="Completed",
        work_class="pipeline", work_class_basis="test",
        location=LocationRef(state="Telangana", district="Suryapet", ward=WARD,
                             lat=17.0, lon=79.9, location_uncertain=False),
    )
    out = _run(cfg, [cluster("c1", works=["w9"])], [pipe],
               {"w9": real_evidence("w9")}, verify_mode="real", monkeypatch=monkeypatch)
    rec = out.recommendations[0]
    assert rec.delivery_status is DeliveryStatus.NO_PRIOR_SANCTION
    listed = rec.why.past_sanctions[0]
    assert listed["answers_this_demand"] is False
    assert any("different need" in c for c in rec.why.caveats)
