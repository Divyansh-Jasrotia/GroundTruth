"""S2 exit criterion: prove the data is usable before anything is built on it.

    python scripts/verify_datasets.py --district configs/pune.yaml

Spec section 5: "Verify each one actually downloads before you architect around it. Budget a
half-day for this and do it first - a dataset that turns out to be aggregated to state level
breaks a whole layer."

Verdicts:
  OK        usable as-is
  DEGRADED  usable but with a stated limitation
  DEAD      not usable; the named fallback applies
  ABSENT    not configured yet
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from groundtruth.config import DistrictConfig, load_config
from groundtruth.stages.works import load_works_csv

OK, DEGRADED, DEAD, ABSENT = "OK", "DEGRADED", "DEAD", "ABSENT"

# Fields S9 cannot work without. Named here so a failure says which LAYER dies, not just
# which column is missing.
CRITICAL_FOR_VERIFICATION = ("work_name", "district", "amount", "sanction_date", "status")


def check_mplads(cfg: DistrictConfig) -> tuple[str, list[str]]:
    lines: list[str] = []
    if not cfg.data.mplads_file:
        return ABSENT, ["no data.mplads_file configured"]

    path = Path(cfg.data.mplads_file)
    if not path.exists():
        return DEAD, [f"file not found: {path}", "FALLBACK: hand-download from data.gov.in"]

    try:
        works, report = load_works_csv(path, district=cfg.district)
    except Exception as exc:
        return DEAD, [f"failed to parse: {type(exc).__name__}: {exc}"]

    lines.append(f"file: {path}")
    lines.append(f"rows in file: {report['rows_in_file']}")
    lines.append(f"works for {cfg.district}: {report['works_loaded']}")
    lines.append(f"other districts skipped: {report['skipped_wrong_district']}")

    verdict = OK

    if report["works_loaded"] == 0:
        return DEAD, lines + [f"no works matched district {cfg.district!r}"]

    missing_critical = [c for c in report["columns_missing"] if c in CRITICAL_FOR_VERIFICATION]
    if missing_critical:
        verdict = DEGRADED
        lines.append(f"MISSING CRITICAL COLUMNS: {', '.join(missing_critical)}")
        lines.append("  -> the delivery-evidence layer (S9) is degraded without these")
    elif report["columns_missing"]:
        lines.append(f"missing non-critical columns: {', '.join(report['columns_missing'])}")

    # Granularity. Spec section 5's specific warning: state-level data breaks a whole layer.
    districts = {w.district for w in works if w.district}
    if len(districts) == 1 and cfg.district in districts:
        lines.append(f"granularity: district-level or finer - OK ({cfg.district})")
    else:
        verdict = DEGRADED
        lines.append(f"granularity: WARNING - {len(districts)} distinct district values")

    # Coordinates. Confirmed absent in real MPLADS; this asserts it rather than assuming.
    with_coords = sum(1 for w in works if w.location.lat is not None)
    lines.append(
        f"coordinates present: {with_coords}/{len(works)} "
        "(MPLADS publishes none - this is why S5 exists)"
    )

    dated = [w for w in works if w.sanction_date]
    if not dated:
        verdict = DEGRADED
        lines.append("NO SANCTION DATES - S9 cannot pick before/after imagery without them")
    else:
        lo, hi = min(w.sanction_date for w in dated), max(w.sanction_date for w in dated)
        lines.append(f"sanction dates: {len(dated)}/{len(works)} present, {lo} to {hi}")

    amounts = [w.sanctioned_amount_inr for w in works if w.sanctioned_amount_inr]
    if amounts:
        lines.append(
            f"amounts: {len(amounts)}/{len(works)} present, "
            f"Rs {min(amounts)/1_00_000:.1f}L to Rs {max(amounts)/1_00_000:.1f}L, "
            f"total Rs {sum(amounts)/1_00_00_000:.2f} cr"
        )
    else:
        verdict = DEGRADED
        lines.append("NO AMOUNTS - the 'money already spent' claim cannot be made")

    claimed_complete = sum(
        1 for w in works if (w.reported_status or "").strip().lower().startswith("complet")
    )
    lines.append(
        f"claimed complete: {claimed_complete}/{len(works)} "
        "- these are the candidates for delivery verification"
    )

    verifiable = sum(1 for w in works if w.is_verifiable_class)
    lines.append(
        f"visually verifiable class: {verifiable}/{len(works)} "
        f"({report['unclassified']} unclassified) - only these may receive a verdict"
    )
    if verifiable == 0:
        verdict = DEAD
        lines.append("NO VERIFIABLE WORKS - the differentiator has nothing to run on")

    if "SAMPLE" in path.name.upper():
        verdict = DEGRADED if verdict == OK else verdict
        lines.append("NOTE: this is the SAMPLE file, not a real MPLADS export")

    return verdict, lines


def check_optional(label: str, value: str | None, purpose: str) -> tuple[str, list[str]]:
    if not value:
        return ABSENT, [f"not configured - {purpose}"]
    path = Path(value)
    if not path.exists():
        return DEAD, [f"file not found: {path}"]
    return OK, [f"file: {path} ({path.stat().st_size:,} bytes)"]


def check_wards(cfg: DistrictConfig) -> tuple[str, list[str]]:
    if not cfg.wards:
        return DEAD, ["no wards configured - clustering and demand allocation cannot run"]
    lines = [
        f"{len(cfg.wards)} wards, total population {sum(w.population for w in cfg.wards):,}",
        f"provenance: {cfg.wards_source.strip()[:120]}",
    ]
    verdict = OK
    if "SAMPLE" in cfg.wards_source.upper() or "NOT CENSUS" in cfg.wards_source.upper():
        verdict = DEGRADED
        lines.append("-> populations are placeholders; no claim about real population served")
    return verdict, lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a district's datasets are usable.")
    parser.add_argument("--district", default="configs/pune.yaml")
    args = parser.parse_args()

    cfg = load_config(args.district)

    checks = [
        ("MPLADS sanctioned works", lambda: check_mplads(cfg)),
        ("Ward / population figures", lambda: check_wards(cfg)),
        ("Census / SECC", lambda: check_optional(
            "census", cfg.data.census_file, "population and deprivation for S7 fusion")),
        ("District infra indicators", lambda: check_optional(
            "infra", cfg.data.infra_file, "NITI/NFHS indicators for S7 fusion")),
        ("IMD rainfall", lambda: check_optional(
            "rainfall", cfg.data.rainfall_file, "drainage demand context, optional")),
    ]

    print()
    print("=" * 78)
    print(f"  S2 dataset verification - {cfg.display_name}")
    print("=" * 78)

    verdicts: dict[str, str] = {}
    for label, fn in checks:
        try:
            verdict, lines = fn()
        except Exception as exc:
            verdict, lines = DEAD, [f"check raised {type(exc).__name__}: {exc}"]
        verdicts[label] = verdict
        print()
        print(f"  [{verdict:<8}] {label}")
        for line in lines:
            print(f"             {line}")

    print()
    print("  " + "-" * 74)
    dead = [k for k, v in verdicts.items() if v == DEAD]
    degraded = [k for k, v in verdicts.items() if v == DEGRADED]
    print(f"  {sum(1 for v in verdicts.values() if v == OK)} OK, "
          f"{len(degraded)} degraded, {len(dead)} dead, "
          f"{sum(1 for v in verdicts.values() if v == ABSENT)} absent")
    if dead:
        print(f"  DEAD: {', '.join(dead)} - a layer is blocked until these are fixed")
    print()
    return 1 if dead else 0


if __name__ == "__main__":
    sys.exit(main())
