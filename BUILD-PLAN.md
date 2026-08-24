# BUILD-PLAN — GroundTruth

Maps to `docs/GroundTruth-Execution-Plan-v2.md` (the spec). Side plans are independent: each
swaps exactly ONE stub in the Spine for a real implementation. The Spine always runs — an
unbuilt or failed side plan falls back to its stub.

A side plan is DONE only when its **Test** and its **Demo** have been RUN and their real output
pasted into `PROGRESS.md`. Each has a NOT-list; doing those things is drift.

**Horizon A** = prototype, due 24 Aug. A layer is done when its video beat (spec §9) can be shot
HONESTLY — not when it is complete. That rule is what makes 3 days survivable solo.
**Horizon B** = 11–30 Sept build window, if shortlisted. Fresh public repo (Rule 02).

---

## S0 — Access & environment · BLOCKING · 1.0 h
Goal: every credential in hand. Approval latency is the only thing money cannot fix.

Tasks: S0.1 GCP project + billing + enable APIs · S0.2 Gemini API key into `.env` · S0.3 Maps
browser key (referrer-restricted) + server key (Geocoding/Static) · S0.4 gcloud CLI + ADC login
· S0.5 **Earth Engine registration — start TODAY, needed for S16 in Sept, will not arrive for
Horizon A** · S0.6 Meta developer app + WhatsApp test number + self as verified recipient.

Exit criteria:
- [ ] `python scripts/check_access.py` prints PASS for every service in use
- [ ] `.env` exists, is gitignored, and `git status` shows it untracked
- [ ] Earth Engine registration submitted

NOT in S0: writing any pipeline code, loading any data, optimising cost.

---

## S1 — Contracts, repo, stubs · BLOCKING · 1.5 h
Goal: make every other side plan un-blockable. The leverage of the whole build sits here.

Tasks: S1.1 typed contracts + JSON Schema export · S1.2 district config loader · S1.3 a stub per
stage returning schema-valid fixtures · S1.4 the Spine CLI · S1.5 contract tests + the ranking
property tests (the thesis, encoded before the ranker exists).

Exit criteria:
- [ ] `python -m groundtruth.run --district configs/demo.yaml --stub` prints a ranked list in <5s
- [ ] `pytest` green, including the funded-but-undelivered property test
- [ ] Every stub output validates against its contract

NOT in S1: any real API call, any real data, any UI, any cloud service.

---

## S2 — Data truth · BLOCKING · 2.5 h · do before architecting anything
Goal: spec §5 half-day, compressed. Find out what actually downloads before building on it.

Tasks: S2.1 MPLADS works (data.gov.in / MoSPI eSAKSHI / dataful.in) · S2.2 Census/SECC ·
S2.3 NITI district indices / NFHS factsheets · S2.4 IMD rainfall · S2.5 load to BigQuery ·
S2.6 pick the demo district FROM the data, not before it.

Exit criteria:
- [ ] `DATA-REPORT.md` — one verdict per dataset: `OK / DEGRADED / DEAD` + named fallback
- [ ] `python scripts/verify_datasets.py` asserts row counts, non-null district, granularity,
      and date coverage spanning the sanction dates S9 needs
- [ ] Demo district chosen and written into `configs/`

NOT in S2: modelling, cleaning beyond what the assertions need, any dataset not in spec §5.

---

## S3 — Synthetic demand corpus · 2.0 h · [stub: intake]
Goal: a realistic multilingual demand corpus, grounded in published grievance distributions.

Exit criteria:
- [ ] 5,000 records generated; sample printed in 4+ languages with English glosses
- [ ] Distribution assertions pass: category mix vs published source, language mix vs census
      language profile, geographic spread proportional to ward population
- [ ] Every record carries `is_sample_data=True` and surfaces as sample data downstream

NOT in S3: inventing statistics, hiding the synthetic origin anywhere (spec §11).

---

## S4 — Gemini extraction · 3.0 h · AI job 1 · [stub: extract]
Goal: free text / voice note / photo to a typed `DemandRecord`.

Exit criteria:
- [ ] Golden set of ~40 hand-labelled inputs across 4+ languages
- [ ] 100% schema-valid output; field accuracy above a threshold WRITTEN DOWN BEFORE running
- [ ] Demo: Marathi voice note in, structured record on screen (video beat 0:25–1:10, unedited)

NOT in S4: a separate STT call (see DEVIATIONS), fine-tuning, batching optimisation.

---

## S5 — Works geocoding · 2.0 h · AI job 2 · [stub: works_geo]
Goal: MPLADS free-text work names to structured location to coordinates. Without this, S9 is
impossible — MPLADS publishes no latitude or longitude.

Exit criteria:
- [ ] 30-work sample hand-verified against the district map; precision above a stated floor
- [ ] Every below-confidence record marked `location_uncertain` and EXCLUDED from S9, not guessed
- [ ] Demo: table of raw work name to parsed structure to map pin

NOT in S5: guessing at low confidence, scraping any login-walled portal.

---

## S6 — Clustering · 2.0 h · [stub: cluster]
Exit criteria:
- [ ] Synthetic clusters with known ground truth recovered above a stated ARI floor
- [ ] Demo: cluster map for the demo district

NOT in S6: tuning for beauty, deep embeddings if a cheap one clears the floor.

---

## S7 — Fusion · 2.0 h · [stub: fuse]
Goal: the BigQuery join in spec §4 — clusters x Census/SECC x infra indices x MPLADS sanctions.

Exit criteria:
- [ ] Join cardinality asserted; **no row explosion** (the silent failure that inflates
      every number downstream)
- [ ] Demo: one query returning a cluster with population, deprivation, and past sanctions

NOT in S7: a warehouse design, partitioning optimisation, more than one district.

---

## S8 — Ranking + why-panel · 3.0 h · **NEVER CUT** (spec §8) · [stub: rank]
Goal: deterministic ranking plus the evidence chain that IS the product's credibility (spec §4).

Exit criteria:
- [ ] Property tests green: funded-undelivered outranks no-prior-sanction at equal need;
      monotonic in population and severity; **every** recommendation traces to 1+ citizen record
- [ ] Demo: ranked list + full `WhyPanel` payload for #1

NOT in S8: ML, Vertex, weight-tuning to make the demo look good.

---

## S9 — Delivery evidence · 4.0 h · **NEVER CUT** · THE DIFFERENTIATOR · [stub: verify]
Goal: the spec §8 exit test — one real, defensible example where the ranking CHANGES because of
delivery evidence. This single example is the entire pitch.

Exit criteria:
- [ ] `ImageryProvider` interface with `CuratedPairs` (now) and `EarthEngineProvider` (S16);
      swapping is a config line
- [ ] Labelled set of known-built vs known-not-built sites; `delivery_status` correct on each
- [ ] The ranking demonstrably changes for the flagged cluster
- [ ] Work classes it works for are STATED; drains and culverts explicitly excluded (spec §11)

NOT in S9: claiming coverage for invisible work classes, cherry-picking a site that only works
by luck, hiding the manual imagery step.

---

## S10 — Console · 5.0 h
Goal: the three views in spec §7. Map, ranked list, why-this-ranked panel. Budget slider LAST.

Exit criteria:
- [ ] Playwright smoke: load, click #1, why-panel renders citizen evidence
- [ ] Demo: click-through (video beat 2:40–3:20)

NOT in S10: visual polish, branding, a fourth view, mobile layout.

---

## S11 — Deploy · 2.0 h
Goal: one Cloud Run service — FastAPI serving the API and the built React static files.
`gcloud run deploy --source .` uses Cloud Buildpacks, so no local Docker is needed.

Exit criteria:
- [ ] `curl <url>/api/recommendations` returns 200 and a ranked list
- [ ] Public URL recorded in PROGRESS.md

NOT in S11: custom domain, CI/CD, autoscaling config, multi-region.

---

## S12 — WhatsApp intake · 3.0 h · cut 3rd · [stub: intake, live]
Exit criteria:
- [ ] Signed-webhook replay test passes
- [ ] Demo: a message to the test number appears on the map; ack returns in the sender's language

NOT in S12: business verification, template messages, IVR (that is S18, Horizon B).

---

## S13 — Second district · 1.5 h · cut 2nd
Exit criteria:
- [ ] Pipeline runs on the second config AND `git diff --stat src/` is EMPTY — this turns the
      spec §3 "config change only" claim into something mechanically proven rather than asserted

NOT in S13: a third district, per-district special-casing anywhere in src/.

---

## S14 — DPG package · 2.0 h · cut 4th
Exit criteria:
- [ ] `python scripts/dpg_check.py` green on the spec §6 checklist
- [ ] Privacy test: no raw phone number or personal identifier in ANY public endpoint response
- [ ] Apache 2.0 LICENSE, published schema, OpenAPI docs, redeploy-grade README

NOT in S14: a governance doc, a roadmap, a code of conduct.

---

## S15 — Submission package · 4.0 h · reserve it, do not compress it
Goal: the spec §9 video, the spec §10 deck, description, public repo.

Exit criteria:
- [ ] Every video beat maps to a demo command that ALREADY EXISTS. A beat with no demo behind
      it is a lie — cut the beat, not the honesty.
- [ ] The last instruction in spec §12 done: the Constituency Development Planning block pulled
      VERBATIM from the event page and checked line by line against spec §2
- [ ] Submitted before the deadline

NOT in S15: stock footage, documentary narration, invented impact numbers (spec §9).

---

## Horizon B — outline only (detail after shortlisting)
S16 Earth Engine provider · S17 Vertex AI scoring model · S18 IVR path ·
S19 Citizen photo corroboration · real second district · pilot-readiness docs.

## Cut order (spec §8, extended)
IVR (S18) → second district (S13) → photo corroboration (S19) → budget slider (S10) →
clustering sophistication (S6) → fusion breadth (S7) → WhatsApp (S12).

**Never cut: the S8 why-panel, the S9 verification example.**

## Three-day schedule
| Day | Side plans | End-of-day proof |
|---|---|---|
| Day 1 | S0, S1, S2, S3, S4 | Spine runs on stubs; real data loaded; Gemini extracts a Marathi voice note |
| Day 2 | S5, S6, S7, S8, S9 | **The ranked list changes because of delivery evidence** — the pitch exists |
| Day 3 | S12, S10, S11, S14, S15 | Deployed link, video, deck submitted |

**Hard cut line: end of Day 2.** If S8 and S9 are not both green by then, cut S12 and S13
entirely and spend Day 3 on console, deploy, and submission. A prototype with a working
differentiator and no WhatsApp beats a prototype with WhatsApp and no differentiator — the
"civic dashboard collapse" in spec §11 is what actually kills entries in this track.
