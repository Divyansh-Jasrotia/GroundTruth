"""Can this work be SEEN at the imagery resolution we actually have?

`workclass.py` answers "is this kind of thing visible from above at all" - a drain is buried,
so no imagery of any resolution will settle it. This module answers the second, harder
question, which the spec's honesty rules imply but nobody had written down: **a road is a
visible class, but a 3.5 m wide village road is invisible in 10 m imagery.** Both guards have
to pass before S9 may issue a verdict.

WHY THIS EXISTS, in one measurement. Across the whole national MPLADS dump there are 617
completed works of a visually verifiable class. Their MEDIAN sanctioned amount is Rs 5 lakh
and only 17 of them exceed Rs 20 lakh. Rs 5 lakh of rural road is roughly 200 m of a 3.5 m
carriageway. In free Sentinel-2 imagery at 10 m per pixel that is about a third of one pixel
across. It cannot be seen, it will never be seen, and any system claiming to have checked it
from space is claiming something false.

That is a property of the SCHEME, not of the district we picked - MPLADS funds small works
everywhere - so it cannot be fixed by choosing differently. It can only be handled honestly:
state the resolution required, state what the available imagery resolves, and refuse the rest.

THE KEY POINT FOR LINEAR WORKS, which makes this robust rather than a guess. For a road, what
decides visibility is its WIDTH, and width is set by the road class, not by the sanctioned
amount. Spending twice as much builds a longer road, not a wider one. So the verdict "a
village road is invisible at 10 m" survives even if every cost assumption below is wrong by a
factor of three - which is the only reason it is safe to reason from indicative rates at all.
"""

from __future__ import annotations

from dataclasses import dataclass

# Imagery resolutions, metres per pixel. FREE and DATED is the constraint that bites: the two
# free tiers are the coarse ones, and sub-metre archives are commercial.
SENTINEL2_M = 10.0     # free, dated, global - the best free option
LANDSAT_HLS_M = 30.0   # free, dated, via NASA GIBS
PLANETSCOPE_M = 3.0    # commercial
SUBMETRE_M = 0.5       # commercial archive, or a drone flight

# A feature needs roughly this many pixels across its NARROW dimension before a before/after
# comparison can distinguish it from noise, compression and seasonal colour shift. Three is
# already generous for change detection; two is wishful.
MIN_PIXELS_ACROSS = 3.0

# Typical built width in metres, by work class. These are the numbers that actually decide
# the answer for linear works, and they are physical facts about Indian rural construction
# rather than derived quantities.
TYPICAL_WIDTH_M: dict[str, float] = {
    "road": 3.5,                   # village / link road carriageway
    "culvert": 6.0,                # roughly the road it carries
    "drain": 1.0,
    "pipeline": 0.6,
    "street_light": 0.3,
    "borewell": 0.2,
}

# Indicative construction rates. PROVENANCE: order-of-magnitude engineering rules of thumb,
# NOT a sourced schedule of rates - state PWD schedules vary widely and none was downloaded.
# They are used only to estimate EXTENT, and for linear works the verdict does not depend on
# them (see the module docstring). Treat any length or area they produce as approximate.
RATE_PER_METRE_ROAD_INR = 2_000.0     # rural WBM / CC road, per running metre
RATE_PER_SQM_BUILDING_INR = 15_000.0  # RCC construction, per square metre

AREA_CLASSES = frozenset({"building", "open_ground_structure", "waterlogging_extent"})


@dataclass(frozen=True)
class Detectability:
    """Whether a work is big enough to check, and the arithmetic that decided it."""

    detectable: bool
    narrow_dimension_m: float | None
    pixels_across: float | None
    required_resolution_m: float | None
    basis: str

    @property
    def summary(self) -> str:
        return self.basis


def estimate_extent(work_class: str | None, amount_inr: float | None) -> tuple[float | None, str]:
    """Estimate the NARROW dimension of the built thing, in metres.

    For a linear work that is its width, which cost does not change. For an area work it is
    the side of an equivalent square, which cost does change - so an area verdict is only as
    good as the rate, and the basis string says so.
    """
    if not work_class:
        return None, "no work class, so no extent could be estimated"

    if work_class in AREA_CLASSES:
        if work_class == "waterlogging_extent":
            # Checked BEFORE the amount, because flooding is observed rather than built: its
            # extent has nothing to do with what anyone spent, and gating it on a sanctioned
            # amount would refuse the one class free imagery genuinely handles.
            return 100.0, "waterlogging extent is an observed area, typically hectares"
        if not amount_inr or amount_inr <= 0:
            return None, "no sanctioned amount, so the built area could not be estimated"
        area = amount_inr / RATE_PER_SQM_BUILDING_INR
        side = area ** 0.5
        return side, (
            f"Rs {amount_inr:,.0f} at an indicative Rs {RATE_PER_SQM_BUILDING_INR:,.0f}/sqm "
            f"is about {area:.0f} sqm, roughly {side:.0f} m across"
        )

    width = TYPICAL_WIDTH_M.get(work_class)
    if width is None:
        return None, f"no typical width recorded for class {work_class!r}"

    length_note = ""
    if amount_inr and work_class == "road":
        length = amount_inr / RATE_PER_METRE_ROAD_INR
        length_note = f", about {length:.0f} m long at an indicative Rs 2,000/m"
    return width, (
        f"a {work_class} is typically {width:.1f} m wide{length_note}; width is what decides "
        f"visibility and the sanctioned amount does not change it"
    )


def assess(
    work_class: str | None, amount_inr: float | None, resolution_m: float
) -> Detectability:
    """Is this work resolvable in imagery at `resolution_m` metres per pixel?"""
    narrow, basis = estimate_extent(work_class, amount_inr)
    if narrow is None:
        return Detectability(False, None, None, None, basis)

    pixels = narrow / resolution_m
    required = narrow / MIN_PIXELS_ACROSS
    ok = pixels >= MIN_PIXELS_ACROSS

    verdict = (
        f"{basis}. At {resolution_m:g} m/pixel that is {pixels:.1f} pixels across; "
        f"{MIN_PIXELS_ACROSS:g} are needed"
    )
    if not ok:
        verdict += f", so imagery of about {required:.1f} m/pixel or finer is required"
    return Detectability(ok, narrow, pixels, required, verdict)


def resolution_needed(work_class: str | None, amount_inr: float | None) -> float | None:
    """The coarsest imagery that could still resolve this work, metres per pixel."""
    narrow, _ = estimate_extent(work_class, amount_inr)
    return None if narrow is None else narrow / MIN_PIXELS_ACROSS
