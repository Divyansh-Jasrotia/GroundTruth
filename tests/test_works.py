"""S2 tests: the MPLADS loader, and the classification guard that gates S9.

`classify_work` is the highest-stakes function in this file. It decides whether a delivery
verdict may be claimed at all, so a permissive bug here becomes an overclaim in the pitch
(spec section 11) and a restrictive bug silences the differentiator.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from groundtruth.config import load_config
from groundtruth.contracts import (
    UNVERIFIABLE_WORK_CLASSES,
    VERIFIABLE_WORK_CLASSES,
    DeliveryEvidence,
    DeliveryStatus,
)
from groundtruth.stages.works import _parse_amount, _parse_date, load_works_csv
from groundtruth.workclass import classify_work

SAMPLE = Path("data/sample/mplads_pune_SAMPLE.csv")


@pytest.fixture(scope="module")
def loaded():
    return load_works_csv(SAMPLE, district="Pune")


# ---------------------------------------------------------------------------------------
# CLASSIFICATION - the guard that decides whether S9 may speak
# ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("name,expected", [
    ("Widening and strengthening of internal road at Yerwada", "road"),
    ("Tar road construction at Dhankawadi", "road"),
    ("Construction of WBM road at Warje", "road"),
    ("Construction of community hall and paved area at Kasba Peth", "building"),
    ("Construction of anganwadi building at Shivajinagar", "building"),
    ("Construction of school classroom block at Katraj", "building"),
    ("Construction of compound wall for playground at Warje", "open_ground_structure"),
])
def test_visible_works_are_classified_verifiable(name: str, expected: str):
    work_class, basis = classify_work(name)
    assert work_class == expected
    assert work_class in VERIFIABLE_WORK_CLASSES
    assert basis


@pytest.mark.parametrize("name,expected", [
    ("Construction of covered drain at Kothrud", "drain"),
    ("Deepening and cleaning of nala at Katraj", "drain"),
    ("Construction of sewerage line at Bibvewadi", "drain"),
    ("Laying of water supply pipeline at Hadapsar", "pipeline"),
    ("Providing borewell with hand pump at Dhankawadi", "borewell"),
    ("Construction of tube well at Kondhwa", "borewell"),
    ("Installation of solar street light at Vishrantwadi", "street_light"),
    ("Providing and fixing of high mast street light at Bibvewadi", "street_light"),
])
def test_invisible_works_are_classified_unverifiable(name: str, expected: str):
    """Spec section 11 names these explicitly: do not claim detection for small works."""
    work_class, basis = classify_work(name)
    assert work_class == expected
    assert work_class in UNVERIFIABLE_WORK_CLASSES
    assert "no delivery verdict" in basis


def test_compound_work_is_classified_by_its_visible_component():
    """A drain-and-road work: the road is checkable even though the drain is not."""
    work_class, basis = classify_work(
        "Construction of RCC storm water drain and approach road at Kasba Peth"
    )
    assert work_class == "road"
    assert "drain" in basis
    assert "NOT covered by the delivery verdict" in basis


def test_compound_basis_names_the_component_that_was_not_assessed():
    """The why-panel must be able to tell a policymaker exactly what was left out."""
    _cls, basis = classify_work("Construction of storm water drain along main road at Kondhwa")
    assert "not visually verifiable" in basis


def test_word_boundary_prevents_false_matches():
    """'Broadening' contains 'road'. Substring matching alone would misclassify it."""
    work_class, _ = classify_work("Broadening of public awareness programme")
    assert work_class is None


def test_unrecognised_work_gets_no_class_and_no_verdict():
    work_class, basis = classify_work("Purchase of furniture for office")
    assert work_class is None
    assert "unassessable" in basis


def test_empty_work_name_is_handled():
    assert classify_work("")[0] is None
    assert classify_work("   ")[0] is None


def test_classification_feeds_the_contract_guard():
    """End to end: an unverifiable class must make DeliveryEvidence refuse a verdict."""
    work_class, _ = classify_work("Construction of covered drain at Kothrud")
    supported = work_class in VERIFIABLE_WORK_CLASSES
    assert supported is False

    import pydantic
    with pytest.raises(pydantic.ValidationError):
        DeliveryEvidence(
            work_id="w", class_supported=supported,
            status=DeliveryStatus.NOT_VISIBLE_PERSISTS, work_class=work_class,
        )


# ---------------------------------------------------------------------------------------
# CSV LOADING
# ---------------------------------------------------------------------------------------

def test_sample_file_loads(loaded):
    works, report = loaded
    assert works
    assert report["works_loaded"] == len(works)


def test_works_from_other_districts_are_excluded(loaded):
    works, report = loaded
    assert report["skipped_wrong_district"] == 2
    assert all(w.district == "Pune" for w in works)


def test_every_expected_column_was_matched(loaded):
    """A silently unmatched column becomes a silently missing field downstream."""
    _works, report = loaded
    critical = {"work_id", "work_name", "district", "amount", "sanction_date", "status"}
    assert not (critical & set(report["columns_missing"]))


def test_works_arrive_ungeocoded(loaded):
    """MPLADS publishes no coordinates. Anything claiming otherwise before S5 is a bug."""
    works, _ = loaded
    assert all(w.location.lat is None for w in works)
    assert all(w.location.location_uncertain for w in works)


def test_amounts_and_dates_are_parsed(loaded):
    works, _ = loaded
    assert all(w.sanctioned_amount_inr and w.sanctioned_amount_inr > 0 for w in works)
    assert all(w.sanction_date is not None for w in works)


def test_portal_claimed_status_is_preserved_verbatim(loaded):
    """We check this claim against evidence later - it must not be normalised away."""
    works, _ = loaded
    statuses = {w.reported_status for w in works}
    assert "Completed" in statuses


def test_every_work_carries_its_classification_basis(loaded):
    works, _ = loaded
    assert all(w.work_class_basis for w in works)


def test_sample_file_has_both_verifiable_and_unverifiable_works(loaded):
    """The demo needs both: something to assess, and something to visibly refuse to assess."""
    _works, report = loaded
    assert report["verifiable_class"] > 0
    assert report["unverifiable_class"] > 0


@pytest.mark.parametrize("raw,expected", [
    ("4800000", 4800000.0), ("48,00,000", 4800000.0), ("  1500000 ", 1500000.0),
    ("Rs. 45.5", 45.5), ("", None), ("NA", None), ("-", None), (None, None),
])
def test_amount_parsing_handles_real_world_formatting(raw, expected):
    assert _parse_amount(raw) == expected


@pytest.mark.parametrize("raw", ["14-06-2023", "2023-06-14", "14/06/2023", "14-Jun-2023"])
def test_date_parsing_accepts_the_formats_indian_exports_use(raw):
    parsed = _parse_date(raw)
    assert parsed is not None and parsed.year == 2023 and parsed.month == 6


def test_unparseable_date_returns_none_rather_than_guessing():
    assert _parse_date("sometime last year") is None
    assert _parse_date("NA") is None


# ---------------------------------------------------------------------------------------
# HONESTY OF THE SAMPLE FILE (spec section 11)
# ---------------------------------------------------------------------------------------

def test_sample_work_ids_cannot_be_mistaken_for_real_mplads_numbers(loaded):
    works, _ = loaded
    assert all(w.work_id.startswith("SAMPLE-") for w in works)


def test_sample_file_is_named_so_the_verifier_can_downgrade_it():
    assert "SAMPLE" in SAMPLE.name.upper()


def test_pune_config_points_at_a_file_that_exists():
    cfg = load_config("configs/pune.yaml")
    assert cfg.data.mplads_file
    assert Path(cfg.data.mplads_file).exists()


def test_the_demo_beat_survives_in_the_sample_data():
    """Kasba Peth must have several works all claimed complete; Yerwada must have none."""
    works, _ = load_works_csv(SAMPLE, district="Pune")
    kasba = [w for w in works if "Kasba Peth" in w.work_name_raw]
    yerwada = [w for w in works if "Yerwada" in w.work_name_raw]

    assert len(kasba) >= 3, "the flagged ward needs multiple sanctioned works"
    assert all(w.reported_status == "Completed" for w in kasba)
    assert any(w.is_verifiable_class for w in kasba), "at least one must be checkable"
    assert not yerwada, "the never-funded twin must have no sanctioned works"


# ---------------------------------------------------------------------------------------
# "with or without drainage" is a category template, not a drain
# ---------------------------------------------------------------------------------------
def test_with_or_without_drainage_does_not_make_a_road_a_drain():
    """62 of Nalgonda's 289 works carry this exact template text. Counting it as drainage let
    one road's imagery verdict flag a ward's drainage and sanitation demand as FUNDED BUT
    UNDELIVERED - a public claim about a real work, resting on nothing."""
    from groundtruth.workclass import satisfied_categories

    name = ("Construction of roads, link roads, pathways or any other road with or without "
            "drainage system")
    assert satisfied_categories(name) == frozenset({"road"})


def test_a_compound_work_that_really_names_a_drain_still_counts_for_both():
    from groundtruth.workclass import satisfied_categories

    got = satisfied_categories("Construction of RCC storm water drain and approach road")
    assert {"road", "drainage"} <= got
