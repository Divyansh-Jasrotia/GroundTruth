"""S6 clustering: contract, invariants, and the ARI floors as regression tests.

The floors live here as well as in `scripts/eval_clustering.py` deliberately. A number that
only exists inside a script nobody runs in CI is a number that silently rots.
"""

from __future__ import annotations

import importlib.util
import sys
import math
from datetime import datetime
from pathlib import Path

import pytest

from groundtruth.clustering import (
    adjusted_rand_index,
    cluster_records,
    haversine_m,
    text_tokens,
    token_cosine,
)
from groundtruth.config import load_config
from groundtruth.contracts import (
    Channel,
    DemandCategory,
    DemandRecord,
    EvidenceType,
    LocationRef,
)

REPO = Path(__file__).resolve().parents[1]
_METRES_PER_DEGREE_LAT = 111_320.0


def _load_script(name: str):
    """Import a file from scripts/, which is not an installed package.

    The sys.modules registration is required, not tidiness: @dataclass resolves its own
    annotations via sys.modules[cls.__module__], which is None for a module that was executed
    without being registered.
    """
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def rec(
    rid: str,
    *,
    ward: str = "Ward A",
    category: DemandCategory = DemandCategory.DRAINAGE,
    north_m: float = 0.0,
    east_m: float = 0.0,
    severity: int = 3,
    month: int = 6,
    text: str | None = "the drain is blocked and the lane floods",
    uncertain: bool = False,
    lat: float | None = 18.52,
    lon: float | None = 73.85,
) -> DemandRecord:
    if lat is not None and lon is not None:
        lat = lat + north_m / _METRES_PER_DEGREE_LAT
        lon = lon + east_m / (_METRES_PER_DEGREE_LAT * math.cos(math.radians(lat)))
    return DemandRecord(
        record_id=rid,
        received_at=datetime(2025, month, 12, 10, 0),
        channel=Channel.WHATSAPP,
        evidence_type=EvidenceType.TEXT,
        source_language="en",
        citizen_ref="hashed-abcdef0123",
        raw_text=text,
        text_normalised_en=text,
        category=category,
        severity=severity,
        location=LocationRef(
            state="Maharashtra",
            district="Pune",
            ward=ward,
            lat=lat,
            lon=lon,
            geo_confidence=0.9,
            location_uncertain=uncertain,
        ),
        is_sample_data=True,
    )


# ---------------------------------------------------------------------------------------
# Geometry and the metric
# ---------------------------------------------------------------------------------------
def test_haversine_matches_known_distance():
    # Kasba Peth to Yerwada, from configs/pune.yaml. Roughly 4.5 km on any map.
    d = haversine_m(18.5196, 73.8553, 18.5510, 73.8830)
    assert 4400 < d < 4700


def test_haversine_is_zero_for_the_same_point():
    assert haversine_m(18.52, 73.85, 18.52, 73.85) == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize(
    "truth,pred,expected",
    [
        ([0, 0, 1, 1], [0, 0, 1, 1], 1.0),
        ([0, 0, 1, 1], [1, 1, 0, 0], 1.0),          # labels are arbitrary, partitions are not
        ([0, 0, 1, 2], [0, 0, 1, 1], 0.5714285714285715),
        ([0, 0, 1, 1], [0, 1, 0, 1], -0.5),          # worse than chance
        ([0, 1, 2, 3], [0, 0, 1, 1], 0.0),
    ],
)
def test_adjusted_rand_index_matches_published_values(truth, pred, expected):
    """Values cross-checked against scikit-learn's documented examples for adjusted_rand_score."""
    assert adjusted_rand_index(truth, pred) == pytest.approx(expected)


def test_ari_rejects_mismatched_lengths():
    with pytest.raises(ValueError):
        adjusted_rand_index([0, 1], [0])


# ---------------------------------------------------------------------------------------
# The three design commitments
# ---------------------------------------------------------------------------------------
def test_ward_is_a_hard_boundary():
    """100 m apart, same category, different wards. The ward line wins - it is who gets paid."""
    records = [
        *[rec(f"a{i}", ward="Ward A", north_m=0) for i in range(3)],
        *[rec(f"b{i}", ward="Ward B", north_m=100) for i in range(3)],
    ]
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert len(out.clusters) == 2
    for cluster in out.clusters:
        wards = {cluster.location.ward}
        assert len(wards) == 1


def test_categories_never_merge_even_at_the_same_point():
    records = [
        *[rec(f"d{i}", category=DemandCategory.DRAINAGE) for i in range(3)],
        *[rec(f"l{i}", category=DemandCategory.STREET_LIGHTING) for i in range(3)],
    ]
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert len(out.clusters) == 2
    assert {c.category for c in out.clusters} == {
        DemandCategory.DRAINAGE,
        DemandCategory.STREET_LIGHTING,
    }


def test_distant_sites_in_one_ward_split():
    records = [
        *[rec(f"near{i}", north_m=i * 20) for i in range(4)],
        *[rec(f"far{i}", north_m=2000 + i * 20) for i in range(4)],
    ]
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert len(out.clusters) == 2
    assert sorted(c.demand_count for c in out.clusters) == [4, 4]


def test_nearby_records_merge_into_one_site():
    records = [rec(f"n{i}", north_m=i * 80) for i in range(5)]  # 320 m end to end
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert len(out.clusters) == 1
    assert out.clusters[0].demand_count == 5


def test_single_link_chains_through_a_bridge():
    """The documented weakness, pinned so a future 'fix' has to be a deliberate decision.

    Two sites 900 m apart merge when records bridge the gap in sub-radius steps. Complete-link
    would prevent it and would also split a genuinely long flooded road.
    """
    records = [rec(f"c{i}", north_m=i * 300) for i in range(4)]  # 0, 300, 600, 900 m
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert len(out.clusters) == 1


# ---------------------------------------------------------------------------------------
# Degeneracy: the honesty mechanism
# ---------------------------------------------------------------------------------------
def test_identical_coordinates_are_flagged_as_degenerate():
    """This is the current corpus's shape and the demo must never imply geometry it lacks."""
    records = [rec(f"x{i}") for i in range(6)]
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert len(out.clusters) == 1
    assert out.groups_total == 1
    assert out.groups_degenerate == 1
    assert out.all_coords_degenerate is True


def test_real_geometry_is_not_flagged_as_degenerate():
    records = [rec(f"x{i}", north_m=i * 50) for i in range(6)]
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert out.groups_degenerate == 0
    assert out.all_coords_degenerate is False


def test_degenerate_input_recovers_ward_by_category_exactly():
    records = []
    for ward in ("Ward A", "Ward B"):
        for category in (DemandCategory.DRAINAGE, DemandCategory.ROAD):
            records += [rec(f"{ward}-{category.value}-{i}", ward=ward, category=category)
                        for i in range(5)]
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert len(out.clusters) == 4
    assert out.all_coords_degenerate is True


# ---------------------------------------------------------------------------------------
# Never guess a location
# ---------------------------------------------------------------------------------------
def test_uncertain_locations_are_dropped_and_counted():
    records = [
        *[rec(f"ok{i}") for i in range(3)],
        rec("bad", uncertain=True),
    ]
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert out.dropped_unplaced["location_uncertain"] == 1
    assert out.dropped_unplaced_total == 1
    assert sum(c.demand_count for c in out.clusters) == 3
    assert "bad" not in [r for c in out.clusters for r in c.record_ids]


def test_records_without_coordinates_are_dropped_and_counted():
    records = [*[rec(f"ok{i}") for i in range(3)], rec("nocoord", lat=None, lon=None)]
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert out.dropped_unplaced["no_coordinates"] == 1


def test_records_without_a_ward_are_dropped_and_counted():
    records = [*[rec(f"ok{i}") for i in range(3)], rec("noward", ward="")]
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert out.dropped_unplaced["no_ward"] == 1


def test_min_demand_drops_thin_clusters_and_reports_the_records_lost():
    records = [
        *[rec(f"big{i}", north_m=i * 10) for i in range(5)],
        *[rec(f"tiny{i}", north_m=3000 + i * 10) for i in range(2)],
    ]
    out = cluster_records(records, radius_m=400, min_demand=3)
    assert len(out.clusters) == 1
    assert out.dropped_below_min == 1
    assert out.dropped_below_min_records == 2


# ---------------------------------------------------------------------------------------
# Cluster contents
# ---------------------------------------------------------------------------------------
def test_cluster_statistics_are_computed_from_members():
    records = [
        rec("a", severity=2, month=3),
        rec("b", severity=4, month=3),
        rec("c", severity=3, month=7),
    ]
    out = cluster_records(records, radius_m=400, min_demand=1)
    cluster = out.clusters[0]
    assert cluster.demand_count == 3
    assert cluster.mean_severity == pytest.approx(3.0)
    assert cluster.distinct_months == 2  # March and July, not three separate messages
    assert sorted(cluster.record_ids) == ["a", "b", "c"]
    assert cluster.is_sample_data is True


def test_s6_leaves_the_s7_fields_alone():
    """The contract boundary. Demographics are S7's join; costing is S8's."""
    out = cluster_records([rec(f"x{i}") for i in range(3)], radius_m=400, min_demand=1)
    cluster = out.clusters[0]
    assert cluster.population_served == 0
    assert cluster.deprivation_index == 0.0
    assert cluster.estimated_cost_inr is None
    assert cluster.related_work_ids == []


def test_cluster_centroid_sits_between_its_members():
    records = [rec("a", north_m=0), rec("b", north_m=200), rec("c", north_m=100)]
    out = cluster_records(records, radius_m=400, min_demand=1)
    loc = out.clusters[0].location
    assert loc.lat is not None and loc.lon is not None
    assert loc.location_uncertain is False
    lats = [r.location.lat for r in records]
    assert min(lats) < loc.lat < max(lats)


def test_output_is_deterministic():
    records = [rec(f"x{i}", north_m=i * 30) for i in range(8)]
    first = cluster_records(records, radius_m=400, min_demand=1)
    second = cluster_records(list(reversed(records)), radius_m=400, min_demand=1)
    assert [c.cluster_id for c in first.clusters] == [c.cluster_id for c in second.clusters]
    assert [sorted(c.record_ids) for c in first.clusters] == [
        sorted(c.record_ids) for c in second.clusters
    ]


def test_cluster_ids_are_unique():
    records = []
    for ward in ("Ward A", "Ward B"):
        for n in range(3):
            records += [rec(f"{ward}{n}{i}", ward=ward, north_m=n * 2000 + i * 10)
                        for i in range(3)]
    out = cluster_records(records, radius_m=400, min_demand=1)
    ids = [c.cluster_id for c in out.clusters]
    assert len(ids) == len(set(ids))


# ---------------------------------------------------------------------------------------
# The semantic pass
# ---------------------------------------------------------------------------------------
def test_semantic_pass_is_off_by_default():
    records = [
        *[rec(f"t{i}", text="the water tanker has not come for a week") for i in range(3)],
        *[rec(f"p{i}", text="the pipeline is leaking onto the road") for i in range(3)],
    ]
    out = cluster_records(records, radius_m=400, min_demand=1)
    assert len(out.clusters) == 1
    assert out.semantic_splits == 0


def test_semantic_pass_separates_two_problems_at_one_point_when_enabled():
    records = [
        *[rec(f"t{i}", text="the water tanker has not come for a week") for i in range(3)],
        *[rec(f"p{i}", text="the pipeline is leaking onto the road") for i in range(3)],
    ]
    out = cluster_records(records, radius_m=400, min_demand=1, semantic_split_threshold=0.5)
    assert len(out.clusters) == 2
    assert out.semantic_splits == 1


def test_records_without_text_are_not_split_out_on_absent_evidence():
    """A voice note with no transcript proves nothing. It joins the largest group."""
    records = [
        *[rec(f"t{i}", text="the water tanker has not come for a week") for i in range(4)],
        rec("silent", text=None),
    ]
    out = cluster_records(records, radius_m=400, min_demand=1, semantic_split_threshold=0.5)
    assert len(out.clusters) == 1
    assert "silent" in out.clusters[0].record_ids


def test_token_cosine_ignores_function_words():
    a = text_tokens(rec("a", text="the drain is blocked"))
    b = text_tokens(rec("b", text="a drain is blocked"))
    assert a == b
    assert token_cosine(a, b) == pytest.approx(1.0)
    assert token_cosine(a, frozenset()) == 0.0


# ---------------------------------------------------------------------------------------
# The exit criterion, pinned
# ---------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def evaluation():
    return _load_script("eval_clustering")


@pytest.fixture(scope="module")
def pune():
    return load_config(REPO / "configs" / "pune.yaml")


def test_ari_floors_hold(evaluation, pune):
    """S6's exit criterion as a regression test, at reduced size so it stays fast."""
    sites = evaluation.build_sites(pune, n_wards=4, sites_per_ward=3)
    clean = evaluation.populate(pune, sites, seed=1, per_site=20, jitter_m=60.0)
    noisy = evaluation.populate(pune, sites, seed=2, per_site=20, jitter_m=150.0,
                                misplace_p=0.05)

    ari_clean, _ = evaluation.score(clean, pune, None)
    ari_noisy, _ = evaluation.score(noisy, pune, None)

    assert ari_clean >= evaluation.THRESHOLDS["ari_clean"], f"clean ARI {ari_clean:.3f}"
    assert ari_noisy >= evaluation.THRESHOLDS["ari_noisy"], f"noisy ARI {ari_noisy:.3f}"


def test_benchmark_sites_are_actually_separated(evaluation, pune):
    """Guards the benchmark itself: a floor over sites that overlap would prove nothing."""
    sites = evaluation.build_sites(pune, n_wards=2, sites_per_ward=3)
    same_ward = [s for s in sites if s.ward == sites[0].ward]
    for i, a in enumerate(same_ward):
        for b in same_ward[i + 1:]:
            assert haversine_m(a.lat, a.lon, b.lat, b.lon) > 2 * pune.cluster.radius_m


def test_semantic_threshold_sweep_never_beats_off_on_geometry(evaluation, pune):
    """The reason `semantic_split_threshold` ships as null, asserted rather than asserted-in-prose."""
    sites = evaluation.build_sites(pune, n_wards=3, sites_per_ward=3)
    clean = evaluation.populate(pune, sites, seed=1, per_site=20, jitter_m=60.0)
    off, _ = evaluation.score(clean, pune, None)
    for tau in (0.3, 0.5, 0.7):
        on, _ = evaluation.score(clean, pune, tau)
        assert on < off, f"tau {tau} beat 'off' on clean geometry - revisit the default"


# ---------------------------------------------------------------------------------------
# The map demo
# ---------------------------------------------------------------------------------------
def test_map_template_pins_subresource_integrity():
    """A page framed around government data must not load an unpinned script from a CDN."""
    page = _load_script("cluster_map").PAGE
    assert page.count("integrity=") == 2
    assert page.count('crossorigin="anonymous"') == 2
    assert "leaflet@1.9.4" in page


def test_map_fans_out_markers_that_share_a_coordinate():
    module = _load_script("cluster_map")
    features = [
        {"lat": 18.52, "lon": 73.85, "fanned": False},
        {"lat": 18.52, "lon": 73.85, "fanned": False},
        {"lat": 18.60, "lon": 73.90, "fanned": False},
    ]
    fanned = module._fan_out(features)
    assert fanned == 2
    assert features[0]["fanned"] and features[1]["fanned"]
    assert features[2]["fanned"] is False           # a lone marker is never moved
    assert (features[0]["lat"], features[0]["lon"]) != (features[1]["lat"], features[1]["lon"])
    moved = haversine_m(features[0]["lat"], features[0]["lon"], 18.52, 73.85)
    assert moved == pytest.approx(module.FAN_OUT_M, rel=0.05)
