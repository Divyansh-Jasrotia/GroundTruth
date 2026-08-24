"""Nominatim geocoding client for S5.

Nominatim replaces the Maps Geocoding API because Maps needs a billing account
(DEVIATIONS.md). It is free and keyless, and in exchange its usage policy asks for three
things, all of which are enforced here rather than left to good intentions:

  1. at most one request per second
  2. a genuine identifying User-Agent, never a library default
  3. cache results; do not re-ask for something you already know

The cache is on disk and keyed by the query string, so the whole geocode runs once for a
constituency and every later run is free and offline. That also makes the demo reproducible
without a network, which matters more than it sounds: a live geocode in front of judges is a
dependency on someone else's uptime.
"""

from __future__ import annotations

import json
import math
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
CACHE_PATH = REPO / "data" / "cache" / "nominatim.json"
ENDPOINT = "https://nominatim.openstreetmap.org/search"

# The usage policy requires a real identifying agent. A default urllib agent gets 403'd, and
# rightly so.
USER_AGENT = "GroundTruth/0.1 (civic budget prototype; contact via repo)"
MIN_INTERVAL_S = 1.1

EARTH_RADIUS_M = 6_371_008.8

# Place types worth trusting for a work site. A hit that resolves to a whole state or country
# is not a location, it is a shrug.
USEFUL_PLACE_TYPES = frozenset(
    {
        "village", "hamlet", "town", "city", "suburb", "neighbourhood", "locality",
        "isolated_dwelling", "quarter", "municipality", "administrative", "residential",
    }
)
TOO_COARSE = frozenset({"country", "state", "region", "continent"})


@dataclass(frozen=True)
class GeocodeHit:
    lat: float
    lon: float
    display_name: str
    place_type: str
    osm_class: str
    importance: float

    @property
    def is_too_coarse(self) -> bool:
        return self.place_type in TOO_COARSE


class Geocoder:
    """Rate-limited, disk-cached Nominatim client.

    `offline=True` answers only from cache and never touches the network - which is what the
    test suite and a re-run of the demo both want.
    """

    def __init__(self, cache_path: Path | None = None, offline: bool = False) -> None:
        self.cache_path = Path(cache_path or CACHE_PATH)
        self.offline = offline
        self._cache: dict[str, Any] = {}
        self._last_call = 0.0
        self.live_calls = 0
        self.cache_hits = 0
        self.failures = 0
        if self.cache_path.exists():
            try:
                self._cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                # A corrupt cache must not take the pipeline down; it is only a cache.
                self._cache = {}

    def _save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self._cache, indent=1, ensure_ascii=False), encoding="utf-8"
        )

    def _fetch(self, query: str) -> dict[str, Any] | None:
        # Nominatim asks for <= 1 req/sec. Sleep the remainder rather than trusting the
        # caller to have paced itself.
        gap = time.monotonic() - self._last_call
        if gap < MIN_INTERVAL_S:
            time.sleep(MIN_INTERVAL_S - gap)

        url = ENDPOINT + "?" + urllib.parse.urlencode(
            {"q": query, "format": "json", "limit": 1, "addressdetails": 1}
        )
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=20, context=ssl.create_default_context()) as r:
                data = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            self.failures += 1
            return None
        finally:
            self._last_call = time.monotonic()
            self.live_calls += 1
        return data[0] if data else None

    def geocode(self, query: str) -> GeocodeHit | None:
        """Resolve one query. Returns None for a miss - never a guess."""
        query = query.strip()
        if not query:
            return None
        if query in self._cache:
            self.cache_hits += 1
            raw = self._cache[query]
        elif self.offline:
            return None
        else:
            raw = self._fetch(query)
            self._cache[query] = raw
            self._save()
        if not raw:
            return None
        try:
            return GeocodeHit(
                lat=float(raw["lat"]),
                lon=float(raw["lon"]),
                display_name=raw.get("display_name", ""),
                place_type=raw.get("type", "") or raw.get("addresstype", ""),
                osm_class=raw.get("class", ""),
                importance=float(raw.get("importance") or 0.0),
            )
        except (KeyError, TypeError, ValueError):
            return None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a)) / 1000.0


@dataclass
class Plausibility:
    """Whether a geocode may be believed, and why. `reason` reaches the why-panel."""

    ok: bool
    reason: str
    distance_km: float | None = None


def check_plausible(
    hit: GeocodeHit,
    *,
    centroid_lat: float,
    centroid_lon: float,
    max_km: float,
    expect_state: str = "",
    expect_districts: tuple[str, ...] = (),
) -> Plausibility:
    """Reject geocodes that cannot be right, before they become map pins.

    Nominatim will cheerfully answer a bare village name with a match on the other side of the
    world. Three guards, cheapest first: is it a real place type, is it inside the state and
    district we asked about, and is it within a sane distance of the constituency.
    """
    if hit.is_too_coarse:
        return Plausibility(False, f"resolved only to a {hit.place_type}, not a settlement")

    haystack = hit.display_name.lower()
    if expect_state and expect_state.lower() not in haystack:
        return Plausibility(False, f"resolved outside {expect_state} ({hit.display_name[:60]})")

    distance = haversine_km(hit.lat, hit.lon, centroid_lat, centroid_lon)
    if distance > max_km:
        return Plausibility(
            False, f"{distance:.0f} km from the constituency centroid, limit {max_km:.0f}",
            distance,
        )

    if expect_districts and not any(d.lower() in haystack for d in expect_districts):
        # Not fatal on its own - OSM does not always name the district in display_name - but
        # it is the weakest kind of hit, so say so and let confidence carry it.
        return Plausibility(
            True, f"in {expect_state} and {distance:.0f} km away, but no district named",
            distance,
        )

    return Plausibility(True, f"{distance:.0f} km from centroid, district matches", distance)
