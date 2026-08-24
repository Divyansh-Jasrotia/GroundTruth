"""S5 works geocoding: the guards, the cache, and the never-guess rule.

The rule under test throughout: an unresolvable work gets NO coordinate. Every alternative -
falling back to a mandal centroid, to the district centroid, to the last good answer - would
put a confident pin on a road that may never have existed, and S9 would then issue a delivery
verdict about it. An honest gap is cheaper than a wrong verdict.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from groundtruth.config import load_config
from groundtruth.contracts import LocationRef, SanctionedWork
from groundtruth.gemini import GeminiKeyMissing
from groundtruth.geocode import GeocodeHit, Geocoder, check_plausible, haversine_km
from groundtruth.stages import works_geo
from groundtruth.stages.base import PipelineState

REPO = Path(__file__).resolve().parents[1]

# Roughly the middle of the Nalgonda constituency.
CENTRE = (16.9535, 79.8295)


def hit(lat: float, lon: float, *, name: str, place_type: str = "village") -> GeocodeHit:
    return GeocodeHit(lat=lat, lon=lon, display_name=name, place_type=place_type,
                      osm_class="place", importance=0.3)


def work(work_id: str, *, village: str = "Medaram", ward: str = "Kodad",
         name: str = "Construction of roads, link roads, pathways") -> SanctionedWork:
    return SanctionedWork(
        work_id=work_id,
        work_name_raw=name,
        district="Suryapet",
        sanctioned_amount_inr=400000.0,
        sanction_date=date(2023, 12, 12),
        reported_status="Completed",
        work_class="road",
        work_class_basis="matched 'road'",
        location=LocationRef(state="Telangana", district="Suryapet", ward=ward,
                             locality_text=village, location_uncertain=True),
    )


# ---------------------------------------------------------------------------------------
# Distance and the plausibility guards
# ---------------------------------------------------------------------------------------
def test_haversine_km_matches_a_known_distance():
    # Kodad to Huzurnagar, from configs/nalgonda.yaml. Around 14 km.
    km = haversine_km(16.9948, 79.9750, 16.9004, 79.8746)
    assert 12 < km < 17


def test_guard_rejects_a_result_that_is_only_a_state_or_country():
    verdict = check_plausible(
        hit(*CENTRE, name="Telangana, India", place_type="state"),
        centroid_lat=CENTRE[0], centroid_lon=CENTRE[1], max_km=60, expect_state="Telangana",
    )
    assert verdict.ok is False
    assert "not a settlement" in verdict.reason


def test_guard_rejects_a_same_named_village_in_another_state():
    verdict = check_plausible(
        hit(26.8467, 80.9462, name="Ramapuram, Uttar Pradesh, India"),
        centroid_lat=CENTRE[0], centroid_lon=CENTRE[1], max_km=60, expect_state="Telangana",
    )
    assert verdict.ok is False
    assert "outside Telangana" in verdict.reason


def test_guard_rejects_a_result_too_far_from_the_constituency():
    # Same state, but ~200 km away: Telangana is large and village names repeat inside it.
    verdict = check_plausible(
        hit(18.6725, 78.0941, name="Nizamabad, Telangana, India"),
        centroid_lat=CENTRE[0], centroid_lon=CENTRE[1], max_km=60, expect_state="Telangana",
        expect_districts=("Suryapet",),
    )
    assert verdict.ok is False
    assert "km from the constituency centroid" in verdict.reason


def test_guard_accepts_a_good_hit_and_names_the_district():
    verdict = check_plausible(
        hit(16.9948, 79.9750, name="Kodada, Kodad mandal, Suryapet, Telangana, India"),
        centroid_lat=CENTRE[0], centroid_lon=CENTRE[1], max_km=60, expect_state="Telangana",
        expect_districts=("Suryapet", "Nalgonda"),
    )
    assert verdict.ok is True
    assert "district matches" in verdict.reason


def test_guard_flags_a_hit_that_names_no_district_but_does_not_reject_it():
    """OSM does not always name the district. That is weak evidence, not disqualifying."""
    verdict = check_plausible(
        hit(16.99, 79.97, name="Somewhere, Telangana, India"),
        centroid_lat=CENTRE[0], centroid_lon=CENTRE[1], max_km=60, expect_state="Telangana",
        expect_districts=("Suryapet",),
    )
    assert verdict.ok is True
    assert "no district named" in verdict.reason


# ---------------------------------------------------------------------------------------
# The cache, which is what keeps us inside Nominatim's usage policy
# ---------------------------------------------------------------------------------------
def test_offline_geocoder_never_touches_the_network(tmp_path):
    g = Geocoder(cache_path=tmp_path / "c.json", offline=True)
    assert g.geocode("Somewhere nobody cached") is None
    assert g.live_calls == 0


def test_geocoder_serves_a_cached_answer_without_a_live_call(tmp_path):
    cache = tmp_path / "c.json"
    cache.write_text(
        '{"Kodad, Suryapet, Telangana, India": {"lat": "16.99", "lon": "79.97", '
        '"display_name": "Kodada, Suryapet, Telangana", "type": "town", "class": "place", '
        '"importance": 0.4}}',
        encoding="utf-8",
    )
    g = Geocoder(cache_path=cache, offline=True)
    got = g.geocode("Kodad, Suryapet, Telangana, India")
    assert got is not None and got.lat == pytest.approx(16.99)
    assert g.live_calls == 0 and g.cache_hits == 1


def test_geocoder_caches_a_miss_so_it_is_not_asked_twice(tmp_path):
    cache = tmp_path / "c.json"
    cache.write_text('{"Nowhere at all": null}', encoding="utf-8")
    g = Geocoder(cache_path=cache, offline=True)
    assert g.geocode("Nowhere at all") is None
    assert g.live_calls == 0


def test_a_corrupt_cache_does_not_take_the_pipeline_down(tmp_path):
    cache = tmp_path / "c.json"
    cache.write_text("{not json at all", encoding="utf-8")
    g = Geocoder(cache_path=cache, offline=True)
    assert g.geocode("anything") is None       # degraded, not crashed


def test_empty_query_is_never_sent(tmp_path):
    g = Geocoder(cache_path=tmp_path / "c.json", offline=False)
    assert g.geocode("   ") is None
    assert g.live_calls == 0


# ---------------------------------------------------------------------------------------
# The stage, and the never-guess rule
# ---------------------------------------------------------------------------------------
class FakeGeocoder:
    def __init__(self, answers: dict[str, GeocodeHit | None]) -> None:
        self.answers = answers
        self.live_calls = 0
        self.cache_hits = 0
        self.asked: list[str] = []

    def geocode(self, query: str):
        self.asked.append(query)
        return self.answers.get(query)


@pytest.fixture
def nalgonda():
    return load_config(REPO / "configs" / "nalgonda.yaml")


def _state(cfg, works):
    s = PipelineState(config=cfg)
    s.works = works
    return s


def test_gemini_unavailable_places_nothing_and_guesses_nothing(monkeypatch, nalgonda):
    def boom(*a, **k):
        raise GeminiKeyMissing("no key")

    monkeypatch.setattr(works_geo, "generate_json", boom)
    out = works_geo.run(_state(nalgonda, [work("w1"), work("w2")]))
    assert all(w.location.location_uncertain for w in out.works)
    assert all(w.location.lat is None for w in out.works)
    assert "none was guessed" in out.notes[-1]


def test_a_ward_number_is_never_geocoded(monkeypatch, nalgonda):
    """'Ward - 15' is an administrative label, not a place. It must not become a pin."""
    monkeypatch.setattr(works_geo, "generate_json", lambda *a, **k: {
        "places": [{"index": 0, "query": "", "kind": "not_a_place", "confidence": 0.0}]
    })
    monkeypatch.setattr(works_geo, "Geocoder", lambda *a, **k: FakeGeocoder({}))
    out = works_geo.run(_state(nalgonda, [work("w1", village="Ward - 15", ward="Kodad")]))
    assert out.works[0].location.location_uncertain is True
    assert out.works[0].location.lat is None


def test_low_model_confidence_leaves_the_work_unplaced(monkeypatch, nalgonda):
    monkeypatch.setattr(works_geo, "generate_json", lambda *a, **k: {
        "places": [{"index": 0, "query": "Medaram, Suryapet, Telangana, India",
                    "kind": "village", "confidence": 0.2}]
    })
    fake = FakeGeocoder({"Medaram, Suryapet, Telangana, India": hit(16.99, 79.97, name="x")})
    monkeypatch.setattr(works_geo, "Geocoder", lambda *a, **k: fake)
    out = works_geo.run(_state(nalgonda, [work("w1")]))
    assert out.works[0].location.location_uncertain is True
    assert fake.asked == []            # not even looked up: refused before spending a request


def test_an_implausible_geocode_is_refused(monkeypatch, nalgonda):
    """High model confidence must not rescue a coordinate in the wrong state."""
    monkeypatch.setattr(works_geo, "generate_json", lambda *a, **k: {
        "places": [{"index": 0, "query": "Ramapuram, Suryapet, Telangana, India",
                    "kind": "village", "confidence": 0.95}]
    })
    monkeypatch.setattr(works_geo, "Geocoder", lambda *a, **k: FakeGeocoder(
        {"Ramapuram, Suryapet, Telangana, India": hit(26.8467, 80.9462,
                                                     name="Ramapuram, Uttar Pradesh, India")}
    ))
    out = works_geo.run(_state(nalgonda, [work("w1", village="Ramapuram")]))
    assert out.works[0].location.location_uncertain is True
    assert out.works[0].location.lat is None


def test_a_good_place_is_placed_with_its_ward_preserved(monkeypatch, nalgonda):
    monkeypatch.setattr(works_geo, "generate_json", lambda *a, **k: {
        "places": [{"index": 0, "query": "Medaram, Suryapet, Telangana, India",
                    "kind": "village", "confidence": 0.9}]
    })
    monkeypatch.setattr(works_geo, "Geocoder", lambda *a, **k: FakeGeocoder(
        {"Medaram, Suryapet, Telangana, India": hit(
            16.95, 79.83, name="Medaram, Nereducherla mandal, Suryapet, Telangana, India")}
    ))
    out = works_geo.run(_state(nalgonda, [work("w1", village="Medaram", ward="Kodad")]))
    placed = out.works[0]
    assert placed.location.location_uncertain is False
    assert placed.location.lat == pytest.approx(16.95)
    # The ward must survive: S7 links works to demand clusters by ward, not by coordinate.
    assert placed.location.ward == "Kodad"
    assert placed.location.geo_confidence >= 0.6


def test_works_in_the_same_place_are_geocoded_once(monkeypatch, nalgonda):
    """Cost control: 288 works over ~90 distinct places must not be 288 lookups."""
    monkeypatch.setattr(works_geo, "generate_json", lambda *a, **k: {
        "places": [{"index": 0, "query": "Medaram, Suryapet, Telangana, India",
                    "kind": "village", "confidence": 0.9}]
    })
    fake = FakeGeocoder({"Medaram, Suryapet, Telangana, India": hit(
        16.95, 79.83, name="Medaram, Suryapet, Telangana, India")})
    monkeypatch.setattr(works_geo, "Geocoder", lambda *a, **k: fake)
    works = [work(f"w{i}", village="Medaram", ward="Kodad") for i in range(25)]
    out = works_geo.run(_state(nalgonda, works))
    assert len(fake.asked) == 1
    assert sum(1 for w in out.works if not w.location.location_uncertain) == 25


def test_boilerplate_work_name_is_not_mistaken_for_a_village(monkeypatch, nalgonda):
    """The loader puts the work name in locality_text when there is no village column."""
    name = "Construction of roads, link roads, pathways"
    w = work("w1", village=name, ward="Kodad", name=name)
    assert works_geo._place_key(w) == ("", "Kodad")
