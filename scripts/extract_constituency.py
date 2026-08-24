"""Extract one parliamentary constituency's works from the full MPLADS dump.

    python scripts/extract_constituency.py --constituency NALGONDA

The upstream file is the ODbL-licensed community mirror at github.com/Vonter/india-mplads-works
(see data/mplads/SOURCE.md). It is one 15 MB CSV of 60,359 rows covering the whole country,
semicolon-delimited, and its columns do not match our loader's expectations. This script does
the smallest honest ETL that fixes that:

  - filters to one constituency
  - splits the WORK field, which is really `<work number> - <boilerplate description>`, into a
    real MPLADS work number and a work name. That work number is genuine and citable.
  - lifts the district out of the IDA field ("DISTRICT COLLECTOR SURYAPET_IDA" -> "Suryapet")
  - collapses CITY (urban) and BLOCK (rural) into one `ward` column, since the dump uses
    whichever applies and never both
  - renames headers to ones stages/works.py already recognises

It does NOT invent, correct or drop values. Every output cell traces to an input cell.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

SOURCE = Path("data/raw/MPLADS_full.csv")
OUT_DIR = Path("data/mplads")

# "WS/MP771/2023-2024/61012 - Construction of roads, link roads, pathways or any other road"
WORK_CODE = re.compile(r"^\s*([A-Z]{2,4}/[A-Z0-9]+/[\d\-]+/\d+)\s*-\s*(.+)$", re.DOTALL)
IDA_DISTRICT = re.compile(r"DISTRICT\s+COLLECTOR\s+(.+?)_IDA", re.IGNORECASE)

FIELDS = [
    "work id", "work name", "district", "ward", "village", "state", "constituency",
    "mp name", "implementing agency", "sanctioned amount", "sanction date", "work status",
]


def district_from_ida(ida: str) -> str:
    m = IDA_DISTRICT.search(ida or "")
    if m:
        return m.group(1).strip().title()
    return (ida or "").strip()


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract one constituency from the MPLADS dump.")
    ap.add_argument("--constituency", required=True)
    ap.add_argument("--source", default=str(SOURCE))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    src = Path(args.source)
    if not src.exists():
        print(f"error: {src} not found. See data/mplads/SOURCE.md for where to get it.",
              file=sys.stderr)
        return 2

    target = args.constituency.strip().upper()
    rows_out = []
    seen = 0
    no_code = 0
    districts: Counter[str] = Counter()
    statuses: Counter[str] = Counter()

    with src.open(encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.DictReader(fh, delimiter=";"):
            if (row.get("CONSTITUENCY") or "").strip().upper() != target:
                continue
            seen += 1
            raw_work = (row.get("WORK") or "").strip()
            m = WORK_CODE.match(raw_work)
            if m:
                work_id, work_name = m.group(1), m.group(2).strip()
            elif raw_work.upper().startswith("NA -"):
                # The dump writes a literal "NA" where no work number has been issued yet,
                # which is every unsanctioned proposal. Strip it rather than leaving "NA" glued
                # to the front of the description, where it would pollute work classification.
                no_code += 1
                work_id, work_name = "", raw_work[4:].strip()
            else:
                # Keep the row. A work with no parseable number is still a sanctioned work;
                # dropping it would quietly shrink the denominator of every later percentage.
                no_code += 1
                work_id, work_name = "", raw_work

            district = district_from_ida(row.get("IDA", ""))
            districts[district] += 1
            status = (row.get("STATUS") or "").strip()
            statuses[status] += 1

            rows_out.append({
                "work id": work_id,
                "work name": work_name,
                "district": district,
                # CITY is populated for urban works, BLOCK for rural, never both.
                "ward": ((row.get("CITY") or "").strip() or (row.get("BLOCK") or "").strip()),
                "village": (row.get("VILLAGE") or "").strip(),
                "state": (row.get("STATE") or "").strip(),
                "constituency": (row.get("CONSTITUENCY") or "").strip(),
                "mp name": (row.get("MP NAME") or "").strip(),
                "implementing agency": (row.get("IDA") or "").strip(),
                "sanctioned amount": (row.get("ALLOCATION AMOUNT") or "").strip(),
                "sanction date": (row.get("RECOMMENDED DATE") or "").strip(),
                "work status": status,
            })

    if not rows_out:
        print(f"error: no rows for constituency {target!r}", file=sys.stderr)
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = Path(args.out or OUT_DIR / f"{target.lower().replace(' ', '_')}_works.csv")
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows_out)

    placed = sum(1 for r in rows_out if r["ward"] or r["village"])
    dated = sum(1 for r in rows_out if r["sanction date"])
    print(f"  {target}: {seen} rows -> {out}")
    print(f"  work numbers parsed: {seen - no_code}/{seen}"
          + (f"  ({no_code} had no parseable code, kept anyway)" if no_code else ""))
    print(f"  districts: {dict(districts)}")
    print(f"  statuses:  {dict(statuses)}")
    print(f"  with a ward or village: {placed}/{seen}   with a sanction date: {dated}/{seen}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
