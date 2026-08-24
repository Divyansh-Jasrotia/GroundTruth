"""S11 - the deployed service. FastAPI serving the console, the API, and one live AI endpoint.

    uvicorn app:app --reload            # local
    docker build -t groundtruth . && docker run -p 7860:7860 groundtruth

Deploy target is a Hugging Face Space rather than Cloud Run, because Cloud Run needs a billing
account (DEVIATIONS.md). Same container either way.

THE ARCHITECTURE IS DELIBERATE, not a shortcut (DEVIATIONS.md, "cached pipeline plus one live
endpoint"). The ranked list is PRE-COMPUTED and served from a file. The free Gemini tier is
rate-limited, a cold Space is slow, and a ranked list that can fail in front of a judge is not
worth the realism. Exactly one endpoint runs a live model - POST /api/extract, on a message
typed during the demo - which is also how the system would genuinely run in production: batch
analysis, live intake.

If the export is missing the service still starts and says so. A deploy that 500s because a
data file is absent is a deploy that will do it during the demo.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

REPO = Path(__file__).resolve().parent
CONSOLE = REPO / "console"
EXPORT = REPO / "data" / "out" / "recommendations.json"

app = FastAPI(
    title="GroundTruth",
    version="0.1.0",
    description=(
        "Citizen voices to ranked, costed, delivery-aware project recommendations for "
        "constituency budget planning. Demand data is synthetic and labelled; sanctioned "
        "works are real MPLADS records (ODbL). Every response carries its own provenance."
    ),
)

_cache: dict[str, Any] | None = None


def load_export() -> dict[str, Any]:
    global _cache
    if _cache is None:
        if not EXPORT.exists():
            raise HTTPException(
                status_code=503,
                detail=(
                    "recommendations.json has not been generated. Run "
                    "`python scripts/export_console_data.py --district configs/nalgonda.yaml`."
                ),
            )
        _cache = json.loads(EXPORT.read_text(encoding="utf-8"))
    return _cache


@app.get("/api/health", tags=["meta"])
def health() -> dict[str, Any]:
    """Liveness plus an honest statement of what this instance is actually serving."""
    ready = EXPORT.exists()
    provenance: dict[str, Any] = {}
    if ready:
        try:
            provenance = json.loads(EXPORT.read_text(encoding="utf-8")).get("provenance", {})
        except json.JSONDecodeError:
            ready = False
    return {
        "status": "ok" if ready else "degraded",
        "recommendations_available": ready,
        "live_extraction_available": bool(os.environ.get("GEMINI_API_KEY")),
        "demand_is_sample_data": provenance.get("demand_is_sample_data"),
        "delivery_verified": provenance.get("delivery_verified"),
        "stubbed_stages": provenance.get("stubbed_stages", []),
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/recommendations", tags=["recommendations"])
def recommendations(top: int = 50, flagged_only: bool = False) -> dict[str, Any]:
    """The ranked project list, pre-computed. Every item carries its evidence and caveats."""
    data = load_export()
    rows = data["recommendations"]
    if flagged_only:
        rows = [r for r in rows if r["delivery_status"] == "not_visible_persists"]
    return {
        "district": data["district"],
        "provenance": data["provenance"],
        "count": len(rows[:top]),
        "recommendations": rows[:top],
    }


@app.get("/api/recommendations/{recommendation_id}", tags=["recommendations"])
def recommendation(recommendation_id: str) -> dict[str, Any]:
    data = load_export()
    for row in data["recommendations"]:
        if row["recommendation_id"] == recommendation_id:
            return row
    raise HTTPException(status_code=404, detail=f"no recommendation {recommendation_id!r}")


class ExtractRequest(BaseModel):
    """One citizen message, as it would arrive from WhatsApp, IVR or the web form."""

    text: str = Field(min_length=3, max_length=2000,
                      description="The message in the citizen's own language.")
    reported_location: str | None = Field(
        default=None, max_length=200,
        description="Where the citizen says they are, in their own words.",
    )


@app.post("/api/extract", tags=["live"])
def extract(request: ExtractRequest) -> JSONResponse:
    """THE ONE LIVE MODEL CALL. Runs real Gemini on a message typed during the demo.

    Returns the structured record the pipeline would have produced: category, severity,
    language, English gloss, and the ward it resolves to. Nothing is stored.
    """
    try:
        from groundtruth.config import load_config
        from groundtruth.stages.extract import extract_texts, resolve_locations
    except ImportError as exc:  # pragma: no cover - deploy-time only
        raise HTTPException(status_code=503, detail=f"pipeline unavailable: {exc}") from exc

    if not os.environ.get("GEMINI_API_KEY"):
        raise HTTPException(
            status_code=503,
            detail="GEMINI_API_KEY is not set on this instance, so live extraction is off.",
        )

    data = load_export()
    config_path = REPO / "configs" / f"{data['district']['id']}.yaml"
    if not config_path.exists():
        raise HTTPException(status_code=503, detail="district config missing on this instance")
    cfg = load_config(config_path)

    try:
        extracted = extract_texts([request.text])
        result = dict(extracted.get(request.text, {}))
        if request.reported_location:
            located = resolve_locations([request.reported_location], cfg)
            result["ward"] = located.get(request.reported_location, {}).get("ward") or None
            result["ward_confidence"] = located.get(
                request.reported_location, {}
            ).get("confidence")
    except Exception as exc:
        # Never surface a stack trace to a public endpoint, and never fabricate a result.
        raise HTTPException(status_code=502, detail=f"extraction failed: {type(exc).__name__}") from exc

    return JSONResponse({
        "input": request.model_dump(),
        "extracted": result,
        "note": (
            "Live Gemini call. Nothing was stored. A ward the model invents is dropped rather "
            "than trusted: a wrongly placed complaint is worse than an unplaced one."
        ),
    })


@app.get("/recommendations.json", include_in_schema=False)
def raw_export() -> FileResponse:
    if not EXPORT.exists():
        raise HTTPException(status_code=503, detail="recommendations.json not generated")
    return FileResponse(EXPORT, media_type="application/json")


@app.get("/", include_in_schema=False)
def console() -> FileResponse:
    index = CONSOLE / "index.html"
    if not index.exists():
        raise HTTPException(status_code=503, detail="console/index.html is missing")
    return FileResponse(index, media_type="text/html")


@app.get("/old", include_in_schema=False)
def old_console() -> FileResponse:
    old_index = CONSOLE / "old.html"
    if not old_index.exists():
        old_index = CONSOLE / "index.html"
    return FileResponse(old_index, media_type="text/html")


@app.get("/new", include_in_schema=False)
def new_console() -> FileResponse:
    new_index = CONSOLE / "new.html"
    if not new_index.exists():
        new_index = CONSOLE / "index.html"
    return FileResponse(new_index, media_type="text/html")

