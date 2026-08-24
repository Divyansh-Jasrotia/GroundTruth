"""S6 demo: write a standalone cluster map for one district.

    python scripts/cluster_map.py --district configs/pune.yaml

One self-contained HTML file, Leaflet + OpenStreetMap tiles, no build step, no API key, no
billing account (DEVIATIONS.md: Leaflet/OSM replaces Maps Platform). This is the S6 demo
artefact, NOT the console - S10 builds the real React console with the ranked list and the
why-panel. Everything here is deliberately throwaway.

Two honesty requirements are wired into the page itself rather than left to the presenter:
  - the sample-data banner, because the demand is synthetic (spec section 11)
  - a stub banner listing which pipeline stages were fixtures on this run
"""

from __future__ import annotations

import argparse
import html
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

from groundtruth.config import STAGE_ORDER
from groundtruth.run import run_pipeline

# Colour-blind-safe qualitative palette (Okabe-Ito). Chosen so the map is legible to the
# roughly 1 in 12 men with a colour vision deficiency, which for a civic tool is not optional.
CATEGORY_COLOURS = {
    "drainage": "#0072B2",
    "water_supply": "#56B4E9",
    "road": "#E69F00",
    "sanitation": "#009E73",
    "street_lighting": "#F0E442",
    "health": "#D55E00",
    "education": "#CC79A7",
    "other": "#999999",
}
FAN_OUT_M = 130.0
_METRES_PER_DEGREE_LAT = 111_320.0


def _fan_out(features: list[dict]) -> int:
    """Spread markers that share an exact coordinate onto a small ring around it.

    Needed because on the current corpus every cluster in a ward sits on that ward's centroid
    (see groundtruth/clustering.py), so without this the map draws six markers on top of each
    other and shows one. The page says it is doing this - a map that silently moves a point is
    a map that lies about where something is.
    """
    groups: dict[tuple[float, float], list[dict]] = defaultdict(list)
    for feature in features:
        groups[(feature["lat"], feature["lon"])].append(feature)

    fanned = 0
    for (lat, lon), members in groups.items():
        if len(members) < 2:
            continue
        fanned += len(members)
        for i, feature in enumerate(members):
            angle = 2 * math.pi * i / len(members)
            dlat = FAN_OUT_M * math.cos(angle) / _METRES_PER_DEGREE_LAT
            dlon = FAN_OUT_M * math.sin(angle) / (
                _METRES_PER_DEGREE_LAT * math.cos(math.radians(lat))
            )
            feature["lat"] = lat + dlat
            feature["lon"] = lon + dlon
            feature["fanned"] = True
    return fanned


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GroundTruth - demand clusters - __DISTRICT__</title>
<!-- Pinned version + Subresource Integrity: a compromised CDN must not be able to swap the
     script under a page that carries a government-data framing. These are Leaflet 1.9.4's
     published hashes; tests/test_clustering.py asserts they are still present, and if one is
     ever wrong the browser refuses the file outright and the map does not render - a loud
     failure, not a silent one. -->
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
      integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="
      crossorigin="anonymous">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
        integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="
        crossorigin="anonymous"></script>
<style>
  :root { color-scheme: light dark; }
  * { box-sizing: border-box; }
  body { margin: 0; font: 14px/1.5 system-ui, -apple-system, Segoe UI, sans-serif; }
  #map { position: absolute; inset: 0; }
  .banner { position: absolute; z-index: 1000; left: 12px; right: 12px; top: 12px;
            padding: 10px 14px; border-radius: 8px; font-weight: 600;
            background: #b45309; color: #fff; box-shadow: 0 2px 8px rgba(0,0,0,.3); }
  .panel { position: absolute; z-index: 1000; left: 12px; bottom: 12px; max-width: 380px;
           max-height: 55vh; overflow: auto; padding: 12px 14px; border-radius: 8px;
           background: rgba(255,255,255,.95); color: #111;
           box-shadow: 0 2px 8px rgba(0,0,0,.3); }
  .panel h2 { margin: 0 0 6px; font-size: 15px; }
  .panel p { margin: 6px 0; font-size: 12px; color: #444; }
  .key { display: flex; align-items: center; gap: 8px; margin: 3px 0; font-size: 12px; }
  .dot { width: 12px; height: 12px; border-radius: 50%; border: 1px solid #333; }
  .note { font-size: 11px; color: #7a2e0e; }
  code { font-size: 11px; }
</style>
</head>
<body>
<div id="map"></div>
<div class="banner">SAMPLE DATA - demand is synthetic (S3). __STUBLINE__</div>
<div class="panel">
  <h2>__DISTRICT__ - __NCLUSTERS__ demand clusters</h2>
  <p>__SUBTITLE__</p>
  <div id="legend"></div>
  <p class="note">__CAVEAT__</p>
</div>
<script>
const CLUSTERS = __DATA__;
const COLOURS = __COLOURS__;
const map = L.map('map').setView([__LAT__, __LON__], 12);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 19,
  attribution: '&copy; OpenStreetMap contributors'
}).addTo(map);

const radius = c => 6 + Math.sqrt(c.demand_count) * 1.6;
const bounds = [];
for (const c of CLUSTERS) {
  bounds.push([c.lat, c.lon]);
  L.circleMarker([c.lat, c.lon], {
    radius: radius(c),
    color: '#222', weight: 1,
    fillColor: COLOURS[c.category] || '#999', fillOpacity: 0.75
  }).addTo(map).bindPopup(
    `<b>${c.ward}</b><br>${c.category.replace(/_/g, ' ')}<br>` +
    `${c.demand_count} demands &middot; mean severity ${c.mean_severity.toFixed(1)}<br>` +
    `active in ${c.distinct_months} distinct month(s)<br>` +
    `<code>${c.cluster_id}</code>` +
    (c.fanned ? '<br><i>marker fanned out: shares a coordinate with others</i>' : '') +
    (c.is_sample_data ? '<br><b>sample data</b>' : '')
  );
}
// Fit AFTER confirming the container has been laid out. If the page opens in a hidden tab or
// a collapsed pane, Leaflet initialises at size 0x0, fitBounds collapses to a single point and
// the map lands at max zoom on a grey square. Observed, not theoretical - it happened on the
// first render of this file.
function fitToClusters() {
  map.invalidateSize();
  if (bounds.length) map.fitBounds(bounds, {padding: [50, 50]});
}
fitToClusters();
window.addEventListener('load', fitToClusters);
window.addEventListener('resize', () => map.invalidateSize());

// `load` is not enough on its own: a pane that is collapsed at load time is still 0x0 when
// the event fires. Watch the container and fit the moment it actually gains a size, then stop
// watching so invalidateSize() cannot feed its own observer.
if (window.ResizeObserver) {
  const watcher = new ResizeObserver(() => {
    const el = document.getElementById('map');
    if (el.clientWidth > 0 && el.clientHeight > 0) {
      watcher.disconnect();
      fitToClusters();
    }
  });
  watcher.observe(document.getElementById('map'));
}

const seen = [...new Set(CLUSTERS.map(c => c.category))].sort();
document.getElementById('legend').innerHTML = seen.map(cat =>
  `<div class="key"><span class="dot" style="background:${COLOURS[cat] || '#999'}"></span>` +
  `${cat.replace(/_/g, ' ')}</div>`
).join('');
</script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Write a standalone S6 cluster map.")
    parser.add_argument("--district", default="configs/pune.yaml")
    parser.add_argument("--out", default=None, help="Output HTML path.")
    parser.add_argument("--stub", action="store_true", help="Force every stage to its stub.")
    args = parser.parse_args()

    state = run_pipeline(args.district, force_stub=args.stub)
    cfg = state.config

    features = [
        {
            "cluster_id": c.cluster_id,
            "ward": c.location.ward or "?",
            "category": c.category.value,
            "lat": c.location.lat,
            "lon": c.location.lon,
            "demand_count": c.demand_count,
            "mean_severity": round(c.mean_severity, 2),
            "distinct_months": c.distinct_months,
            "is_sample_data": c.is_sample_data,
            "fanned": False,
        }
        for c in state.clusters
        if c.location.lat is not None and c.location.lon is not None
    ]
    dropped = len(state.clusters) - len(features)
    fanned = _fan_out(features)

    stubs = [s for s in STAGE_ORDER if state.stage_modes.get(s) == "stub"]
    stub_line = (
        f"Stubbed stages on this run: {', '.join(stubs)}." if stubs else "All stages real."
    )
    caveat = (
        f"{fanned} markers share an exact coordinate and were fanned out {FAN_OUT_M:.0f} m "
        "for visibility - S4 places every record at its ward centroid, so these are ward x "
        "category groupings, not surveyed sites."
        if fanned
        else "Marker positions are cluster centroids."
    )
    if dropped:
        caveat += f" {dropped} cluster(s) had no coordinates and are not drawn."

    total_demand = sum(f["demand_count"] for f in features)
    subtitle = (
        f"{total_demand:,} citizen demands, single-link {cfg.cluster.radius_m:.0f} m, "
        f"ward-bounded. Marker area tracks demand count."
    )

    page = PAGE
    for token, value in (
        ("__DISTRICT__", html.escape(cfg.display_name)),
        ("__NCLUSTERS__", str(len(features))),
        ("__SUBTITLE__", html.escape(subtitle)),
        ("__STUBLINE__", html.escape(stub_line)),
        ("__CAVEAT__", html.escape(caveat)),
        ("__DATA__", json.dumps(features)),
        ("__COLOURS__", json.dumps(CATEGORY_COLOURS)),
        ("__LAT__", str(cfg.centroid_lat or 0.0)),
        ("__LON__", str(cfg.centroid_lon or 0.0)),
    ):
        page = page.replace(token, value)

    out = Path(args.out or f"data/out/clusters_{cfg.district_id}.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")

    print(f"  wrote {out}  ({out.stat().st_size:,} bytes)")
    print(f"  {len(features)} clusters, {total_demand:,} demands, {fanned} markers fanned out")
    print(f"  {stub_line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
