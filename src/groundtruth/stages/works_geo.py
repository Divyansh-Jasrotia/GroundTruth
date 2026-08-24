"""S5 - real works geocoding. AI job 2. Replaces stubs/works_geo.py.

MPLADS publishes no coordinates, anywhere. Without a coordinate per sanctioned work, S9 cannot
match a work to a demand cluster or point imagery at it, and the delivery-evidence
differentiator is impossible. This stage is the bridge.

WHAT THE INPUT ACTUALLY IS (see the S5 correction in DEVIATIONS.md). The original plan assumed
the location sat in free text inside the work name. It does not. Real work names are category
boilerplate - hundreds of records read `Construction of roads, link roads, pathways or any
other road with or without drainage system` verbatim. The location lives in separate
structured columns, and those columns are dirty in exactly the ways human-entered geography is
dirty:

    'Anantha Giri'  'MUKUNDA PURAM'  'DONABANDA-TANDA'  'Mella Cheruvu'  'Mattapalle'

Casing is inconsistent, compound names are split or joined arbitrarily, and the Telugu hamlet
suffix appears as both "Thanda" and "Tanda". Nominatim answers almost none of these as written.

So the AI job is normalisation and disambiguation, not extraction: Gemini turns a dirty
fragment into the place name OpenStreetMap would actually recognise, and says how sure it is.
Nominatim then does the lookup. Both halves are deduplicated - there are far fewer distinct
places than works - so the whole constituency costs a handful of calls.

THE RULE THAT MATTERS (spec, and the S5 NOT-list): never guess. A work whose location cannot
be resolved with confidence is marked `location_uncertain` and is EXCLUDED from S9. A wrongly
placed work is worse than an unplaced one, because it produces a confident verdict about a
road that was never there.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from groundtruth.contracts import LocationRef, SanctionedWork
from groundtruth.gemini import GeminiError, GeminiKeyMissing, generate_json, model_name
from groundtruth.geocode import Geocoder, check_plausible, haversine_km
from groundtruth.stages.base import PipelineState

BATCH = 30

NORMALISE_SCHEMA = {
    "type": "object",
    "properties": {
        "places": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer"},
                    "query": {"type": "string"},
                    "kind": {
                        "type": "string",
                        "enum": ["village", "town", "mandal", "not_a_place"],
                    },
                    "confidence": {"type": "number"},
                },
                "required": ["index", "query", "kind", "confidence"],
            },
        }
    },
    "required": ["places"],
}

PROMPT = """You are normalising Indian administrative place names so they can be looked up in
OpenStreetMap. These come from a government works register and were typed by hand.

For each entry below, return the place name as OpenStreetMap would most likely spell it,
followed by district and state, ready to send to a geocoder.

Rules:
  query        the corrected place name, then district, then state, comma separated.
               Fix casing ("MUKUNDA PURAM" -> "Mukundapuram"). Join or split compound names
               the way the local convention does ("Anantha Giri" -> "Ananthagiri",
               "Mella Cheruvu" -> "Mellacheruvu"). Keep the hamlet suffix Thanda/Tanda, which
               marks a distinct settlement - do NOT drop it.
  kind         village, town, mandal, or not_a_place. Use not_a_place when the entry is an
               administrative number rather than a name - "Ward - 15", "3rd ward", "56" - or
               is otherwise not a settlement anyone could point to on a map.
  confidence   0.0 to 1.0. How sure you are that this names ONE real settlement in the given
               district. Be strict. A generic name that could match dozens of villages across
               the state should score low. A ward number should score 0.

Do NOT invent a place. If the entry is unusable, return kind "not_a_place" and confidence 0.

District: {district}, {state}

Entries:
{entries}
"""


@dataclass
class GeoOutcome:
    placed: int = 0
    mandal_only: int = 0
    uncertain: int = 0
    unique_places: int = 0
    reasons: dict[str, int] = field(default_factory=dict)
    model: str | None = None

    def note(self, reason: str) -> None:
        self.reasons[reason] = self.reasons.get(reason, 0) + 1


def _norm_ward(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def canonical_ward(
    raw: str, cfg, lat: float | None = None, lon: float | None = None
) -> str | None:
    """Map the register's mandal string onto the config's ward name.

    The works register and the ward table spell the same mandal differently - "MATTAM PALLY"
    against "Mattampally", "Nereducharla" against "Nereducherla", "Mella Chervu" against
    "Mellacheruvu". Without reconciling them, S7 links nothing by ward and the whole
    funded-but-undelivered comparison silently returns zero, which is how a demo dies quietly.

    Order matters. The REGISTER is authoritative about which mandal a work belongs to, so name
    matching is tried first and geography is only a fallback for names that match nothing -
    mandal boundaries are not Voronoi cells around their towns, so nearest-centroid would
    happily reassign a border village to the wrong mandal if it were allowed to go first.
    """
    if not cfg.wards:
        return raw or None

    by_norm = {_norm_ward(w.name): w.name for w in cfg.wards}
    target = _norm_ward(raw)
    if target and target in by_norm:
        return by_norm[target]

    if target:
        close = difflib.get_close_matches(target, list(by_norm), n=1, cutoff=0.82)
        if close:
            return by_norm[close[0]]

    if lat is not None and lon is not None:
        nearest = min(cfg.wards, key=lambda w: haversine_km(lat, lon, w.lat, w.lon))
        if haversine_km(lat, lon, nearest.lat, nearest.lon) <= cfg.cluster.radius_m / 1000 * 20:
            return nearest.name

    return raw or None


def _place_key(work: SanctionedWork) -> tuple[str, str]:
    """The (village, mandal) pair this work sits in. Deduplicated across works."""
    village = (work.location.locality_text or "").strip()
    # The loader falls back to the work name when there is no village column; a boilerplate
    # work name is not a place, so treat it as absent.
    if village == work.work_name_raw:
        village = ""
    return village, (work.location.ward or "").strip()


def normalise_places(
    pairs: list[tuple[str, str]], district: str, state: str
) -> dict[tuple[str, str], dict]:
    """Ask Gemini for a geocodable query per distinct place. Batched and deduplicated."""
    out: dict[tuple[str, str], dict] = {}
    for start in range(0, len(pairs), BATCH):
        batch = pairs[start : start + BATCH]
        entries = "\n".join(
            f"  {i}. village={v or '(none)'} | mandal_or_town={w or '(none)'}"
            for i, (v, w) in enumerate(batch)
        )
        data = generate_json(
            PROMPT.format(district=district, state=state, entries=entries),
            NORMALISE_SCHEMA,
        )
        for item in data.get("places", []):
            idx = item.get("index")
            if not isinstance(idx, int) or not 0 <= idx < len(batch):
                continue
            out[batch[idx]] = {
                "query": (item.get("query") or "").strip(),
                "kind": item.get("kind", "not_a_place"),
                "confidence": float(item.get("confidence", 0.0)),
            }
    return out


def _with_ward(work: SanctionedWork, ward: str | None) -> SanctionedWork:
    """Rewrite only the ward, leaving location_uncertain and the absent coordinates alone."""
    if ward == work.location.ward:
        return work
    return work.model_copy(
        update={"location": work.location.model_copy(update={"ward": ward})}
    )


def run(state: PipelineState) -> PipelineState:
    cfg = state.config
    works = state.works
    if not works:
        state.notes.append("works_geo[real S5]: no works to geocode")
        return state

    outcome = GeoOutcome()
    # ONLY village-level entries are worth geocoding. A work whose register row names just the
    # mandal cannot be placed at a SITE: geocoding the mandal returns the centroid of the
    # mandal town, which is not where the work is. Handing that to S9 would mean pointing
    # imagery at a town centre and issuing a verdict about a village road kilometres away.
    # We already know the mandal from the config, so nothing is lost by refusing - and the
    # ward field carries it forward so S7 can still link these works to demand clusters.
    pairs = sorted({p for p in (_place_key(w) for w in works) if p[0]})
    outcome.unique_places = len(pairs)

    try:
        normalised = normalise_places(pairs, cfg.district, cfg.state)
        outcome.model = model_name()
    except (GeminiKeyMissing, GeminiError) as exc:
        # Falling back to the stub here would GUESS locations. Refusing to place anything is
        # the correct failure: S9 then has nothing to verify, and says so.
        state.notes.append(
            f"works_geo[real S5]: place normalisation unavailable ({type(exc).__name__}); "
            f"no work was placed and none was guessed - all {len(works)} stay location_uncertain"
        )
        return state

    geocoder = Geocoder()
    resolved: dict[tuple[str, str], tuple[float, float, float, str]] = {}

    for pair in pairs:
        info = normalised.get(pair)
        if not info:
            outcome.note("no normalisation returned")
            continue
        if info["kind"] == "not_a_place" or info["confidence"] < cfg.geocode.min_confidence:
            outcome.note("not a locatable place name")
            continue

        hit = geocoder.geocode(info["query"])
        if hit is None:
            outcome.note("no OpenStreetMap match")
            continue

        verdict = check_plausible(
            hit,
            centroid_lat=cfg.centroid_lat or 0.0,
            centroid_lon=cfg.centroid_lon or 0.0,
            max_km=cfg.geocode.max_km_from_centroid,
            expect_state=cfg.state,
            expect_districts=cfg.geocode.expect_districts or (cfg.district,),
        )
        if not verdict.ok:
            outcome.note(f"implausible: {verdict.reason.split('(')[0].strip()}")
            continue

        # Geometric confidence, not the model's self-report. Both must hold: the model has to
        # believe the name, and the result has to land where a work in this constituency could
        # plausibly be.
        confidence = min(info["confidence"], 1.0)
        if "no district named" in verdict.reason:
            confidence *= 0.8
        resolved[pair] = (hit.lat, hit.lon, confidence, verdict.reason)

    placed_works: list[SanctionedWork] = []
    for work in works:
        pair = _place_key(work)
        if not pair[0]:
            # Mandal known, site unknown. Not a failure of the geocoder - a limit of the
            # register, which simply does not record where inside the mandal the work went.
            # Still worth canonicalising the ward: S7 links by ward, so this work can inform
            # the funded-but-undelivered comparison even though S9 may not verify it.
            outcome.mandal_only += 1
            placed_works.append(_with_ward(work, canonical_ward(work.location.ward or "", cfg)))
            continue
        got = resolved.get(pair)
        if got is None:
            outcome.uncertain += 1
            placed_works.append(_with_ward(work, canonical_ward(work.location.ward or "", cfg)))
            continue
        lat, lon, confidence, reason = got
        if confidence < cfg.geocode.min_confidence:
            outcome.uncertain += 1
            placed_works.append(_with_ward(work, canonical_ward(work.location.ward or "", cfg)))
            continue
        outcome.placed += 1
        placed_works.append(
            work.model_copy(
                update={
                    "location": LocationRef(
                        state=work.location.state,
                        district=work.location.district,
                        block=work.location.ward,
                        ward=canonical_ward(work.location.ward or "", cfg, lat, lon),
                        locality_text=work.location.locality_text,
                        lat=lat,
                        lon=lon,
                        geo_confidence=confidence,
                        location_uncertain=False,
                    )
                }
            )
        )
    state.works = placed_works

    top_reasons = sorted(outcome.reasons.items(), key=lambda kv: -kv[1])[:3]
    reason_text = "; ".join(f"{k} x{v}" for k, v in top_reasons) or "none"
    state.notes.append(
        f"works_geo[real S5]: {outcome.placed}/{len(works)} works placed to a SITE from "
        f"{outcome.unique_places} distinct villages via {outcome.model} + Nominatim "
        f"({geocoder.live_calls} live lookups, {geocoder.cache_hits} cached) | "
        f"{outcome.mandal_only} name only a mandal - ward known, site unknown, no coordinate "
        f"invented | {outcome.uncertain} village names unresolved | "
        f"{outcome.mandal_only + outcome.uncertain} total EXCLUDED from S9 | "
        f"top reasons: {reason_text}"
    )
    return state
