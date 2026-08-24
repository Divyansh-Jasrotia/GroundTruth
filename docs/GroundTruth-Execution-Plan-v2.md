# GroundTruth v2 — Execution Plan
### Build with AI: Code for Communities (Second Edition) · Track: Constituency Development Planning

---

## 0. What changed from v1, and why

v1 built a **works-verification** product: citizen photos + satellite + Gemini vision, checked against claimed completions of MPLADS/civic works.

That product answers one sentence of the problem statement ("no way to measure the impact of large-scale digital public infrastructure initiatives") and misses the Challenge paragraph, which is what problem-solution fit is scored against. The Challenge asks for a **demand aggregation and prioritisation platform**, not an audit tool.

**v2 keeps the verification engine but demotes it from product to layer.** The spine now matches the six things the PS actually asks for. Verification becomes (a) an input to the ranking and (b) the answer to their impact-measurement gap.

Why this is better, not just compliant:
- The Challenge paragraph as written is the *exact* shape that won every podium spot in Edition 1 (multilingual intake → classify → dashboard). Hundreds of teams will rebuild it. Matching the spine gets you scored; the delivery-evidence layer is what separates you inside that crowd.
- It removes a political liability. v1 said "your completion records may be false" to a track whose problem statements come from government. v2 says "stop funding the same problem twice." Same data, same engine, opposite posture.

**Also corrected in v2:** all cross-border/Brazil framing is removed from the build. The scored criterion is *Depth & Reach Across India* (20%). BRICS appears only in Rule 04 as a design consideration — it earns one slide, not one line of code.

---

## 1. The idea, in plain language

Right now a citizen complaint and a government spending decision live in two different worlds. Complaints get closed one at a time. Budgets get set from someone's list. Nothing connects them.

GroundTruth connects them, and adds one thing nobody else has: **memory of what was already built.**

A citizen sends a voice note in Marathi to a WhatsApp number: "no drainage on our street, floods every monsoon." Thousands of messages like this arrive across languages and channels. GroundTruth turns them into structured demand, groups them by place and problem, weighs each cluster against who lives there and what infrastructure they already have, and hands the policymaker a ranked list of projects worth funding.

Then the part that makes it different. Before recommending a new drain for that ward, it checks: *has a drain already been sanctioned here?* If three were funded and satellite imagery still shows standing water every monsoon, that ward doesn't drop down the list for being "already covered" — it rises, flagged **funded but undelivered**. Which is a completely different instruction to a policymaker than "build a drain."

One line: **a platform that turns citizen voices into a funded project list, and refuses to recommend building something that was already paid for and never delivered.**

---

## 2. Ask-by-ask fit against the problem statement

| PS asks for | v2 delivers | Where it lives |
|---|---|---|
| Multilingual platform, voice + text + messaging apps | WhatsApp + IVR + web; Speech-to-Text and Translation across Indian languages | Intake layer |
| Aggregate citizen development requests | Gemini structures free-form input into a typed demand schema | Extraction layer |
| Analyse large datasets combining feedback with demographic data, infrastructure indices, public investment plans | BigQuery join: demand clusters × Census/SECC × district infra indicators × MPLADS sanction & expenditure | Fusion layer |
| Surface demand hotspots | Geospatial clustering, mapped by ward/block | Hotspot layer |
| Recommend high-priority development projects to policymakers | Explainable ranking with costed project recommendations | Ranking layer |
| Designed as a Digital Public Good | Open licence, open API, open schema, privacy-by-design, documented | Cross-cutting |
| (Problem para) No way to measure impact of DPI initiatives | Delivery-evidence engine — satellite + citizen photos vs sanctioned works | Verification layer |

Seven for seven. That is the point of the rewrite.

---

## 3. Rubric map — where each block is earned

**AI/Technical Execution (25%) — the biggest single block.** Google AI must be doing real work, not captioning.
- Gemini multimodal: unstructured voice/text/photo → typed demand records with location, category, severity, and evidence.
- Vertex AI: demand-density model and the priority scoring model, served as an endpoint.
- Gemini vision + Earth Engine: change detection on sanctioned work sites — did the thing get built, is the problem still visible.
- Gemini for the natural-language justification attached to every recommendation.
- Speech-to-Text + Translation for the multilingual layer.
Five distinct AI jobs, each load-bearing. If any could be removed without breaking the product, cut it from the pitch too.

**Problem-Solution Fit (20%).** Section 2 table goes on a slide, near-verbatim against their wording. Judges with a rubric want to tick boxes; make ticking easy.

**Depth & Reach Across India (20%).** Nothing in the system is district-specific. Every dataset used is national. Demonstrate the same pipeline running on two structurally different districts — one urban, one rural, different languages — from the same codebase with a config change. Say the number: works across 700+ districts and 22 scheduled languages on data that already exists nationally.

**Deployability & Scalability (20%).** "Could this be piloted within a ministry in weeks?" Answer it directly: no new hardware, no new citizen app to install, no new government system to procure. WhatsApp is already installed. The data is already published. The output is a ranked list that plugs into an existing budgeting process. Serverless on Cloud Run — cost scales with usage, not with district count.

**Impact Potential (15%).** Argue it with arithmetic, not adjectives: MPLADS is ₹5 crore per MP per year across 543 Lok Sabha constituencies, plus state and municipal capital budgets. Even a small shift in allocation accuracy is a large absolute number. Be explicit that this is a modelled estimate, not a measured result — judges reward honesty and punish invented impact numbers.

---

## 4. Architecture

```
INTAKE          WhatsApp Cloud API · IVR (Speech-to-Text) · Web form · Photo upload
                        ↓
EXTRACTION      Gemini multimodal → typed demand record
                {location, category, severity, evidence_type, language, timestamp}
                Translation API normalises to a common working language
                        ↓
CLUSTERING      Geospatial + semantic clustering → demand clusters per ward/block
                        ↓
FUSION          BigQuery join with:
                · Census / SECC demographics (population, deprivation)
                · District infrastructure indicators
                · MPLADS sanctions + expenditure records
                · Existing scheme coverage
                        ↓
VERIFICATION    For every sanctioned work near a cluster:
                · Earth Engine imagery before/after sanction date
                · Gemini vision change detection
                · Citizen photo corroboration
                → delivery_status: delivered / not_visible / problem_persists
                        ↓
RANKING         Vertex AI scoring:
                need (population × severity × deprivation)
                × persistence (is this a repeat demand)
                × delivery_gap (funded but undelivered → boost, not suppress)
                ÷ estimated cost
                → ranked, costed project list
                        ↓
OUTPUT          Policymaker console (map + ranked list + why-this-ranked panel)
                Open API + open data export (DPG compliance)
                Citizen acknowledgement back on WhatsApp in their language
```

**Design rule for the whole system:** every recommendation must be traceable to the citizen evidence that produced it. No black-box scores. The "why this ranked here" panel is not a nice-to-have — it is the product's credibility.

---

## 5. Named datasets

Do not write "we would integrate government data." Name them on the slide:

- **data.gov.in** — the general open data portal, and the MPLADS datasets
- **Census / SECC** — population, household deprivation indicators
- **District-level infrastructure and development indicators** (NITI Aayog district indices, NFHS district factsheets)
- **MPLADS portal** — sanctioned works, cost, implementing agency, claimed completion status
- **ISRO / Bhuvan** and **Google Earth Engine** — satellite imagery for delivery verification
- **IMD** — rainfall, for waterlogging and drainage demand context

Verify each one actually downloads before you architect around it. Budget a half-day for this and do it first — a dataset that turns out to be aggregated to state level breaks a whole layer.

---

## 6. Digital Public Good compliance

The PS says "designed as a Digital Public Good." That is a real standard with concrete criteria, not a mood. Almost no team will read this carefully, so it is cheap points.

Checklist to satisfy and state explicitly on a slide:
- [ ] Open licence on the repo (Apache 2.0 or MIT), stated in LICENSE
- [ ] Open, documented **demand schema** — so any state can publish or ingest demand data in the same format
- [ ] Public read API with documentation
- [ ] Open standards throughout; no proprietary lock-in in the data path
- [ ] Privacy by design: citizen identifiers hashed, location generalised to ward level in anything public, explicit consent language in the WhatsApp flow
- [ ] Documentation good enough that another team could deploy it for their state
- [ ] Do no harm: no individual-level data exposed in any public output

The schema is the strategic piece. A platform is one product; a schema other governments adopt is infrastructure. Say that out loud in the pitch.

---

## 7. UX — the screens that matter

**Citizen side (WhatsApp, the only interface most users see)**
1. Send voice note, text, or photo in any language.
2. Bot confirms in the same language what it understood — category, location — and asks for one correction if confidence is low.
3. Acknowledgement with a tracking reference.
4. Later: notification when a project covering their demand enters the recommended list, and when it is sanctioned.

Design constraint: no app install, no login, no form. If a citizen has to learn anything, the digital-divide problem the PS describes is unsolved.

**Policymaker side (web console — three views, not thirty)**
1. **Map view** — demand hotspots as heat, sized by cluster, coloured by category. Toggle: overlay sanctioned works. The visual moment is seeing hot zones sitting on top of already-funded works.
2. **Ranked list** — projects in priority order with estimated cost, population served, and a delivery-status badge. Filters by category and budget envelope.
3. **Why-this-ranked panel** — click any recommendation: the citizen evidence behind it (anonymised, with sample voice-note transcripts), the demographic weighting, the past sanctions, the satellite evidence, and the plain-language justification.

Plus one budget slider: "I have ₹X crore" → the list resolves to what fits, with what gets left out shown below the line. This is the interaction that makes a policymaker lean forward.

---

## 8. Build plan

**Phase 0 — Verify (half a day, do this first)**
Download every dataset in Section 5. Confirm granularity is district or finer. Kill or swap anything that isn't. Get WhatsApp Cloud API sandbox credentials and Google Cloud project set up.

**Phase 1 — Spine (data → recommendation, no UI)**
- Ingest one district's real MPLADS records + Census + infra indicators into BigQuery.
- Seed demand: synthesise a realistic corpus of multilingual citizen requests (clearly labelled as sample data — the rules explicitly permit sample data). Ground the categories and volumes in real published grievance distributions so it isn't fantasy.
- Gemini extraction → typed records → clustering.
- Ranking function v1 (deterministic, no ML) so you always have a working end-to-end path.
Exit test: run the pipeline, get a ranked list out, sanity-check the top five against local news for that district.

**Phase 2 — Intake (make it real)**
- WhatsApp Cloud API webhook → Cloud Functions → extraction pipeline.
- Speech-to-Text for voice notes; Translation for normalisation; reply in source language.
- IVR path if time allows; if not, say honestly in the pitch that it's the same pipeline behind a different front door.
Exit test: a judge can message the number live during the demo and see their input appear on the map.

**Phase 3 — Verification layer (the differentiator)**
- For sanctioned works in the demo district, pull Earth Engine imagery at sanction date and now.
- Gemini vision change detection → delivery_status.
- Wire delivery_gap into the ranking.
- Citizen photo corroboration path.
Exit test: at least one real, defensible example where the ranking changes because of delivery evidence. This one example is your whole pitch.

**Phase 4 — Console + polish**
- Map, ranked list, why-this-ranked panel, budget slider.
- Second district config to prove reach.
- Open API + docs + licence + schema publication.

**Phase 5 — Submission package**
Deployed link, repo, video, deck, description. Leave two full days for this. Every hackathon post-mortem says the same thing and every team ignores it.

**Stack:** Firebase auth + Firestore for real-time demand records · BigQuery for the analytical joins · Cloud Run for services · Cloud Functions for webhooks · Vertex AI endpoints for scoring · Gemini API for extraction, vision, and justification · Maps Platform for the console · Earth Engine for imagery. All on the recommended list — no explaining why you went off-platform.

**If time runs out, cut in this order:** IVR → second district → citizen photo corroboration → budget slider. Never cut: the why-this-ranked panel, or the verification example.

---

## 9. Demo video (3–5 min)

| Time | Beat |
|---|---|
| 0:00–0:25 | The gap, concretely: a real ward that has had drainage works sanctioned and still floods. Show the sanction record and the satellite image side by side. |
| 0:25–1:10 | Citizen intake, live. Voice note in a regional language → transcript → structured record → appears on the map. Do this on camera, unedited. |
| 1:10–1:50 | Scale: thousands of requests across languages become demand clusters. Map fills. Fusion with demographics and infra indices. |
| 1:50–2:40 | The differentiator. Overlay sanctioned works. Two clusters look equally hot; one has three funded works and a persistent problem. Show the ranking change and the flag. |
| 2:40–3:20 | Policymaker console: ranked list, budget slider, why-this-ranked panel opened on one recommendation showing the full evidence chain. |
| 3:20–3:50 | Reach: same codebase, second district, different language, config change only. |
| 3:50–4:20 | DPG: open schema, open API, licence on screen. Honest limitations slide. |

Rules for the video: no stock footage, no narrator voice pretending to be a documentary, no invented impact statistics. Show the working system. Judges have watched forty videos by the time they reach yours; the ones that survive show software working.

---

## 10. Pitch deck (10–12 slides)

1. The gap — complaints and budgets don't talk; money gets spent twice on undelivered work
2. What exists today and where it stops (grievance systems redress, they don't plan)
3. GroundTruth in one sentence + one diagram
4. Ask-by-ask fit against the problem statement (the Section 2 table)
5. Architecture — five AI jobs, named
6. The differentiator: delivery evidence changes the ranking (the worked example)
7. Data: named national datasets, all public
8. Reach across India — 700+ districts, 22 languages, one codebase, two-district proof
9. Deployability — no new app, no new hardware, no procurement; pilot path in weeks
10. Digital Public Good — schema, licence, API, privacy
11. Impact — modelled, with the assumptions stated
12. Limitations and what we'd need for a real pilot

Slide 12 is not weakness. Stating your own limitations before a judge finds them is the strongest credibility move available in a room full of overclaiming demos. One caveat: state limits, don't apologise.

---

## 11. Honest risks

- **Demand data is synthetic.** No open API gives real citizen grievance text at scale. Mitigation: label it plainly, ground the distribution in published grievance statistics, and make the *live* WhatsApp intake real so judges can test the actual pipeline themselves. Do not hide this; a judge who discovers it feels deceived, a judge who is told upfront respects it.
- **Satellite change detection is genuinely hard** for small works — a drain or a culvert may be below usable resolution. Pick demo works that are visible (roads, buildings, waterlogging extent). Do not claim it works for everything. Say which classes it works for.
- **"This is a civic dashboard" collapse.** Hundreds of entries will look adjacent. Defence: the delivery-evidence mechanism must appear within the first 45 seconds of the video and on slide 3, not slide 6.
- **The politics.** Frame every output as "prevent duplicate spending," never as "detect fraud." Same engine, and only one of those gets piloted.
- **Rule 02 — pre-existing projects are not eligible unless substantially extended.** Everything so far is design documents, so you are clean, but build the code inside the hackathon window and keep commit history public.

---

## 12. Logistics to check today

- **Registration closes 24 Aug 2026.** The page also shows a build-and-submit window of 11–30 September, which is internally inconsistent with a 24 August registration close. Register now regardless — registration is free and closing in days; clarify the submission date with the organisers afterwards.
- Event is Hybrid; shortlist is **top 20 teams**; finale October (the page describes it as in-person in one place and online in another — ask).
- Prize pool ₹10 lakh. Team size up to 4.
- The problem-statement block on the page rendered only the Clean Air challenge in the copy shared. Pull the Constituency Development Planning block verbatim from the page and check this plan's Section 2 wording against it line by line before writing the deck.
