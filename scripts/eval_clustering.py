"""S6 exit criterion: recover known synthetic clusters above a stated ARI floor.

    python scripts/eval_clustering.py --district configs/pune.yaml

WHY THE BENCHMARK IS SYNTHETIC AND SEPARATE FROM THE CORPUS - read this before quoting a
number from it. After S4, every record in a ward carries that ward's CENTROID coordinate,
because S4 resolves a citizen's free text to a ward NAME and looks the coordinate up from the
district config. So on the real corpus there is no sub-ward geometry at all, and any grouping
by (ward, category) scores ARI 1.000 by construction - measuring nothing. Reporting that
would be the same class of overclaim as "100% extraction accuracy" on a phrase bank.

So the geometry is built here: known site centroids, jittered records, coordinate error, and
records misplaced by simulated upstream extraction failure. The floors below say how well the
algorithm recovers sites when sites actually exist - which is the data the product gets from
S12 WhatsApp pins (real GPS) and photo EXIF, and the data S5's geocoded works already have.

The thresholds were WRITTEN DOWN BEFORE THE FIRST RUN. Same rule as S4: a threshold chosen
after seeing the number is not a threshold, it is a description.
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from groundtruth.clustering import adjusted_rand_index, cluster_records
from groundtruth.config import DistrictConfig, load_config
from groundtruth.contracts import (
    Channel,
    DemandCategory,
    DemandRecord,
    EvidenceType,
    LocationRef,
    hash_citizen_ref,
)
from groundtruth.phrasebank import phrases_for

# ---------------------------------------------------------------------------------------
# THRESHOLDS - declared before the first run. Do not edit these to make a run pass.
# ---------------------------------------------------------------------------------------
THRESHOLDS = {
    "ari_clean": 0.90,  # well-separated sites, light jitter: the algorithm's best case
    "ari_noisy": 0.80,  # 150 m coordinate error + 5% of records misplaced by extraction
}

_METRES_PER_DEGREE_LAT = 111_320.0
SITE_RING_M = 600.0  # sites sit on a ring this far from the ward centroid


# ---------------------------------------------------------------------------------------
# Benchmark construction
# ---------------------------------------------------------------------------------------
@dataclass
class Site:
    """A known problem site. Its id is the ground-truth cluster label."""

    site_id: str
    ward: str
    category: DemandCategory
    lat: float
    lon: float
    texts: tuple[tuple[str, str, str], ...] = ()  # (language, raw, english gloss)


@dataclass
class Benchmark:
    records: list[DemandRecord] = field(default_factory=list)
    truth: dict[str, str] = field(default_factory=dict)  # record_id -> site_id


def _offset(lat: float, lon: float, north_m: float, east_m: float) -> tuple[float, float]:
    dlat = north_m / _METRES_PER_DEGREE_LAT
    dlon = east_m / (_METRES_PER_DEGREE_LAT * math.cos(math.radians(lat)))
    return lat + dlat, lon + dlon


def _phrase_texts(category: DemandCategory) -> tuple[tuple[str, str, str], ...]:
    """Real phrase-bank wording for a category, across the languages the corpus uses."""
    out = []
    for lang in ("mr", "hi", "en"):
        for phrase in phrases_for(lang, category):
            out.append((lang, phrase.text, phrase.gloss))
    return tuple(out)


def build_sites(
    cfg: DistrictConfig, *, n_wards: int, sites_per_ward: int, ring_m: float = SITE_RING_M
) -> list[Site]:
    """Place `sites_per_ward` sites on a ring around each ward centroid, evenly spaced.

    Even spacing is deliberate: it makes the separation between sites an exact, stateable
    number rather than something that varies run to run. Three sites on a 600 m ring are
    1039 m apart, comfortably outside the 400 m single-link radius.
    """
    categories = list(DemandCategory)
    sites: list[Site] = []
    for w, ward in enumerate(cfg.wards[:n_wards]):
        for s in range(sites_per_ward):
            angle = 2 * math.pi * s / sites_per_ward
            lat, lon = _offset(
                ward.lat, ward.lon, ring_m * math.cos(angle), ring_m * math.sin(angle)
            )
            category = categories[(w + s) % len(categories)]
            sites.append(
                Site(
                    site_id=f"site-{w:02d}-{s}",
                    ward=ward.name,
                    category=category,
                    lat=lat,
                    lon=lon,
                    texts=_phrase_texts(category),
                )
            )
    return sites


def populate(
    cfg: DistrictConfig,
    sites: list[Site],
    *,
    seed: int,
    per_site: int,
    jitter_m: float,
    misplace_p: float = 0.0,
    collapse_to_ward_centroid: bool = False,
) -> Benchmark:
    """Emit records around each site. The site id is the ground truth label."""
    rng = random.Random(seed)
    ward_lookup = {w.name: w for w in cfg.wards}
    bench = Benchmark()
    start = datetime(2025, 3, 1, 9, 0)

    for site in sites:
        for k in range(per_site):
            record_id = f"bench-{site.site_id}-{k:03d}"
            lang, raw, gloss = rng.choice(site.texts)

            if collapse_to_ward_centroid:
                # Exactly what S4 produces today: the ward centroid, for every record.
                ward_cfg = ward_lookup[site.ward]
                lat, lon, ward = ward_cfg.lat, ward_cfg.lon, site.ward
            else:
                lat, lon = _offset(
                    site.lat, site.lon, rng.gauss(0, jitter_m), rng.gauss(0, jitter_m)
                )
                ward = site.ward

            if misplace_p and rng.random() < misplace_p:
                # Simulated upstream failure: S4 resolved the citizen's wording to the WRONG
                # ward. Clustering cannot recover this, and the truth label stays the real
                # site, so the metric is charged for it. That makes the floor conservative
                # rather than flattering.
                other = rng.choice([s for s in sites if s.ward != site.ward])
                lat, lon, ward = other.lat, other.lon, other.ward

            bench.records.append(
                DemandRecord(
                    record_id=record_id,
                    received_at=start + timedelta(days=rng.randrange(0, 500)),
                    channel=Channel.WHATSAPP,
                    evidence_type=EvidenceType.TEXT,
                    source_language=lang,
                    citizen_ref=hash_citizen_ref(f"bench-{rng.randrange(9999)}", "bench-salt"),
                    raw_text=raw,
                    text_normalised_en=gloss,
                    category=site.category,
                    severity=rng.randint(1, 5),
                    location=LocationRef(
                        state=cfg.state,
                        district=cfg.district,
                        ward=ward,
                        lat=lat,
                        lon=lon,
                        geo_confidence=0.9,
                        location_uncertain=False,
                    ),
                    extraction_model="benchmark/synthetic",
                    is_sample_data=True,
                )
            )
            bench.truth[record_id] = site.site_id
    return bench


# ---------------------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------------------
def score(bench: Benchmark, cfg: DistrictConfig, semantic: float | None) -> tuple[float, dict]:
    """Cluster the benchmark and return (ARI, outcome facts).

    min_demand=1 so that nothing is silently dropped: every record must receive a label or the
    ARI would be computed over a subset the algorithm chose for itself.
    """
    outcome = cluster_records(
        bench.records,
        radius_m=cfg.cluster.radius_m,
        min_demand=1,
        semantic_split_threshold=semantic,
        min_shared_tokens=cfg.cluster.min_shared_tokens,
        id_prefix="bench",
    )
    predicted: dict[str, str] = {}
    for cluster in outcome.clusters:
        for record_id in cluster.record_ids:
            predicted[record_id] = cluster.cluster_id

    ids = [r.record_id for r in bench.records]
    labels_true = [bench.truth[i] for i in ids]
    # A record the algorithm refused to place is its own singleton, never silently excluded.
    labels_pred = [predicted.get(i, f"unplaced-{i}") for i in ids]

    facts = {
        "clusters": len(outcome.clusters),
        "records": len(ids),
        "unplaced": sum(1 for i in ids if i not in predicted),
        "degenerate_groups": outcome.groups_degenerate,
        "semantic_splits": outcome.semantic_splits,
        "outcome": outcome,
    }
    return adjusted_rand_index(labels_true, labels_pred), facts


WARD_PURITY = "no cluster spans two wards"
CATEGORY_PURITY = "no cluster mixes two categories"
CO_LOCATED = "co-located categories stay separate"
WARD_LINE = "sites 200 m apart across a ward boundary stay separate"
DEGENERATE = "ward-centroid input recovers exactly (ward, category)"
INVARIANTS = (WARD_PURITY, CATEGORY_PURITY, CO_LOCATED, WARD_LINE, DEGENERATE)


def check_purity(outcome, bench: Benchmark, label: str) -> list[tuple[str, str]]:
    """Structural violations, tagged with the invariant they break. A hit is a bug."""
    by_id = {r.record_id: r for r in bench.records}
    problems: list[tuple[str, str]] = []
    for cluster in outcome.clusters:
        wards = {by_id[i].location.ward for i in cluster.record_ids}
        cats = {by_id[i].category for i in cluster.record_ids}
        if len(wards) > 1:
            problems.append(
                (WARD_PURITY, f"{label}: {cluster.cluster_id} spans "
                              f"{sorted(w or '?' for w in wards)}")
            )
        if len(cats) > 1:
            problems.append(
                (CATEGORY_PURITY, f"{label}: {cluster.cluster_id} mixes "
                                  f"{sorted(c.value for c in cats)}")
            )
    return problems


# ---------------------------------------------------------------------------------------
# Scenarios
# ---------------------------------------------------------------------------------------
def scenario_co_located_categories(cfg: DistrictConfig, seed: int) -> Benchmark:
    """Two different problems at the identical coordinate. Category must keep them apart."""
    ward = cfg.wards[0]
    sites = [
        Site(f"colo-{c.value}", ward.name, c, ward.lat, ward.lon, _phrase_texts(c))
        for c in (DemandCategory.DRAINAGE, DemandCategory.STREET_LIGHTING)
    ]
    return populate(cfg, sites, seed=seed, per_site=25, jitter_m=0.0)


def scenario_cross_ward(cfg: DistrictConfig, seed: int) -> Benchmark:
    """Same category, 200 m apart, opposite sides of a ward line. The line must win."""
    a, b = cfg.wards[0], cfg.wards[1]
    lat, lon = a.lat, a.lon
    lat2, lon2 = _offset(lat, lon, 200.0, 0.0)
    cat = DemandCategory.DRAINAGE
    sites = [
        Site("edge-a", a.name, cat, lat, lon, _phrase_texts(cat)),
        Site("edge-b", b.name, cat, lat2, lon2, _phrase_texts(cat)),
    ]
    return populate(cfg, sites, seed=seed, per_site=25, jitter_m=20.0)


def scenario_chained(cfg: DistrictConfig, seed: int) -> Benchmark:
    """The documented weakness: two real sites joined by a trail of demand between them.

    Single-link chains through the bridge and merges them. This is not a threshold, it is a
    number we publish about a known limitation, because a stated weakness is worth more than
    a hidden one. Complete-link would fix it and would break a genuinely long flooded road,
    which is the more common case.
    """
    ward = cfg.wards[0]
    cat = DemandCategory.ROAD
    far_lat, far_lon = _offset(ward.lat, ward.lon, 900.0, 0.0)
    sites = [
        Site("chain-a", ward.name, cat, ward.lat, ward.lon, _phrase_texts(cat)),
        Site("chain-b", ward.name, cat, far_lat, far_lon, _phrase_texts(cat)),
    ]
    bench = populate(cfg, sites, seed=seed, per_site=25, jitter_m=40.0)
    # The bridge: four records at 250 m spacing between the two sites, each labelled with the
    # site it is nearer to, so the truth partition stays honest.
    for n, north in enumerate((250.0, 400.0, 550.0, 700.0)):
        lat, lon = _offset(ward.lat, ward.lon, north, 0.0)
        record_id = f"bench-bridge-{n}"
        template = bench.records[0]
        bench.records.append(
            template.model_copy(
                update={
                    "record_id": record_id,
                    "location": template.location.model_copy(update={"lat": lat, "lon": lon}),
                }
            )
        )
        bench.truth[record_id] = "chain-a" if north <= 450.0 else "chain-b"
    return bench


# Benchmark-only wording. Two genuinely different problems that a citizen would file under
# the same category from the same street corner - the only case where a lexical split can
# add information that geography cannot.
TANKER = (
    ("en", "the water tanker has not come to our lane for a week", "the water tanker has not come to our lane for a week"),
    ("en", "no tanker delivery this week, we are buying water", "no tanker delivery this week, we are buying water"),
    ("en", "tanker skipped our street again today", "tanker skipped our street again today"),
)
PIPELINE = (
    ("en", "the pipeline is leaking and flooding the road", "the pipeline is leaking and flooding the road"),
    ("en", "burst pipeline floods the road every morning", "burst pipeline floods the road every morning"),
    ("en", "leaking pipeline has flooded the road outside", "leaking pipeline has flooded the road outside"),
)


def scenario_two_problems_one_place(cfg: DistrictConfig, seed: int) -> Benchmark:
    """The semantic pass's audition: same ward, same category, same point, two problems."""
    ward = cfg.wards[0]
    cat = DemandCategory.WATER_SUPPLY
    sites = [
        Site("problem-tanker", ward.name, cat, ward.lat, ward.lon, TANKER),
        Site("problem-pipeline", ward.name, cat, ward.lat, ward.lon, PIPELINE),
    ]
    return populate(cfg, sites, seed=seed, per_site=25, jitter_m=0.0)


# ---------------------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate S6 clustering against known sites.")
    parser.add_argument("--district", default="configs/pune.yaml")
    parser.add_argument("--seed", type=int, default=20260821)
    parser.add_argument("--wards", type=int, default=6)
    parser.add_argument("--sites-per-ward", type=int, default=3)
    parser.add_argument("--per-site", type=int, default=40)
    parser.add_argument("--semantic", type=float, default=0.5,
                        help="Threshold used for the semantic-pass audition columns.")
    args = parser.parse_args()

    cfg = load_config(args.district)
    sites = build_sites(cfg, n_wards=args.wards, sites_per_ward=args.sites_per_ward)

    print()
    print(f"  S6 clustering evaluation - {cfg.display_name}")
    print(f"  {len(sites)} known sites across {args.wards} wards, {args.per_site} records each")
    print(f"  single-link radius {cfg.cluster.radius_m:.0f} m, ward-bounded, "
          f"sites {SITE_RING_M:.0f} m from centroid "
          f"({SITE_RING_M * math.sqrt(3):.0f} m apart at {args.sites_per_ward} per ward)")
    print()

    clean = populate(cfg, sites, seed=args.seed, per_site=args.per_site, jitter_m=60.0)
    noisy = populate(cfg, sites, seed=args.seed + 1, per_site=args.per_site,
                     jitter_m=150.0, misplace_p=0.05)

    ari_clean, clean_facts = score(clean, cfg, None)
    ari_noisy, noisy_facts = score(noisy, cfg, None)

    scores = {"ari_clean": ari_clean, "ari_noisy": ari_noisy}
    print(f"  {'metric':<26}{'ARI':>8}{'floor':>9}   verdict")
    print("  " + "-" * 58)
    failures = []
    for metric, floor in THRESHOLDS.items():
        value = scores[metric]
        ok = value >= floor
        if not ok:
            failures.append(metric)
        print(f"  {metric:<26}{value:>8.3f}{floor:>9.2f}   {'PASS' if ok else 'FAIL'}")

    print()
    print(f"  clean:  {clean_facts['clusters']} clusters from {clean_facts['records']} records "
          f"(truth: {len(sites)} sites)")
    print(f"  noisy:  {noisy_facts['clusters']} clusters from {noisy_facts['records']} records "
          f"(5% of records misplaced into another ward by simulated extraction error)")

    # ---------------------------------------------------------------- hard invariants
    print()
    print("  INVARIANTS (a violation is a bug, not a low score)")
    violations: list[tuple[str, str]] = []

    violations += check_purity(clean_facts["outcome"], clean, "clean")
    violations += check_purity(noisy_facts["outcome"], noisy, "noisy")

    colo = scenario_co_located_categories(cfg, args.seed)
    _, colo_facts = score(colo, cfg, None)
    violations += check_purity(colo_facts["outcome"], colo, "co-located")
    if colo_facts["clusters"] != 2:
        violations.append(
            (CO_LOCATED, f"expected 2 clusters at one point, got {colo_facts['clusters']}")
        )

    edge = scenario_cross_ward(cfg, args.seed)
    _, edge_facts = score(edge, cfg, None)
    violations += check_purity(edge_facts["outcome"], edge, "cross-ward")
    if edge_facts["clusters"] != 2:
        violations.append(
            (WARD_LINE, f"200 m apart across a ward line merged into "
                        f"{edge_facts['clusters']} cluster(s)")
        )

    degen = populate(cfg, sites, seed=args.seed, per_site=args.per_site, jitter_m=0.0,
                     collapse_to_ward_centroid=True)
    degen_ari, degen_facts = score(degen, cfg, None)
    expected_groups = len({(s.ward, s.category) for s in sites})
    if degen_facts["clusters"] != expected_groups:
        violations.append(
            (DEGENERATE, f"expected {expected_groups} (ward, category) groups, "
                         f"got {degen_facts['clusters']}")
        )
    if degen_facts["degenerate_groups"] != degen_facts["clusters"]:
        violations.append((DEGENERATE, "degeneracy not detected on every group"))

    broken = {key for key, _ in violations}
    for invariant in INVARIANTS:
        print(f"    [{'FAIL' if invariant in broken else ' OK '}] {invariant}")
    if violations:
        print()
        for key, message in violations:
            print(f"    ! {key} -- {message}")

    print()
    print(f"  ward-centroid input (= today's corpus): {degen_facts['clusters']} clusters, "
          f"ARI {degen_ari:.3f} - TRIVIALLY 1.000 BY CONSTRUCTION, not a result.")
    print("    Truth there is (ward, category) and so is the prediction. This is the number")
    print("    that must never be quoted as clustering accuracy.")

    # ---------------------------------------------------------------- semantic audition
    print()
    print(f"  SEMANTIC PASS AUDITION (token cosine >= {args.semantic})")
    print(f"    {'scenario':<34}{'off':>8}{'on':>8}   effect")
    print("    " + "-" * 62)

    two = scenario_two_problems_one_place(cfg, args.seed)
    rows = [
        ("clean sites", clean, ari_clean),
        ("noisy sites", noisy, ari_noisy),
        ("two problems, one place", two, score(two, cfg, None)[0]),
    ]
    for label, bench, off in rows:
        on, facts_on = score(bench, cfg, args.semantic)
        delta = on - off
        arrow = "helps" if delta > 0.01 else ("shatters" if delta < -0.01 else "no change")
        print(f"    {label:<34}{off:>8.3f}{on:>8.3f}   {arrow} ({delta:+.3f}, "
              f"{facts_on['semantic_splits']} splits)")

    # One threshold proves nothing - the question is whether ANY threshold both recovers the
    # two-problems case and leaves the geometric cases alone. Sweep it and let the table
    # answer, rather than picking a number that flatters the feature.
    print()
    print("    threshold sweep (ARI per scenario; 'off' row is the shipped default)")
    print(f"      {'tau':>5}{'clean':>9}{'noisy':>9}{'two-problems':>15}")
    print("      " + "-" * 38)
    print(f"      {'off':>5}{rows[0][2]:>9.3f}{rows[1][2]:>9.3f}{rows[2][2]:>15.3f}")
    for tau in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        values = [score(bench, cfg, tau)[0] for _, bench, _ in rows]
        print(f"      {tau:>5.1f}{values[0]:>9.3f}{values[1]:>9.3f}{values[2]:>15.3f}")

    # ---------------------------------------------------------------- known weakness
    chained = scenario_chained(cfg, args.seed)
    chain_ari, chain_facts = score(chained, cfg, None)
    print()
    print("  KNOWN WEAKNESS (published, not hidden)")
    print(f"    two real sites 900 m apart, bridged by 4 records at 250 m spacing:")
    print(f"      single-link merged them into {chain_facts['clusters']} cluster(s), "
          f"ARI {chain_ari:.3f}")
    print("      chaining is the price of not having to be told how many sites a ward has.")

    print()
    if failures or violations:
        if failures:
            print(f"  FAILED: {', '.join(failures)}")
        if violations:
            print(f"  INVARIANT VIOLATIONS: {len(violations)}")
        print("  Fix the algorithm. Do NOT lower the floors.")
        return 1
    print("  ALL FLOORS MET, ALL INVARIANTS HELD")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
