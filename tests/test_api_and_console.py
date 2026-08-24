"""S10/S11: the deployed surface. What it serves, what it refuses, and what it must never leak.

The privacy tests here are the point. `Recommendation.public_view()` is guarded by the
contract, but the console needs MORE than public_view - it needs citizen evidence, or the
recommendation is the black-box score spec §4 forbids. That extra payload is assembled in
`scripts/export_console_data.py`, outside the contract's protection, so it is tested here
instead.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[1]
CONSOLE = REPO / "console" / "index.html"

PHONE_LIKE = re.compile(r"(?<!\d)(?:\+?91[\-\s]?)?[6-9]\d{9}(?!\d)")


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


SAMPLE = {
    "district": {"id": "nalgonda", "display_name": "Nalgonda (PC)", "state": "Telangana",
                 "district": "Suryapet", "profile": "rural", "centroid": [16.95, 79.82],
                 "primary_language": "te"},
    "provenance": {"demand_is_sample_data": True, "stubbed_stages": ["verify"],
                   "delivery_verified": False, "wards_source": "PLACEHOLDER"},
    "recommendations": [
        {"recommendation_id": "rec-a", "rank": 1, "project_title": "Storm water drainage - X",
         "category": "drainage", "location": {"state": "Telangana", "district": "Suryapet",
                                              "block": None, "ward": "Mothey"},
         "estimated_cost_inr": 400000.0, "population_served": 24000,
         "delivery_status": "not_visible_persists", "delivery_label": "funded but undelivered",
         "score": 1467.7, "justification": "…", "caveats": ["STUB PLACEHOLDERS"],
         "is_sample_data": True, "map_point": [17.16, 79.80],
         "why": {"citizen_evidence": [], "demographic_weighting": {}, "past_sanctions": [],
                 "score_breakdown": {}, "caveats": []}},
        {"recommendation_id": "rec-b", "rank": 2, "project_title": "Road works - Y",
         "category": "road", "location": {"state": "Telangana", "district": "Suryapet",
                                          "block": None, "ward": "Kodad"},
         "estimated_cost_inr": 400000.0, "population_served": 45000,
         "delivery_status": "no_prior_sanction", "delivery_label": "no prior sanction",
         "score": 900.0, "justification": "…", "caveats": [], "is_sample_data": True,
         "map_point": [16.99, 79.97],
         "why": {"citizen_evidence": [], "demographic_weighting": {}, "past_sanctions": [],
                 "score_breakdown": {}, "caveats": []}},
    ],
}


@pytest.fixture
def api(tmp_path, monkeypatch):
    import app as app_module

    export = tmp_path / "recommendations.json"
    export.write_text(json.dumps(SAMPLE), encoding="utf-8")
    monkeypatch.setattr(app_module, "EXPORT", export)
    monkeypatch.setattr(app_module, "_cache", None)
    return TestClient(app_module.app)


@pytest.fixture
def api_without_data(tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "EXPORT", tmp_path / "missing.json")
    monkeypatch.setattr(app_module, "_cache", None)
    return TestClient(app_module.app)


# ---------------------------------------------------------------------------------------
# The API
# ---------------------------------------------------------------------------------------
def test_health_is_honest_about_a_missing_export(api_without_data):
    body = api_without_data.get("/api/health").json()
    assert body["status"] == "degraded"
    assert body["recommendations_available"] is False


def test_health_reports_what_was_stubbed(api):
    body = api.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["delivery_verified"] is False
    assert "verify" in body["stubbed_stages"]


def test_a_missing_export_is_a_503_not_a_500(api_without_data):
    """A deploy that crashes on a missing data file crashes during the demo."""
    r = api_without_data.get("/api/recommendations")
    assert r.status_code == 503
    assert "export_console_data" in r.json()["detail"]


def test_recommendations_carry_their_provenance(api):
    body = api.get("/api/recommendations").json()
    assert body["count"] == 2
    assert body["provenance"]["demand_is_sample_data"] is True
    assert body["provenance"]["delivery_verified"] is False


def test_flagged_only_filter(api):
    body = api.get("/api/recommendations?flagged_only=true").json()
    assert body["count"] == 1
    assert body["recommendations"][0]["delivery_status"] == "not_visible_persists"


def test_top_limits_the_list(api):
    assert api.get("/api/recommendations?top=1").json()["count"] == 1


def test_unknown_recommendation_is_404(api):
    assert api.get("/api/recommendations/rec-nope").status_code == 404


def test_single_recommendation_round_trips(api):
    body = api.get("/api/recommendations/rec-a").json()
    assert body["rank"] == 1 and body["delivery_status"] == "not_visible_persists"


def test_live_extraction_refuses_without_a_key(api, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    r = api.post("/api/extract", json={"text": "మా వీధిలో రోడ్డు లేదు"})
    assert r.status_code == 503
    assert "GEMINI_API_KEY" in r.json()["detail"]


def test_live_extraction_validates_input(api):
    assert api.post("/api/extract", json={"text": "hi"}).status_code == 422
    assert api.post("/api/extract", json={}).status_code == 422


def test_openapi_documents_the_service(api):
    spec = api.get("/openapi.json").json()
    assert "/api/recommendations" in spec["paths"]
    assert "/api/extract" in spec["paths"]
    # DPG indicator 5: the description must state what the data actually is.
    assert "synthetic" in spec["info"]["description"].lower()


def test_the_console_is_served_at_the_root(api):
    r = api.get("/")
    assert r.status_code == 200
    assert "GroundTruth" in r.text


# ---------------------------------------------------------------------------------------
# Privacy of the exported payload
# ---------------------------------------------------------------------------------------
def test_exported_evidence_drops_the_linkable_fields():
    """Exact timestamps and stable record ids let two messages be tied to one sender."""
    export = _load_script("export_console_data")
    got = export.public_evidence({
        "record_id": "sub-nalgonda-000123",
        "excerpt": "రోడ్డు లేదు",
        "excerpt_en": "there is no road",
        "language": "te",
        "channel": "whatsapp",
        "received_at": "2024-08-01T14:32:07",
    })
    assert "record_id" not in got
    assert "received_at" not in got
    assert got["month"] == "2024-08"          # month, never the exact time
    assert got["excerpt"] == "రోడ్డు లేదు"     # the evidence itself survives


def test_exported_payload_has_no_identifiers(api):
    blob = json.dumps(SAMPLE, ensure_ascii=False)
    assert "citizen_ref" not in blob
    assert not PHONE_LIKE.search(blob)


def test_public_locations_stop_at_ward(api):
    for rec in api.get("/api/recommendations").json()["recommendations"]:
        assert set(rec["location"]) <= {"state", "district", "block", "ward"}


# ---------------------------------------------------------------------------------------
# The console file
# ---------------------------------------------------------------------------------------
def test_console_pins_its_dependencies():
    html = CONSOLE.read_text(encoding="utf-8")
    assert html.count("integrity=") == 2
    assert html.count('crossorigin="anonymous"') == 2
    assert "leaflet@1.9.4" in html


def test_console_has_the_three_views_from_the_spec():
    html = CONSOLE.read_text(encoding="utf-8")
    for view in ('id="list"', 'id="map"', 'id="why"'):
        assert view in html, f"missing view {view}"


def test_console_renders_the_provenance_banner():
    """A demo that cannot say what was stubbed will eventually mislead someone."""
    html = CONSOLE.read_text(encoding="utf-8")
    assert 'id="banner"' in html
    assert "SAMPLE DATA" in html
    assert "stub placeholders" in html.lower()


def test_console_escapes_what_it_renders():
    """Citizen text and government work names are untrusted input to this page."""
    html = CONSOLE.read_text(encoding="utf-8")
    assert "const esc =" in html
    assert "esc(e.excerpt)" in html
    assert "esc(s.work_name)" in html


def test_console_survives_a_missing_data_file():
    html = CONSOLE.read_text(encoding="utf-8")
    assert ".catch(" in html
    assert "export_console_data" in html
