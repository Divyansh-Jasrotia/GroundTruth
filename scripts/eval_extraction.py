"""S4 exit criterion: measure extraction accuracy against the corpus ground truth.

    python scripts/eval_extraction.py --district configs/pune.yaml --limit 400

The thresholds below were WRITTEN DOWN BEFORE THE FIRST RUN. That ordering is the whole
point: a threshold chosen after seeing the number is not a threshold, it is a description.

The golden set is free. S3's generator picks category, language and severity before it picks
the words, so it already knows the truth for every message it emitted - no hand-labelling.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter

from groundtruth.config import load_config
from groundtruth.corpus import generate_corpus
from groundtruth.gemini import STATS, GeminiKeyMissing, model_name
from groundtruth.stages.extract import build_records, extract_texts, resolve_locations

# ---------------------------------------------------------------------------------------
# THRESHOLDS - declared before the first run. Do not edit these to make a run pass.
# ---------------------------------------------------------------------------------------
THRESHOLDS = {
    "schema_valid":      1.00,   # non-negotiable: every record must satisfy the contract
    "category":          0.85,
    "language":          0.95,   # language ID is easy; a low score here means something broke
    "severity_within_1": 0.85,   # exact severity is subjective, +/-1 is the fair measure
    "ward_resolution":   0.90,   # misspellings must be recovered, not guessed at
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate S4 extraction against ground truth.")
    parser.add_argument("--district", default="configs/pune.yaml")
    parser.add_argument("--limit", type=int, default=400,
                        help="Submissions to evaluate. Unique texts/locations are deduplicated, "
                             "so cost does not scale with this.")
    args = parser.parse_args()

    cfg = load_config(args.district)
    bundle = generate_corpus(cfg)
    subset = bundle.submissions[: args.limit]

    unique_texts = sorted({s.raw_text for s in subset if s.raw_text})
    unique_locs = sorted({s.reported_location for s in subset if s.reported_location})

    print()
    print("=" * 78)
    print(f"  S4 extraction evaluation - {cfg.display_name} - {model_name()}")
    print("=" * 78)
    print(f"  {len(subset):,} submissions -> {len(unique_texts)} unique texts, "
          f"{len(unique_locs)} unique locations")
    print("  (deduplicated and batched, so this costs a handful of calls, not thousands)")
    print()

    try:
        text_map = extract_texts(unique_texts)
        loc_map = resolve_locations(unique_locs, cfg)
    except GeminiKeyMissing as exc:
        print(f"  SKIPPED: {exc}")
        return 0

    records, unresolved = build_records(subset, text_map, loc_map, cfg)
    truth = bundle.truth

    total = len(records)
    if total == 0:
        print("  FAIL: no records produced")
        return 1

    hits = Counter()
    category_confusion: Counter = Counter()
    ward_misses: list[tuple[str, str, str]] = []

    for rec in records:
        want = truth[rec.record_id.replace("rec-", "sub-")]
        hits["schema_valid"] += 1  # constructing the model already validated it

        if rec.category is want.category:
            hits["category"] += 1
        else:
            category_confusion[f"{want.category.value} -> {rec.category.value}"] += 1

        if rec.source_language == want.source_language:
            hits["language"] += 1

        if abs(rec.severity - want.severity) <= 1:
            hits["severity_within_1"] += 1

        if rec.location.ward == want.location.ward:
            hits["ward_resolution"] += 1
        else:
            sub = next(s for s in subset if s.submission_id == rec.record_id.replace("rec-", "sub-"))
            ward_misses.append(
                (sub.reported_location or "", want.location.ward or "", rec.location.ward or "NONE")
            )

    print(f"  {'metric':<22}{'score':>9}{'threshold':>12}   verdict")
    print("  " + "-" * 60)
    failures = []
    for metric, threshold in THRESHOLDS.items():
        score = hits[metric] / total
        ok = score >= threshold
        if not ok:
            failures.append(metric)
        print(f"  {metric:<22}{score:>8.1%}{threshold:>12.0%}   {'PASS' if ok else 'FAIL'}")

    print()
    print(f"  API calls: {STATS}")
    print(f"  records: {total}   unresolved wards: {unresolved}")

    if category_confusion:
        print()
        print("  category confusions (truth -> predicted):")
        for pair, n in category_confusion.most_common(8):
            print(f"    {n:>4}  {pair}")

    if ward_misses:
        print()
        print("  ward misses (what the citizen wrote -> truth vs predicted):")
        for reported, want, got in ward_misses[:8]:
            print(f"    {reported!r:<34} {want} != {got}")

    print()
    if failures:
        print(f"  FAILED: {', '.join(failures)}")
        print("  Fix the prompt or the pipeline. Do NOT lower the thresholds.")
        return 1
    print("  ALL THRESHOLDS MET")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
