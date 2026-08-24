"""S9 - real delivery verification. AI job 3. THE DIFFERENTIATOR. Replaces stubs/verify.py.

The product's whole claim: government records say a work was Completed; imagery says whether
anything was built. A ward that was funded and never delivered RISES in the ranking, flagged
FUNDED BUT UNDELIVERED, instead of dropping out for being "already covered".

FOUR GATES, and a work must pass every one before any verdict is offered. Each refusal is
recorded with its reason, because "we did not check this" is a finding a policymaker is
entitled to, and because a system that quietly skips what it cannot do looks identical to one
that has checked everything.

  1. sanctioned?      An unsanctioned proposal was never funded, so it cannot be undelivered.
  2. visible class?   `workclass.py`. Drains, pipelines and borewells are buried or too thin -
                      spec §11 forbids claiming to detect them, and the contract enforces it.
  3. big enough?      `detectability.py`. A road is a visible CLASS, but a 3.5 m village road
                      is a third of a pixel in free 10 m imagery. This gate is why S9 refuses
                      most MPLADS works honestly rather than guessing about them confidently.
  4. imagery exists?  A dated pair that actually BRACKETS the sanction date. An "after" image
                      predating the sanction proves nothing.

Only then does Gemini compare the two images, and even then the verdict is paired with the
citizen demand: imagery showing nothing built AND complaints still arriving is
NOT_VISIBLE_PERSISTS. Imagery showing the thing built while complaints continue is
DELIVERED_PERSISTS, which is a different and equally useful finding - it was built and it did
not work.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from groundtruth import detectability
from groundtruth.contracts import (
    DeliveryEvidence,
    DeliveryStatus,
    SanctionedWork,
    was_actually_sanctioned,
)
from groundtruth.gemini import GeminiError, GeminiKeyMissing, generate_json, model_name
from groundtruth.imagery import ImageryPair, ImageryProvider, get_provider
from groundtruth.stages.base import PipelineState

VISION_SCHEMA = {
    "type": "object",
    "properties": {
        "built": {"type": "string", "enum": ["yes", "no", "unclear"]},
        "confidence": {"type": "number"},
        "observation": {"type": "string"},
    },
    "required": ["built", "confidence", "observation"],
}

VISION_PROMPT = """You are comparing two satellite images of the SAME location, taken on
different dates, to judge whether a specific public work was built between them.

Image 1 was taken {before_date}, BEFORE the work was sanctioned.
Image 2 was taken {after_date}, AFTER it was reported complete.
Imagery resolution: about {resolution} metres per pixel.

The work: {work_name}
Expected to appear as: {expectation}

Answer only about what is VISIBLE. Rules:
  built        "yes" only if a new structure matching the description is clearly present in
               image 2 and clearly absent in image 1. "no" only if the location is clearly
               unchanged. "unclear" for anything else - cloud, shadow, different season,
               different look angle, or a feature too small to resolve at this resolution.
  confidence   0.0 to 1.0. At {resolution} m per pixel a feature narrower than about
               {min_feature} metres CANNOT be resolved; if the thing you are asked about is
               near that limit, say "unclear" and score low.
  observation  one sentence on what actually differs between the images.

Seasonal colour change, crop cycles and water level differences are NOT construction. Do not
infer a road from a field boundary or a track that appears in both images.
"""

EXPECTATION = {
    "road": "a new linear paved or gravel strip where there was bare ground or a dirt track",
    "building": "a new roofed structure with a regular rectangular outline",
    "open_ground_structure": "a newly cleared, levelled or paved open area, or a new boundary wall",
    "waterlogging_extent": "a change in the extent of standing water",
}


@dataclass
class VerifyOutcome:
    assessed: int = 0
    flagged: int = 0
    refused: dict[str, int] = field(default_factory=dict)
    provider: str = "none"
    resolution_m: float = float("inf")
    model: str | None = None

    def refuse(self, reason: str) -> None:
        self.refused[reason] = self.refused.get(reason, 0) + 1


def _demand_persists(work: SanctionedWork, state: PipelineState) -> bool:
    """Are citizens still reporting this problem in this ward, after the sanction date?

    This is what separates 'built and it worked' from 'built and it did not', and it is the
    half of the verdict that imagery alone can never supply.
    """
    if work.sanction_date is None:
        return False
    ward = work.location.ward
    for record in state.records:
        if record.location.ward != ward:
            continue
        if record.received_at.date() > work.sanction_date:
            return True
    return False


def _read_image(uri: str) -> tuple[str, bytes] | None:
    path = Path(uri)
    if not path.exists():
        return None
    suffix = path.suffix.lower()
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".webp": "image/webp"}.get(suffix)
    if mime is None:
        return None
    return mime, path.read_bytes()


def assess_pair(work: SanctionedWork, pair: ImageryPair) -> dict:
    """One Gemini vision call. Returns the raw structured answer."""
    before = _read_image(pair.before_uri)
    after = _read_image(pair.after_uri)
    if before is None or after is None:
        missing = pair.before_uri if before is None else pair.after_uri
        raise FileNotFoundError(f"imagery file missing or unsupported: {missing}")

    prompt = VISION_PROMPT.format(
        before_date=pair.before_date.isoformat(),
        after_date=pair.after_date.isoformat(),
        resolution=f"{pair.resolution_m:g}",
        work_name=work.work_name_raw,
        expectation=EXPECTATION.get(work.work_class or "", "a new built structure"),
        min_feature=f"{pair.resolution_m * detectability.MIN_PIXELS_ACROSS:g}",
    )
    return generate_json(prompt, VISION_SCHEMA, inline_data=[before, after])


def _status_from(built: str, persists: bool) -> DeliveryStatus:
    """Combine what imagery saw with whether citizens are still complaining."""
    if built == "yes":
        return (
            DeliveryStatus.DELIVERED_PERSISTS if persists
            else DeliveryStatus.DELIVERED_RESOLVED
        )
    if built == "no":
        # The product's central case - but only when demand continues. Nothing built and
        # nobody complaining is not a finding worth acting on.
        return (
            DeliveryStatus.NOT_VISIBLE_PERSISTS if persists
            else DeliveryStatus.UNKNOWN
        )
    return DeliveryStatus.UNKNOWN


def _withheld(work: SanctionedWork, reason: str, provider: str) -> DeliveryEvidence:
    return DeliveryEvidence(
        work_id=work.work_id,
        class_supported=False,
        status=DeliveryStatus.UNKNOWN,
        work_class=work.work_class,
        imagery_provider=provider,
        reasoning=reason,
        confidence=0.0,
    )


def run(state: PipelineState) -> PipelineState:
    cfg = state.config
    provider: ImageryProvider = get_provider(
        cfg.imagery.provider, cfg.imagery.manifest_path
    )
    outcome = VerifyOutcome(provider=provider.name, resolution_m=provider.resolution_m)

    evidence: dict[str, DeliveryEvidence] = {}

    for work in state.works:
        # ---- gate 1: was it ever funded?
        if not was_actually_sanctioned(work.reported_status):
            outcome.refuse("never sanctioned")
            evidence[work.work_id] = _withheld(
                work,
                f"status is '{work.reported_status}' - never sanctioned, so no delivery "
                f"claim is made about it",
                provider.name,
            )
            continue

        # ---- gate 2: is the class visible at all? (spec §11)
        if not work.is_verifiable_class:
            outcome.refuse("class not visually verifiable")
            evidence[work.work_id] = _withheld(
                work,
                f"work class '{work.work_class}' is not visually verifiable. "
                + (work.work_class_basis or ""),
                provider.name,
            )
            continue

        # ---- gate 3: is it big enough to see at this resolution?
        det = detectability.assess(
            work.work_class, work.sanctioned_amount_inr, provider.resolution_m
        )
        if not det.detectable:
            outcome.refuse("too small for the available imagery")
            evidence[work.work_id] = _withheld(
                work, f"too small to resolve. {det.basis}", provider.name
            )
            continue

        # ---- gate 4: do we have a dated pair that brackets the sanction?
        pair = provider.pair_for(work.work_id)
        if pair is None:
            outcome.refuse("no imagery pair available")
            evidence[work.work_id] = _withheld(
                work, f"no before/after imagery available from provider '{provider.name}'",
                provider.name,
            )
            continue
        if not pair.brackets(work.sanction_date):
            outcome.refuse("imagery does not bracket the sanction date")
            evidence[work.work_id] = _withheld(
                work,
                f"imagery dated {pair.before_date} to {pair.after_date} does not bracket the "
                f"sanction date {work.sanction_date}, so it cannot show whether this was built",
                provider.name,
            )
            continue

        # ---- all gates passed: ask the model
        try:
            answer = assess_pair(work, pair)
        except (GeminiKeyMissing, GeminiError, FileNotFoundError) as exc:
            outcome.refuse(f"vision unavailable ({type(exc).__name__})")
            evidence[work.work_id] = _withheld(
                work, f"imagery analysis did not run: {exc}", provider.name
            )
            continue

        outcome.model = model_name()
        persists = _demand_persists(work, state)
        status = _status_from(answer.get("built", "unclear"), persists)
        if status is DeliveryStatus.NOT_VISIBLE_PERSISTS:
            outcome.flagged += 1
        outcome.assessed += 1

        # A before-image years older than the sanction cannot attribute what it shows. The
        # first real pair had a 2019 'before' for a Dec-2023 sanction, and the model credited a
        # lane paved at any point in those four years to this work. Say so in the evidence;
        # the verdict stands, the reader decides.
        gap_months = (work.sanction_date - pair.before_date).days // 30
        stale = (
            f" [before image is {gap_months} months older than the sanction: anything built "
            f"in that window would look like delivery]"
            if answer.get("built") == "yes" and gap_months > 12 else ""
        )

        evidence[work.work_id] = DeliveryEvidence(
            work_id=work.work_id,
            class_supported=True,
            status=status,
            work_class=work.work_class,
            imagery_before_uri=pair.before_uri,
            imagery_after_uri=pair.after_uri,
            imagery_before_date=pair.before_date,
            imagery_after_date=pair.after_date,
            imagery_provider=pair.provider,
            vision_model=outcome.model,
            reasoning=(
                f"{answer.get('observation', '').strip()}{stale} "
                f"[citizen demand after the sanction date: "
                f"{'yes' if persists else 'no'}] {det.basis}"
            ).strip(),
            confidence=float(answer.get("confidence", 0.0)),
        )

    state.evidence = evidence

    top = sorted(outcome.refused.items(), key=lambda kv: -kv[1])[:4]
    refusals = "; ".join(f"{k} x{v}" for k, v in top) or "none"
    resolution = (
        "no imagery" if outcome.resolution_m == float("inf")
        else f"{outcome.resolution_m:g} m/px"
    )
    state.notes.append(
        f"verify[real S9]: {outcome.assessed}/{len(state.works)} works actually assessed "
        f"against imagery ({provider.name}, {resolution}) | {outcome.flagged} FUNDED BUT "
        f"UNDELIVERED | {sum(outcome.refused.values())} refused a verdict rather than guessing "
        f"| reasons: {refusals}"
    )
    if outcome.assessed == 0:
        state.notes.append(
            "verify[real S9]: NOTHING was verified against imagery. Every delivery status "
            "downstream is UNKNOWN and no claim about delivery may be made from this run. "
            "See data/imagery/README.md for the manual curation step."
        )
    return state
