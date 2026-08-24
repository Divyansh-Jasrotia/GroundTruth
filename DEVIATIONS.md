# DEVIATIONS — departures from the spec (docs/GroundTruth-Execution-Plan-v2.md)

Format per entry:
- **Date | SideplanID** — what changed, why, what it affects, approval status.

Entries:

- **2026-08-21 | S9** — **Earth Engine deferred to Horizon B (S16).** Spec §4/§5 name Google
  Earth Engine as the imagery source for delivery verification. EE registration takes days and
  the prototype is due 24 Aug. Horizon A uses hand-curated dated before/after imagery pairs
  behind an `ImageryProvider` interface; `EarthEngineProvider` drops in as a config line in
  September. Gemini vision still does the actual change detection, so the AI work is unchanged.
  Affects: S9 imagery sourcing only. Status: **approved** (Ranvir, this session).

- **2026-08-21 | S4** — **Separate Speech-to-Text dropped.** Spec §4 specifies a Speech-to-Text
  stage feeding extraction. Gemini multimodal accepts audio directly: one model call instead of
  two, no lossy intermediate transcript, and the language tag falls out of the same call.
  Translation API is retained for normalisation only. Affects: intake→extraction interface.
  Status: **approved** (Ranvir, this session).

- **2026-08-21 | S5** — **New stage added: works geocoding.** Not in the spec. MPLADS publishes
  work name, work number, district, agency, sanctioned amount and work status — but NO
  coordinates. Location exists only as free text inside the work name. Without parsing and
  geocoding it, S9 cannot match sanctioned works to demand clusters at all, so the entire
  delivery-evidence differentiator is impossible. Adds a sixth Gemini job (helps spec §3's
  AI/Technical Execution block). Affects: new stage between fusion and verification.
  Status: **approved** (Ranvir, this session).

- **2026-08-21 | S8** — **Vertex AI deferred to Horizon B (S17).** Spec §4 puts ranking on a
  Vertex AI endpoint. Spec §8 Phase 1 itself calls for a deterministic ranking function first
  so there is always a working end-to-end path; Horizon A ships only that. Affects: ranking
  implementation, not its interface. Status: **approved** (Ranvir, this session).

---

## No-billing prototype pivot (2026-08-21)

Scope decision by Ranvir: build the prototype using only services that need no billing
account or payment method. Approved this session. Each substitution below is honest about
what it replaces, and none of them change the product's claim.

- **2026-08-21 | S7** — **DuckDB replaces BigQuery.** Spec section 4 puts the fusion join on
  BigQuery. BigQuery needs a billing-enabled GCP project. The join is written as portable SQL
  and run on DuckDB over local files. At one district's volume the engine is irrelevant.
  September migration is a connection change, not a rewrite. Affects: S7 only.

- **2026-08-21 | S11** — **Hugging Face Spaces replaces Cloud Run.** Spec section 8 names
  Cloud Run. Cloud Run needs billing. HF Spaces runs the same Docker container free, gives a
  public HTTPS URL, and holds GEMINI_API_KEY in its own Secrets store. Affects: deploy target.

- **2026-08-21 | S10** — **Leaflet + OpenStreetMap replaces Maps Platform.** Maps JavaScript
  API needs billing. Leaflet with OSM tiles needs no key and no card. Affects: console map only.

- **2026-08-21 | S5** — **Nominatim replaces Maps Geocoding API.** Maps Geocoding needs
  billing. Nominatim is free and keyless. Gemini still does the hard part - parsing the MPLADS
  free-text work name into a structured location - so the AI contribution is unchanged.
  Constraint: roughly 1 request/second and a real User-Agent, so results are cached to disk and
  the geocode runs once. Affects: S5 only.

- **2026-08-21 | S9** — **Imagery stays curated.** Already logged above; the no-billing pivot
  does not change it. Earth Engine remains deferred to S16.

- **2026-08-21 | architecture** — **Cached pipeline plus one live endpoint.** The deployed app
  serves pre-computed recommendations rather than running Gemini per request: the free tier has
  rate limits, cold Spaces are slow, and a ranked list that can fail in front of a judge is not
  worth the realism. One live endpoint (POST /api/extract) runs real Gemini on a message typed
  during the demo. Affects: S11 API design. This also mirrors how the system would genuinely
  run in production - batch analysis, live intake.

- **2026-08-21 | S12** — **WhatsApp downgraded to a stretch.** It needs no billing, but it does
  need a Meta developer app, and it is the first thing cut if S8 or S9 slip. The HF Space URL
  serves as the webhook if it is built. Affects: schedule, not architecture.

- **2026-08-21 | S6** — **The semantic clustering pass ships DISABLED.** `config.py`'s
  STAGE_ORDER describes the cluster stage as "geospatial + semantic", and the semantic pass is
  implemented (binary bag-of-words cosine over the normalised English text). It is off by
  default because it was measured and it loses. `scripts/eval_clustering.py` sweeps the
  threshold across three scenarios: no value both recovers two distinct problems reported from
  one coordinate AND leaves clean geometry intact. The best trade (tau 0.30) buys +0.747 ARI on
  the co-located case and costs -0.344 on clean sites and -0.341 on noisy ones. The S6 NOT-list
  forbids reaching for deep embeddings before a cheap measure has been shown to fall short;
  this is that demonstration, so sentence embeddings become a justified Horizon B item rather
  than a guess. Flipping `cluster.semantic_split_threshold` in a district config re-enables it.
  Affects: S6 only, no interface change. Status: internal implementation choice, logged.

---

## Decisions taken 2026-08-21 (approved by Ranvir this session)

- **2026-08-21 | S8** — **Cost leaves the score and becomes its own column.** Spec §4 defines
  `score = (need x persistence x delivery_multiplier) / estimated_cost`. Running the real
  72-cluster list showed the ranking is *perfectly stratified by category unit cost*: street
  lighting ranks 1-6, sanitation from 7, drainage not until 20, health at 44. Root cause:
  `estimated_cost` is a per-CATEGORY constant from the district config, so dividing by it is
  arithmetically identical to sorting by category — it measures nothing about an individual
  project. Consequence: the delivery multiplier caps at 2.5x while drainage costs 3.75x street
  lighting, so a FUNDED BUT UNDELIVERED drainage project — the product's entire thesis —
  cannot outrank an ordinary street light. S8 will rank on `need x persistence x delivery` and
  present cost as a separate column plus a cost-efficiency figure. Affects: the score formula,
  which is spec. Status: **approved** (Ranvir, this session). Horizon B fix is real per-project
  cost estimates derived from MPLADS actuals, which would make `/ cost` meaningful again.

- **2026-08-21 | S2.6** — **Demo district: NALGONDA parliamentary constituency, Telangana.**
  Chosen FROM the data as spec §5 / S2.6 require, not before it. Every constituency in the
  60,359-row ODbL MPLADS dump was scored on what the differentiator actually needs: works that
  are (a) claimed Completed, (b) a visually verifiable class per `workclass.py`, and (c) carry
  a real place name that can be geocoded. Nalgonda wins on all three at once — 50 such works
  against 22 for the runner-up — with 288 works totalling Rs 11.41 cr, 89% of them visually
  verifiable, and 230 of them roads, which is the single best class for satellite change
  detection. Replaces Pune, which had 38 real rows and was running on SAMPLE data.
  Cost of the choice: Telugu is not in the phrase bank and must be written. That extends an
  existing logged honesty debt (no language has had native-speaker review) rather than creating
  a new class of one, and switching districts later is a config change by construction.

- **2026-08-21 | S5** — **CORRECTION to the S5 premise recorded above.** The earlier S5 entry
  says "Location exists only as free text inside the work name". Reading the real dump shows
  that is wrong. MPLADS work names are CATEGORY BOILERPLATE — e.g.
  `"WS/MP771/2023-2024/61012 - Construction of roads, link roads, pathways or any other road
  with or without drainage system"` — identical across hundreds of works and containing no
  location at all. The location lives in separate structured columns (CITY / WARD / BLOCK /
  VILLAGE), which are populated for 167 of Nalgonda's 288 works.
  S5's exit criteria are unaffected and its AI job survives, but the job changes shape: Gemini
  no longer parses a location out of prose, it normalises and disambiguates structured
  fragments into a geocodable query (transliteration variants like "Anantha Giri" vs
  "Ananthagiri", village-vs-mandal ambiguity, ward numbers that are not places). Nominatim
  still does the lookup.
  This also disqualified the Bihar candidates on the spot: PATNA SAHIB and PURNEA carry place
  names that are bare NUMBERS ("56", "34", "02"), which cannot be geocoded at all. Had the
  district been picked on work counts rather than from the data, S9 would have had nothing to
  point a satellite at. Status: logged; exit criteria unchanged, so not blocking.

- **2026-08-21 | S8 — the cost deviation is WITHDRAWN.** The entry above ("Cost leaves the
  score") was approved, then the real MPLADS cost table was computed and its justification
  collapsed. National medians: road ₹500 k, building ₹500 k, drain ₹499 k, street light
  ₹200 k — a 2.5x spread, not the 3.75x Pune's INVENTED table implied, and exactly equal to the
  delivery multiplier, so on real data an undelivered drainage project ties an ordinary street
  light and need/persistence break the tie. In Nalgonda the costs are flat (~₹4 L for every
  class), so `÷ cost` divides by a near-constant and produces the SAME ranking as removing it.
  The cost-domination bug was our placeholder data, not spec §4. **Spec §4 stands unchanged;
  no deviation is taken.** Costs come from real per-work MPLADS figures instead. Decision taken
  by Claude under Ranvir's standing instruction to "take decisions best for the demo"; it needs
  no approval precisely because it removes a spec departure rather than adding one.

- **2026-08-21 | S2/S7/S9 — unsanctioned proposals are not sanctions.** Not a spec departure,
  a correctness fix the real data forced. 235 of Nalgonda's 288 register rows have status
  `Unsanctioned` — proposals an MP recommended that were never funded. The pipeline was
  treating them as prior sanctions and issuing delivery verdicts about them, which would have
  put "claimed Completed → assessed not delivered" next to works where no money was ever
  committed. That is an accusation about spending that never happened. `was_actually_sanctioned`
  in contracts.py now gates this, and the verify stub offers no verdict at all about an
  unsanctioned work. Effect on the demo: FUNDED BUT UNDELIVERED went from 66 of 66 clusters
  (meaningless) to 10 of 66.

- **2026-08-21 | S7/S8 — a road sanction is not evidence a drainage complaint was funded.**
  Also forced by real data: ward-only linking gave one cluster 64 "prior sanctions", all of
  them road works, for a drainage demand. Two views are now distinguished. `related_work_ids`
  stays ward-wide and feeds the why-panel's transparency view of everything the ward received.
  The delivery VERDICT aggregates only over works that could have answered that specific
  demand, via `workclass.satisfied_categories`, which reads the work NAME rather than the work
  CLASS - the class answers "what is visible from above", and for a compound work like
  "storm water drain and approach road" (classed `road`) the two answers differ.

- **2026-08-21 | S9 — the resolution ceiling, and a new honesty guard.** Not a departure from
  the spec, a measured limit the spec does not anticipate. Spec §11 forbids claiming to detect
  drains and culverts because they are the wrong KIND of thing to see from above. Building S9
  surfaced a second, independent limit: a work can be of a visible class and still be too
  SMALL to see. A village road is 3.5 m wide; in free Sentinel-2 imagery at 10 m/pixel that is
  0.35 of one pixel.
  `detectability.py` now computes this and `verify` refuses on it. The census for the demo
  constituency: of 283 works, 53 were actually sanctioned, 52 are a visually verifiable class,
  and **0 are large enough to resolve in any FREE dated imagery**. The median candidate needs
  1.2 m/pixel; the best free dated source is 10 m/pixel — about 9x too coarse. At sub-metre
  resolution all 52 become checkable.
  This is a property of MPLADS, which funds small works nationwide — across the whole national
  dump there are 617 completed visually-verifiable works, median sanction ₹5 lakh, only 17
  above ₹20 lakh. **No district switch fixes it**, so Nalgonda stands.
  The guard is robust in a way worth stating: for a linear work, visibility is decided by
  WIDTH, and money buys LENGTH. A ₹50 lakh road is exactly as invisible at 10 m as a ₹4 lakh
  one, so the verdict survives any error in the cost assumptions it uses.
  **Consequence for the pitch:** the differentiator needs sub-metre before/after pairs, curated
  by hand for the few sites shown. `data/imagery/README.md` documents that step in full rather
  than hiding it, which the S9 NOT-list requires. Until pairs exist, `verify` stays on its stub
  and every run says NOTHING was verified against imagery.

- **2026-08-21 | S10** — **The console is one self-contained HTML file, not React + Vite.**
  BUILD-PLAN's architecture notes name React + Vite + Leaflet. Leaflet stays; React and the
  build step go. Three reasons, in order of weight:
  1. **Nothing to break in front of a judge.** A build step is a thing that can fail on a cold
     Hugging Face Space, on a different Node version, or at 2 a.m. before a deadline. The
     console is now a file a browser opens.
  2. **The S10 NOT-list forbids exactly what React would buy here** — "no visual polish, no
     branding, no fourth view, no mobile layout". The three views in spec §7 are a list, a map
     and a detail panel. That is not a state-management problem.
  3. **It is verifiable in this environment.** A Vite build plus a Playwright smoke test could
     not be run and checked honestly here; a static file's DOM can be.
  Affects: S10 implementation and the S11 container, which no longer needs Node at all.
  Status: internal implementation choice, logged. Reversible - the data contract is
  `data/out/recommendations.json`, so a React front end can be dropped in later against the
  same file without touching the pipeline.

- **2026-08-21 | S14** — **`scripts/dpg_check.py` checks the DPG standard by inspection, not
  by checklist.** Indicator 7 (privacy) runs the real pipeline, serialises the actual public
  payload and hunts for phone-shaped digit runs, identity keys, and any location finer than
  ward. Two real defects were found the first time it ran: the README claimed no SDG relevance
  at all (indicator 1), and the fraud-framing check produced a false positive on the README's
  own disclaimer - which would have trained everyone to ignore the output, so the check was
  narrowed to unnegated claims. A check that cries wolf is worse than no check.

- **2026-08-23 | S9** — **First real imagery verdicts, and three things they forced.**
  Four Google Earth Pro before/after pairs (0.7 m/px, same frame, bracketing the sanction)
  went through the real verify stage. Gemini returned: Nereducherla road 61012
  `not_visible_persists` (0.85), Mothey road 56892 `delivered_persists` (0.85), Kodad 56499
  and Mattampally 35738 `unknown`. Ranvir asked Claude to label the pairs; every label is
  `unclear`, and the manifest's `truth_provenance` says who labelled and why it is not ground
  truth.
  1. **`truth` gains a third value, `unclear`.** A labeller who looked and could not decide
     must be able to say so; the alternative is a forced built/not_built that becomes a fake
     accuracy number. Only built/not_built are scored. `imagery.py`, `check_imagery.py`,
     `eval_verification.py`.
  2. **`eval_verification.py` scoring bug.** It compared "verdict is DELIVERED" with "label is
     built", so every UNKNOWN counted as a correct not_built. A verifier that refused every
     pair would have scored 100% against a labeller who saw nothing. Now only decided verdicts
     are scored and refusals are reported beside the number, never inside it. Test pins it.
  3. **`satisfied_categories()` ignores "with or without ...".** 62 of Nalgonda's 289 works are
     named "...or any other road with or without drainage system" - scheme template text. The
     `drain` keyword inside it made those works count as drainage AND sanitation sanctions, so
     one road's imagery verdict flagged Nereducherla drainage (#1) and sanitation (#3) as
     FUNDED BUT UNDELIVERED. After the fix the flag lands on the road cluster only. This
     changes what fuse/rank count as a prior sanction for a category - internal logic, not a
     contract - and the S1 compound-work case ("storm water drain and approach road") still
     counts for both.
  Also: when the before-image predates the sanction by more than 12 months and the verdict is
  `built`, the evidence now says so ("57 months older than the sanction: anything built in
  that window would look like delivery") - Mothey's 2019 before-image is the reason.
  Affects: ranked output (3 flags -> 1), console banner (now states 4/283 assessed, by what,
  and the label review), DEMO-SCRIPT beats 3/5/7. Spec §4 formula untouched.
  Status: internal implementation choices, logged. The AI-labelled truth is a deliberate
  compromise at Ranvir's request; a human review of the four pairs replaces it in one edit.
