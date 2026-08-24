"""S4 tests: the parts of extraction that must hold regardless of what the model says.

These deliberately do NOT call Gemini. Model quality is measured by
`scripts/eval_extraction.py` against the corpus ground truth; what is tested here is
everything around the model - the joins, the guards, and the degradation behaviour - because
those are what turn a plausible model response into a wrong recommendation.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from groundtruth.config import load_config
from groundtruth.contracts import Channel, DemandCategory, EvidenceType, hash_citizen_ref
from groundtruth.stages.base import RawSubmission
from groundtruth.stages.extract import build_records

CFG = load_config("configs/pune.yaml")
WARD = CFG.wards[0].name


def make_submission(text="no drain here", location=WARD, sub_id="sub-pune-000001"):
    return RawSubmission(
        submission_id=sub_id,
        received_at=datetime(2026, 7, 1, 10, 0),
        channel=Channel.WHATSAPP,
        evidence_type=EvidenceType.TEXT,
        citizen_ref=hash_citizen_ref("someone", "salt"),
        raw_text=text,
        declared_language="mr",
        reported_location=location,
        is_sample_data=True,
    )


GOOD_TEXT = {
    "no drain here": {
        "category": "drainage", "severity": 4, "language": "mr",
        "english": "no drain here", "confidence": 0.9,
    }
}
GOOD_LOC = {WARD: {"ward": WARD, "confidence": 0.95}}


def test_records_are_built_from_the_two_lookup_tables():
    records, unresolved = build_records([make_submission()], GOOD_TEXT, GOOD_LOC, CFG)
    assert len(records) == 1
    assert unresolved == 0
    rec = records[0]
    assert rec.category is DemandCategory.DRAINAGE
    assert rec.severity == 4
    assert rec.location.ward == WARD
    assert rec.location.lat is not None


def test_ward_coordinates_come_from_config_not_from_the_model():
    """The model resolves a NAME. Coordinates are looked up, never generated."""
    records, _ = build_records([make_submission()], GOOD_TEXT, GOOD_LOC, CFG)
    ward_cfg = CFG.ward(WARD)
    assert records[0].location.lat == ward_cfg.lat
    assert records[0].location.lon == ward_cfg.lon


def test_unresolved_location_leaves_the_record_uncertain_rather_than_guessing():
    """A wrongly placed complaint is worse than an unplaced one."""
    records, unresolved = build_records(
        [make_submission(location="somewhere else")], GOOD_TEXT, {}, CFG
    )
    assert unresolved == 1
    assert records[0].location.ward is None
    assert records[0].location.location_uncertain is True
    assert records[0].location.lat is None


def test_a_hallucinated_ward_is_dropped_not_trusted():
    """If the model invents a ward name, build_records must not place the record there."""
    records, unresolved = build_records(
        [make_submission()], GOOD_TEXT, {WARD: {"ward": "Atlantis", "confidence": 0.99}}, CFG
    )
    assert unresolved == 1
    assert records[0].location.ward is None


def test_an_unknown_category_falls_back_to_other_rather_than_raising():
    text_map = {"no drain here": {**GOOD_TEXT["no drain here"], "category": "teleportation"}}
    records, _ = build_records([make_submission()], text_map, GOOD_LOC, CFG)
    assert records[0].category is DemandCategory.OTHER


@pytest.mark.parametrize("raw,expected", [(0, 1), (-3, 1), (9, 5), (3, 3)])
def test_severity_is_clamped_into_the_contract_range(raw, expected):
    text_map = {"no drain here": {**GOOD_TEXT["no drain here"], "severity": raw}}
    records, _ = build_records([make_submission()], text_map, GOOD_LOC, CFG)
    assert records[0].severity == expected


def test_submissions_the_model_did_not_return_are_skipped_not_faked():
    """A missing model response must lose the record, never invent one."""
    records, _ = build_records([make_submission(text="unseen message")], GOOD_TEXT, GOOD_LOC, CFG)
    assert records == []


def test_sample_data_flag_survives_extraction():
    records, _ = build_records([make_submission()], GOOD_TEXT, GOOD_LOC, CFG)
    assert records[0].is_sample_data is True


def test_extraction_records_which_model_produced_them():
    """Provenance: the fallback chain can switch models, so the record must say which ran."""
    records, _ = build_records([make_submission()], GOOD_TEXT, GOOD_LOC, CFG)
    assert records[0].extraction_model


def test_citizen_ref_is_carried_through_unchanged_and_stays_hashed():
    sub = make_submission()
    records, _ = build_records([sub], GOOD_TEXT, GOOD_LOC, CFG)
    assert records[0].citizen_ref == sub.citizen_ref
    assert not records[0].citizen_ref.isdigit()


# ---------------------------------------------------------------------------------------
# DEGRADATION - the Spine must survive a missing key or a dead API
# ---------------------------------------------------------------------------------------

def test_missing_api_key_raises_a_clear_error(monkeypatch, tmp_path):
    from groundtruth import gemini

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(gemini, "REPO", tmp_path)  # no .env in a temp dir
    with pytest.raises(gemini.GeminiKeyMissing, match="aistudio"):
        gemini.load_api_key()


def test_spine_falls_back_to_stub_when_extraction_raises(monkeypatch):
    """The whole point of the fallback: no credential failure can take the demo down."""
    from groundtruth import run as run_module
    from groundtruth.stages import extract as extract_stage

    def boom(state):
        raise RuntimeError("simulated API outage")

    monkeypatch.setattr(extract_stage, "run", boom)
    state = run_module.run_pipeline("configs/pune.yaml", force_stub=False)

    assert state.recommendations, "Spine must still produce a ranked list"
    assert state.stage_modes["extract"] == "stub"
    assert any("FAILED at runtime" in n for n in state.notes)


def test_fallback_chain_is_ordered_and_contains_no_duplicates():
    from groundtruth.gemini import DEFAULT_MODEL, FALLBACK_MODELS

    assert FALLBACK_MODELS[0] == DEFAULT_MODEL
    assert len(FALLBACK_MODELS) == len(set(FALLBACK_MODELS))


def test_only_overload_codes_trigger_a_model_switch():
    """A 400 means our request is malformed - switching model would repeat the same mistake."""
    from groundtruth.gemini import OVERLOAD_CODES

    assert 400 not in OVERLOAD_CODES
    assert 403 not in OVERLOAD_CODES
    assert 503 in OVERLOAD_CODES
    assert 429 in OVERLOAD_CODES
