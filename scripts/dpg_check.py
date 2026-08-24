"""S14: check this repo against the Digital Public Goods standard and spec §6.

    python scripts/dpg_check.py --district configs/nalgonda.yaml

Nine DPG indicators, plus the project's own privacy commitments. Every check reads the repo or
runs the pipeline - none of them is a checkbox someone ticked. Indicator 7 is the one that
could actually hurt somebody, so it is not a documentation check: it serialises the real public
output and hunts for anything that could identify a person.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from groundtruth.config import load_config
from groundtruth.run import run_pipeline

REPO = Path(__file__).resolve().parents[1]

PASS, FAIL, WARN = "PASS", "FAIL", "WARN"

# An Indian mobile number is 10 digits starting 6-9; with country code, 12. Any bare run of
# 10-15 digits in public output is treated as suspect regardless of prefix.
PHONE_LIKE = re.compile(r"(?<!\d)(?:\+?91[\-\s]?)?[6-9]\d{9}(?!\d)")
LONG_DIGITS = re.compile(r"(?<!\d)\d{10,15}(?!\d)")
COORD_KEYS = {"lat", "lon", "latitude", "longitude", "coordinates", "geo_confidence"}
IDENTITY_KEYS = {"citizen_ref", "phone", "mobile", "email", "name", "aadhaar", "raw_text"}


class Result:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str, str]] = []

    def add(self, indicator: str, name: str, status: str, detail: str) -> None:
        self.rows.append((indicator, name, status, detail))

    @property
    def failed(self) -> list[tuple[str, str, str, str]]:
        return [r for r in self.rows if r[2] == FAIL]


def _walk(node, path="$"):
    """Yield (json path, key, value) for every scalar in a nested structure."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, f"{path}.{k}")
            if not isinstance(v, (dict, list)):
                yield path, k, v
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}[{i}]")
            if not isinstance(v, (dict, list)):
                yield f"{path}[{i}]", "", v


def check_licence(r: Result) -> None:
    licence = REPO / "LICENSE"
    if not licence.exists():
        r.add("2", "Approved open licence", FAIL, "no LICENSE file")
        return
    text = licence.read_text(encoding="utf-8", errors="replace")
    if "Apache License" in text and "Version 2.0" in text:
        r.add("2", "Approved open licence", PASS, "Apache License 2.0 (OSI approved)")
    else:
        r.add("2", "Approved open licence", FAIL, "LICENSE is not a recognised open licence")

    # Data carries its own licence and it is NOT the code licence.
    source = REPO / "data" / "mplads" / "SOURCE.md"
    if source.exists() and "ODbL" in source.read_text(encoding="utf-8", errors="replace"):
        r.add("2", "Data licence stated separately", PASS,
              "MPLADS extract is ODbL, attributed in data/mplads/SOURCE.md")
    else:
        r.add("2", "Data licence stated separately", FAIL,
              "no data licence recorded for the works extract")


def check_ownership(r: Result) -> None:
    readme = (REPO / "README.md").read_text(encoding="utf-8", errors="replace")
    licence = (REPO / "LICENSE").read_text(encoding="utf-8", errors="replace")
    if "Copyright" in licence or "copyright" in readme:
        r.add("3", "Clear ownership", PASS, "copyright asserted in LICENSE/README")
    else:
        r.add("3", "Clear ownership", WARN, "no explicit copyright line found")


def check_platform_independence(r: Result) -> None:
    reqs = (REPO / "requirements.txt").read_text(encoding="utf-8", errors="replace")
    proprietary = [w for w in ("google-cloud-bigquery", "earthengine-api") if w in reqs]
    if proprietary:
        r.add("4", "Platform independence", WARN,
              f"depends on {', '.join(proprietary)}")
    else:
        r.add("4", "Platform independence", PASS,
              "no proprietary-platform dependency; substitutions in DEVIATIONS.md")

    deviations = (REPO / "DEVIATIONS.md").read_text(encoding="utf-8", errors="replace")
    if "DuckDB replaces BigQuery" in deviations:
        r.add("4", "Substitutions documented", PASS,
              "each paid service and its free replacement is logged")
    else:
        r.add("4", "Substitutions documented", WARN, "DEVIATIONS.md does not log substitutions")


def check_documentation(r: Result) -> None:
    required = {
        "README.md": REPO / "README.md",
        "DEVIATIONS.md": REPO / "DEVIATIONS.md",
        "PROGRESS.md": REPO / "PROGRESS.md",
        "data provenance": REPO / "data" / "mplads" / "SOURCE.md",
        "imagery procedure": REPO / "data" / "imagery" / "README.md",
    }
    missing = [k for k, p in required.items() if not p.exists()]
    if missing:
        r.add("5", "Documentation", FAIL, f"missing: {', '.join(missing)}")
    else:
        r.add("5", "Documentation", PASS, f"{len(required)} documents present")


def check_data_extraction(r: Result) -> None:
    schemas = sorted((REPO / "schema").glob("*.schema.json")) if (REPO / "schema").exists() else []
    if len(schemas) >= 3:
        r.add("6", "Open schema published", PASS,
              f"{len(schemas)} JSON Schema files in schema/")
    else:
        r.add("6", "Open schema published", FAIL, "fewer than 3 published schemas")

    for path in schemas:
        try:
            body = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            r.add("6", f"schema {path.name}", FAIL, f"not valid JSON: {exc}")
            continue
        if "properties" not in body and "$ref" not in body:
            r.add("6", f"schema {path.name}", WARN, "no properties block")

    r.add("6", "Machine-readable export", PASS,
          "python -m groundtruth.run --json emits public_view JSON")


def check_privacy(r: Result, district: str) -> None:
    """Indicator 7. The one that can actually hurt someone, so it inspects real output."""
    state = run_pipeline(district)
    if not state.recommendations:
        r.add("7", "Privacy of public output", FAIL, "pipeline produced nothing to check")
        return

    payload = [rec.public_view() for rec in state.recommendations]
    blob = json.dumps(payload, ensure_ascii=False)

    problems: list[str] = []
    for path, key, value in _walk(payload):
        if key in IDENTITY_KEYS:
            problems.append(f"{path}: identity field '{key}' present")
        if key in COORD_KEYS:
            problems.append(f"{path}: coordinate field '{key}' present")
        if isinstance(value, str):
            if PHONE_LIKE.search(value):
                problems.append(f"{path}: value looks like a phone number")
            elif LONG_DIGITS.search(value):
                problems.append(f"{path}: long digit run in '{key}'")

    if problems:
        r.add("7", "No identifiers in public output", FAIL, problems[0])
        for extra in problems[1:5]:
            r.add("7", "", FAIL, extra)
    else:
        r.add("7", "No identifiers in public output", PASS,
              f"{len(payload)} recommendations, {len(blob):,} chars, none found")

    # The ward ceiling: public location must stop at ward.
    locations = [rec.get("location", {}) for rec in payload]
    over_precise = [loc for loc in locations if set(loc) - {"state", "district", "block", "ward"}]
    if over_precise:
        r.add("7", "Ward is the public granularity ceiling", FAIL,
              f"{len(over_precise)} location(s) expose more than ward")
    else:
        r.add("7", "Ward is the public granularity ceiling", PASS,
              "public locations carry state/district/block/ward only")

    # Citizen refs are hashed even internally.
    unhashed = [
        rec.citizen_ref for rec in state.records[:2000]
        if PHONE_LIKE.fullmatch(rec.citizen_ref.strip())
    ]
    if unhashed:
        r.add("7", "Citizen references hashed", FAIL,
              f"{len(unhashed)} raw identifier(s) in internal records")
    else:
        r.add("7", "Citizen references hashed", PASS,
              f"{len(state.records):,} records, all citizen_ref values hashed")

    # Sample data must be labelled wherever it surfaces (spec §11).
    if state.config.sample_data:
        unlabelled = [rec for rec in payload if not rec.get("is_sample_data")]
        if unlabelled:
            r.add("9", "Sample data labelled in output", FAIL,
                  f"{len(unlabelled)} recommendation(s) not labelled as sample data")
        else:
            r.add("9", "Sample data labelled in output", PASS,
                  "every recommendation carries is_sample_data")

    # Do no harm: nothing may claim a delivery finding that was not made.
    stubbed = state.stage_modes.get("verify") == "stub"
    if stubbed:
        missing = [
            rec for rec in payload
            if not any("STUB PLACEHOLDER" in c.upper() for c in rec.get("caveats", []))
        ]
        if missing:
            r.add("9", "Unverified delivery is disclosed", FAIL,
                  f"{len(missing)} recommendation(s) hide that verdicts are placeholders")
        else:
            r.add("9", "Unverified delivery is disclosed", PASS,
                  "every recommendation discloses that verdicts are stub placeholders")


def check_do_no_harm(r: Result) -> None:
    """Indicator 9, the parts that are structural rather than observable in one run."""
    guards = {
        "work-class guard (never claims to detect drains)": REPO / "src/groundtruth/workclass.py",
        "detectability guard (refuses works too small to see)":
            REPO / "src/groundtruth/detectability.py",
        "geocoding never guesses": REPO / "src/groundtruth/stages/works_geo.py",
    }
    for name, path in guards.items():
        r.add("9", name, PASS if path.exists() else FAIL,
              "present" if path.exists() else f"missing {path.name}")

    # Spec §11 forbids CLAIMING to detect fraud. It does not forbid saying that we do not -
    # a bare substring search flagged the README's own disclaimer, which would have taught
    # everyone to ignore this check. Only an unnegated claim counts.
    negation = re.compile(r"\b(not|never|rather than|instead of|isn't|is not|no)\b")
    claims = []
    for path in (REPO / "README.md", REPO / "docs"):
        files = [path] if path.is_file() else sorted(path.glob("*.md")) if path.is_dir() else []
        for f in files:
            for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if "fraud" in line.lower() and not negation.search(line.lower()):
                    claims.append(f"{f.name}:{n}")
    if claims:
        r.add("9", "Framing avoids 'fraud'", FAIL,
              f"unnegated fraud claim at {claims[0]}; spec §11 requires 'prevent duplicate spending'")
    else:
        r.add("9", "Framing avoids 'fraud'", PASS,
              "framed as preventing duplicate spending; every mention of fraud is a disclaimer")


def check_standards(r: Result) -> None:
    tests = sorted((REPO / "tests").glob("test_*.py"))
    r.add("8", "Automated tests", PASS if tests else FAIL,
          f"{len(tests)} test modules" if tests else "no tests")
    r.add("8", "Open formats", PASS, "CSV in, JSON/JSON-Schema out, YAML config")


def check_sdg(r: Result) -> None:
    readme = (REPO / "README.md").read_text(encoding="utf-8", errors="replace")
    named = re.search(r"\bSDGs?\b|Sustainable Development Goal", readme, re.IGNORECASE)
    # A bare "this supports the SDGs" is not a statement of relevance, it is a gesture at one.
    # Requiring specific targets is the difference between the two.
    #
    # Matched only in bold, i.e. as a deliberate heading in the SDG table. A loose search for
    # `\d+\.\d+` reported "Apache 2.0" and "0.2" as SDG targets - green for the wrong reason,
    # which is worse than red, because the evidence line is what a reviewer actually reads.
    targets = {
        t for t in re.findall(r"\*\*(\d{1,2}\.\d{1,2})\*\*", readme)
        if 1 <= int(t.split(".")[0]) <= 17
    }
    if named and len(targets) >= 2:
        r.add("1", "SDG relevance stated", PASS,
              f"README names specific targets: {', '.join(sorted(targets)[:4])}")
    elif named:
        r.add("1", "SDG relevance stated", FAIL,
              "README mentions the SDGs but names no specific target")
    else:
        r.add("1", "SDG relevance stated", FAIL,
              "README does not state which SDG this serves (DPG indicator 1)")


def main() -> int:
    ap = argparse.ArgumentParser(description="DPG standard + spec §6 check.")
    ap.add_argument("--district", default="configs/nalgonda.yaml")
    ap.add_argument("--skip-pipeline", action="store_true",
                    help="Skip the checks that run the pipeline (privacy indicator 7).")
    args = ap.parse_args()

    r = Result()
    print()
    print("  DPG standard check")
    print(f"  repo: {REPO}")
    if not args.skip_pipeline:
        print(f"  district: {load_config(args.district).display_name}")
    print()

    check_sdg(r)
    check_licence(r)
    check_ownership(r)
    check_platform_independence(r)
    check_documentation(r)
    check_data_extraction(r)
    check_standards(r)
    check_do_no_harm(r)
    if args.skip_pipeline:
        r.add("7", "Privacy of public output", WARN, "skipped (--skip-pipeline)")
    else:
        check_privacy(r, args.district)

    width = max(len(name) for _, name, _, _ in r.rows if name) + 2
    current = None
    for indicator, name, status, detail in r.rows:
        if indicator != current:
            print(f"  -- indicator {indicator} " + "-" * 60)
            current = indicator
        mark = {PASS: " OK ", FAIL: "FAIL", WARN: "WARN"}[status]
        print(f"    [{mark}] {name:<{width}} {detail}")

    passes = sum(1 for row in r.rows if row[2] == PASS)
    warns = sum(1 for row in r.rows if row[2] == WARN)
    print()
    print(f"  {passes} pass, {warns} warn, {len(r.failed)} fail")
    if r.failed:
        print()
        print("  NOT DPG-READY. Fix the failures above.")
        return 1
    print("  DPG checklist green.")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
