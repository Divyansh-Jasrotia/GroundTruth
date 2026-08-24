"""S9 delivery verification: the four gates, and the refusal to guess.

The product's central claim is an accusation about public money. Every test here exists to
make sure the system can only make it when it has actually looked.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest

from groundtruth import detectability
from groundtruth.config import load_config
from groundtruth.contracts import (
    Channel,
    DeliveryEvidence,
    DeliveryStatus,
    DemandCategory,
    DemandRecord,
    EvidenceType,
    LocationRef,
    SanctionedWork,
    was_actually_sanctioned,
)
from groundtruth.imagery import (
    CuratedPairs,
    EarthEngineProvider,
    ImageryPair,
    NullProvider,
    get_provider,
)
from groundtruth.stages import verify
from groundtruth.stages.base import PipelineState

REPO = Path(__file__).resolve().parents[1]


def work(
    work_id: str = "w1",
    *,
    name: str = "Construction of roads, link roads, pathways",
    work_class: str | None = "road",
    amount: float | None = 400_000.0,
    status: str = "Completed",
    sanction: date | None = date(2023, 6, 1),
    ward: str = "Kodad",
) -> SanctionedWork:
    return SanctionedWork(
        work_id=work_id,
        work_name_raw=name,
        district="Suryapet",
        sanctioned_amount_inr=amount,
        sanction_date=sanction,
        reported_status=status,
        work_class=work_class,
        work_class_basis="test",
        location=LocationRef(state="Telangana", district="Suryapet", ward=ward,
                             lat=17.0, lon=79.9, location_uncertain=False),
    )


def demand(ward: str = "Kodad", when: datetime = datetime(2024, 8, 1)) -> DemandRecord:
    return DemandRecord(
        record_id="r1", received_at=when, channel=Channel.WHATSAPP,
        evidence_type=EvidenceType.TEXT, source_language="te", citizen_ref="hashed-abc123",
        raw_text="the road is still not built", text_normalised_en="the road is still not built",
        category=DemandCategory.ROAD, severity=4,
        location=LocationRef(state="Telangana", district="Suryapet", ward=ward,
                             lat=17.0, lon=79.9),
    )


# ---------------------------------------------------------------------------------------
# Detectability - the guard that says a village road is invisible from space
# ---------------------------------------------------------------------------------------
def test_a_typical_village_road_is_invisible_in_free_imagery():
    """The single most important number in S9. Rs 4 lakh is the national MPLADS median."""
    at_free = detectability.assess("road", 400_000, detectability.SENTINEL2_M)
    assert at_free.detectable is False
    assert at_free.pixels_across < 1.0


def test_the_same_road_is_visible_at_sub_metre_resolution():
    at_fine = detectability.assess("road", 400_000, detectability.SUBMETRE_M)
    assert at_fine.detectable is True
    assert at_fine.pixels_across >= detectability.MIN_PIXELS_ACROSS


def test_spending_more_on_a_road_does_not_make_it_visible():
    """Width decides visibility, and money buys length. This is why the guard is robust."""
    cheap = detectability.assess("road", 400_000, detectability.SENTINEL2_M)
    dear = detectability.assess("road", 50_000_000, detectability.SENTINEL2_M)
    assert cheap.pixels_across == pytest.approx(dear.pixels_across)
    assert dear.detectable is False


def test_a_large_building_is_visible_where_a_small_one_is_not():
    """Area works DO scale with cost, so the guard must not treat them like roads."""
    small = detectability.assess("building", 400_000, detectability.SENTINEL2_M)
    large = detectability.assess("building", 18_460_000, detectability.SENTINEL2_M)
    assert small.detectable is False
    assert large.detectable is True


def test_waterlogging_extent_does_not_depend_on_a_sanctioned_amount():
    """Flooding is observed, not built. Gating it on cost would refuse the one class that works."""
    assert detectability.assess("waterlogging_extent", None, detectability.SENTINEL2_M).detectable


def test_an_unknown_class_is_refused_rather_than_assumed_visible():
    assessed = detectability.assess(None, 400_000, detectability.SUBMETRE_M)
    assert assessed.detectable is False
    assert "no work class" in assessed.basis


def test_the_basis_always_states_the_arithmetic():
    """A refusal a policymaker cannot interrogate is not much better than a guess."""
    a = detectability.assess("road", 400_000, detectability.SENTINEL2_M)
    assert "pixels across" in a.basis and "m/pixel or finer is required" in a.basis


# ---------------------------------------------------------------------------------------
# Imagery providers
# ---------------------------------------------------------------------------------------
def test_the_default_provider_supplies_nothing_and_admits_it():
    p = NullProvider()
    assert p.pair_for("anything") is None
    # Infinite resolution means the detectability gate also refuses - a provider with no
    # imagery must never look like a provider with excellent imagery.
    assert detectability.assess("building", 10_000_000, p.resolution_m).detectable is False


def test_unknown_provider_names_fail_loudly():
    with pytest.raises(ValueError, match="Unknown imagery provider"):
        get_provider("magic-satellite")


def test_earth_engine_is_declared_but_not_pretended():
    with pytest.raises(NotImplementedError, match="S16"):
        EarthEngineProvider().pair_for("w1")


def test_a_pair_must_bracket_the_sanction_date():
    pair = ImageryPair("w1", "b.png", "a.png", date(2023, 1, 1), date(2024, 1, 1), 0.5, "t")
    assert pair.brackets(date(2023, 6, 1)) is True
    assert pair.brackets(date(2022, 1, 1)) is False   # sanctioned before the 'before' image
    assert pair.brackets(date(2025, 1, 1)) is False   # sanctioned after the 'after' image
    assert pair.brackets(None) is False


def _manifest(tmp_path: Path, pairs: list[dict], **top) -> Path:
    body = {"provider": "test", "resolution_m": 0.5, "pairs": pairs}
    body.update(top)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def test_a_manifest_without_a_resolution_refuses_everything(tmp_path):
    """A guard that cannot run must not silently pass."""
    path = tmp_path / "m.json"
    path.write_text(json.dumps({"provider": "t", "pairs": []}), encoding="utf-8")
    provider = CuratedPairs(path)
    assert provider.resolution_m == float("inf")
    assert any("no resolution_m" in p for p in provider.problems)


def test_a_reversed_pair_is_rejected(tmp_path):
    path = _manifest(tmp_path, [{
        "work_id": "w1", "before_uri": "b.png", "after_uri": "a.png",
        "before_date": "2024-01-01", "after_date": "2023-01-01",
    }])
    provider = CuratedPairs(path)
    assert len(provider) == 0
    assert any("not later than" in p for p in provider.problems)


def test_a_malformed_pair_is_skipped_without_killing_the_manifest(tmp_path):
    path = _manifest(tmp_path, [
        {"work_id": "bad", "before_uri": "b.png"},
        {"work_id": "good", "before_uri": "b.png", "after_uri": "a.png",
         "before_date": "2023-01-01", "after_date": "2024-01-01", "truth": "built"},
    ])
    provider = CuratedPairs(path)
    assert len(provider) == 1
    assert provider.pair_for("good").truth == "built"


# ---------------------------------------------------------------------------------------
# The four gates
# ---------------------------------------------------------------------------------------
@pytest.fixture
def cfg():
    return load_config(REPO / "configs" / "nalgonda.yaml")


def _run(cfg, works, records=()):
    state = PipelineState(config=cfg)
    state.works = list(works)
    state.records = list(records)
    return verify.run(state)


def test_gate_1_an_unsanctioned_proposal_never_gets_a_verdict(cfg):
    out = _run(cfg, [work(status="Unsanctioned")])
    ev = out.evidence["w1"]
    assert ev.status is DeliveryStatus.UNKNOWN
    assert ev.class_supported is False
    assert "never sanctioned" in ev.reasoning


def test_gate_2_an_invisible_class_never_gets_a_verdict(cfg):
    """Spec section 11: never claim to detect a drain."""
    out = _run(cfg, [work(work_class="drain", name="Construction of covered drain")])
    ev = out.evidence["w1"]
    assert ev.status is DeliveryStatus.UNKNOWN
    assert "not visually verifiable" in ev.reasoning


def test_gate_3_a_work_too_small_for_the_imagery_gets_no_verdict(cfg, monkeypatch):
    # Pin the provider rather than trusting the committed config: once nalgonda.yaml switched
    # to `curated`, this test silently started exercising gate 4 instead of gate 3.
    monkeypatch.setattr(cfg.imagery, "provider", "none")   # 'none' => infinite m/px
    out = _run(cfg, [work()])
    ev = out.evidence["w1"]
    assert ev.status is DeliveryStatus.UNKNOWN
    assert "too small to resolve" in ev.reasoning


def test_gate_4_no_imagery_means_no_verdict(cfg, tmp_path, monkeypatch):
    """Passes the size gate, but there is still no picture to look at."""
    path = _manifest(tmp_path, [])
    monkeypatch.setattr(cfg.imagery, "provider", "curated")
    monkeypatch.setattr(cfg.imagery, "manifest_path", str(path))
    out = _run(cfg, [work()])
    ev = out.evidence["w1"]
    assert ev.status is DeliveryStatus.UNKNOWN
    assert "no before/after imagery" in ev.reasoning


def test_gate_4_imagery_that_does_not_bracket_the_sanction_is_refused(cfg, tmp_path, monkeypatch):
    path = _manifest(tmp_path, [{
        "work_id": "w1", "before_uri": "b.png", "after_uri": "a.png",
        "before_date": "2019-01-01", "after_date": "2020-01-01",
    }])
    monkeypatch.setattr(cfg.imagery, "provider", "curated")
    monkeypatch.setattr(cfg.imagery, "manifest_path", str(path))
    out = _run(cfg, [work(sanction=date(2023, 6, 1))])
    assert "does not bracket the sanction date" in out.evidence["w1"].reasoning


def test_a_run_that_verified_nothing_says_so_unmistakably(cfg):
    out = _run(cfg, [work(), work("w2")])
    assert any("NOTHING was verified against imagery" in n for n in out.notes)


# ---------------------------------------------------------------------------------------
# The verdict itself
# ---------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "built,persists,expected",
    [
        ("no", True, DeliveryStatus.NOT_VISIBLE_PERSISTS),   # the product's central case
        ("no", False, DeliveryStatus.UNKNOWN),               # nothing built, nobody asking
        ("yes", True, DeliveryStatus.DELIVERED_PERSISTS),    # built, and it did not work
        ("yes", False, DeliveryStatus.DELIVERED_RESOLVED),
        ("unclear", True, DeliveryStatus.UNKNOWN),
    ],
)
def test_imagery_alone_never_decides_the_verdict(built, persists, expected):
    """Whether citizens are still complaining is half the answer, and imagery cannot supply it."""
    assert verify._status_from(built, persists) is expected


def test_demand_after_the_sanction_date_counts_as_persisting(cfg):
    state = PipelineState(config=cfg)
    state.works = [work(sanction=date(2023, 6, 1))]
    state.records = [demand(when=datetime(2024, 8, 1))]
    assert verify._demand_persists(state.works[0], state) is True


def test_demand_before_the_sanction_date_does_not_count(cfg):
    state = PipelineState(config=cfg)
    state.works = [work(sanction=date(2023, 6, 1))]
    state.records = [demand(when=datetime(2022, 1, 1))]
    assert verify._demand_persists(state.works[0], state) is False


def test_demand_in_another_ward_does_not_count(cfg):
    state = PipelineState(config=cfg)
    state.works = [work(ward="Kodad", sanction=date(2023, 6, 1))]
    state.records = [demand(ward="Mothey", when=datetime(2024, 8, 1))]
    assert verify._demand_persists(state.works[0], state) is False


def test_unsanctioned_status_detection():
    assert was_actually_sanctioned("Completed") is True
    assert was_actually_sanctioned("Unsanctioned") is False
    assert was_actually_sanctioned("") is False
    assert was_actually_sanctioned(None) is False


# ---------------------------------------------------------------------------------------
# Labels and scoring: a refusal is never a free point
# ---------------------------------------------------------------------------------------
def _load_script(name: str):
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_unclear_is_a_real_label_and_provenance_travels_with_it(tmp_path):
    """'unclear' records that someone looked and could not decide. It must load, and the
    statement of who labelled must be available wherever an accuracy figure could print."""
    path = _manifest(
        tmp_path,
        [{"work_id": "w1", "before_uri": "b.png", "after_uri": "a.png",
          "before_date": "2023-01-01", "after_date": "2024-01-01", "truth": "unclear"}],
        truth_provenance="labelled by an AI, not a site visit",
    )
    provider = CuratedPairs(path)
    assert provider.pair_for("w1").truth == "unclear"
    assert provider.truth_provenance == "labelled by an AI, not a site visit"


def _ev(work_id: str, status: DeliveryStatus) -> DeliveryEvidence:
    return DeliveryEvidence(work_id=work_id, class_supported=True, status=status,
                            vision_model="test", confidence=0.9)


def test_a_refusal_is_not_scored_as_a_correct_not_built_call():
    """The bug this guards: comparing `verdict is DELIVERED` with `label is built` scores
    every UNKNOWN as a correct not_built. A verifier that refuses everything would then be
    100% accurate against a labeller who saw nothing."""
    ev = _load_script("eval_verification")
    truths = {
        "refused": "not_built",   # model said UNKNOWN -> must not count as a hit
        "hit_nb": "not_built",    # model said not visible -> hit
        "hit_b": "built",         # model said delivered -> hit
        "miss": "not_built",      # model said delivered -> miss
        "undecided": "unclear",   # labeller could not decide -> excluded entirely
    }
    evidence = {
        "refused": _ev("refused", DeliveryStatus.UNKNOWN),
        "hit_nb": _ev("hit_nb", DeliveryStatus.NOT_VISIBLE_PERSISTS),
        "hit_b": _ev("hit_b", DeliveryStatus.DELIVERED_RESOLVED),
        "miss": _ev("miss", DeliveryStatus.DELIVERED_RESOLVED),
        "undecided": _ev("undecided", DeliveryStatus.UNKNOWN),
    }
    tally = ev.score_labelled(truths, evidence)
    assert tally == {"decided": 3, "refused": 1, "hits": 2}


def test_an_all_refusal_run_scores_nothing_rather_than_everything():
    ev = _load_script("eval_verification")
    truths = {"a": "not_built", "b": "not_built", "c": "built"}
    evidence = {k: _ev(k, DeliveryStatus.UNKNOWN) for k in truths}
    tally = ev.score_labelled(truths, evidence)
    assert tally["decided"] == 0 and tally["refused"] == 3 and tally["hits"] == 0


def test_a_stale_before_image_is_flagged_in_the_evidence(cfg, tmp_path, monkeypatch):
    """A 2019 'before' for a 2023 sanction cannot attribute a new lane to THIS work. The
    verdict stands, but the evidence must say so where a reader will see it."""
    path = _manifest(tmp_path, [{
        "work_id": "w1", "before_uri": "b.png", "after_uri": "a.png",
        "before_date": "2019-03-06", "after_date": "2025-02-16",
    }])
    monkeypatch.setattr(cfg.imagery, "provider", "curated")
    monkeypatch.setattr(cfg.imagery, "manifest_path", str(path))
    monkeypatch.setattr(verify, "assess_pair", lambda w, p: {
        "built": "yes", "confidence": 0.9, "observation": "a new paved lane"})
    monkeypatch.setattr(verify, "model_name", lambda: "test-model")
    out = _run(cfg, [work(sanction=date(2023, 12, 5))], [demand()])
    ev = out.evidence["w1"]
    assert ev.status is DeliveryStatus.DELIVERED_PERSISTS
    assert "57 months older than the sanction" in ev.reasoning

    # A tight bracket gets no such warning.
    path2 = _manifest(tmp_path / "t", [{
        "work_id": "w1", "before_uri": "b.png", "after_uri": "a.png",
        "before_date": "2023-06-01", "after_date": "2025-02-16",
    }]) if (tmp_path / "t").mkdir() is None else None
    monkeypatch.setattr(cfg.imagery, "manifest_path", str(path2))
    out = _run(cfg, [work(sanction=date(2023, 12, 5))], [demand()])
    assert "older than the sanction" not in out.evidence["w1"].reasoning
