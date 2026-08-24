# Demo script — every beat has a command behind it

S15's rule: *"Every video beat maps to a demo command that ALREADY EXISTS. A beat with no demo
behind it is a lie — cut the beat, not the honesty."*

So this file is written backwards from what runs today. Each beat lists the exact command, what
it actually prints, and — the column that matters — **what you must not say over it**.

Run `python scripts/export_console_data.py --district configs/nalgonda.yaml` once before
filming so the console has data. Everything else is cached and offline.

---

## Beat 1 · 0:00–0:30 — The problem

**Command:** none, this is the opening line.

> An MP gets ₹5 crore a year. The requests arrive as WhatsApp voice notes in Telugu, phone
> calls, and paper. The record of what was already built is a spreadsheet of 288 rows where
> every work is called "Construction of roads, link roads, pathways".

**Do not say:** any figure about how much MPLADS money is wasted nationally. We have not
measured that and the corpus is synthetic.

---

## Beat 2 · 0:30–1:10 — Citizen voices become structured demand

**Command:**
```bash
python -m groundtruth.run --district configs/nalgonda.yaml --top 3
```

**What appears:** 5,000 messages, `te:3613 en:905 hi:482`, 2,128 voice notes, all 5,000 placed
to a ward, 0 unresolved — from **15 live model calls**, because 5,000 messages contain 40
distinct texts and 515 distinct location strings.

**Say:** *"Deduplication and batching, not brute force — 5,000 messages for 15 calls."*

**Do not say:** "100% extraction accuracy." The corpus is synthetic and drawn from a phrase
bank where each phrasing maps cleanly to one category. The defensible claim is: *on a labelled
synthetic set across three languages, extraction was schema-valid 100% of the time and
recovered category, language and ward correctly.*

---

## Beat 3 · 1:10–1:50 — The differentiator, and its honest limit

**Command:**
```bash
python scripts/eval_verification.py --district configs/nalgonda.yaml
```

**What appears:**
```
283 works -> 53 actually sanctioned -> 52 of a visually verifiable class
-> 0 large enough to resolve in ANY free dated imagery
median candidate needs 1.2 m/pixel; best free dated source is 10 m/pixel

GATE 4: 4 curated pair(s) (Google Earth Pro, 0.7 m/px)
   61012  2021-08-07 -> 2025-02-14  label=unclear  model=not_visible_persists  conf=0.85
   56892  2019-03-06 -> 2025-02-16  label=unclear  model=delivered_persists    conf=0.85
   56499  2022-12-22 -> 2025-01-31  label=unclear  model=unknown               conf=0.40
   35738  2022-06-07 -> 2025-05-18  label=unclear  model=unknown               conf=0.50
vision_accuracy  --  NOT MEASURED   (4 reviewed: 0 built, 0 not built, 4 unclear)
```

**Say:** *"Before recommending a road, we check whether one was already paid for. Government
records say what was sanctioned; imagery says whether anything was built. A village road is
3.5 metres wide — in free 10-metre imagery that is a third of a pixel, so the system refuses
to judge 279 of 283 works and says why. For four works we hand-curated sub-metre imagery. On
one of them — Nereducherla, seven road sanctions worth ₹28 lakh, all claiming Completed — the
model sees the dirt lanes unchanged, and citizens are still asking. That ward moves to #1."*

**Then say the weak part yourself:** *"An independent review of the same four image pairs
could not decide on any of them. So the accuracy of that verdict is not measured, and the
screen says so. What we can claim is the pipeline: sanction record, dated imagery, continuing
demand, and a verdict you can open and argue with."*

**Do not say:** "satellite-verified", "proven undelivered", or any accuracy figure. Do not
say the Mothey road was "built under this sanction" — its before-image is from 2019, and the
evidence line says anything built in those four years would look like delivery.

---

## Beat 4 · 1:50–2:40 — Never guessing, in three places

**Command:**
```bash
python scripts/eval_geocoding.py --district configs/nalgonda.yaml
```

**What appears:** `coverage_located 82.3%`, `district_named 100%`, `near_own_mandal 95.8%`, and
`coverage_site_level 38.9%` against a **58% ceiling set by the register itself**.

**Say:** *"Only 58% of these works name a village at all. We reach 39%, which is two-thirds of
what the data permits. The other 42% get no coordinate — because a work placed at a mandal
centroid would send a satellite to a town centre and produce a confident verdict about a road
kilometres away."*

**Do not say:** that geocoding "works". Say the number and the ceiling.

---

## Beat 5 · 2:40–3:20 — The console

**Command:**
```bash
uvicorn app:app --port 8000     # then open http://localhost:8000
```

**Click-through:** the ranked list loads → click #1 (Nereducherla, road, flagged
`FUNDED BUT UNDELIVERED`) → the why-panel shows citizen messages in Telugu with English
glosses, the score formula with every term (delivery multiplier 2.5), and seven prior road
sanctions with real MPLADS work numbers claiming `Completed` — one assessed against imagery,
six marked `verdict withheld`.

**Say:** *"Every recommendation traces back to the citizens who asked for it. No black-box
score — the formula is on screen with each term filled in."*

**Point at the orange banner.** It says the demand is synthetic, that 4 of 283 works were
assessed against Google Earth Pro imagery by gemini-3.7-flash, that every other work is not
assessed, and that an independent review labelled all four pairs unclear. Saying it out loud
before a judge notices it is worth more than the beat.

---

## Beat 6 · 3:20–4:00 — Why it is a Digital Public Good

**Commands:**
```bash
python scripts/dpg_check.py --district configs/nalgonda.yaml
python scripts/prove_config_only.py
```

**What appears:** `19 pass, 0 warn, 0 fail`, including indicator 7 serialising 66
recommendations and finding no identifier and no location finer than ward. And the config-only
proof: every district runs on identical code, `git diff --stat src/` empty.

**Say:** *"Apache 2.0, published JSON Schema, ODbL data attributed separately. A second
constituency is a config file, and that is proven by running it, not asserted."*

---

## Beat 7 · 4:00–4:30 — What is not done

**Say plainly:**
- delivery verdicts exist for 4 of 283 works, from hand-curated imagery, and I reviewed
  the same four pairs myself and could not decide on any — accuracy is NOT MEASURED;
- that is desk review of screenshots, not a site visit, and the pin is a village centroid;
- citizen demand is synthetic and labelled everywhere it surfaces;
- ward populations are placeholders, though the coordinates are real.

A closing beat that lists the gaps reads as competence. It is also the only ending consistent
with a tool whose entire pitch is that it refuses to overclaim.

---

## Numbers you may quote, and the command that produces each

| Claim | Command |
|---|---|
| 5,000 messages → 15 live model calls, 0 unresolved wards | `python -m groundtruth.run --district configs/nalgonda.yaml` |
| 288 real MPLADS works, ₹11.41 cr, 51 completed | `python scripts/verify_datasets.py --district configs/nalgonda.yaml` |
| Clustering ARI 0.943 with 5% of records misplaced | `python scripts/eval_clustering.py` |
| 0 of 52 candidate works resolvable in free imagery | `python scripts/eval_verification.py` |
| 4 of 283 works assessed against 0.7 m imagery; 1 FUNDED BUT UNDELIVERED | `python scripts/eval_verification.py` |
| Fusion 66→66 rows, naive join would give 318 | `python scripts/eval_fusion.py` |
| 19/19 DPG checks | `python scripts/dpg_check.py` |
| 306 tests | `python -m pytest -q` |

## Numbers you may NOT quote

- Any accuracy figure as if measured on real citizen messages. It is synthetic.
- Any delivery-verdict accuracy. Four pairs, all labelled unclear on review: NOT MEASURED.
- "Verified by satellite" for anything. Four works were assessed by a vision model reading
  two screenshots each; that is the whole claim.
- Any population-served total summed across recommendations — ward population is used as a
  catchment, so summing double-counts. The caveat says this on every recommendation.
- Any national estimate of undelivered public works. Not measured.
