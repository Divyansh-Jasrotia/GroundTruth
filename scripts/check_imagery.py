"""Validate an imagery manifest BEFORE running the pipeline on it.

    python scripts/check_imagery.py

Authoring JSON by hand against a CSV of work ids is exactly the kind of task where a typo
costs twenty minutes of confusion. This checks every failure mode in one go and says which
line to fix - so the first time you run the real pipeline, it works.

Checks, in the order they bite:
  1. the file parses, and states resolution_m
  2. every work_id exists in the constituency's register
  3. the image files exist and are a format Gemini accepts
  4. each pair BRACKETS its work's sanction date
  5. the work passes the class and size guards at the stated resolution
  6. `truth` labels, if present, are spelled correctly
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from groundtruth import detectability
from groundtruth.config import load_config
from groundtruth.stages import works as works_stage
from groundtruth.stages.base import PipelineState

REPO = Path(__file__).resolve().parents[1]
OK_SUFFIX = {".png", ".jpg", ".jpeg", ".webp"}
# "unclear" is a real label: the pair was reviewed and the reviewer could not decide. Only
# the first two are scored; the third keeps a forced guess out of the accuracy number.
TRUTH_VALUES = ("built", "not_built", "unclear")
SCORED_TRUTH = ("built", "not_built")


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate an imagery manifest.")
    ap.add_argument("--district", default="configs/nalgonda.yaml")
    ap.add_argument("--manifest", default=None)
    args = ap.parse_args()

    cfg = load_config(args.district)
    path = Path(args.manifest or cfg.imagery.manifest_path)

    print()
    print(f"  Imagery manifest check - {path}")
    if not path.exists():
        print(f"  [FAIL] no manifest at {path}")
        print(f"         copy data/imagery/manifest.example.json to {path} and edit it")
        return 1

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"  [FAIL] not valid JSON: line {exc.lineno}, column {exc.colno} - {exc.msg}")
        print("         a trailing comma after the last item is the usual cause")
        return 1

    problems: list[str] = []

    resolution = raw.get("resolution_m")
    try:
        resolution = float(resolution)
        print(f"  [ OK ] resolution_m = {resolution:g} m/pixel")
    except (TypeError, ValueError):
        print("  [FAIL] resolution_m is missing or not a number")
        print("         without it the size guard cannot run, and every work is refused")
        return 1

    if resolution > 3.0:
        print(f"  [WARN] {resolution:g} m/pixel is coarse. Expect most works to be refused -")
        print("         run scripts/eval_verification.py to see exactly how many.")

    # Load the register so work ids and sanction dates can be checked against reality.
    state = PipelineState(config=cfg)
    state = works_stage.run(state)
    works = {w.work_id: w for w in state.works}
    print(f"  [ OK ] register loaded: {len(works)} works in {cfg.display_name}")

    pairs = raw.get("pairs") or []
    if not pairs:
        print("  [FAIL] the manifest lists no pairs")
        return 1

    print()
    print(f"  {len(pairs)} pair(s):")
    usable = 0
    for i, entry in enumerate(pairs):
        label = entry.get("work_id", f"<pair {i}>")
        errs: list[str] = []

        work = works.get(entry.get("work_id", ""))
        if work is None:
            errs.append("work_id is not in the register - copy it exactly from "
                        "data/mplads/nalgonda_works.csv")

        dates = {}
        for field in ("before_date", "after_date"):
            try:
                dates[field] = datetime.strptime(entry[field], "%Y-%m-%d").date()
            except (KeyError, ValueError):
                errs.append(f"{field} missing or not YYYY-MM-DD")

        for field in ("before_uri", "after_uri"):
            uri = entry.get(field)
            if not uri:
                errs.append(f"{field} missing")
                continue
            image = REPO / uri
            if not image.exists():
                errs.append(f"{field}: no file at {uri}")
            elif image.suffix.lower() not in OK_SUFFIX:
                errs.append(f"{field}: {image.suffix} is not a supported format "
                            f"({', '.join(sorted(OK_SUFFIX))})")

        if len(dates) == 2 and dates["before_date"] >= dates["after_date"]:
            errs.append("after_date must be later than before_date")

        if work is not None and len(dates) == 2 and not errs:
            if work.sanction_date is None:
                errs.append("this work has no sanction date, so no pair can bracket it")
            elif not (dates["before_date"] <= work.sanction_date <= dates["after_date"]):
                errs.append(
                    f"does not bracket the sanction date {work.sanction_date} - "
                    f"your pair runs {dates['before_date']} to {dates['after_date']}"
                )

        if work is not None:
            if not work.is_verifiable_class:
                errs.append(f"work class '{work.work_class}' is not visually verifiable, "
                            f"so no verdict can be issued whatever the imagery shows")
            else:
                det = detectability.assess(
                    work.work_class, work.sanctioned_amount_inr, resolution
                )
                if not det.detectable:
                    errs.append(f"too small at {resolution:g} m/pixel - {det.basis}")

        truth = entry.get("truth")
        if truth is not None and truth not in TRUTH_VALUES:
            errs.append(f"truth must be one of {', '.join(TRUTH_VALUES)}, got {truth!r}")

        if errs:
            print(f"    [FAIL] {label}")
            for e in errs:
                print(f"           - {e}")
            problems.extend(errs)
        else:
            usable += 1
            labelled = f" (labelled '{truth}')" if truth else " (no truth label)"
            print(f"    [ OK ] {label}{labelled}")

    print()
    labelled = sum(1 for e in pairs if e.get("truth") in SCORED_TRUTH)
    unclear = sum(1 for e in pairs if e.get("truth") == "unclear")
    if problems:
        print(f"  {usable}/{len(pairs)} pairs usable, {len(problems)} problem(s) above.")
        return 1

    print(f"  All {usable} pair(s) usable. {labelled} carry a scorable truth label, "
          f"{unclear} reviewed and labelled unclear.")
    if labelled < 3:
        print("  Add built/not_built labels to at least 3 pairs to get a measured accuracy "
              "number instead of NOT MEASURED.")
    if raw.get("truth_provenance"):
        print(f"  truth_provenance: {raw['truth_provenance'][:150]}...")
    print()
    print("  Next:")
    print(f"    1. in {args.district}, set  imagery.provider: curated")
    print(f"    2. in {args.district}, set  verify: real")
    print("    3. python scripts/eval_verification.py --district " + args.district)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
