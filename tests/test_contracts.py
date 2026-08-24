"""Contract tests: privacy by design and honest verdicts.

Spec section 6 (Digital Public Good) and section 11 (honest risks) both make promises that
are easy to state on a slide and easy to break in code. These tests make the promises
structural - the type system refuses to represent the violation.
"""

from __future__ import annotations

from datetime import date, datetime

import pydantic
import pytest

from groundtruth.contracts import (
    SCHEMA_VERSION,
    UNVERIFIABLE_WORK_CLASSES,
    VERIFIABLE_WORK_CLASSES,
    Channel,
    DeliveryEvidence,
    DeliveryStatus,
    DemandCategory,
    DemandRecord,
    EvidenceType,
    LocationRef,
    SanctionedWork,
    hash_citizen_ref,
)

SALT = "test-salt"
LOC = LocationRef(state="Maharashtra", district="Pune", ward="Ward 12")


def make_record(citizen_ref: str) -> DemandRecord:
    return DemandRecord(
        record_id="r1",
        received_at=datetime(2026, 8, 1, 10, 0),
        channel=Channel.WHATSAPP,
        evidence_type=EvidenceType.TEXT,
        source_language="mr",
        citizen_ref=citizen_ref,
        category=DemandCategory.DRAINAGE,
        severity=4,
        location=LOC,
        is_sample_data=True,
    )


# ---------------------------------------------------------------------------------------
# PRIVACY (spec section 6)
# ---------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw",
    ["919876543210", "+91 98765 43210", "9876543210", "022-24501234", "(022) 2450 1234"],
)
def test_raw_phone_numbers_cannot_be_stored_as_citizen_ref(raw: str):
    with pytest.raises(pydantic.ValidationError):
        make_record(raw)


def test_hashed_citizen_ref_is_accepted():
    rec = make_record(hash_citizen_ref("919876543210", SALT))
    assert len(rec.citizen_ref) == 32


def test_hashing_is_stable_and_salt_dependent():
    a = hash_citizen_ref("919876543210", "salt-a")
    b = hash_citizen_ref("919876543210", "salt-a")
    c = hash_citizen_ref("919876543210", "salt-b")
    assert a == b
    assert a != c


def test_public_view_of_a_location_has_no_coordinates():
    loc = LocationRef(state="MH", district="Pune", ward="W12", lat=18.5, lon=73.8,
                      locality_text="behind the old mill")
    pv = loc.public_view()
    assert "lat" not in pv and "lon" not in pv
    assert "locality_text" not in pv, "free-text locality can re-identify a household"


def test_public_view_of_a_record_has_no_citizen_ref_and_no_raw_text():
    rec = make_record(hash_citizen_ref("919876543210", SALT))
    pv = rec.public_view()
    assert "citizen_ref" not in pv
    assert "raw_text" not in pv, "raw message text can contain names and addresses"


def test_sample_data_flag_survives_into_public_view():
    """Spec section 11: synthetic data must be labelled wherever it surfaces."""
    rec = make_record(hash_citizen_ref("x", SALT))
    assert rec.public_view()["is_sample_data"] is True


# ---------------------------------------------------------------------------------------
# HONEST VERDICTS (spec section 11)
# ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("status", [
    DeliveryStatus.NOT_VISIBLE_PERSISTS,
    DeliveryStatus.DELIVERED_RESOLVED,
    DeliveryStatus.DELIVERED_PERSISTS,
])
def test_unverifiable_work_class_cannot_carry_a_delivery_verdict(status: DeliveryStatus):
    """A drain is below usable satellite resolution. We must refuse to claim we can see it."""
    with pytest.raises(pydantic.ValidationError):
        DeliveryEvidence(work_id="w1", class_supported=False, status=status, work_class="drain")


def test_unverifiable_work_class_may_be_recorded_as_unknown():
    ev = DeliveryEvidence(work_id="w1", class_supported=False,
                          status=DeliveryStatus.UNKNOWN, work_class="drain")
    assert ev.status is DeliveryStatus.UNKNOWN


def test_verifiable_work_class_may_carry_a_verdict():
    ev = DeliveryEvidence(work_id="w1", class_supported=True,
                          status=DeliveryStatus.NOT_VISIBLE_PERSISTS, work_class="road")
    assert ev.status is DeliveryStatus.NOT_VISIBLE_PERSISTS


def test_verifiable_and_unverifiable_class_sets_do_not_overlap():
    assert not (VERIFIABLE_WORK_CLASSES & UNVERIFIABLE_WORK_CLASSES)


@pytest.mark.parametrize("work_class", sorted(UNVERIFIABLE_WORK_CLASSES))
def test_known_small_works_are_classified_unverifiable(work_class: str):
    """Named explicitly in spec section 11: do not claim detection for small works."""
    work = SanctionedWork(work_id="w", work_name_raw="x", district="Pune",
                          work_class=work_class, location=LOC)
    assert work.is_verifiable_class is False


@pytest.mark.parametrize("work_class", sorted(VERIFIABLE_WORK_CLASSES))
def test_large_visible_works_are_classified_verifiable(work_class: str):
    work = SanctionedWork(work_id="w", work_name_raw="x", district="Pune",
                          work_class=work_class, location=LOC)
    assert work.is_verifiable_class is True


# ---------------------------------------------------------------------------------------
# SCHEMA (spec section 6 - the DPG asset)
# ---------------------------------------------------------------------------------------

def test_demand_record_carries_a_schema_version():
    """Other states adopting the schema need to know which version they are reading."""
    assert make_record(hash_citizen_ref("x", SALT)).schema_version == SCHEMA_VERSION


def test_severity_is_bounded():
    for bad in (0, 6, -1):
        with pytest.raises(pydantic.ValidationError):
            DemandRecord(record_id="r", received_at=datetime.now(), channel=Channel.WEB,
                         evidence_type=EvidenceType.TEXT, source_language="mr",
                         citizen_ref=hash_citizen_ref("x", SALT),
                         category=DemandCategory.DRAINAGE, severity=bad, location=LOC)


def test_mplads_work_starts_ungeocoded():
    """MPLADS publishes no coordinates. Anything claiming otherwise before S5 is a bug."""
    work = SanctionedWork(
        work_id="MP-1", work_name_raw="Construction of CC road at Ward 12", district="Pune",
        sanction_date=date(2023, 6, 1),
        location=LocationRef(state="MH", district="Pune", location_uncertain=True),
    )
    assert work.location.lat is None
    assert work.location.location_uncertain is True


def test_json_schema_can_be_exported_for_publication():
    """The DPG deliverable: a schema another state can read without our code."""
    schema = DemandRecord.model_json_schema()
    assert schema["title"] == "DemandRecord"
    for required_field in ("record_id", "category", "severity", "location"):
        assert required_field in schema["properties"]
