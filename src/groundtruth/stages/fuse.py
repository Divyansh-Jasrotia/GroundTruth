"""S7 - real fusion. Replaces stubs/fuse.py.

Spec §4 puts this join on BigQuery. It runs on DuckDB over local tables instead, because
BigQuery needs a billing account (DEVIATIONS.md). The SQL is ordinary ANSI, so the September
migration is a connection string rather than a rewrite. At one constituency's volume the
engine is irrelevant; what matters is that the join is written down as SQL a reviewer can read
rather than buried in a Python loop.

THE FAILURE THIS STAGE EXISTS TO PREVENT is a row explosion. Joining 66 clusters to 283 works
on ward alone is many-to-many: a ward with 60 works turns one cluster into 60 rows, and every
count, sum and average downstream is then silently multiplied. Nothing crashes. The numbers
just quietly become wrong, and a demand_count of 4,260 looks as plausible on a slide as 71.

The defence is structural rather than a check bolted on afterwards: **aggregate first, then
join 1:1**. Prior sanctions are collapsed to one row per cluster BEFORE they meet the cluster
table, so the join cannot multiply anything. `assert_no_explosion` then verifies the invariant
held, because a structural argument that nobody tests is a comment.
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb

from groundtruth.contracts import was_actually_sanctioned
from groundtruth.stages.base import PipelineState
from groundtruth.workclass import satisfied_categories

# One row per cluster, guaranteed. The prior-sanction aggregate is computed in its own scope
# and joined on cluster_id, which is unique - so the cardinality of the result is the
# cardinality of `clusters`, by construction rather than by luck.
FUSION_SQL = """
WITH sanction_rollup AS (
    SELECT
        l.cluster_id,
        COUNT(*)                             AS prior_sanction_count,
        COALESCE(SUM(w.amount_inr), 0)       AS prior_sanction_total_inr,
        MIN(w.sanction_date)                 AS first_sanction_date,
        MAX(w.sanction_date)                 AS last_sanction_date
    FROM work_links l
    JOIN works w ON w.work_id = l.work_id
    GROUP BY l.cluster_id
)
SELECT
    c.cluster_id,
    c.ward,
    c.category,
    c.demand_count,
    c.mean_severity,
    c.distinct_months,
    d.population,
    d.deprivation_index,
    d.infra_indicator,
    COALESCE(s.prior_sanction_count, 0)     AS prior_sanction_count,
    COALESCE(s.prior_sanction_total_inr, 0) AS prior_sanction_total_inr,
    s.first_sanction_date,
    s.last_sanction_date
FROM clusters c
LEFT JOIN demographics d ON d.ward = c.ward
LEFT JOIN sanction_rollup s ON s.cluster_id = c.cluster_id
ORDER BY c.cluster_id
"""


def _insert(con, sql: str, rows: list) -> None:
    """executemany, but tolerant of nothing to insert.

    DuckDB raises on an empty parameter list. A constituency whose works file failed to load
    has clusters and no works, which is a degraded state the Spine is supposed to survive -
    not a crash. Found by a test, not in a demo.
    """
    if rows:
        con.executemany(sql, rows)


class RowExplosion(AssertionError):
    """The join multiplied rows. Every downstream number would be wrong."""


@dataclass
class FusionReport:
    clusters_in: int = 0
    rows_out: int = 0
    work_links: int = 0
    wards_matched: int = 0
    wards_missing: tuple[str, ...] = ()
    works_considered: int = 0
    works_excluded_unsanctioned: int = 0


def assert_no_explosion(clusters_in: int, rows_out: int) -> None:
    """One cluster in, one row out. The silent failure mode, made loud."""
    if rows_out != clusters_in:
        raise RowExplosion(
            f"fusion returned {rows_out} rows for {clusters_in} clusters. "
            f"A many-to-many join has multiplied the data; every count, sum and average "
            f"downstream is now wrong. Aggregate before joining."
        )


def build_work_links(state: PipelineState) -> tuple[list[tuple[str, str]], int, int]:
    """(cluster_id, work_id) pairs: which sanctions could have answered which demand.

    Category relevance is decided in Python, from the work NAME, because that is where the
    keyword logic already lives and having two copies of it - one in SQL - is how they drift
    apart. The SQL joins on the resulting pairs.
    """
    links: list[tuple[str, str]] = []
    considered = 0
    excluded = 0
    for work in state.works:
        if not was_actually_sanctioned(work.reported_status):
            excluded += 1
            continue
        considered += 1
        categories = satisfied_categories(work.work_name_raw)
        for cluster in state.clusters:
            if cluster.location.ward != work.location.ward:
                continue
            if cluster.category.value in categories:
                links.append((cluster.cluster_id, work.work_id))
    return links, considered, excluded


def run(state: PipelineState) -> PipelineState:
    cfg = state.config
    if not state.clusters:
        state.notes.append("fuse[real S7]: no clusters to fuse")
        return state

    links, considered, excluded = build_work_links(state)

    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE clusters (cluster_id VARCHAR, ward VARCHAR, category VARCHAR, "
        "demand_count INTEGER, mean_severity DOUBLE, distinct_months INTEGER)"
    )
    _insert(
        con,
        "INSERT INTO clusters VALUES (?, ?, ?, ?, ?, ?)",
        [
            (c.cluster_id, c.location.ward, c.category.value, c.demand_count,
             c.mean_severity, c.distinct_months)
            for c in state.clusters
        ],
    )

    con.execute(
        "CREATE TABLE demographics (ward VARCHAR, population INTEGER, "
        "deprivation_index DOUBLE, infra_indicator DOUBLE)"
    )
    _insert(
        con,
        "INSERT INTO demographics VALUES (?, ?, ?, ?)",
        [(w.name, w.population, w.deprivation_index, w.infra_indicator) for w in cfg.wards],
    )

    con.execute(
        "CREATE TABLE works (work_id VARCHAR, ward VARCHAR, amount_inr DOUBLE, "
        "sanction_date DATE)"
    )
    _insert(
        con,
        "INSERT INTO works VALUES (?, ?, ?, ?)",
        [
            (w.work_id, w.location.ward, w.sanctioned_amount_inr, w.sanction_date)
            for w in state.works
        ],
    )

    con.execute("CREATE TABLE work_links (cluster_id VARCHAR, work_id VARCHAR)")
    _insert(con, "INSERT INTO work_links VALUES (?, ?)", links)

    rows = con.execute(FUSION_SQL).fetchall()
    columns = [d[0] for d in con.description]
    con.close()

    assert_no_explosion(len(state.clusters), len(rows))

    by_id = {c.cluster_id: c for c in state.clusters}
    links_by_cluster: dict[str, list[str]] = {}
    for cluster_id, work_id in links:
        links_by_cluster.setdefault(cluster_id, []).append(work_id)

    report = FusionReport(
        clusters_in=len(state.clusters),
        rows_out=len(rows),
        work_links=len(links),
        works_considered=considered,
        works_excluded_unsanctioned=excluded,
    )
    missing: set[str] = set()

    for row in rows:
        record = dict(zip(columns, row))
        cluster = by_id[record["cluster_id"]]
        if record["population"] is None:
            missing.add(cluster.location.ward or "?")
            continue
        report.wards_matched += 1
        # Ward population as the catchment. NOT split across the ward's clusters: a drainage
        # problem and a road problem in the same ward can both affect everyone who lives
        # there, and dividing by the number of categories would be arithmetic dressed up as
        # analysis. It does mean population must never be SUMMED across recommendations.
        cluster.population_served = int(record["population"])
        cluster.deprivation_index = float(record["deprivation_index"] or 0.0)
        cluster.infra_indicator = record["infra_indicator"]
        cluster.related_work_ids = links_by_cluster.get(cluster.cluster_id, [])

    report.wards_missing = tuple(sorted(missing))

    note = (
        f"fuse[real S7]: DuckDB join, {report.rows_out} rows out for {report.clusters_in} "
        f"clusters in (1:1 asserted, no row explosion) | {report.work_links} cluster-to-work "
        f"links from {report.works_considered} sanctioned works "
        f"({report.works_excluded_unsanctioned} unsanctioned proposals excluded) | "
        f"{report.wards_matched} clusters got ward demographics"
    )
    if report.wards_missing:
        note += f" | NO ward row for: {', '.join(report.wards_missing[:5])}"
    note += (
        f" | population is WARD population as catchment, from {cfg.wards_source[:40]}..."
    )
    state.notes.append(note)
    return state
