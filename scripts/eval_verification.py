"""S9 exit criteria: state what delivery verification can and cannot see, and measure it.

    python scripts/eval_verification.py --district configs/nalgonda.yaml

Two jobs, and the first matters more than the second right now.

1. THE CENSUS. Spec §11 and the S9 exit criteria require the supported work classes to be
   STATED, not implied. This walks every sanctioned work through the four gates and reports
   how many survive at each imagery resolution. It needs no imagery and no API key, so the
   claim "we verify X of this constituency's works" is always backed by a number anyone can
   reproduce.

2. THE LABELLED SET. If the manifest carries hand-labelled pairs (`"truth": "built"` or
   `"not_built"`), the vision verdict is scored against them. With no labelled pairs the
   accuracy is reported as NOT MEASURED - never as a pass.

THRESHOLD DECLARED BEFORE ANY IMAGERY EXISTS, which is the only honest moment to declare it.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter

from groundtruth import detectability
from groundtruth.config import load_config
from groundtruth.contracts import DeliveryStatus, was_actually_sanctioned
from groundtruth.imagery import CuratedPairs, get_provider
from groundtruth.run import run_pipeline

THRESHOLDS = {
    # Of hand-labelled before/after pairs, the fraction where the model's built/not-built
    # call matches the label. 0.80 because a change-detection call that is wrong one time in
    # five is still useful for triage but must never be presented as proof.
    "vision_accuracy": 0.80,
}

SCORED_TRUTH = ("built", "not_built")
DECIDED = (
    DeliveryStatus.DELIVERED_RESOLVED, DeliveryStatus.DELIVERED_PERSISTS,
    DeliveryStatus.NOT_VISIBLE_PERSISTS,
)
BUILT = (DeliveryStatus.DELIVERED_RESOLVED, DeliveryStatus.DELIVERED_PERSISTS)


def score_labelled(truths: dict[str, str], evidence: dict) -> dict[str, int]:
    """Score decided verdicts against built/not_built labels. Refusals are NOT free points.

    The first version of this compared `is the verdict DELIVERED` with `is the label built`,
    which silently scored every UNKNOWN as a correct not_built call. A verifier that refused
    every pair would then have scored 100% against a labeller who saw nothing - the exact
    number this whole script exists to prevent. So: a pair counts only when the model actually
    decided; refusals are reported alongside, never inside, the accuracy.
    """
    decided = refused = hits = 0
    for work_id, truth in truths.items():
        if truth not in SCORED_TRUTH:
            continue
        ev = evidence.get(work_id)
        if ev is None or ev.status not in DECIDED:
            refused += 1
            continue
        decided += 1
        if (ev.status in BUILT) == (truth == "built"):
            hits += 1
    return {"decided": decided, "refused": refused, "hits": hits}

TIERS = [
    ("Sentinel-2 (free, dated)", detectability.SENTINEL2_M),
    ("Landsat / HLS (free, dated)", detectability.LANDSAT_HLS_M),
    ("PlanetScope (paid)", detectability.PLANETSCOPE_M),
    ("sub-metre (paid / drone)", detectability.SUBMETRE_M),
]


def main() -> int:
    ap = argparse.ArgumentParser(description="Evaluate S9 delivery verification.")
    ap.add_argument("--district", default="configs/nalgonda.yaml")
    args = ap.parse_args()

    cfg = load_config(args.district)
    # The FULL pipeline, not just the works loader. A verdict of NOT_VISIBLE_PERSISTS needs
    # two things - imagery showing nothing built AND citizen demand continuing after the
    # sanction - and the second half lives in state.records. An earlier version of this script
    # built a bare PipelineState and ran only the works stage, so records was always empty,
    # `_demand_persists` always returned False, and the evaluation could NEVER report the
    # product's central case however good the imagery was. It reported 0 and looked correct.
    state = run_pipeline(args.district)
    works = state.works

    print()
    print(f"  S9 delivery verification - {cfg.display_name}")
    print(f"  {len(works)} works in the register")
    print()

    # ------------------------------------------------------------------ gate census
    sanctioned = [w for w in works if was_actually_sanctioned(w.reported_status)]
    visible = [w for w in sanctioned if w.is_verifiable_class]

    print("  GATE 1-2: what is even a candidate")
    print(f"    {len(works):>5}  works in the register")
    print(f"    {len(sanctioned):>5}  actually sanctioned "
          f"({len(works) - len(sanctioned)} were never funded)")
    print(f"    {len(visible):>5}  AND of a visually verifiable class "
          f"({len(sanctioned) - len(visible)} are drains, pipelines, borewells, street lights)")

    print()
    print("  GATE 3: how many of those are physically big enough to see")
    print(f"    {'imagery tier':<32}{'m/px':>7}{'detectable':>12}{'share':>8}")
    print("    " + "-" * 60)
    for label, res in TIERS:
        n = sum(
            1 for w in visible
            if detectability.assess(w.work_class, w.sanctioned_amount_inr, res).detectable
        )
        share = n / len(visible) if visible else 0.0
        print(f"    {label:<32}{res:>7g}{n:>12}{share:>8.0%}")

    needed = [
        detectability.resolution_needed(w.work_class, w.sanctioned_amount_inr) for w in visible
    ]
    needed = sorted(x for x in needed if x is not None)
    if needed:
        print()
        print(f"    resolution required by the MEDIAN candidate work: "
              f"{needed[len(needed) // 2]:.1f} m/pixel or finer")
        print(f"    best free dated imagery available: "
              f"{detectability.SENTINEL2_M:g} m/pixel (Sentinel-2)")
        gap = detectability.SENTINEL2_M / needed[len(needed) // 2]
        print(f"    -> free imagery is about {gap:.0f}x too coarse for the typical work here")

    # ------------------------------------------------------------------ gate 4 + vision
    provider = get_provider(cfg.imagery.provider, cfg.imagery.manifest_path)
    print()
    print(f"  GATE 4: imagery available from provider '{provider.name}' "
          f"({'no imagery' if provider.resolution_m == float('inf') else f'{provider.resolution_m:g} m/px'})")

    truths: dict[str, str] = {}
    if isinstance(provider, CuratedPairs):
        for problem in provider.problems:
            print(f"    ! {problem}")
        print(f"    {len(provider)} curated pair(s) in {provider.manifest_path}")
        for w in works:
            pair = provider.pair_for(w.work_id)
            if pair is None:
                continue
            if pair.truth:
                truths[w.work_id] = pair.truth
            ev = state.evidence.get(w.work_id)
            verdict = ev.status.value if ev is not None else "-"
            conf = f"{ev.confidence:.2f}" if ev is not None else "-"
            print(f"      {w.work_id.split('/')[-1]:>6}  {pair.before_date} -> {pair.after_date}"
                  f"  label={pair.truth or '-':<10} model={verdict:<22} conf={conf}")
    else:
        print("    no curated manifest configured - see data/imagery/README.md")

    unclear = sum(1 for t in truths.values() if t == "unclear")
    scorable = sum(1 for t in truths.values() if t in SCORED_TRUTH)

    print()
    print(f"  {'metric':<20}{'score':>10}{'floor':>9}   verdict")
    print("  " + "-" * 52)

    failures: list[str] = []
    tally = score_labelled(truths, state.evidence)
    if tally["decided"] == 0:
        print(f"  {'vision_accuracy':<20}{'--':>10}{THRESHOLDS['vision_accuracy']:>9.0%}   "
              f"NOT MEASURED")
        print()
        if not truths:
            print("    No labelled before/after pairs exist yet, so change-detection accuracy")
            print("    has NOT been measured and must not be claimed. The threshold above was")
            print("    declared before any imagery existed, which is the only honest moment.")
        else:
            print(f"    {len(truths)} pair(s) were reviewed: {scorable} labelled built/not_built, "
                  f"{unclear} labelled unclear.")
            if scorable:
                print(f"    The model refused all {tally['refused']} scorable pair(s), so there is "
                      f"nothing to score. A refusal is not a correct not_built call.")
            else:
                print("    Nothing is scorable: the labeller could not decide either. That is a")
                print("    finding about the imagery, not a pass.")
    else:
        score = tally["hits"] / tally["decided"]
        ok = score >= THRESHOLDS["vision_accuracy"]
        if not ok:
            failures.append("vision_accuracy")
        print(f"  {'vision_accuracy':<20}{score:>9.1%}{THRESHOLDS['vision_accuracy']:>9.0%}   "
              f"{'PASS' if ok else 'FAIL'}   (n={tally['decided']} decided, "
              f"{tally['refused']} refused, {unclear} unclear)")
    if isinstance(provider, CuratedPairs) and provider.truth_provenance and truths:
        print()
        print("    LABEL PROVENANCE: " + provider.truth_provenance)

    # ------------------------------------------------------------------ full-run refusals
    reasons = Counter()
    for ev in state.evidence.values():
        if ev.status is DeliveryStatus.UNKNOWN and ev.reasoning:
            reasons[ev.reasoning.split(".")[0][:60]] += 1

    print()
    print("  WHY VERDICTS WERE REFUSED (a refusal is a result, not a gap)")
    for reason, n in reasons.most_common(6):
        print(f"    {n:>5}  {reason}")

    print()
    for note in state.notes[-2:]:
        print(f"  {note[:160]}")

    print()
    if failures:
        print(f"  FAILED: {', '.join(failures)}")
        return 1
    print("  Census complete. Vision accuracy is measured only when labelled pairs exist.")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
