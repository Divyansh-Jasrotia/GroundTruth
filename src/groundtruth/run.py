"""The Spine.

    python -m groundtruth.run --district configs/nalgonda.yaml

Raw citizen messages -> typed demand records -> clusters -> fused with demographics and past
sanctions -> delivery-checked -> ranked, costed, justified project list.

The Spine has no logic of its own. It resolves each stage to a real implementation or its
stub, runs them in order, and prints the result along with an honest account of which layers
were real. That last part is not decoration: a demo that cannot tell you what was stubbed is
a demo that will eventually mislead someone.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from groundtruth.config import STAGE_ORDER, load_config
from groundtruth.contracts import DeliveryStatus
from groundtruth.stages.base import PipelineState, build_pipeline, resolve

RUPEE = "Rs"


def _fmt_inr(amount: float) -> str:
    """Indian convention: crore and lakh, because that is how budgets are actually discussed."""
    if amount >= 1_00_00_000:
        return f"{RUPEE} {amount / 1_00_00_000:.2f} cr"
    if amount >= 1_00_000:
        return f"{RUPEE} {amount / 1_00_000:.2f} L"
    return f"{RUPEE} {amount:,.0f}"


def run_pipeline(config_path: str, force_stub: bool = False) -> PipelineState:
    config = load_config(config_path)
    state = PipelineState(config=config)

    for name, fn, resolution in build_pipeline(config, force_stub):
        state.stage_modes[name] = resolution.actual
        if resolution.fell_back:
            state.notes.append(
                f"{name}: requested real, fell back to stub - {resolution.reason}"
            )
        try:
            state = fn(state)
        except Exception as exc:
            # A real stage can fail at RUNTIME for reasons that have nothing to do with our
            # code - a missing data file, a rate-limited API, an expired key. The Spine must
            # still run (CLAUDE.md), so degrade to the stub and say so loudly rather than
            # taking the whole demo down mid-presentation.
            if resolution.actual == "stub":
                raise  # a stub failing is a real bug; do not paper over it
            stub_fn, _ = resolve(name, "stub")
            state.stage_modes[name] = "stub"
            state.notes.append(
                f"{name}: real stage FAILED at runtime, fell back to stub - "
                f"{type(exc).__name__}: {str(exc)[:160]}"
            )
            state = stub_fn(state)

    return state


def print_report(state: PipelineState, top: int) -> None:
    cfg = state.config
    stub_count = sum(1 for m in state.stage_modes.values() if m == "stub")

    print()
    print("=" * 78)
    print(f"  GroundTruth - {cfg.display_name} ({cfg.district}, {cfg.state}) [{cfg.profile}]")
    print("=" * 78)

    print()
    print("  PIPELINE")
    for name in STAGE_ORDER:
        mode = state.stage_modes.get(name, "?")
        marker = "STUB" if mode == "stub" else "real"
        print(f"    [{marker:>4}]  {name}")
    print(f"    {stub_count}/{len(STAGE_ORDER)} stages still stubbed")

    print()
    print("  NOTES")
    for note in state.notes:
        print(f"    - {note}")

    print()
    print(f"  RANKED PROJECT LIST  (top {min(top, len(state.recommendations))} "
          f"of {len(state.recommendations)})")
    print("  " + "-" * 76)

    if not state.recommendations:
        print("    (no recommendations produced)")
        return

    for rec in state.recommendations[:top]:
        flag = ""
        if rec.delivery_status == DeliveryStatus.NOT_VISIBLE_PERSISTS:
            flag = "  <<< FUNDED BUT UNDELIVERED"
        elif rec.delivery_status == DeliveryStatus.DELIVERED_PERSISTS:
            flag = "  <<< delivered, problem persists"

        print()
        print(f"  #{rec.rank}  {rec.project_title}{flag}")
        print(f"      score {rec.score:>8.2f}   {_fmt_inr(rec.estimated_cost_inr):>12}"
              f"   {rec.population_served:>7,} people")
        b = rec.why.score_breakdown
        print(f"      need {b.need:.2f} x persistence {b.persistence:.2f} "
              f"x delivery {b.delivery_multiplier:.1f} ({b.delivery_status.value})")
        print(f"      evidence: {len(rec.why.citizen_evidence)} citizen records, "
              f"{len(rec.why.past_sanctions)} prior sanction(s)")
        for sanction in rec.why.past_sanctions:
            withheld = " [verdict withheld]" if sanction["assessment_withheld"] else ""
            print(f"        - {sanction['work_id']}  "
                  f"{_fmt_inr(sanction['sanctioned_amount_inr'] or 0)}  "
                  f"claimed '{sanction['portal_claimed_status']}'  "
                  f"-> assessed '{sanction['assessed_delivery_status']}'{withheld}")

    print()
    print("  CAVEATS (top recommendation)")
    for caveat in state.recommendations[0].why.caveats:
        print(f"    ! {caveat}")
    print()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="groundtruth.run", description="Run the GroundTruth pipeline for one district."
    )
    parser.add_argument("--district", required=True, help="Path to a district config YAML.")
    parser.add_argument("--stub", action="store_true",
                        help="Force every stage to its stub, ignoring the config.")
    parser.add_argument("--top", type=int, default=5, help="How many recommendations to print.")
    parser.add_argument("--json", action="store_true",
                        help="Emit public_view JSON instead of the human report.")
    args = parser.parse_args(argv)

    if not Path(args.district).exists():
        print(f"error: district config not found: {args.district}", file=sys.stderr)
        return 2

    started = time.perf_counter()
    state = run_pipeline(args.district, force_stub=args.stub)
    elapsed = time.perf_counter() - started

    if args.json:
        # public_view only - never the internal models. Spec section 6.
        print(json.dumps(
            [r.public_view() for r in state.recommendations[: args.top]],
            indent=2, ensure_ascii=False,
        ))
    else:
        print_report(state, args.top)
        print(f"  completed in {elapsed:.3f}s")
        print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
