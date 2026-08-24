"""Stub works geocoding. Replaced by S5 (Gemini parse + Nominatim).

MPLADS ships no coordinates - location exists only as free text inside the work name.

Two paths, matching stubs/verify.py:
  - built-in scenario works keep their hand-authored ward, so `--stub` reproduces the demo
    beat even for a district config that declares no wards at all;
  - any other work (real MPLADS rows from S2) gets a naive case-insensitive substring match
    of each configured ward name against the work name.

The naive match is genuinely all a stub should do here - no model, no network - and it is
also precisely why S5 exists. Substring matching fails on abbreviations, misspellings,
locality names that are not ward names, and works naming two wards. Anything it cannot place
stays location_uncertain, which excludes it from verification rather than guessing.
"""

from __future__ import annotations

from groundtruth.contracts import LocationRef
from groundtruth.stages.base import PipelineState
from groundtruth.stubs import _scenario


def run(state: PipelineState) -> PipelineState:
    fixture_ward_index = {w[0]: w[1] for w in _scenario.WORKS}
    wards = state.config.wards

    from_fixture = 0
    from_match = 0
    unplaced = 0

    for work in state.works:
        idx = fixture_ward_index.get(work.work_id)
        if idx is not None:
            ward_name = _scenario.WARDS[idx][0]
            lat, lon = _scenario._ward_coords(idx)
            # State and district come from the CONFIG, never from a literal. A hardcoded
            # place name here would silently stamp every district's works with another
            # district's geography - and spec §3's "nothing is district-specific" would be
            # false while every test still passed. Caught by scripts/prove_config_only.py.
            work.location = LocationRef(
                state=state.config.state, district=state.config.district, ward=ward_name,
                locality_text=work.work_name_raw, lat=lat, lon=lon,
                geo_confidence=0.90, location_uncertain=False,
            )
            from_fixture += 1
            continue

        haystack = f"{work.work_name_raw} {work.location.locality_text or ''}".lower()
        match = next((w for w in wards if w.name.lower() in haystack), None)
        if match is None:
            work.location.location_uncertain = True
            unplaced += 1
            continue

        work.location = LocationRef(
            state=state.config.state, district=state.config.district, ward=match.name,
            locality_text=work.work_name_raw, lat=match.lat, lon=match.lon,
            geo_confidence=0.60,          # naive match - deliberately not high
            location_uncertain=False,
        )
        from_match += 1

    state.notes.append(
        f"works_geo[stub]: {from_fixture} from fixture, {from_match} by naive ward-name "
        f"substring match, {unplaced} left location_uncertain and excluded from verification"
    )
    return state
