"""Stub delivery verification. Replaced by S9 (imagery + Gemini vision).

Verdicts here are FIXTURES, not findings. Every one carries confidence 0.0 and says so in
its reasoning, so a stub verdict can never be mistaken for evidence.

Two paths:
  - work IDs from the built-in scenario keep their hand-authored verdicts, so `--stub` mode
    reproduces the spec section 9 demo beat exactly;
  - any other work (i.e. real MPLADS rows loaded by S2) gets a DETERMINISTIC placeholder
    derived from a hash of its ID. It is not rigged toward any ward, because rigging a
    placeholder would make the mixed-mode output look like a finding.

Both paths obey the honesty guard: a work whose class is not visually verifiable gets
UNKNOWN, never a verdict.
"""

from __future__ import annotations

import hashlib

from groundtruth.contracts import DeliveryEvidence, DeliveryStatus, was_actually_sanctioned
from groundtruth.stages.base import PipelineState
from groundtruth.stubs import _scenario

# Most sanctioned works are in fact delivered; the placeholder spread reflects that so the
# mixed-mode output is not absurdly pessimistic.
PLACEHOLDER_SPREAD = (
    [DeliveryStatus.DELIVERED_RESOLVED] * 6
    + [DeliveryStatus.DELIVERED_PERSISTS] * 2
    + [DeliveryStatus.NOT_VISIBLE_PERSISTS] * 2
)


def _placeholder_status(work_id: str) -> DeliveryStatus:
    digest = hashlib.sha256(work_id.encode()).digest()
    return PLACEHOLDER_SPREAD[digest[0] % len(PLACEHOLDER_SPREAD)]


def run(state: PipelineState) -> PipelineState:
    scenario = _scenario.build_evidence()
    evidence: dict[str, DeliveryEvidence] = {}

    if not state.works:
        evidence = scenario
    else:
        for work in state.works:
            if work.work_id in scenario:
                evidence[work.work_id] = scenario[work.work_id]
                continue
            # A work nobody funded cannot be 'funded but undelivered'. No verdict is
            # offered about it at all - not even a placeholder one.
            sanctioned = was_actually_sanctioned(work.reported_status)
            supported = work.is_verifiable_class and sanctioned
            evidence[work.work_id] = DeliveryEvidence(
                work_id=work.work_id,
                class_supported=supported,
                status=(
                    _placeholder_status(work.work_id) if supported else DeliveryStatus.UNKNOWN
                ),
                work_class=work.work_class,
                imagery_provider="stub",
                reasoning=(
                    ("never sanctioned - no delivery claim is made about it. "
                     if not sanctioned else "STUB VERDICT - no imagery was analysed. ")
                    + (work.work_class_basis or "")
                ).strip(),
                confidence=0.0,
            )

    state.evidence = evidence
    withheld = sum(1 for e in evidence.values() if not e.class_supported)
    unsanctioned = sum(
        1 for w in state.works if not was_actually_sanctioned(w.reported_status)
    )
    flagged = sum(
        1 for e in evidence.values() if e.status is DeliveryStatus.NOT_VISIBLE_PERSISTS
    )
    state.notes.append(
        f"verify[stub]: {len(evidence)} placeholder verdicts, {flagged} would flag as "
        f"undelivered, {withheld} withheld as UNKNOWN "
        f"({unsanctioned} of those were never sanctioned at all)"
    )
    return state
