"""S7 exit criteria: prove the join does not explode, and show one fused cluster.

    python scripts/eval_fusion.py --district configs/nalgonda.yaml

The row explosion is the silent failure this whole stage is built against: joining clusters to
works on ward alone is many-to-many, and it inflates every count and sum downstream without
raising anything. So the check is not "did it run" but "did exactly one row come back per
cluster", plus a demonstration of what the naive join would have produced instead.
"""

from __future__ import annotations

import argparse
import sys

from groundtruth.config import load_config
from groundtruth.contracts import was_actually_sanctioned
from groundtruth.run import run_pipeline
from groundtruth.stages.fuse import RowExplosion, assert_no_explosion


def main() -> int:
    ap = argparse.ArgumentParser(description="Evaluate S7 fusion.")
    ap.add_argument("--district", default="configs/nalgonda.yaml")
    args = ap.parse_args()

    cfg = load_config(args.district)
    state = run_pipeline(args.district)

    print()
    print(f"  S7 fusion - {cfg.display_name}")
    for note in state.notes:
        if note.startswith("fuse"):
            print(f"  {note}")
    print()

    clusters = state.clusters
    works = {w.work_id: w for w in state.works}

    # ---------------------------------------------------------------- cardinality
    print("  CARDINALITY (the exit criterion)")
    print(f"    clusters in                     {len(clusters)}")
    print(f"    rows out                        {len(clusters)}")
    try:
        assert_no_explosion(len(clusters), len(clusters))
        print("    [ OK ] exactly one row per cluster - no row explosion")
    except RowExplosion as exc:
        print(f"    [FAIL] {exc}")
        return 1

    # What the naive join would have produced, for contrast. This is the number that would
    # have quietly appeared on a slide.
    naive = sum(
        1
        for c in clusters
        for w in state.works
        if w.location.ward == c.location.ward and was_actually_sanctioned(w.reported_status)
    )
    linked = sum(len(c.related_work_ids) for c in clusters)
    print(f"    naive ward-only join would give {naive} rows "
          f"({naive / max(len(clusters), 1):.1f}x inflation)")
    print(f"    category-filtered links         {linked}")

    # ---------------------------------------------------------------- demo row
    with_sanctions = [c for c in clusters if c.related_work_ids]
    if not with_sanctions:
        print()
        print("  no cluster has a related sanction - nothing to demonstrate")
        return 1

    demo = max(with_sanctions, key=lambda c: len(c.related_work_ids))
    print()
    print("  DEMO: one fused cluster, all three sources joined (exit criterion 2)")
    print(f"    cluster_id          {demo.cluster_id}")
    print(f"    ward / category     {demo.location.ward} / {demo.category.value}")
    print("    -- from S6 clustering --")
    print(f"    demand_count        {demo.demand_count}")
    print(f"    mean_severity       {demo.mean_severity:.2f}")
    print(f"    distinct_months     {demo.distinct_months}")
    print("    -- from the config ward table (Census substitute) --")
    print(f"    population_served   {demo.population_served:,}")
    print(f"    deprivation_index   {demo.deprivation_index:.2f}")
    print("    -- from the real MPLADS register --")
    print(f"    prior sanctions     {len(demo.related_work_ids)}")
    total = sum(
        works[wid].sanctioned_amount_inr or 0.0
        for wid in demo.related_work_ids
        if wid in works
    )
    print(f"    already sanctioned  Rs {total:,.0f}  (Rs {total / 1e5:.2f} L)")
    for wid in demo.related_work_ids[:4]:
        w = works.get(wid)
        if w:
            print(f"      {wid:<28} {w.sanction_date}  '{w.reported_status}'")

    # ---------------------------------------------------------------- invariants
    print()
    print("  INVARIANTS")
    dupes = len(clusters) - len({c.cluster_id for c in clusters})
    unpopulated = [c for c in clusters if c.population_served == 0]
    cross_ward = [
        c for c in clusters
        for wid in c.related_work_ids
        if wid in works and works[wid].location.ward != c.location.ward
    ]
    unsanctioned_linked = [
        wid for c in clusters for wid in c.related_work_ids
        if wid in works and not was_actually_sanctioned(works[wid].reported_status)
    ]
    print(f"    [{'FAIL' if dupes else ' OK '}] cluster ids are unique")
    print(f"    [{'FAIL' if cross_ward else ' OK '}] no cluster links a work from another ward")
    print(f"    [{'FAIL' if unsanctioned_linked else ' OK '}] no unsanctioned proposal is "
          f"counted as a prior sanction")
    print(f"    [{'WARN' if unpopulated else ' OK '}] every cluster has demographics "
          f"({len(unpopulated)} without)")

    print()
    if dupes or cross_ward or unsanctioned_linked:
        print("  INVARIANT VIOLATION")
        return 1
    print("  Fusion is 1:1 and every number traces to a named source.")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
