# PROGRESS — GroundTruth
Last updated: 2026-08-23

## Scope
**No-billing prototype.** Nothing that requires a payment method. See `DEVIATIONS.md` for the
substitution per paid service. Prototype due 24 Aug; build window 11–30 Sept if shortlisted.

## Current side plan
**All 8 stages run real.** Ranvir curated four same-frame Google Earth Pro pairs (0.7 m/px);
`verify` assessed 4 of 283 works and flagged one — **Nereducherla road, now #1**. Vision
accuracy is **NOT MEASURED**: Ranvir reviewed all four pairs and labelled every one
`unclear` (an earlier AI pass agreed). `verify: real` is the decision. The Telugu phrase bank
has had its native-speaker review. **306 tests pass.** What remains needs Ranvir's accounts,
not Ranvir's judgement — see "Your turn" at the bottom.

### S7 — Fusion · CLOSED 2026-08-21
DuckDB (BigQuery needs billing). The exit criterion is the row explosion, which raises nothing
and breaks no test that only asks "did it run":
```
  clusters in                     66
  rows out                        66   [OK] no row explosion
  naive ward-only join would give 318 rows (4.8x inflation)
```
Defended structurally rather than by a check bolted on afterwards: prior sanctions are
aggregated to one row per cluster **before** they meet the cluster table, so the join cannot
multiply anything. Demo row — `nalgonda-kodad-road-00`: 227 demands, 45,000 people,
**22 prior sanctions worth ₹87.50 L, all claimed 'Completed'**.

A crash found by a test rather than in a demo: DuckDB's `executemany` rejects an empty list, so
a constituency whose works file failed to load would have taken the stage down.

### S8 — Ranking + why-panel · CLOSED 2026-08-21 · AI JOB 4
**Spec §4's formula is UNCHANGED.** The cost divisor stays — see the withdrawn deviation.
Adds real fused inputs, real costs, and a Gemini justification for the top 10 (the rest get a
deterministic sentence; nobody reads to rank 58).

**A false claim reached the output, and finding it is the most important thing in this session.**
On a run where `verify` was a stub and no imagery existed anywhere, the model wrote:

> *"Imagery analysis indicates that the project was funded but undelivered."*

That is exactly the failure this project exists to prevent — a data gap turned into a public
accusation about spent money. Two root causes, both fixed:
1. The stage asked `class_supported` whether a verdict existed. **The stub sets it True.** So a
   stubbed run was indistinguishable from a satellite-backed one. `has_real_verdict` now
   requires `vision_model`, which only real S9 sets, because only real S9 calls a model.
2. The output filter listed `"imagery shows"` but not `"imagery analysis indicates"`. It now
   refuses any mention of imagery, satellites or built/not-built when no verdict was reached.

A regression test carries that exact sentence. Every recommendation now also carries
`DELIVERY VERDICTS ARE STUB PLACEHOLDERS` whenever verify ran stubbed.

Exit criteria met: funded-undelivered outranks no-prior-sanction at equal need; monotonic in
population and severity; **every** recommendation traces to ≥1 citizen record, asserted
universally rather than sampled.

### S13 — Config-only proof · CLOSED 2026-08-21
`scripts/prove_config_only.py` turns spec §3 from an assertion into a fact: it runs every
config, then checks `git diff --stat src/` is empty **and** that no district name appears in
executable source. It found two real violations first run — `stubs/works_geo.py` hardcoded
`district="Pune"`, and the extraction prompt fed Pune misspelling examples to a Telangana run.
Both fixed.

### S14 — DPG package · CLOSED 2026-08-21
`python scripts/dpg_check.py` → **20 pass, 0 warn, 0 fail.** Indicator 7 is not a
documentation check: it serialises the real payload and hunts for identifiers.
```
  [ OK ] No identifiers in public output   66 recommendations, 77,650 chars, none found
  [ OK ] Ward is the public granularity ceiling
  [ OK ] Citizen references hashed          5,000 records, all hashed
  [ OK ] Unverified delivery is disclosed   every recommendation says verdicts are placeholders
```
Two real defects found: the README claimed no SDG relevance at all, and the fraud-framing check
false-positived on the README's own disclaimer — which would have trained everyone to ignore
the output. SDG targets 16.6, 16.7, 11.3, 10.2 now stated narrowly; 6.2 and 9.1 explicitly
**not** claimed.

### S10 — Console · CLOSED 2026-08-21
One self-contained `console/index.html`. No build step — nothing to fail on a cold Space or a
different Node version. Deviation logged. **Verified against a running uvicorn, not asserted:**
```
  50 recommendations · 50 list items · 50 map markers · 10 FUNDED BUT UNDELIVERED badges
  click item 4 -> why-panel switches, highlights, renders 5 citizen quotes
                  (original text + English gloss + language/channel/month) + score formula
```
Citizen text and government work names are HTML-escaped — both are untrusted input to that page.

### S11 — Deploy · BUILT, NOT DEPLOYED
`app.py` (FastAPI) + `Dockerfile` for Hugging Face Spaces. Ranked list pre-computed and served
from a file; exactly one endpoint runs a live model. A missing export returns **503 with the
command that fixes it**, not a 500. Verified locally:
`{"status":"ok","delivery_verified":false,"stubbed_stages":["verify"]}`.
Deploying needs an HF account — Ranvir's step.

### Free-tier quota: two real defects fixed
`gemini-2.5-flash` is still listed by the models endpoint but returns **404 "no longer
available to new users"** — a dead rung that wasted four retries and then reported a confusing
404 instead of the 429 that was the real cause. Removed; lite models added as last resort
(separate quota). And a **circuit breaker**: once every model refuses on 429, further calls
fail in milliseconds saying `FREE-TIER QUOTA EXHAUSTED — daily limit, not a bug`, instead of
grinding through the ladder once per remaining call.

**The daily quota was exhausted during this session.** Nalgonda is fully cached so the demo is
unaffected; Pune's extraction degraded to fixtures on its last run, which is why
`prove_config_only.py` now reports stages that fell back rather than only counting outputs.

### S9 — Delivery evidence · FIRST REAL VERDICTS 2026-08-23 · one exit criterion met, one not
Built and tested (29 tests): `imagery.py` (provider interface — `CuratedPairs`,
`NullProvider`, `EarthEngineProvider` declared and deferred to S16; swapping is a config line,
which was the exit criterion), `detectability.py`, `stages/verify.py` with four gates, and
`scripts/eval_verification.py`.

**THE FINDING OF THE SESSION, and it must reach the pitch before anything else does.**
`python scripts/eval_verification.py --district configs/nalgonda.yaml`:

```
  GATE 1-2: what is even a candidate
      283  works in the register
       53  actually sanctioned (230 were never funded)
       52  AND of a visually verifiable class

  GATE 3: how many of those are physically big enough to see
    imagery tier                       m/px  detectable   share
    Sentinel-2 (free, dated)             10           0      0%
    Landsat / HLS (free, dated)          30           0      0%
    PlanetScope (paid)                    3           0      0%
    sub-metre (paid / drone)            0.5          52    100%

    resolution required by the MEDIAN candidate work: 1.2 m/pixel or finer
    best free dated imagery available: 10 m/pixel (Sentinel-2)
    -> free imagery is about 9x too coarse for the typical work here
```

**No free dated satellite imagery can verify an MPLADS work.** A village road is 3.5 m wide;
at 10 m/pixel that is 0.35 of one pixel. This is a property of the *scheme* — nationally there
are 617 completed visually-verifiable works, median sanction ₹5 lakh, only 17 above ₹20 lakh —
so **no district switch fixes it** and Nalgonda stands.

**Why the guard is trustworthy rather than a guess:** for a linear work, visibility is decided
by WIDTH and money buys LENGTH. A ₹50 lakh road is *exactly* as invisible at 10 m as a ₹4 lakh
one. The verdict survives any error in the cost assumptions it uses, and there is a test
pinning that.

**A second honesty guard now exists.** Spec §11 says never claim to detect a drain — that is
about the *kind* of thing. `detectability.py` adds the *size* question, which the spec does not
anticipate: a work can be of a visible class and still be too small to see.

**2026-08-23 — four real pairs, first real verdicts.** Ranvir captured same-frame Google
Earth Pro pairs for Mattampally 35738, Nereducherla 61012, Kodad 56499 and Mothey 56892
(re-shot; the first attempt's 730 m offset is gone, but Google Earth has nothing for Mothey
between 2019 and the sanction, so its before-image is still 2019). Screenshots are gitignored;
dates were read off the baked-in status bar, not the time slider, which lied last time.
`python scripts/eval_verification.py --district configs/nalgonda.yaml`:

```
  GATE 4: imagery available from provider 'Google Earth Pro (Airbus / Maxar / CNES imagery)' (0.7 m/px)
    4 curated pair(s) in data\imagery\manifest.json
       61012  2021-08-07 -> 2025-02-14  label=unclear    model=not_visible_persists   conf=0.85
       56892  2019-03-06 -> 2025-02-16  label=unclear    model=delivered_persists     conf=0.85
       56499  2022-12-22 -> 2025-01-31  label=unclear    model=unknown                conf=0.40
       35738  2022-06-07 -> 2025-05-18  label=unclear    model=unknown                conf=0.50

  vision_accuracy             --      80%   NOT MEASURED
    4 pair(s) were reviewed: 0 labelled built/not_built, 4 labelled unclear.
    Nothing is scorable: the labeller could not decide either. That is a
    finding about the imagery, not a pass.

  verify[real S9]: 4/283 works actually assessed against imagery (...0.7 m/px) | 1 FUNDED BUT UNDELIVERED | 279 refused
  rank[real S8]: 66 recommendations, 1 flagged FUNDED BUT UNDELIVERED | spec section 4 formula unchanged
```

**The flag:** Nereducherla road — 7 road sanctions worth ₹28 L, every one claiming
`Completed`; the one assessed shows *"the dirt road network near the coordinates remains
unchanged"*; 143 citizen road reports over 18 months after the sanction. Multiplier 2.5 takes
its score from 517 (which would sit around #45 of 66) to 1,293 and **#1**.

**Exit criteria, honestly:**
- *"the ranking demonstrably changes for the flagged cluster"* — **MET**, above.
- *"labelled set of known-built vs known-not-built sites; delivery_status correct on each"* —
  **NOT MET, and now known to be unmeetable with this imagery.** Ranvir looked at both
  images of all four pairs and labelled every one `unclear`; Claude's earlier pass from 2×
  crops had said the same. Neither could separate a newly paved 3.5 m lane from a dry-season
  dirt lane across two sensors, and the pin is a village centroid, so even a visible lane
  could not be attributed to the sanction. `truth_provenance` in the manifest records both
  reviews. The eval prints NOT MEASURED and the console banner prints the review result.
  Meeting this criterion needs a site photo or someone who knows the village — not more
  screenshots.

**What the first real run exposed (all fixed, all in DEVIATIONS 2026-08-23):**
1. One road verdict flagged Nereducherla **drainage and sanitation** too — 62 works are named
   "...road with or without drainage system", and the `drain` keyword in that template text
   counted as a drainage sanction. 3 flags became 1.
2. The eval scored every refusal as a correct `not_built`. A verifier that refused everything
   would have scored 100%.
3. Gemini said `delivered` at 0.85 for Mothey off a 2019 before-image; the evidence line now
   carries "57 months older than the sanction: anything built in that window would look like
   delivery". Model confidence on two pairs (0.85) against a reviewer who could not decide:
   **do not quote the model's confidence as accuracy.**
4. `test_gate_3` had been exercising gate 4 since the config flipped to `curated` — it pinned
   the committed config instead of its own provider. Fixed; it was failing at HEAD.

### S5 — Works geocoding · CLOSED 2026-08-21 · AI JOB 2 IS LIVE
`python scripts/eval_geocoding.py --district configs/nalgonda.yaml`, floors declared **before**
the run:

```
  metric                  score    floor   verdict
  ----------------------------------------------------
  coverage_located       82.3%      60%   PASS
  district_named        100.0%      85%   PASS
  near_own_mandal        95.8%      85%   PASS

  coverage_site_level    38.9%   (no pre-declared floor - the register names a village
                                  for only 58.0% of works)
    of a 58.0% ceiling set by the data, that is 67% of what is achievable

  283 works | 110 placed to a site | 123 mandal known, site unknown | 50 unresolved
  INVARIANTS
    [ OK ] every placed work has coordinates
    [ OK ] no location_uncertain work carries a guessed coordinate
```

**`near_own_mandal` is the honest precision measure** and it is deliberately not something the
code already enforces: the guard only checks distance from the whole-constituency centroid,
while this asks whether each geocoded village landed within 25 km of *its own mandal's*
centroid. 3 of 72 did not (Raghavapuram twice at 45 km, Dacharam at 36 km).

**A correctness bug the first run exposed.** Works whose register row names only a mandal were
being geocoded to the mandal TOWN's centroid and marked located — which is not where a village
road is, and S9 would have pointed imagery at a town centre and issued a verdict about
something kilometres away. Those are now refused: ward known, site unknown, no coordinate
invented. Fixing it dropped site coverage from a flattering 76% to an honest 38.9%.

**Never-guess is enforced at four separate points, each with a test:** a ward number
(`"Ward - 15"`) never becomes a pin; low model confidence refuses *before* spending a Nominatim
request; an implausible coordinate is rejected even at 0.95 model confidence; and if Gemini is
unavailable the stage places nothing rather than falling back to the stub, because the stub
would guess.

`pytest` → **219 passed**.

### Three correctness fixes the real data forced (all in DEVIATIONS.md)
1. **Unsanctioned proposals are not sanctions.** 235 of 288 register rows are `Unsanctioned` —
   never funded. The pipeline was treating them as prior sanctions and printing
   "claimed Completed → assessed not delivered" about money that was never committed. That is
   an accusation, not an analysis. FUNDED BUT UNDELIVERED went from **66 of 66** clusters
   (meaningless) to **10 of 66**.
2. **A road sanction is not evidence a drainage complaint was funded.** Ward-only linking gave
   one cluster 64 "prior sanctions", all road works, for drainage demand. The why-panel keeps
   the ward-wide transparency view; the delivery *verdict* now aggregates only over works that
   could have answered that demand — read from the work NAME, not its class, because the class
   answers "what is visible from above" and for "storm water drain and approach road" the two
   answers differ.
3. **Ward strings are reconciled** between register and config (`"MATTAM PALLY"` →
   `"Mattampally"`, `"Nereducharla"` → `"Nereducherla"`). Without this S7 links nothing and the
   whole comparison silently returns zero.

**The demo beat now reads honestly on real records:**
```
  #1  Storm water drainage works - Mothey  <<< FUNDED BUT UNDELIVERED
      evidence: 5 citizen records, 5 prior sanction(s)
        - WS/MP771/2023-2024/56892  Rs 4.00 L  claimed 'Completed' -> assessed 'not_visible_persists'
        - WS/MP771/2023-2024/56890  Rs 4.00 L  claimed 'Completed' -> assessed 'not_visible_persists'
```
Those are **real MPLADS work numbers with real sanction dates**. The *verdicts* are still stub
placeholders at confidence 0.0 — S9 replaces them with actual imagery analysis, and until it
does, nothing about delivery may be claimed on a slide.

**Demo constituency is now NALGONDA (Telangana), on REAL MPLADS records.** Pune is retained as
a second config. See the S2.6 entry in `DEVIATIONS.md` for how it was chosen and
`data/mplads/SOURCE.md` for the ODbL provenance.

### S2.6 — demo constituency chosen · CLOSED 2026-08-21
Every constituency in the 60,359-row national dump was scored on works that are
*simultaneously* claimed Completed, a visually verifiable class, and carrying a geocodable
place name — the three things the differentiator needs at once:

```
  GOLD  total   Rs cr  lang  constituency
    50    288   11.41    te  Telangana / NALGONDA
    22    253    9.90    ta  Tamil Nadu / KANCHEEPURAM(SC)
    20    121    7.16    hi  Bihar / PATNA SAHIB
    18     87    8.62    hi  Bihar / PURNEA
```

**Bihar disqualified itself on inspection**: its place names are bare numbers — `"56"`, `"34"`,
`"02"` — which cannot be geocoded at all. Picking on work counts alone would have left S9 with
nothing to point a satellite at. That is what the "choose the district FROM the data" rule
bought.

Built: `scripts/extract_constituency.py` (reusable for any constituency),
`data/mplads/nalgonda_works.csv` (288 real records), `data/mplads/SOURCE.md` (ODbL
attribution + known limits), 11 mandals geocoded through Nominatim with **real coordinates**,
a Telugu phrase bank, and `configs/nalgonda.yaml`.

**The works layer is no longer sample data.** `verify_datasets.py` reports `OK`, not
`DEGRADED` — the SAMPLE filename downgrade no longer applies:
```
  works for Suryapet: 283      other districts skipped: 5
  claimed complete: 51/283 - these are the candidates for delivery verification
  visually verifiable class: 252/283 (8 unclassified) - only these may receive a verdict
```
All 51 completed works carry genuine MPLADS work numbers; ₹2.04 cr; sanctioned 2023.

**Telugu extraction works on the first run**, with no prompt changes:
```
  extract[real S4]: 5000 records from 5000 submissions via gemini-3.7-flash
  | 40 unique texts + 515 unique locations deduplicated to 15 live calls (0 cached)
  | 5000 placed to a ward, 0 unresolved
```
`pytest` → **201 passed**. Cluster map for the new constituency:
`data/out/clusters_nalgonda.html`, 66 clusters over 5,000 demands.

**THE FINDING THAT MATTERS — the differentiator currently produces nothing here:**
```
  works_geo[stub]: 0 by naive ward-name substring match, 283 left location_uncertain
  fuse[stub]:      0 work links across 66 clusters
  rank[stub]:      66 recommendations, 0 flagged FUNDED BUT UNDELIVERED
```
The `works_geo` stub locates a work by looking for a ward name *inside the work name*. That
worked on the Pune SAMPLE file, whose names were written to contain ward names. Real MPLADS
work names are category boilerplate and contain no location, so it matches nothing — and,
correctly, **refuses to guess** rather than inventing a placement. The result is an honest
zero.

This is not a regression; it is the S5-shaped hole becoming visible with real data, exactly
where it should. Two concrete consequences for S5:
1. `stages/works.py`'s `COLUMN_ALIASES` has no `ward` or `village` entry, so the structured
   location columns that DO exist in the file are dropped at load time. S5 must carry them.
2. S5 is now strictly blocking the demo beat. Until it lands, the ranked list has no prior
   sanctions and therefore no FUNDED BUT UNDELIVERED flag.

---

## Done

### S1 — Contracts, repo, stubs · CLOSED
Spine runs end to end on stubs in 16 ms; 75 tests green; Ward 12 (funded, undelivered) ranks
#1 at 112.76 vs its near-identical twin Ward 05 at 43.44; Ward 08 (delivered) suppressed to
last at 4.35. Three spec promises enforced by the type system. Commit `0b52081`.

Two bugs found by running it: the privacy validator rejected its own hex hash output (counted
digits anywhere); a privacy test matched `"lat"` inside `"population_served"`. Both fixed.

### S0 — Free-stack access check · CLOSED (the parts that do not need Ranvir)
`scripts/check_access.py` retargeted at free services only. Commit `bc15c94`.

```
  S0 - access check (free services only, no billing)
  [SKIP]  .env file            no .env yet - copy .env.example to .env and add GEMINI_API_KEY
  [SKIP]  Gemini API (free)    GEMINI_API_KEY not set - get one free at aistudio.google.com
  [PASS]  Nominatim geocoder   geocoded Kasba Peth to 18.5214,73.8596
  [SKIP]  Hugging Face         HF_TOKEN not set - only needed at S11 deploy
  [PASS]  Spine (no creds)     6 recommendations with zero credentials
  2 pass, 0 fail, 4 not configured yet
```
Nominatim verified as a working free replacement for Maps Geocoding. The Spine confirmed to
run with no credentials at all, which is the property that makes the demo un-breakable.

### S3 — Synthetic demand corpus · CLOSED 2026-08-21
`python scripts/demo_corpus.py` → 5,000 messages across 12 Pune wards in 0.130 s.

**Distributions match the config within ~1 point:**
```
  category:  drainage 26.0% | water_supply 21.8% | road 20.0% | sanitation 15.6%
             street_lighting 10.1% | health 6.6%
  language:  mr 54.7% | hi 25.3% | en 20.0%
  channel:   whatsapp 71.1% | web 16.9% | ivr 12.0%
  evidence:  text 48.1% | voice 42.9% | photo 9.0%
```

**Ward volume tracks population**, not noise — Hadapsar 614 msgs / 55,000 people down to
Vishrantwadi 272 msgs / 29,000 people.

**Seasonality is real, not decorative** — 77.4% of drainage demand falls in Jun–Sep, water
supply peaks Mar–May at 55.6%, street lighting stays flat:
```
  drainage      Jun 17.5%  Jul 23.7%  Aug 20.3%  Sep 15.9%
  water_supply  Mar 13.0%  Apr 17.8%  May 24.8%
```

**The corpus is self-labelling.** The generator picks category, language and severity before
it picks the words, so it knows the truth for every message. That makes it S4's labelled
golden set for free — no hand-labelling of hundreds of messages required.

`pytest` → **104 passed in 0.95s**

Two stale tests caught by the run: a spine test asserted "nothing real exists yet", which
stopped being true when `stages/intake.py` landed (rewritten to assert the invariant instead
of counting stubs); and Bengali had 7 phrasings against a floor of 8 (added two rather than
lowering the bar).

### S2 — Data truth · CLOSED (DEGRADED) 2026-08-21
Full findings in `DATA-REPORT.md`. Headline: **work-level MPLADS data is published and has
every field the differentiator needs, but is not machine-downloadable.**

- `www.mplads.gov.in` — connection failed
- `mplads.mospi.gov.in` (eSAKSHI) — HTTP 200, but data sits behind a ZK-framework app whose
  pre-login REST endpoints are stored **reversed** in the bundled JS
  (`"ataDeruneTteg/..."` → `/rest/PreLoginDashboardData/getTenureData`); a plain GET returns
  an HTML framework page, not JSON
- `data.gov.in` — 403 to automated fetchers; its backend resource API timed out

**Decision: do not scrape.** Reverse-engineering an obfuscated government portal is slow,
legally greyer than the intended download path, and yields a demo that breaks on their next
redeploy. The real file is a 5-minute browser download and swapping it in is a one-line config
change — instructions in `DATA-REPORT.md`.

**Confirmed structurally:** work name, work number, district, agency, sanctioned amount,
sanction date, and portal-claimed status all exist. **Coordinates do not.** That is why S5
exists at all.

Built instead: a tolerant CSV loader (`stages/works.py`) that maps many header aliases onto
our contract and reports what it could not match, plus a structurally faithful sample file.

```
  [DEGRADED] MPLADS sanctioned works
             works for Pune: 36        other districts skipped: 2
             granularity: district-level or finer - OK (Pune)
             coordinates present: 0/36 (MPLADS publishes none - this is why S5 exists)
             sanction dates: 36/36 present, 2022-04-22 to 2024-05-11
             amounts: 36/36 present, total Rs 12.46 cr
             claimed complete: 30/36 - these are the candidates for delivery verification
             visually verifiable class: 25/36 - only these may receive a verdict
             NOTE: this is the SAMPLE file, not a real MPLADS export
  0 OK, 2 degraded, 0 dead, 3 absent
```

The verifier **downgrades any file whose name contains SAMPLE**, so it can never report OK on
fixture data.

**`workclass.py` — the guard that decides whether S9 may speak.** Rule: *a work is verifiable
if it contains at least one visible component.* A compound "storm water drain and approach
road" is classed `road` (the road is checkable) with the basis recording that the drain is NOT
covered. A standalone drain, pipeline, borewell or street light gets an unverifiable class, and
the contract then refuses any verdict but UNKNOWN. Word-boundary matching stops
"**Broad**ening" false-matching "road".

`pytest` → **150 passed in 1.29s**

Also fixed: a real stage raising at RUNTIME used to kill the whole Spine — only import errors
were caught. `run_pipeline` now degrades that stage to its stub and says so, so a missing data
file or a rate-limited API cannot take the demo down mid-presentation. A *stub* failing still
raises, because that is a real bug.

### S4 — Gemini extraction · CLOSED 2026-08-21 · AI JOB 1 IS LIVE
`python scripts/eval_extraction.py --limit 400`, thresholds written down **before** the run:

```
  S4 extraction evaluation - Pune - gemini-3.7-flash
  400 submissions -> 37 unique texts, 141 unique locations

  metric                    score   threshold   verdict
  ------------------------------------------------------------
  schema_valid            100.0%        100%   PASS
  category                100.0%         85%   PASS
  language                100.0%         95%   PASS
  severity_within_1        96.8%         85%   PASS
  ward_resolution         100.0%         90%   PASS

  API calls: 2 live, 4 cached, 4 retries, 0 model switches [gemini-3.7-flash]
  ALL THRESHOLDS MET
```

Full corpus through the Spine: **5,000 records, all 5,000 placed to a ward, 0 unresolved.**
Cached re-run: **0 live calls, 0.807s** for the whole pipeline.

**Why it costs 2 calls and not 5,000.** The naive shape is one call per message. Instead the
work splits into two DEDUPLICATED tasks — 37 unique texts, 529 unique location strings —
batched 25/40 per call and cached by content hash. Splitting them also makes each prompt do
one job, which is why both score better than one prompt asked to do everything.

**Ward resolution is a real task, not a lookup.** S3 emits citizen-reported locations with
realistic noise: `"Yeerwada"`, `"Kotrhud"`, `"behind Kondhwa market"`, `"Warje area"`. The
model recovers all of them. A ward name it invents is dropped by `build_records`, never
trusted — a wrongly placed complaint is worse than an unplaced one.

**Model fallback chain added.** `gemini-3.7-flash` returned 503 "high demand" mid-run and
stayed down through retries, so the client now falls through
3.7-flash → 3.6-flash → 3.5-flash → 2.5-flash → flash-latest on overload codes only. A 400 or
403 fails fast, because switching model would repeat the same malformed request. Which model
answered is recorded on every record.

`pytest` → **167 passed in 1.15s**

**HONEST CAVEAT on those scores.** The corpus is synthetic and drawn from a phrase bank where
each phrasing maps cleanly to one category, so 100% category accuracy measures an easier task
than real citizen messages. Do NOT put "100% extraction accuracy" on a slide. The defensible
claim is: *on a labelled synthetic set of 400 messages across 3 languages, extraction was
schema-valid 100% of the time and recovered category, language and ward correctly.*

### S6 — Clustering · CLOSED 2026-08-21
`python scripts/eval_clustering.py --district configs/pune.yaml`, floors written down
**before** the run:

```
  S6 clustering evaluation - Pune
  18 known sites across 6 wards, 40 records each
  single-link radius 400 m, ward-bounded, sites 600 m from centroid (1039 m apart at 3 per ward)

  metric                         ARI    floor   verdict
  ----------------------------------------------------------
  ari_clean                    1.000     0.90   PASS
  ari_noisy                    0.943     0.80   PASS

  clean:  18 clusters from 720 records (truth: 18 sites)
  noisy:  44 clusters from 720 records (5% of records misplaced into another ward by simulated extraction error)

  INVARIANTS (a violation is a bug, not a low score)
    [ OK ] no cluster spans two wards
    [ OK ] no cluster mixes two categories
    [ OK ] co-located categories stay separate
    [ OK ] sites 200 m apart across a ward boundary stay separate
    [ OK ] ward-centroid input recovers exactly (ward, category)
```

**READ THIS BEFORE QUOTING THE ARI ANYWHERE.** Those numbers are from a purpose-built
benchmark, **not** from the Pune corpus, and that is deliberate. After S4 every record in a
ward carries that ward's *centroid* coordinate — S4 resolves free text to a ward NAME and
looks the coordinate up from the config. So the corpus has **no sub-ward geometry at all**,
and grouping it by (ward, category) scores ARI 1.000 by construction while measuring nothing.
The evaluation prints that trap explicitly rather than banking it:

```
  ward-centroid input (= today's corpus): 18 clusters, ARI 1.000 - TRIVIALLY 1.000 BY
  CONSTRUCTION, not a result.
```

The defensible claim is: *on a synthetic benchmark of 18 known problem sites with realistic
coordinate error, clustering recovered the sites at ARI 0.943 even with 5% of records
misplaced into the wrong ward by simulated upstream extraction failure.* Never
"clustering is 100% accurate".

**Three design commitments, each pinned by a test.** The ward is a hard boundary (it is the
unit a budget is allocated against); categories never merge even at an identical point;
single-link rather than k-means, because nobody knows in advance how many problem sites a
ward has.

**The semantic pass is implemented, measured, and shipped OFF** — see `DEVIATIONS.md`. The
threshold sweep is the whole argument:

```
    threshold sweep (ARI per scenario; 'off' row is the shipped default)
        tau    clean    noisy   two-problems
      --------------------------------------
        off    1.000    0.943          0.000
        0.3    0.656    0.602          0.747
        0.5    0.464    0.425          0.492
        0.7    0.388    0.362          0.336
```
No threshold recovers two distinct problems reported from one coordinate without wrecking the
geometric cases. That is the evidence that justifies sentence embeddings in Horizon B instead
of guessing at them now — which is exactly what the S6 NOT-list asks for.

**A known weakness is published rather than hidden**, and pinned by a test so removing it has
to be deliberate: single-link chains, so two real sites 900 m apart joined by a trail of
records at 250 m spacing merge into one (ARI 0.000 on that scenario). Complete-link would fix
it and would also split a genuinely long flooded road, which is the more common case.

**Demo** — `python scripts/cluster_map.py --district configs/pune.yaml`:
```
  wrote data\out\clusters_pune.html  (23,038 bytes)
  72 clusters, 5,000 demands, 70 markers fanned out
  Stubbed stages on this run: works_geo, fuse, verify, rank.
```
One standalone Leaflet + OSM file, no build step, no key, no billing. The page carries its own
SAMPLE DATA banner and lists which stages were stubs on the run that produced it, so the
honesty does not depend on the presenter remembering. 70 of 72 markers share a coordinate and
are fanned out 130 m for visibility — **the page says so on its face**, because a map that
silently moves a point is a map that lies about where something is.

`pytest` → **201 passed in 1.42s** (was 167; +34 for S6).

**A real bug S6 exposed and fixed.** Real clusters correctly leave `population_served` at 0 —
that is S7's join, not S6's contract — but `compute_need` multiplies by log(1 + population),
so the moment `cluster` went real *every score in the pipeline collapsed to 0.00* with
"0 people". The fixture-clusters assumption inside `stubs/fuse.py` had died silently. The stub
now enriches whatever clusters it receives from the config ward table and says in its note
that the figures are SAMPLE, and ward population rather than a catchment. A stub whose
assumptions die when an upstream stage becomes real is not standing in for anything.

**A second bug, found by opening the map instead of trusting it.** Leaflet initialised while
its container was 0x0, so `fitBounds` collapsed to a single point and the map opened at zoom
19 on a grey square. Any hidden tab or collapsed pane hits this. Fixed with an explicit
`invalidateSize()` plus a `ResizeObserver` that fits once the container gains a size.

---

## YOUR TURN - everything that needs Ranvir, in priority order

Nothing below can be done by code. Everything that could be, is done.

### 1. Deploy the Space · ~30 min
`app.py` and `Dockerfile` are ready and verified locally. Needs a Hugging Face account, the
repo pushed, and `GEMINI_API_KEY` in the Space's Secrets. Record the public URL here after.

### 2. Record the video and build the deck (S15) · 4 h · reserve it, do not compress it
Every beat must map to a command that already exists - the README table lists them all.

## Decisions taken, no action needed
- **S13 config-only proof re-run clean — CLOSED 2026-08-23.** With quota restored:
  `demo 6 recs/1 flag ok · nalgonda 66/1 ok · pune 72/11 ok`, `git diff --stat src/` empty,
  no district name in executable source. `PROVEN: every district runs on the same code`.
- **`verify: real` stays — CLOSED 2026-08-23.** One honest flag beats ten placeholders.
- **Imagery labels are human — CLOSED 2026-08-23.** Ranvir reviewed all four pairs: all
  `unclear`. Accuracy is NOT MEASURED and will stay so until a site photo exists.
- **Telugu phrase bank reviewed — CLOSED 2026-08-23.** A native speaker read
  `src/groundtruth/phrasebank.py` and passed it. Remove "never reviewed" from the pitch.
- **the cost divisor - CLOSED.** Spec section 4 stands unchanged, no deviation. The
  stratification came from a placeholder cost table we invented; real MPLADS costs are flat.
- **Demo constituency - CLOSED.** Nalgonda, chosen from the data on completed + verifiable +
  geocodable.
- **Console framework - CLOSED.** Self-contained HTML, no build step.

## Still open, low priority
- **Earth Engine registration** - worth starting for September, but note it does **not** solve
  the resolution problem; it only automates the Sentinel-2 half, which is the coarse half.

## Parked (deliberately not done — belongs to a later side plan)
- **S12 WhatsApp intake** — needs a Meta developer app. First thing cut; not started.
- **S16 Earth Engine / S17 Vertex** — Horizon B, after shortlisting.
- Citizen-photo delivery evidence (S19) — the fallback if imagery stays out of reach.

---

## Honesty debts — must be paid before the pitch claims anything

These are places where the code currently states an assumption plainly. If the pitch claims
more than the config admits, that is an overclaim under spec §11.

1. **`corpus.distribution_source` in `configs/pune.yaml` says ASSUMPTION, NOT YET SOURCED.**
   The category mix is a plausible placeholder, not a published distribution. Either find a
   real source (CPGRAMS category statistics, a municipal ward-office breakdown) or do not say
   "grounded in published grievance distributions" in the deck.
2. **`wards_source` says SAMPLE FIGURES, NOT CENSUS DATA.** Ward names and coordinates are
   real Pune localities; populations and deprivation indices are placeholders. S2 must replace
   them before any claim about real population served.
3. **The demand corpus has no sub-ward geometry, so "clustering" on it is ward × category.**
   S4 assigns every record its ward centroid, so all 72 Pune clusters are one-per-
   (ward, category) and the spatial pass had nothing to separate. The Spine prints this in its
   notes and `scripts/eval_clustering.py` prints it too. Do NOT show the cluster map and say
   "the system found problem hotspots" — it found ward-category groups. Real geometry arrives
   with S5 (geocoded works), S12 (WhatsApp GPS pins) or photo EXIF, and the algorithm is
   already measured on it.
4. **`configs/nalgonda.yaml` populations are placeholders.** The COORDINATES are real —
   resolved from OpenStreetMap via Nominatim and reproducible — but every `population` and
   `deprivation_index` is invented to exercise the ranking. Two geocoding imprecisions are
   recorded in the config itself (Ananthagiri resolved into Kodad mandal, Mellacheruvu into
   Garidepalli), and a twelfth mandal, Chilkur, was left out entirely rather than given a
   made-up coordinate. Never say "population served" about these figures.
5. ~~The Telugu phrase bank is brand new and unreviewed~~ **PAID 2026-08-23.** A native
   Telugu speaker read `src/groundtruth/phrasebank.py` and passed it.
6. **Marathi and Hindi phrase-bank translations have had no native-speaker review.** Telugu
   has (2026-08-23). The others are ordinary civic phrasings, not idiomatic regional speech;
   they matter only if Pune is shown. Get them read before showing Pune on camera.

---

## Open design question for S8 (surfaced by the S1 run)

**The `÷ cost` term dominates the ranking.** Street lighting (₹12 L) ranked #2 and sanitation
(₹20 L) #3, both above Yerwada drainage (₹45 L) which serves more people at higher severity.
Spec §4 specifies `÷ estimated cost`, so this is not a bug — but a judge who sees street
lights above flooding will distrust the list.

**Update after S6 (2026-08-21): this is worse than "a quirk" and now needs a decision.** With
real clusters over the full 5,000-message corpus the pipeline produces 72 recommendations, and
the ranked list turns out to be **perfectly stratified by category cost**. First rank at which
each category appears:

```
  rank   1  street_lighting   (Rs 12 L)   <- ranks 1-6 are all street lighting
  rank   7  sanitation        (Rs 20 L)
  rank  20  drainage          (Rs 45 L)
  rank  27  road              (Rs 50 L)
  rank  32  water_supply      (Rs 60 L)
  rank  44  health            (Rs 80 L)
```

Every ward's street lighting outranks every ward's sanitation, which outranks every ward's
drainage, and so on straight down the unit-cost table. Need and persistence only reorder wards
*within* a cost band; they never cross one. Drainage is 26% of all citizen demand and the
highest-severity category in the corpus, and it first appears at rank 20.

**UPDATE 2026-08-21, after the real cost data landed — this partly REVERSES the diagnosis, and
the decision is open again.** Ranvir approved option 2 (cost leaves the score). Then the real
MPLADS cost table was computed and it undercuts the reason given for it:

```
  work class      n        median      p25       p75      (national, 60,350 works)
  road        14,344      500,000  300,000   700,000
  building    16,585      500,000  285,000   800,000
  drain        1,202      499,000  300,000   500,000
  street_light 4,616      200,000  100,000   492,000
```

1. **The Pune cost spread was invented and exaggerated.** That config claimed 3.75x between
   drainage and street lighting; the real national ratio is **2.5x** — and the delivery
   multiplier is *exactly* 2.5x. On real data a FUNDED BUT UNDELIVERED drainage project
   **ties** an ordinary street light and need/persistence break the tie. That is defensible
   behaviour, not broken behaviour. The bug was our placeholder data, not spec §4.
2. **In Nalgonda the costs are flat** — every class sits at ~₹4 L, because MPLADS funds works
   in near-uniform increments. Dividing by a constant reorders nothing, so **option 2 and the
   spec formula produce an identical ranking on the demo constituency.** The deviation would
   buy nothing here.
3. **Real costs vary widely WITHIN a class** (road ₹300 k–₹700 k at the quartiles). That is the
   actual fix: per-project costs make `÷ cost` carry real signal instead of acting as a
   category label. It is option 4 below, and it is now cheap, because we have the real numbers.

**Recommendation is now: do NOT take the deviation.** Keep spec §4 intact, cost recommendations
from real per-work MPLADS figures, show cost transparently in the UI. Same demo list, zero spec
departure, and a better interview answer: *"the cost term looked broken, we traced it to our own
placeholder data, and fixed the data rather than the spec."*

**STATUS: awaiting Ranvir.** The earlier approval for option 2 stands on the record but its
justification has weakened. Nothing has been implemented either way — S8 is not built yet, so
there is no cost to leaving this open a little longer.

---

*(Original write-up below, kept because the reasoning trail matters.)*

**This changes the recommended fix.** Relabelling the column "value per crore" no longer
covers it: the objection is not that the number is misnamed, it is that a judge scrolling the
list sees six street-lighting rows before anything else and concludes the system cannot tell
flooding from a lamp post. Options, cheapest first:

1. **Rank within category, present as per-category lists.** No formula change, spec-compliant,
   and arguably more useful — a planner allocates a drainage budget and a lighting budget
   separately anyway. Cheapest honest fix.
2. **Report cost as a separate column and rank on `need x persistence x delivery`.** Departs
   from spec §4's `÷ estimated cost` → DEVIATIONS entry + your approval.
3. **Damp the cost term** (e.g. `÷ log(cost)`). Also a spec departure, and harder to defend
   than either of the above because the exponent is a taste parameter.

I have not implemented any of these — the formula is spec and S8's call. **This is the one
open decision that most affects whether the ranked list survives a judge reading it.**

Recommended: relabel the column **"value per crore"** so the cost-efficiency intent is explicit
in the UI rather than implicit in the maths. Cheapest, no formula change. Anything more needs
a DEVIATIONS entry.

---

## Risk watch (highest first)
1. **S2 may kill a layer.** MPLADS work-level fields confirmed to exist; the file opening for
   Pune is not confirmed. Confirmed already: MPLADS publishes **no coordinates**, which is why
   S5 exists.
2. **S9 imagery.** No Earth Engine. If dated before/after pairs cannot be found for real
   sanctioned works, the differentiator needs another evidence source. Decide at the **start**
   of Day 2. Fallback: citizen photos over time (S19).
3. **Hugging Face Spaces free tier** — not yet verified for 2026 (Docker support, sleep
   behaviour). Fallback is GitHub Pages with a static `recommendations.json`.

## Rules for maintaining this file
- Update at the end of every session. Compress old "done" entries once a side plan closes.
- Never mark an exit criterion done without naming the evidence (command, output, file path).
- This file + DEVIATIONS.md are the source of truth for "where are we" — not chat memory.
