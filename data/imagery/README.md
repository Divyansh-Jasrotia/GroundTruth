# Imagery for S9 — the manual step, stated plainly

The S9 NOT-list forbids hiding the manual imagery step, so here it is in full.

There is **no free API that returns dated sub-metre satellite imagery for an arbitrary Indian
village.** Free archives that are *dated* (Sentinel-2 at 10 m, Landsat/HLS at 30 m) are too
coarse for MPLADS-scale works. Archives that are *fine enough* (sub-metre commercial imagery)
are either paid or, like the ESRI/Google basemaps, single undated mosaics — and a mosaic with
no date cannot show a before and an after.

So somebody downloads a pair per site by hand and records it here. Earth Engine automates the
Sentinel-2 half of this in September (S16, see `DEVIATIONS.md`); it does not solve the
resolution problem.

## The number that decides everything

`src/groundtruth/detectability.py` computes whether a work is physically large enough to
resolve. The arithmetic for the works this project actually contains:

| work | at Sentinel-2 10 m (free) | at sub-metre 0.5 m (paid) | resolution needed |
|---|---|---|---|
| ₹4 L village road — *the MPLADS median* | 0.3 px — **invisible** | 7.0 px — visible | ~1.2 m/px |
| ₹50 L road widening | 0.3 px — **invisible** | 7.0 px — visible | ~1.2 m/px |
| ₹4 L anganwadi / room | 0.5 px — **invisible** | 10.3 px — visible | ~1.7 m/px |
| ₹1.85 cr building — *national maximum* | 3.5 px — visible | 70 px — visible | ~11.7 m/px |
| waterlogging extent | visible | visible | ~33 m/px |

The ₹50 L road is the row worth staring at: it is **still invisible**, because more money buys
a *longer* road, not a wider one, and width is what resolution has to beat. That is why this
guard is robust — it does not depend on any cost estimate being right.

**Consequence, stated before anyone puts it on a slide:** across the entire national MPLADS
dump there are 617 completed works of a visually verifiable class, their median sanction is
₹5 lakh, and only 17 exceed ₹20 lakh. Free dated imagery can verify almost none of them. This
is a property of the *scheme*, not of the constituency we chose — MPLADS funds small works
everywhere — so no district switch fixes it.

What the system does about that is refuse: `verify` declines a verdict and records the reason.
It never guesses.

## Adding a pair

1. Pick a work that clears the detectability guard. `python scripts/eval_verification.py`
   lists candidates and states the resolution each one needs.
2. Get two images of that location — one dated **before** the sanction date, one **after** the
   reported completion. Both must bracket the sanction date or the pair proves nothing and is
   rejected automatically.
3. Save them under `data/imagery/` as PNG, JPEG or WebP.
4. Add an entry to `manifest.json`:

```json
{
  "provider": "Copernicus Sentinel-2",
  "resolution_m": 10.0,
  "licence": "Copernicus open licence (free, attribution required)",
  "pairs": [
    {
      "work_id": "WS/MP771/2023-2024/61012",
      "before_uri": "data/imagery/61012_before.png",
      "before_date": "2023-01-14",
      "after_uri": "data/imagery/61012_after.png",
      "after_date": "2024-11-02",
      "note": "cloud-free on both dates"
    }
  ]
}
```

5. Point the district config at it:

```yaml
imagery:
  provider: curated
  manifest_path: data/imagery/manifest.json
```

`resolution_m` is **required** and is not decoration — it feeds the detectability guard. A
manifest that omits it causes every work to be refused, deliberately, because a guard that
cannot run must not silently pass.

## Free sources worth trying

| source | resolution | dated? | cost |
|---|---|---|---|
| Copernicus Browser (Sentinel-2) | 10 m | yes | free, registration |
| NASA Worldview / GIBS (HLS) | 30 m | yes | free, no key |
| Bhuvan (ISRO) | varies, some sub-metre | partial | free, registration |
| ESRI/Google basemaps | sub-metre | **no** — undated mosaic | not usable for before/after |

**Bhuvan is the most promising unexplored option** for Indian sites specifically, and is worth
an hour before accepting the resolution ceiling as final.

## Licensing

Whatever you use, record its licence in the manifest. It surfaces in the DPG package (S14) and
in the console footer. Do not commit imagery whose licence forbids redistribution — reference
it by URI instead.
