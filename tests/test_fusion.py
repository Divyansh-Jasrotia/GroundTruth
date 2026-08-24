"""S7 fusion: the join is 1:1, and nothing enters it that should not.

The row explosion is the reason this file exists. It is a failure that raises nothing, breaks
no test that only checks "did it run", and multiplies every number a policymaker would read.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from groundtruth.config import load_config
from groundtruth.contracts import (
    Channel,
    DemandCategory,
    DemandCluster,
    DemandRecord,
    EvidenceType,
    LocationRef,
    SanctionedWork,
)
from groundtruth.stages import fuse
from groundtruth.stages.base import PipelineState
from tests.test_verification import REPO


def cluster(cid: str, ward: str = "Kodad", category=DemandCategory.ROAD, n: int = 10):
    return DemandCluster(
        cluster_id=cid,
        location=LocationRef(state="Telangana", district="Suryapet", ward=ward,
                             lat=17.0, lon=79.9),
        category=category,
        record_ids=[f"r{i}" for i in range(n)],
        demand_count=n,
        mean_severity=3.5,
        distinct_months=6,
    )


def work(wid: str, ward: str = "Kodad", *, name: str = "Construction of roads, link roads",
         status: str = "Completed", amount: float = 400_000.0):
    return SanctionedWork(
        work_id=wid,
        work_name_raw=name,
        district="Suryapet",
        sanctioned_amount_inr=amount,
        sanction_date=date(2023, 6, 1),
        reported_status=status,
        work_class="road",
        work_class_basis="test",
        location=LocationRef(state="Telangana", district="Suryapet", ward=ward,
                             lat=17.0, lon=79.9, location_uncertain=False),
    )


@pytest.fixture
def cfg():
    return load_config(REPO / "configs" / "nalgonda.yaml")


def _run(cfg, clusters, works):
    state = PipelineState(config=cfg)
    state.clusters = list(clusters)
    state.works = list(works)
    return fuse.run(state)


# ---------------------------------------------------------------------------------------
# The invariant this stage exists for
# ---------------------------------------------------------------------------------------
def test_row_explosion_is_detected_and_named():
    with pytest.raises(fuse.RowExplosion, match="many-to-many"):
        fuse.assert_no_explosion(clusters_in=66, rows_out=318)


def test_one_row_out_per_cluster_even_when_a_ward_is_full_of_works(cfg):
    """The exact shape that explodes: one cluster, sixty works, all in the same ward."""
    clusters = [cluster("c1")]
    works = [work(f"w{i}") for i in range(60)]
    out = _run(cfg, clusters, works)
    assert len(out.clusters) == 1
    assert out.clusters[0].demand_count == 10        # not 600
    assert len(out.clusters[0].related_work_ids) == 60


def test_many_clusters_and_many_works_stay_one_to_one(cfg):
    clusters = [cluster(f"c{i}") for i in range(5)]
    works = [work(f"w{i}") for i in range(20)]
    out = _run(cfg, clusters, works)
    assert len(out.clusters) == 5
    assert all(c.demand_count == 10 for c in out.clusters)


# ---------------------------------------------------------------------------------------
# What may enter the join
# ---------------------------------------------------------------------------------------
def test_unsanctioned_proposals_never_become_prior_sanctions(cfg):
    out = _run(cfg, [cluster("c1")], [work("w1", status="Unsanctioned")])
    assert out.clusters[0].related_work_ids == []


def test_a_work_in_another_ward_is_not_linked(cfg):
    out = _run(cfg, [cluster("c1", ward="Kodad")], [work("w1", ward="Mothey")])
    assert out.clusters[0].related_work_ids == []


def test_a_road_sanction_is_not_a_prior_sanction_for_water_supply(cfg):
    out = _run(
        cfg,
        [cluster("c1", category=DemandCategory.WATER_SUPPLY)],
        [work("w1", name="Construction of roads, link roads and pathways")],
    )
    assert out.clusters[0].related_work_ids == []


def test_a_compound_work_counts_for_both_needs_it_answers(cfg):
    """'storm water drain and approach road' is classed road but answers drainage too."""
    name = "Construction of RCC storm water drain and approach road"
    road = _run(cfg, [cluster("c1", category=DemandCategory.ROAD)], [work("w1", name=name)])
    drain = _run(cfg, [cluster("c2", category=DemandCategory.DRAINAGE)], [work("w1", name=name)])
    assert road.clusters[0].related_work_ids == ["w1"]
    assert drain.clusters[0].related_work_ids == ["w1"]


# ---------------------------------------------------------------------------------------
# What comes out
# ---------------------------------------------------------------------------------------
def test_demographics_are_attached_from_the_ward_table(cfg):
    out = _run(cfg, [cluster("c1", ward="Kodad")], [])
    kodad = next(w for w in cfg.wards if w.name == "Kodad")
    assert out.clusters[0].population_served == kodad.population
    assert out.clusters[0].deprivation_index == pytest.approx(kodad.deprivation_index)


def test_a_ward_with_no_row_in_the_config_is_reported_not_invented(cfg):
    out = _run(cfg, [cluster("c1", ward="Nowhere-at-all")], [])
    assert out.clusters[0].population_served == 0     # not guessed
    assert any("NO ward row for" in n for n in out.notes)


def test_the_note_names_the_provenance_of_the_population_figure(cfg):
    """Spec §11: a number on a slide must be traceable to what it came from."""
    out = _run(cfg, [cluster("c1")], [])
    note = next(n for n in out.notes if n.startswith("fuse[real S7]"))
    assert "WARD population as catchment" in note
    assert "POPULATIONS ARE NO" in note   # the config's own provenance string, quoted


def test_sanction_totals_are_not_multiplied_by_the_join(cfg):
    """The specific number a row explosion would have inflated."""
    works = [work(f"w{i}", amount=400_000.0) for i in range(10)]
    out = _run(cfg, [cluster("c1"), cluster("c2")], works)
    for c in out.clusters:
        assert len(c.related_work_ids) == 10
        assert len(set(c.related_work_ids)) == 10   # no duplicates from the join


def test_fusion_survives_a_cluster_with_no_related_works(cfg):
    out = _run(cfg, [cluster("c1")], [])
    assert out.clusters[0].related_work_ids == []
    assert out.clusters[0].population_served > 0


def test_empty_input_does_not_crash(cfg):
    out = _run(cfg, [], [])
    assert out.clusters == []
