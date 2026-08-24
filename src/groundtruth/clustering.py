"""S6 - clustering. Demand records become place-and-problem clusters.

A `DemandCluster` is the unit the rest of the product reasons about: one PLACE with one
PROBLEM and the citizen demand behind it. Everything downstream - S7's join, S9's delivery
check, S8's ranking - operates on clusters, not on individual messages.

Three design decisions worth defending:

1. **The ward is a hard boundary.** Two demands 200 m apart but in different wards are never
   merged. The ward is the accountability unit a budget is actually allocated against, and it
   is the public granularity ceiling (spec section 6). A cluster that straddles two wards
   cannot be handed to anyone.

2. **Single-link agglomeration, not k-means.** Nobody knows how many problem sites a ward has,
   so an algorithm that must be told k is the wrong shape. Single-link takes a distance and
   discovers the count. It chains - A-B 300 m, B-C 300 m puts A and C together at 600 m - which
   is the right behaviour for a flooded stretch of road or a broken lane, and the wrong one if
   two genuine sites are joined by a trail of demand. `scripts/eval_clustering.py` measures
   exactly that failure.

3. **The semantic pass is off unless it earns its place.** Category already carries most of the
   semantic signal, and a lexical split fires on paraphrase, shattering correct clusters. It is
   implemented, measured in both directions by the evaluation, and defaults to disabled with
   the measured numbers written into PROGRESS.md.

DEGENERACY, STATED OUT LOUD: after S4 every record in a ward carries that ward's centroid
coordinate, because S4 resolves a citizen's free text to a ward NAME and looks the coordinate
up from the district config. So on today's corpus the spatial pass has nothing to separate and
collapses to one cluster per (ward, category). The code detects that case, short-circuits it,
and reports it in the stage note. The ARI numbers therefore come from a synthetic benchmark
with real geometry, never from the corpus.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import combinations

from groundtruth.contracts import DemandCategory, DemandCluster, DemandRecord, LocationRef

EARTH_RADIUS_M = 6_371_008.8
_METRES_PER_DEGREE_LAT = 111_320.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


class _Union:
    """Union-find. Single-link clustering is just connected components under a threshold."""

    def __init__(self, n: int) -> None:
        self._parent = list(range(n))

    def find(self, i: int) -> int:
        root = i
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[i] != root:  # path compression
            self._parent[i], i = root, self._parent[i]
        return root

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self._parent[max(ra, rb)] = min(ra, rb)

    def components(self) -> list[list[int]]:
        buckets: dict[int, list[int]] = defaultdict(list)
        for i in range(len(self._parent)):
            buckets[self.find(i)].append(i)
        return [buckets[k] for k in sorted(buckets)]


# ---------------------------------------------------------------------------------------
# Semantic similarity - deliberately the cheapest thing that could work
# ---------------------------------------------------------------------------------------
_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Function words carry no problem-identity. Not a full stopword list, just the ones that
# actually appear in civic complaint glosses and would inflate every similarity score.
_STOPWORDS = frozenset(
    """the and or of in on at to for from with by is are was were be been has have had
    it its this that there here we our my me they their you your not no non do does did will
    would can could please sir madam very much many some any all every""".split()
)


def text_tokens(record: DemandRecord) -> frozenset[str]:
    """Content tokens of a record's English text. Empty set means 'no semantic evidence'."""
    text = (record.text_normalised_en or record.raw_text or "").lower()
    return frozenset(
        t for t in _TOKEN_RE.findall(text) if len(t) > 2 and t not in _STOPWORDS
    )


def token_cosine(a: frozenset[str], b: frozenset[str]) -> float:
    """Cosine over binary bag-of-words vectors (the Ochiai coefficient).

    No IDF, no embeddings. The NOT-list for S6 forbids reaching for deep embeddings before a
    cheap measure has been shown to fall short, so this is the thing that has to be shown to
    fall short first.
    """
    if not a or not b:
        return 0.0
    return len(a & b) / math.sqrt(len(a) * len(b))


# ---------------------------------------------------------------------------------------
# Clustering
# ---------------------------------------------------------------------------------------
@dataclass
class ClusterOutcome:
    """Clusters plus an honest account of what was thrown away and why."""

    clusters: list[DemandCluster] = field(default_factory=list)
    dropped_unplaced: dict[str, int] = field(default_factory=dict)
    dropped_below_min: int = 0
    dropped_below_min_records: int = 0
    groups_total: int = 0
    groups_degenerate: int = 0
    semantic_splits: int = 0

    @property
    def dropped_unplaced_total(self) -> int:
        return sum(self.dropped_unplaced.values())

    @property
    def all_coords_degenerate(self) -> bool:
        """True when NO group had any geometry to work with - today's corpus."""
        return self.groups_total > 0 and self.groups_degenerate == self.groups_total


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "x"


def _spatial_components(
    records: list[DemandRecord], radius_m: float
) -> tuple[list[list[int]], bool]:
    """Single-link components under a metric distance. Returns (components, was_degenerate)."""
    n = len(records)
    coords = [(r.location.lat, r.location.lon) for r in records]

    first = coords[0]
    if all(c == first for c in coords):
        # Every record on one point. Burning O(n^2) haversine calls to prove that 0 < radius
        # is pure waste, and this is the common case on the current corpus - see the module
        # docstring. Short-circuit and report it so nobody mistakes it for real geometry.
        return [list(range(n))], True

    if n == 1:
        return [[0]], False

    uf = _Union(n)
    # Sort by latitude so the inner loop can stop as soon as the latitude gap alone exceeds
    # the radius. Turns the worst-case O(n^2) into something near-linear for spread-out data
    # without changing a single membership decision.
    order = sorted(range(n), key=lambda i: coords[i][0])
    lat_gap_deg = radius_m / _METRES_PER_DEGREE_LAT
    for a in range(n):
        i = order[a]
        for b in range(a + 1, n):
            j = order[b]
            if coords[j][0] - coords[i][0] > lat_gap_deg:
                break
            if haversine_m(*coords[i], *coords[j]) <= radius_m:
                uf.union(i, j)
    return uf.components(), False


def _semantic_split(
    records: list[DemandRecord],
    member_idx: list[int],
    threshold: float,
    min_shared_tokens: int,
) -> list[list[int]]:
    """Split one spatial component into sub-groups of records that talk about the same thing.

    Records with no usable text are NOT split out. A voice note whose transcript did not
    survive carries no semantic evidence, and splitting on absent evidence asserts a
    distinction nobody demonstrated. They join the largest sub-group instead.
    """
    tokens = {i: text_tokens(records[i]) for i in member_idx}
    speaking = [i for i in member_idx if tokens[i]]
    silent = [i for i in member_idx if not tokens[i]]

    if len(speaking) < 2:
        return [sorted(member_idx)]

    local = {orig: k for k, orig in enumerate(speaking)}
    uf = _Union(len(speaking))
    for i, j in combinations(speaking, 2):
        shared = tokens[i] & tokens[j]
        if len(shared) >= min_shared_tokens and token_cosine(tokens[i], tokens[j]) >= threshold:
            uf.union(local[i], local[j])

    groups = [[speaking[k] for k in comp] for comp in uf.components()]
    if silent:
        groups.sort(key=len, reverse=True)
        groups[0].extend(silent)
    return [sorted(g) for g in sorted(groups, key=lambda g: (-len(g), g[0]))]


def cluster_records(
    records: list[DemandRecord],
    *,
    radius_m: float = 400.0,
    min_demand: int = 3,
    semantic_split_threshold: float | None = None,
    min_shared_tokens: int = 2,
    id_prefix: str = "cl",
) -> ClusterOutcome:
    """Group demand records into place-and-problem clusters.

    `population_served`, `deprivation_index` and `estimated_cost_inr` are deliberately left at
    their defaults: those are S7's join and S8's costing. S6's contract is the grouping and the
    demand statistics that fall out of it.
    """
    outcome = ClusterOutcome(
        dropped_unplaced={"location_uncertain": 0, "no_coordinates": 0, "no_ward": 0}
    )

    usable: list[DemandRecord] = []
    for rec in records:
        loc = rec.location
        if loc.location_uncertain:
            # Never guess. A wrongly placed complaint is worse than an unplaced one, and S5
            # applies the same rule to sanctioned works.
            outcome.dropped_unplaced["location_uncertain"] += 1
        elif loc.lat is None or loc.lon is None:
            outcome.dropped_unplaced["no_coordinates"] += 1
        elif not loc.ward:
            outcome.dropped_unplaced["no_ward"] += 1
        else:
            usable.append(rec)

    groups: dict[tuple[str, DemandCategory], list[DemandRecord]] = defaultdict(list)
    for rec in usable:
        groups[(rec.location.ward or "", rec.category)].append(rec)
    outcome.groups_total = len(groups)

    clusters: list[DemandCluster] = []
    for ward, category in sorted(groups, key=lambda k: (k[0], k[1].value)):
        members = groups[(ward, category)]
        components, degenerate = _spatial_components(members, radius_m)
        if degenerate:
            outcome.groups_degenerate += 1

        if semantic_split_threshold is not None:
            split: list[list[int]] = []
            for comp in components:
                parts = _semantic_split(
                    members, comp, semantic_split_threshold, min_shared_tokens
                )
                if len(parts) > 1:
                    outcome.semantic_splits += len(parts) - 1
                split.extend(parts)
            components = split

        for n, comp in enumerate(components):
            picked = [members[i] for i in comp]
            if len(picked) < min_demand:
                outcome.dropped_below_min += 1
                outcome.dropped_below_min_records += len(picked)
                continue
            clusters.append(
                _build_cluster(
                    cluster_id=f"{id_prefix}-{_slug(ward)}-{category.value}-{n:02d}",
                    ward=ward,
                    category=category,
                    members=picked,
                )
            )

    # Deterministic order, biggest demand first. Ties broken by id so two runs never differ.
    clusters.sort(key=lambda c: (-c.demand_count, c.cluster_id))
    outcome.clusters = clusters
    return outcome


def _build_cluster(
    *, cluster_id: str, ward: str, category: DemandCategory, members: list[DemandRecord]
) -> DemandCluster:
    n = len(members)
    lat = sum(m.location.lat for m in members) / n  # type: ignore[misc]
    lon = sum(m.location.lon for m in members) / n  # type: ignore[misc]
    first = members[0].location
    months = {(m.received_at.year, m.received_at.month) for m in members}

    return DemandCluster(
        cluster_id=cluster_id,
        location=LocationRef(
            state=first.state,
            district=first.district,
            block=first.block,
            ward=ward,
            lat=lat,
            lon=lon,
            geo_confidence=sum(m.location.geo_confidence for m in members) / n,
            location_uncertain=False,
        ),
        category=category,
        record_ids=[m.record_id for m in members],
        demand_count=n,
        mean_severity=sum(m.severity for m in members) / n,
        distinct_months=len(months),
        is_sample_data=any(m.is_sample_data for m in members),
    )


# ---------------------------------------------------------------------------------------
# Evaluation metric
# ---------------------------------------------------------------------------------------
def adjusted_rand_index(labels_true: list, labels_pred: list) -> float:
    """Adjusted Rand Index between two partitions of the same items.

    Written out rather than pulled from scikit-learn: it is twenty lines of contingency table,
    the prototype has no numpy or sklearn dependency, and a metric quoted in a pitch is a
    metric worth being able to derive on a whiteboard.

    ARI = (RI - E[RI]) / (max(RI) - E[RI]). 1.0 is identical partitions; 0.0 is what random
    labelling scores; negative is worse than random.
    """
    if len(labels_true) != len(labels_pred):
        raise ValueError("label lists must be the same length")
    n = len(labels_true)
    if n == 0:
        return 1.0

    def choose2(x: int) -> float:
        return x * (x - 1) / 2.0

    contingency: dict[tuple, int] = defaultdict(int)
    rows: dict = defaultdict(int)
    cols: dict = defaultdict(int)
    for t, p in zip(labels_true, labels_pred):
        contingency[(t, p)] += 1
        rows[t] += 1
        cols[p] += 1

    sum_cells = sum(choose2(v) for v in contingency.values())
    sum_rows = sum(choose2(v) for v in rows.values())
    sum_cols = sum(choose2(v) for v in cols.values())
    total_pairs = choose2(n)
    if total_pairs == 0:
        return 1.0

    expected = sum_rows * sum_cols / total_pairs
    maximum = (sum_rows + sum_cols) / 2.0
    if maximum == expected:
        # Both partitions are degenerate (all-one-cluster, or all-singletons). No information
        # to compare, so say so honestly rather than dividing by zero.
        return 1.0 if sum_cells == sum_rows == sum_cols else 0.0
    return (sum_cells - expected) / (maximum - expected)
