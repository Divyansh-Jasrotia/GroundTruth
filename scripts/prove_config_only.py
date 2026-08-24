"""S13: turn the "nothing is district-specific" claim into something mechanically proven.

    python scripts/prove_config_only.py

Spec §3 says "Nothing in the system is district-specific." That is easy to assert and easy to
be wrong about - one hardcoded ward name, one `if district == "pune"`, and the claim is false
while every test still passes.

So this proves it two ways rather than asserting it:

  1. the pipeline runs to a ranked list on EVERY config in configs/, in two languages and two
     scripts, on one urban and one rural constituency;
  2. `git diff --stat src/` is EMPTY afterwards - not one line of source changed to make the
     second district work.

It also greps src/ for the district names themselves, because the diff check only catches a
change made *today*; a district name committed last week would slip past it.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

from groundtruth.config import load_config
from groundtruth.run import run_pipeline

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"

# Words that would betray district-specific code. Deliberately includes the demo districts
# themselves and the languages they speak.
FORBIDDEN = re.compile(
    r"\b(pune|nalgonda|suryapet|kodad|huzurnagar|maharashtra|telangana|kasba|yerwada|"
    r"hadapsar|mothey|mattampally)\b",
    re.IGNORECASE,
)
# Files where a district name is legitimate: fixtures and the stub scenario exist to BE a
# specific place, and docstrings cite real examples on purpose.
EXEMPT = {"_scenario.py"}


def scan_source() -> list[tuple[Path, int, str]]:
    """Find district names in EXECUTABLE source. Prose may cite a real place; code may not.

    Docstring tracking is why this is more than a grep. A first version skipped only lines
    beginning with a quote, so continuation lines inside multi-line docstrings were reported
    as violations - three false positives that would have trained everyone to ignore the
    output, which is worse than not checking.
    """
    hits = []
    for path in sorted(SRC.rglob("*.py")):
        if path.name in EXEMPT or "__pycache__" in path.parts:
            continue
        in_docstring = False
        delimiter = ""
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            stripped = line.strip()

            if in_docstring:
                if delimiter in line:
                    in_docstring = False
                continue
            if stripped.startswith("#"):
                continue
            for mark in ('"""', "'''"):
                if mark in stripped:
                    # Opens and closes on the same line -> not a block; otherwise we are in.
                    if stripped.count(mark) == 1:
                        in_docstring, delimiter = True, mark
                    break
            if in_docstring:
                continue

            if FORBIDDEN.search(line):
                hits.append((path.relative_to(REPO), n, stripped[:90]))
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(description="Prove the pipeline is config-only.")
    ap.add_argument("--configs", nargs="*", default=None)
    args = ap.parse_args()

    configs = [Path(c) for c in args.configs] if args.configs else sorted(
        (REPO / "configs").glob("*.yaml")
    )

    print()
    print("  S13 - config-only proof")
    print(f"  {len(configs)} district config(s) found")
    print()

    failures: list[str] = []
    degraded_runs: list[str] = []
    print(f"    {'config':<20}{'district':<18}{'lang':<6}{'recs':>6}{'flag':>6}  status")
    print("    " + "-" * 78)
    for path in configs:
        try:
            cfg = load_config(path)
            state = run_pipeline(str(path))
            recs = len(state.recommendations)
            flagged = sum(
                1 for r in state.recommendations
                if r.delivery_status.value == "not_visible_persists"
            )
            # A stage that FELL BACK at runtime is not the same as one configured to a stub.
            # Reporting only the recommendation count would let a district that degraded to
            # fixtures look exactly like one that ran for real - which is how "it works on
            # both districts" becomes a claim nobody checked.
            fell_back = [
                n.split(":")[0] for n in state.notes if "FAILED at runtime" in n
            ]
            ok = recs > 0
            if not ok:
                failures.append(f"{path.name} produced no recommendations")
            if fell_back:
                degraded_runs.append(f"{path.name}: {', '.join(fell_back)} fell back mid-run")
            status = "ok" if ok and not fell_back else ("DEGRADED" if ok else "EMPTY")
            print(f"    {path.name:<20}{cfg.display_name[:16]:<18}{cfg.primary_language:<6}"
                  f"{recs:>6}{flagged:>6}  {status}")
            if fell_back:
                for note in state.notes:
                    if "FAILED at runtime" in note:
                        print(f"      ! {note[:140]}")
        except Exception as exc:  # a config that cannot run is the failure this test is for
            failures.append(f"{path.name}: {type(exc).__name__}: {exc}")
            print(f"    {path.name:<20}{'-':<18}{'-':<6}{'-':>6}{'-':>6}  FAILED")

    if degraded_runs:
        print()
        print("    NOTE: a degraded run does NOT disprove the config-only claim - the code was")
        print("    identical - but it does mean that district's output came partly from")
        print("    fixtures, so do not quote its numbers.")

    # ------------------------------------------------------------------ the git proof
    print()
    print("  git diff --stat src/  (must be empty)")
    diff = subprocess.run(
        ["git", "diff", "--stat", "--", "src/"],
        cwd=REPO, capture_output=True, text=True,
    )
    body = diff.stdout.strip()
    if body:
        failures.append("src/ was modified to run a second district")
        for line in body.splitlines():
            print(f"    {line}")
    else:
        print("    (empty - not one line of src/ changed)")

    # ------------------------------------------------------------------ the grep proof
    print()
    print("  district names in src/ code (docstrings and comments exempt)")
    hits = scan_source()
    if hits:
        failures.append(f"{len(hits)} district name(s) hardcoded in src/")
        for path, n, line in hits[:10]:
            print(f"    {path}:{n}  {line}")
    else:
        print("    (none - no district name appears in executable source)")

    print()
    if failures:
        print(f"  FAILED: {len(failures)}")
        for f in failures:
            print(f"    ! {f}")
        return 1
    print("  PROVEN: every district runs on the same code, changed only by its config file.")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
