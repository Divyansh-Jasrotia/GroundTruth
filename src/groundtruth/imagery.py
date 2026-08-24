"""Imagery sources for S9, behind one interface.

Spec §4/§5 name Google Earth Engine. EE registration takes days and the prototype was due in
three, so Horizon A runs on hand-curated dated pairs and `EarthEngineProvider` drops in as a
config line in September (DEVIATIONS.md, S9). The interface is the point: the change-detection
code neither knows nor cares where the two images came from.

THE MANUAL STEP IS NOT HIDDEN. The S9 NOT-list forbids hiding it, so it is in the open here,
in `data/imagery/README.md`, and in every note this stage writes: somebody downloads a
before/after pair per site and records it in a manifest. There is no free API that returns
dated sub-metre imagery for an arbitrary Indian village, and pretending otherwise would be the
kind of claim this project exists to avoid making.

The default provider is `NullProvider`, which returns nothing. That is deliberate: with no
manifest present, S9 declines to assess anything rather than inventing evidence, and the Spine
still runs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Protocol

DEFAULT_MANIFEST = Path("data/imagery/manifest.json")


@dataclass(frozen=True)
class ImageryPair:
    """Two dated images of one place, and everything needed to cite them."""

    work_id: str
    before_uri: str
    after_uri: str
    before_date: date
    after_date: date
    resolution_m: float
    provider: str
    licence: str = "unstated"
    note: str = ""
    truth: str | None = None
    """Optional ground truth for evaluation: "built", "not_built", or "unclear".

    Present only on hand-labelled pairs. It is read by scripts/eval_verification.py and
    NEVER by the stage - a verifier that can see the answer is not a verifier.

    "unclear" means the labeller looked and could not decide. It is a real label, not a
    missing one: it records that the pair was reviewed, and it keeps a forced coin-flip out
    of the accuracy denominator. Only "built" and "not_built" are scored.
    """

    @property
    def straddles(self) -> bool:
        return self.before_date < self.after_date

    def brackets(self, sanction_date: date | None) -> bool:
        """Does this pair actually bracket the sanction? Otherwise it proves nothing.

        An 'after' image taken before the money was sanctioned cannot show whether the work
        was built, and a 'before' image taken after construction would hide it.
        """
        if sanction_date is None:
            return False
        return self.before_date <= sanction_date <= self.after_date


class ImageryProvider(Protocol):
    name: str
    resolution_m: float

    def pair_for(self, work_id: str) -> ImageryPair | None: ...


class NullProvider:
    """No imagery. The honest default, and what keeps the Spine running with no manifest."""

    name = "none"
    # Deliberately coarse so the detectability guard also refuses: a provider with no imagery
    # must never look like a provider with excellent imagery.
    resolution_m = float("inf")

    def pair_for(self, work_id: str) -> ImageryPair | None:  # noqa: ARG002
        return None


class CuratedPairs:
    """Hand-curated dated pairs, listed in a JSON manifest. Horizon A's provider.

    Manifest shape - see data/imagery/README.md:

        {
          "provider": "Copernicus Sentinel-2",
          "resolution_m": 10.0,
          "licence": "Copernicus open licence",
          "pairs": [
            {"work_id": "WS/MP771/2023-2024/61012",
             "before_uri": "data/imagery/61012_before.png", "before_date": "2023-01-14",
             "after_uri":  "data/imagery/61012_after.png",  "after_date":  "2024-11-02",
             "note": "cloud-free both dates"}
          ]
        }
    """

    def __init__(self, manifest_path: Path | str = DEFAULT_MANIFEST) -> None:
        self.manifest_path = Path(manifest_path)
        self.name = "curated"
        self.resolution_m = float("inf")
        self.licence = "unstated"
        self.truth_provenance: str | None = None
        self._pairs: dict[str, ImageryPair] = {}
        self.problems: list[str] = []
        if self.manifest_path.exists():
            self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            self.problems.append(f"manifest is not valid JSON: {exc}")
            return

        self.name = raw.get("provider") or "curated"
        self.licence = raw.get("licence", "unstated")
        # Who labelled the pairs, and how. Printed next to any accuracy figure so a number
        # produced by an AI labeller can never be mistaken for one produced by a site visit.
        self.truth_provenance: str | None = raw.get("truth_provenance")
        try:
            self.resolution_m = float(raw["resolution_m"])
        except (KeyError, TypeError, ValueError):
            # Without a stated resolution the detectability guard cannot run, and a guard that
            # cannot run must not silently pass. Leave it infinite so everything is refused.
            self.problems.append("manifest states no resolution_m; every work will be refused")
            return

        for entry in raw.get("pairs", []):
            try:
                pair = ImageryPair(
                    work_id=entry["work_id"],
                    before_uri=entry["before_uri"],
                    after_uri=entry["after_uri"],
                    before_date=datetime.strptime(entry["before_date"], "%Y-%m-%d").date(),
                    after_date=datetime.strptime(entry["after_date"], "%Y-%m-%d").date(),
                    resolution_m=float(entry.get("resolution_m", self.resolution_m)),
                    provider=self.name,
                    licence=self.licence,
                    note=entry.get("note", ""),
                    truth=entry.get("truth"),
                )
            except (KeyError, ValueError) as exc:
                self.problems.append(f"skipped a malformed pair: {exc}")
                continue
            if not pair.straddles:
                self.problems.append(
                    f"{pair.work_id}: after_date is not later than before_date; ignored"
                )
                continue
            self._pairs[pair.work_id] = pair

    def __len__(self) -> int:
        return len(self._pairs)

    def pair_for(self, work_id: str) -> ImageryPair | None:
        return self._pairs.get(work_id)


class EarthEngineProvider:
    """Horizon B (S16). Registration takes days; see DEVIATIONS.md."""

    name = "earthengine"
    resolution_m = 10.0

    def pair_for(self, work_id: str) -> ImageryPair | None:  # noqa: ARG002
        raise NotImplementedError(
            "EarthEngineProvider is deferred to S16 (Horizon B). Earth Engine registration "
            "does not complete inside the prototype window - see DEVIATIONS.md."
        )


def get_provider(name: str | None, manifest_path: Path | str | None = None) -> ImageryProvider:
    """Resolve a provider by config name. Unknown names fail loudly, never silently to Null."""
    key = (name or "none").strip().lower()
    if key in ("none", "null", ""):
        return NullProvider()
    if key == "curated":
        return CuratedPairs(manifest_path or DEFAULT_MANIFEST)
    if key == "earthengine":
        return EarthEngineProvider()
    raise ValueError(
        f"Unknown imagery provider {name!r}. Valid: none, curated, earthengine."
    )
