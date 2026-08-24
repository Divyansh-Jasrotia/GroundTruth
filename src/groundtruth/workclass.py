"""Classifying an MPLADS work from its free-text name.

This is not cosmetic. `work_class` decides whether S9 is ALLOWED to claim a delivery verdict
at all - the DeliveryEvidence contract refuses any verdict but UNKNOWN for classes too small
to see in imagery (spec section 11). Get this wrong in the permissive direction and the
product overclaims; get it wrong in the restrictive direction and the differentiator goes
quiet.

The rule, and why it is this way:

    A work is verifiable if it contains AT LEAST ONE visible component.

MPLADS work names are frequently compound - "Construction of RCC storm water drain and
approach road at Ward 12". The drain is invisible at available resolution; the approach road
is not. If the road is absent from post-sanction imagery, the work was not delivered, and
that is a legitimate finding. So a mixed work is classified by its visible component, and
`work_class_basis` records that the invisible component was not assessed.

A work with ONLY invisible components - a standalone drain, a pipeline, a borewell - gets an
unverifiable class, and the contract then refuses to let S9 claim anything about it.
"""

from __future__ import annotations

import re

from groundtruth.contracts import UNVERIFIABLE_WORK_CLASSES, VERIFIABLE_WORK_CLASSES

# Order within each class matters only for readability; matching is by keyword presence.
# Keywords include the Hindi/Marathi transliterations that appear in real MPLADS entries.
VERIFIABLE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "road": (
        "road", "raod", "rasta", "resurfac", "widening", "asphalt", "tar road", "wbm",
        "cc road", "concreting", "paver block", "footpath", "approach road", "internal road",
    ),
    "building": (
        "building", "community hall", "community centre", "community center", "school",
        "classroom", "class room", "library", "anganwadi", "shed", "toilet block",
        "sulabh", "auditorium", "gymnasium", "hostel", "dispensary", "health centre",
    ),
    "open_ground_structure": (
        "playground", "play ground", "park", "garden", "compound wall", "boundary wall",
        "open gym", "sports ground", "amphitheatre", "paving",
    ),
    "waterlogging_extent": (
        "storm water", "stormwater", "flood", "waterlogging", "water logging",
    ),
}

# Which citizen demand a sanctioned work of this class could plausibly have ANSWERED.
#
# This is the join key for "was this already paid for?" and it is deliberately narrow. A road
# work is not a prior sanction for a drainage complaint, and treating it as one would let the
# system announce that a problem was already funded when nothing of the sort was built. The
# whole product rests on that comparison being honest, so the mapping errs towards saying "not
# related" - a missed link understates prior spending, a wrong link fabricates it.
SATISFIES_CATEGORY: dict[str, tuple[str, ...]] = {
    "road": ("road",),
    "building": ("health", "education", "sanitation"),
    "open_ground_structure": ("sanitation",),
    "waterlogging_extent": ("drainage",),
    "drain": ("drainage", "sanitation"),
    "culvert": ("drainage", "road"),
    "pipeline": ("water_supply",),
    "borewell": ("water_supply",),
    "street_light": ("street_lighting",),
}


_WITH_OR_WITHOUT = re.compile(r"with\s+or\s+without\b[^,;]*")


def satisfied_categories(work_name: str) -> frozenset[str]:
    """Which demand categories this work could have answered, read from its NAME.

    Deliberately NOT derived from `work_class`. The class answers "what part of this is
    visible from above", which is a question about verification, and for a compound work the
    two answers differ: "Construction of RCC storm water drain and approach road" is classed
    `road`, because the road is the checkable half - but it plainly also answers drainage
    demand. Reading the name catches both, so a ward is not told its drainage was never funded
    when a drain was in fact built alongside a road.
    """
    text = (work_name or "").lower()
    # MPLADS names are scheme category templates, and 62 of Nalgonda's 289 read "...or any
    # other road WITH OR WITHOUT drainage system". That phrase says the category permits a
    # drain; it does not say this work has one. Counting it as drainage (and, via the drain
    # keyword, sanitation) let one road's imagery verdict flag a ward's drainage AND sanitation
    # demand as FUNDED BUT UNDELIVERED - a public claim about a real work, built on nothing.
    text = _WITH_OR_WITHOUT.sub(" ", text)
    out: set[str] = set()
    for table in (VERIFIABLE_KEYWORDS, UNVERIFIABLE_KEYWORDS):
        for cls, keywords in table.items():
            if _matches(text, keywords):
                out.update(SATISFIES_CATEGORY.get(cls, ()))
    return frozenset(out)


def satisfies_category(work_name: str, category: str) -> bool:
    """Could this work be a prior sanction for demand of this category?"""
    return category in satisfied_categories(work_name)


UNVERIFIABLE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "drain": ("drain", "nala", "nalla", "nallah", "gutter", "sewer", "sewerage"),
    "culvert": ("culvert",),
    "pipeline": ("pipeline", "pipe line", "water supply", "pipe laying", "distribution line"),
    "borewell": ("borewell", "bore well", "tube well", "tubewell", "hand pump", "handpump"),
    "street_light": (
        "street light", "streetlight", "high mast", "solar light", "led light", "lamp post",
    ),
}


def _matches(haystack: str, keywords: tuple[str, ...]) -> list[str]:
    found = []
    for keyword in keywords:
        # Word-boundary match so "road" does not fire on "broadening".
        if re.search(rf"(?<![a-z]){re.escape(keyword)}", haystack):
            found.append(keyword)
    return found


def classify_work(work_name: str) -> tuple[str | None, str]:
    """Return (work_class, basis) for an MPLADS work name.

    `basis` is human-readable and ends up in the why-panel, because a policymaker being told
    "we could not assess this work" deserves to know why.
    """
    if not work_name or not work_name.strip():
        return None, "no work name provided; class could not be determined"

    text = work_name.lower()

    visible: dict[str, list[str]] = {}
    for cls, keywords in VERIFIABLE_KEYWORDS.items():
        hits = _matches(text, keywords)
        if hits:
            visible[cls] = hits

    invisible: dict[str, list[str]] = {}
    for cls, keywords in UNVERIFIABLE_KEYWORDS.items():
        hits = _matches(text, keywords)
        if hits:
            invisible[cls] = hits

    if visible:
        # Prefer the class with the most keyword evidence; ties broken by declared order.
        chosen = max(visible, key=lambda c: (len(visible[c]), -list(VERIFIABLE_KEYWORDS).index(c)))
        basis = f"visible component detected: matched {visible[chosen][0]!r}"
        if invisible:
            unassessed = ", ".join(sorted(invisible))
            basis += (
                f"; work also includes {unassessed}, which is not visually verifiable "
                "and is NOT covered by the delivery verdict"
            )
        return chosen, basis

    if invisible:
        chosen = max(invisible, key=lambda c: len(invisible[c]))
        return chosen, (
            f"only non-visible components detected (matched {invisible[chosen][0]!r}); "
            "no delivery verdict may be claimed for this work"
        )

    return None, "no recognised work type in the name; treated as unassessable"


def is_verifiable(work_class: str | None) -> bool:
    return work_class in VERIFIABLE_WORK_CLASSES


def is_explicitly_unverifiable(work_class: str | None) -> bool:
    return work_class in UNVERIFIABLE_WORK_CLASSES
