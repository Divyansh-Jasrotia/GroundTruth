"""S3 demo: generate and inspect a district's synthetic demand corpus.

    python scripts/demo_corpus.py --district configs/pune.yaml

Runs standalone, no credentials, no network. This is the source for the video beat where
"thousands of requests across languages become demand clusters" (spec section 9, 1:10-1:50).
"""

from __future__ import annotations

import argparse
from collections import Counter

from groundtruth.config import load_config
from groundtruth.contracts import DemandCategory
from groundtruth.corpus import generate_corpus, summarise

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def bar(pct: float, width: int = 34) -> str:
    return "#" * int(pct / 100 * width)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate and inspect the S3 demand corpus.")
    parser.add_argument("--district", default="configs/pune.yaml")
    parser.add_argument("--samples", type=int, default=6, help="Example messages to print.")
    args = parser.parse_args()

    cfg = load_config(args.district)
    bundle = generate_corpus(cfg)
    counts = summarise(bundle)

    print()
    print("=" * 78)
    print(f"  S3 demand corpus - {cfg.display_name}  ({len(bundle):,} messages)")
    print("=" * 78)
    print()
    print("  *** SAMPLE DATA. Synthetic citizen messages, not real grievances. ***")
    print(f"  Distribution provenance: {cfg.corpus.distribution_source.strip()[:200]}")
    print()

    for dim in ("category", "language", "channel", "evidence_type"):
        total = sum(counts[dim].values())
        print(f"  {dim.replace('_', ' ').upper()}")
        for key, value in sorted(counts[dim].items(), key=lambda kv: -kv[1]):
            pct = value / total * 100
            print(f"    {key:<18} {value:>6,}  {pct:5.1f}%  {bar(pct)}")
        print()

    print("  DEMAND BY WARD (volume tracks population, not noise)")
    pops = {w.name: w.population for w in cfg.wards}
    for ward, value in sorted(counts["ward"].items(), key=lambda kv: -kv[1]):
        print(f"    {ward:<16} {value:>5,} msgs   population {pops[ward]:>7,}")
    print()

    print("  SEASONALITY - drainage peaks in the monsoon, water supply in summer")
    for category in (DemandCategory.DRAINAGE, DemandCategory.WATER_SUPPLY):
        months = Counter(
            r.received_at.month for r in bundle.truth.values() if r.category is category
        )
        total = sum(months.values())
        row = "  ".join(
            f"{MONTHS[m - 1]}:{months.get(m, 0) / total * 100:4.1f}%" for m in range(1, 13)
        )
        print(f"    {category.value}")
        print(f"      {row}")
    print()

    print(f"  SAMPLE MESSAGES (as a citizen actually sent them)")
    seen: set[str] = set()
    shown = 0
    for submission in bundle.submissions:
        truth = bundle.truth[submission.submission_id]
        key = f"{truth.source_language}/{truth.category.value}"
        if key in seen:
            continue
        seen.add(key)
        shown += 1
        print()
        print(f"    [{truth.source_language}] {submission.raw_text}")
        print(f"      -> {truth.text_normalised_en}")
        print(f"      -> category={truth.category.value}  severity={truth.severity}  "
              f"ward={truth.location.ward}  channel={truth.channel.value}  "
              f"via={truth.evidence_type.value}")
        if shown >= args.samples:
            break
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
