"""S2 - load sanctioned works from an MPLADS CSV export.

Replaces stubs/works.py. Reads whatever CSV is named in `config.data.mplads_file`.

Deliberately tolerant about column names. Real MPLADS exports come from several places
(data.gov.in bulk files, the MoSPI eSAKSHI portal, third-party mirrors) and none of them
agree on headers. Rather than demanding one exact schema, the loader maps a wide set of
aliases onto our contract, and reports which columns it could not find.

Two things it does NOT do:

  - It does not invent coordinates. MPLADS publishes none, so every work leaves this stage
    with `location_uncertain=True` and no lat/lon. S5 geocodes them.
  - It does not guess a work class permissively. Classification decides whether S9 may claim
    a delivery verdict at all, so it goes through groundtruth.workclass, which errs toward
    refusing to assess (spec section 11).

If the file is missing the stage raises, and the Spine falls back to the stub and says so.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from groundtruth.contracts import LocationRef, SanctionedWork
from groundtruth.stages.base import PipelineState
from groundtruth.workclass import classify_work

# Our field -> the header names real exports use. Compared case- and space-insensitively.
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "work_id": (
        "work id", "workid", "unique work number", "work number", "work code",
        "unique work id", "workunique id", "sl no", "serial number",
    ),
    "work_name": (
        "work name", "name of work", "work description", "description of work",
        "workname", "work", "name of the work", "work details",
    ),
    "district": (
        "district", "nodal district", "spending district", "district name",
        "nodal district name", "implementing district",
    ),
    "agency": (
        "implementing agency", "executing agency", "agency", "ia name",
        "implementing agency name", "executing agency name",
    ),
    "amount": (
        "sanctioned amount", "amount sanctioned", "sanction amount", "cost",
        "estimated cost", "amount", "sanctioned amount (in rs)", "work cost",
    ),
    "sanction_date": (
        "sanction date", "date of sanction", "sanctioned date", "date of sanctioned",
        "sanction dt", "date of proposal receipt", "recommendation date",
    ),
    "status": (
        "work status", "status of work", "status", "latest status", "current status",
        "fund status", "completion status",
    ),
    "constituency": ("constituency", "constituency name", "pc name", "parliamentary constituency"),
    "mp_name": ("mp name", "name of mp", "member name", "mp"),
    "state": ("state", "state name", "state/ut", "state ut"),
}

# Sub-district geography. OPTIONAL because most MPLADS exports do not carry it - but when a
# file does, it is the only location information in the record, since the work NAME is
# category boilerplate with no place in it (see DEVIATIONS.md, the S5 premise correction).
# Without these two columns S5 has nothing to geocode and the differentiator cannot run.
OPTIONAL_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "ward": ("ward", "ward name", "mandal", "block", "town", "city", "tehsil", "taluk"),
    "village": ("village", "village name", "habitation", "gram panchayat", "locality"),
}

DATE_FORMATS = (
    "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%b-%Y", "%d %b %Y",
    "%m/%d/%Y", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M:%S",
)


def _norm(header: str) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", header.strip().lower())


def _build_column_map(headers: list[str]) -> tuple[dict[str, str], list[str]]:
    """Map our field names onto the file's actual headers. Returns (mapping, missing)."""
    normalised = {_norm(h): h for h in headers}
    mapping: dict[str, str] = {}
    for field, aliases in {**COLUMN_ALIASES, **OPTIONAL_COLUMN_ALIASES}.items():
        for alias in aliases:
            if alias in normalised:
                mapping[field] = normalised[alias]
                break
        else:
            # Second pass: substring match, for headers like "Sanctioned Amount (Rs. in lakh)".
            for norm_header, original in normalised.items():
                if any(alias in norm_header for alias in aliases):
                    mapping[field] = original
                    break
    # Only the REQUIRED columns count as missing. An export without a village column is a
    # thinner file, not a broken one, and reporting it as missing would cry wolf.
    missing = [f for f in COLUMN_ALIASES if f not in mapping]
    return mapping, missing


def _parse_amount(raw: str | None) -> float | None:
    """MPLADS amounts appear as plain rupees, with commas, or 'in lakh'. Normalise to rupees."""
    if not raw:
        return None
    text = str(raw).strip().replace(",", "")
    if not text or text.lower() in {"na", "n/a", "-", "nil", "none"}:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    return float(match.group())


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    text = str(raw).strip()
    if not text or text.lower() in {"na", "n/a", "-", "nil"}:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def load_works_csv(path: Path, district: str, amount_unit: str = "rupees") -> tuple[
    list[SanctionedWork], dict[str, Any]
]:
    """Load and normalise an MPLADS CSV. Returns (works, report)."""
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []
        mapping, missing = _build_column_map(list(headers))
        rows = list(reader)

    multiplier = 1_00_000.0 if amount_unit == "lakh" else 1.0
    works: list[SanctionedWork] = []
    skipped_wrong_district = 0
    skipped_no_name = 0
    unclassified = 0

    for i, row in enumerate(rows):
        def get(field: str) -> str | None:
            col = mapping.get(field)
            return row.get(col) if col else None

        row_district = (get("district") or "").strip()
        if district and row_district and row_district.lower() != district.lower():
            skipped_wrong_district += 1
            continue

        work_name = (get("work_name") or "").strip()
        if not work_name:
            skipped_no_name += 1
            continue

        work_class, basis = classify_work(work_name)
        if work_class is None:
            unclassified += 1

        amount = _parse_amount(get("amount"))
        works.append(
            SanctionedWork(
                work_id=(get("work_id") or f"{district or 'row'}-{i:05d}").strip(),
                work_name_raw=work_name,
                district=row_district or district,
                implementing_agency=(get("agency") or None),
                sanctioned_amount_inr=amount * multiplier if amount is not None else None,
                sanction_date=_parse_date(get("sanction_date")),
                reported_status=(get("status") or None),
                work_class=work_class,
                work_class_basis=basis,
                # MPLADS ships no coordinates. S5 fills these in; until then, uncertain.
                # `ward` and `locality_text` carry whatever sub-district geography the file
                # had: they are S5's only input, because the work name has no place in it.
                location=LocationRef(
                    state=(get("state") or "").strip() or "unknown",
                    district=row_district or district,
                    ward=(get("ward") or "").strip() or None,
                    locality_text=(get("village") or "").strip() or work_name,
                    location_uncertain=True,
                ),
            )
        )

    verifiable = sum(1 for w in works if w.is_verifiable_class)
    report = {
        "file": str(path),
        "rows_in_file": len(rows),
        "works_loaded": len(works),
        "skipped_wrong_district": skipped_wrong_district,
        "skipped_no_name": skipped_no_name,
        "unclassified": unclassified,
        "verifiable_class": verifiable,
        "unverifiable_class": len(works) - verifiable,
        "columns_matched": mapping,
        "columns_missing": missing,
    }
    return works, report


def run(state: PipelineState) -> PipelineState:
    cfg = state.config
    if not cfg.data.mplads_file:
        raise FileNotFoundError(
            f"district config {cfg.district_id!r} has no data.mplads_file - "
            "S2 needs a downloaded MPLADS CSV"
        )
    path = Path(cfg.data.mplads_file)
    if not path.exists():
        raise FileNotFoundError(f"MPLADS file not found: {path}")

    works, report = load_works_csv(path, district=cfg.district)
    state.works = works

    note = (
        f"works[real S2]: {report['works_loaded']} works from {path.name} "
        f"({report['rows_in_file']} rows, {report['skipped_wrong_district']} other districts) | "
        f"{report['verifiable_class']} visually verifiable, "
        f"{report['unverifiable_class']} not - no verdict may be claimed for those"
    )
    if report["columns_missing"]:
        note += f" | UNMATCHED COLUMNS: {', '.join(report['columns_missing'])}"
    state.notes.append(note)
    return state
