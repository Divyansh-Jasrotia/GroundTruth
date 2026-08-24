"""Export the ranked list as the console's data file, with identifiers stripped.

    python scripts/export_console_data.py --district configs/nalgonda.yaml

`Recommendation.public_view()` is deliberately minimal - it carries no evidence at all. But
spec §4 makes the evidence chain the product's credibility: a recommendation nobody can trace
back to a citizen is exactly the black-box score the spec forbids. So the console needs more
than public_view, and this is where the extra is chosen deliberately rather than by whoever
writes the frontend.

What is added, and what is removed on the way:

  KEPT     the message text and its English gloss, the language, the channel, the MONTH it
           arrived, and the full sanction record - all of which a policymaker needs to believe
           the recommendation.
  DROPPED  record_id and the exact timestamp. Both are pseudonymous rather than anonymous:
           with an exact arrival time you can link two messages to one sender by correlating
           with any other log, and a stable record id makes that trivial. Month granularity
           preserves the seasonality argument and breaks the linkage.
  NEVER    citizen_ref, coordinates, or anything below ward - stripped by the contract itself.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from groundtruth.config import load_config
from groundtruth.contracts import DeliveryStatus
from groundtruth.imagery import CuratedPairs
from groundtruth.run import run_pipeline

OUT = Path("data/out/recommendations.json")


def delivery_provenance(state, cfg) -> dict:
    """What the delivery verdicts actually rest on, for the banner.

    'verify ran real' is not enough once imagery exists: the viewer needs to know how many
    works were looked at, by what, and what an independent review of the same pairs said.
    """
    real = [e for e in state.evidence.values() if e.vision_model]
    out = {
        "delivery_assessed": len(real),
        "delivery_flagged": sum(
            1 for e in real if e.status is DeliveryStatus.NOT_VISIBLE_PERSISTS
        ),
        "works_total": len(state.works),
        "imagery_provider": next((e.imagery_provider for e in real), None),
        "vision_model": next((e.vision_model for e in real), None),
        "label_review": None,
        "label_provenance": None,
    }
    if cfg.imagery.provider == "curated":
        provider = CuratedPairs(cfg.imagery.manifest_path)
        pairs = [p for w in state.works if (p := provider.pair_for(w.work_id)) is not None]
        labels = [p.truth for p in pairs if p.truth]
        if labels:
            counts = {k: labels.count(k) for k in ("built", "not_built", "unclear")}
            out["label_review"] = (
                f"Independent review of the {len(pairs)} image pairs labelled "
                f"{counts['built']} built, {counts['not_built']} not built, "
                f"{counts['unclear']} unclear."
            )
            out["label_provenance"] = provider.truth_provenance
    return out


def public_evidence(entry: dict) -> dict:
    """One citizen excerpt, stripped of anything that could link messages to a person."""
    received = entry.get("received_at") or ""
    return {
        "excerpt": entry.get("excerpt"),
        "excerpt_en": entry.get("excerpt_en"),
        "language": entry.get("language"),
        "channel": entry.get("channel"),
        "month": received[:7],          # YYYY-MM, never the exact timestamp
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Export console data.")
    ap.add_argument("--district", default="configs/nalgonda.yaml")
    ap.add_argument("--out", default=None)
    ap.add_argument("--top", type=int, default=50)
    args = ap.parse_args()

    cfg = load_config(args.district)
    state = run_pipeline(args.district)

    stub_stages = [s for s, mode in state.stage_modes.items() if mode == "stub"]

    payload = {
        "district": {
            "id": cfg.district_id,
            "display_name": cfg.display_name,
            "state": cfg.state,
            "district": cfg.district,
            "profile": cfg.profile,
            "centroid": [cfg.centroid_lat, cfg.centroid_lon],
            "primary_language": cfg.primary_language,
        },
        "provenance": {
            # Everything a viewer needs to judge how much to believe. Not a footnote: the
            # console renders this as a banner, because a demo that cannot say what was
            # stubbed is a demo that will eventually mislead someone.
            "demand_is_sample_data": cfg.sample_data,
            "works_source": "MPLADS register (ODbL) - real government records",
            "wards_source": cfg.wards_source,
            "corpus_distribution_source": cfg.corpus.distribution_source if cfg.corpus else None,
            "stubbed_stages": stub_stages,
            "delivery_verified": "verify" not in stub_stages,
            **delivery_provenance(state, cfg),
            "notes": state.notes,
        },
        "recommendations": [],
    }

    for rec in state.recommendations[: args.top]:
        row = rec.public_view()
        row["why"] = {
            "citizen_evidence": [public_evidence(e) for e in rec.why.citizen_evidence],
            "demographic_weighting": rec.why.demographic_weighting,
            "past_sanctions": rec.why.past_sanctions,
            "score_breakdown": {
                "need": rec.why.score_breakdown.need,
                "persistence": rec.why.score_breakdown.persistence,
                "delivery_status": rec.why.score_breakdown.delivery_status.value,
                "delivery_multiplier": rec.why.score_breakdown.delivery_multiplier,
                "estimated_cost_inr": rec.why.score_breakdown.estimated_cost_inr,
                "final_score": rec.why.score_breakdown.final_score,
            },
            "caveats": rec.why.caveats,
        }
        # The console draws pins, so it needs a coordinate - but only the CLUSTER centroid,
        # which is a place-and-problem, never a citizen's location.
        cluster = next((c for c in state.clusters if c.cluster_id == rec.cluster_id), None)
        row["map_point"] = (
            [cluster.location.lat, cluster.location.lon]
            if cluster and cluster.location.lat is not None
            else None
        )
        payload["recommendations"].append(row)

    out = Path(args.out or OUT)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")

    blob = out.read_text(encoding="utf-8")
    print(f"  wrote {out}  ({len(blob):,} chars, {len(payload['recommendations'])} recommendations)")
    print(f"  stubbed stages recorded: {', '.join(stub_stages) or 'none'}")
    for banned in ("citizen_ref", "record_id", '"lat"', "received_at"):
        status = "ABSENT" if banned not in blob else "PRESENT"
        marker = " OK " if status == "ABSENT" else "FAIL"
        print(f"  [{marker}] {banned:<14} {status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
