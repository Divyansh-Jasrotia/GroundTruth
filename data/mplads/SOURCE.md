# MPLADS works data — provenance and licence

## What is in this folder

`nalgonda_works.csv` — the 288 MPLADS works recommended in the **NALGONDA parliamentary
constituency, Telangana**, extracted from the national dump by:

```bash
python scripts/extract_constituency.py --constituency NALGONDA
```

These are **real government records**, not sample data. Every row traces to a row upstream;
the extractor renames headers, splits the work number out of the work description, lifts the
district out of the implementing-agency string, and collapses the urban `CITY` and rural
`BLOCK` columns into one `ward` column. It invents nothing and drops nothing.

## Upstream source

- **Dataset:** `india-mplads-works`, a community mirror of the MPLADS works published by the
  Ministry of Statistics and Programme Implementation (MoSPI).
- **Where:** https://github.com/Vonter/india-mplads-works
- **Licence:** **ODbL 1.0** (Open Database License).
- **Local copy:** `data/raw/MPLADS_full.csv` — 60,359 rows, ~15 MB, semicolon-delimited.
  `data/raw/` is gitignored because the file is large and re-downloadable; the per-constituency
  extract in this folder is committed so the pipeline runs without it.

## What ODbL requires of us

1. **Attribution.** Any public output built on this data must credit the source. The console
   footer and the DPG package (S14) must both carry it.
2. **Share-alike on derived databases.** If we publish a database derived from this one, it
   goes out under ODbL too. Our *recommendations* are a produced work, not a derived database,
   but `nalgonda_works.csv` plainly is derived — so this folder is ODbL, whatever licence the
   surrounding code carries.
3. **Keep it open.** No technical measures restricting redistribution.

## Why this constituency

Picked from the data, not before it — see the S2.6 entry in `DEVIATIONS.md`. Every
constituency in the national dump was scored on works that are simultaneously (a) claimed
Completed, (b) a visually verifiable class, and (c) carrying a geocodable place name. Nalgonda
led on all three at once.

## What the file actually contains

| | |
|---|---|
| works | 288 |
| districts | Suryapet 283, Nalgonda 5 (the constituency mostly sits in Suryapet after the 2016 redistricting) |
| status | Unsanctioned 235, **Completed 51**, Sanctioned 2 |
| completed **and** visually verifiable | **50** — these are the works S9 may issue a verdict on |
| their combined value | ₹2.04 crore |
| whole-constituency allocation | ₹11.41 crore |
| with a ward or village | 288/288 |
| with a sanction date | 288/288 |
| with a real MPLADS work number | 63/288 — and **51/51 of the completed ones**. The other 225 are unsanctioned proposals, which have no work number issued yet; the dump writes a literal `NA` there. |

## Known limits, stated up front

- **The work names are category boilerplate, not descriptions.** Hundreds of rows read
  `Construction of roads, link roads, pathways or any other road with or without drainage
  system`. There is no per-work detail and no location inside the name. Location lives in the
  structured `ward` / `village` columns. This is why the S5 premise had to be corrected — see
  `DEVIATIONS.md`.
- **The works are small.** The 50 verifiable completed works average about ₹4 lakh each — these
  are village link roads, not arterial highways. Satellite change detection on a few hundred
  metres of rural road is harder than on an urban carriageway, and S9 must not overstate what
  it can see. Treat this as the main open risk on the differentiator.
- **No coordinates.** MPLADS publishes none, anywhere. That is the entire reason S5 exists.
