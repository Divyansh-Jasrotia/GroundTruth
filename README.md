---
title: GroundTruth
emoji: "🛰"
colorFrom: green
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
license: apache-2.0
---

# GroundTruth

Turns citizen voices into a funded project list — and refuses to recommend building something
that was already paid for and never delivered.

A citizen sends a voice note in Marathi to a WhatsApp number: *"no drainage on our street,
floods every monsoon."* Thousands of messages like this arrive across languages and channels.
GroundTruth structures them, groups them by place and problem, weighs each cluster against who
lives there and what infrastructure they already have, and hands a policymaker a ranked list of
projects worth funding.

Then the part that makes it different. Before recommending a new drain for that ward, it checks
whether one was already sanctioned. If three were funded and the problem is still visible, that
ward does not drop down the list for being "already covered" — it **rises**, flagged
`FUNDED BUT UNDELIVERED`. Which is a completely different instruction to a policymaker than
"build a drain".

> Built for **Build with AI: Code for Communities**, track: Constituency Development Planning.
> Product spec: [`docs/GroundTruth-Execution-Plan-v2.md`](docs/GroundTruth-Execution-Plan-v2.md).

---

## Status

**Horizon A (prototype).** The Spine runs end to end. All 8 core stages are now real for the demo district (Nalgonda).
See [`PROGRESS.md`](PROGRESS.md) for detailed findings, and [`BUILD-PLAN.md`](BUILD-PLAN.md) for the side plans.

Run the pipeline and it will tell you itself which layers were real:

```
PIPELINE
  [real]  intake
  [real]  extract
  [real]  cluster
  [real]  works
  [real]  works_geo
  [real]  fuse
  [real]  verify
  [real]  rank
  0/8 stages still stubbed
```

That readout is deliberate. A demo that cannot tell you what was stubbed will eventually
mislead someone.

---

## Quick start

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e .
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m groundtruth.run --district configs/demo.yaml --stub
```

No credentials are needed for that — the Spine runs offline on fixtures. To make layers real:

```bash
cp .env.example .env          # then fill it in
python scripts/check_access.py
```

`check_access.py` reports PASS / FAIL / SKIP per service, so you find out which of six accounts
is the broken one before you build on it.

### The console

```bash
python scripts/export_console_data.py --district configs/nalgonda.yaml
uvicorn app:app --port 8000
```

Then open <http://localhost:8000>. The ranked list is **pre-computed** and served from
`data/out/recommendations.json`; exactly one endpoint (`POST /api/extract`) runs a live model,
on a message typed during a demo. A free-tier API and a cold container are not things to
discover in front of an audience. API docs are at `/docs`.

### Every claim in this README has a command behind it

| Question | Command |
|---|---|
| Does the ranking work end to end? | `python -m groundtruth.run --district configs/nalgonda.yaml` |
| How good is the extraction? | `python scripts/eval_extraction.py` |
| Does clustering recover known sites? | `python scripts/eval_clustering.py` |
| Can the works actually be located? | `python scripts/eval_geocoding.py` |
| **What can delivery verification honestly see?** | `python scripts/eval_verification.py` |
| Does the join inflate the numbers? | `python scripts/eval_fusion.py` |
| Is anything district-specific in `src/`? | `python scripts/prove_config_only.py` |
| Is this actually a Digital Public Good? | `python scripts/dpg_check.py` |

---

## How it fits together

```
INTAKE      WhatsApp / IVR / web / photo
   |
EXTRACTION  Gemini multimodal -> typed DemandRecord (the open schema)
   |
CLUSTERING  geospatial + semantic -> demand clusters per ward
   |
WORKS+GEO   MPLADS sanctioned works; Gemini parses the free-text work name,
            Maps geocodes it (MPLADS publishes no coordinates)
   |
FUSION      BigQuery join with Census/SECC, infra indices, past sanctions
   |
VERIFY      imagery before/after + Gemini vision -> delivery_status
   |
RANK        (need x persistence x delivery_multiplier) / cost -> ranked list + why-panel
```

Every stage is a module exposing `run(state) -> state`, with a stub of the same shape. A stage
that is not built yet falls back to its stub and says so, which is what lets the side plans be
built in any order without ever breaking the pipeline.

### The scoring rule

```
score = (need x persistence x delivery_multiplier) / estimated_cost

need         = log(population) x severity x deprivation
persistence  = 1 + log(1 + months_with_demand)

delivery_multiplier:
  no prior sanction                          1.0
  sanctioned, delivered, problem resolved    0.2   suppress
  sanctioned, delivered, problem persists    1.6   quality failure
  sanctioned, NOT visible, problem persists  2.5   FUNDED BUT UNDELIVERED
```

Those multipliers live in [`contracts.py`](src/groundtruth/contracts.py), not in the ranker,
because the ordering is a product commitment rather than a tunable. It is asserted directly in
[`tests/test_ranking_properties.py`](tests/test_ranking_properties.py) — if those tests fail,
the pitch is false.

---

## What the code refuses to do

Three promises that are easy to make on a slide and easy to break in code, so they are enforced
by the type system and tested:

| Promise | Enforcement |
|---|---|
| Citizen identifiers are never stored raw | `DemandRecord` rejects anything phone-shaped in `citizen_ref` |
| Satellite verification is not claimed for works too small to see | `DeliveryEvidence` refuses any verdict but `UNKNOWN` for drains, culverts, pipelines |
| Public output is generalised to ward level | `public_view()` is the only thing an endpoint may serialise; coordinates and raw text are stripped |

Synthetic demand data is labelled `is_sample_data` everywhere it surfaces, including in the
caveats attached to every recommendation.

---

## Digital Public Good

Verify with `python scripts/dpg_check.py` — it reads the repo and runs the pipeline rather
than reading a checklist, and indicator 7 serialises the real public output and hunts for
anything that could identify a person.

**Which SDGs this serves** (DPG indicator 1), stated narrowly — these are the targets the tool
actually acts on, not every goal a civic project could gesture at:

| Target | How this tool acts on it |
|---|---|
| **16.6** — effective, accountable, transparent institutions | Compares what a register says was *completed* against what is observable, and publishes every refusal to judge alongside every judgement. |
| **16.7** — responsive, inclusive, participatory decision-making | Ranks projects from citizen reports in the languages people actually use — voice notes included, so literacy is not a filter on being heard. |
| **11.3** — inclusive and participatory human settlement planning | Turns unstructured demand into a costed, ranked list a constituency office can act on. |
| **10.2** — social and economic inclusion | Weights need by ward deprivation, so a loud ward does not outrank a poor one. |

Targets 6.2 and 9.1 are downstream of what gets *funded* as a result, and this tool does not
measure that. It is not claimed.

- Open licence — Apache 2.0, see [`LICENSE`](LICENSE)
- Open data licence, stated separately — the MPLADS extract is ODbL, attributed in
  [`data/mplads/SOURCE.md`](data/mplads/SOURCE.md)
- Open schema — [`schema/*.schema.json`](schema/), regenerate with `python scripts/export_schema.py`
- Privacy by design — hashed identifiers, ward-level public output, no individual-level data
- Nothing district-specific in `src/` — proven mechanically by
  `python scripts/prove_config_only.py`, which runs every config and asserts
  `git diff --stat src/` is empty

---

## Repo layout

```
docs/          read-only product spec
src/groundtruth/
  contracts.py   typed contracts + scoring constants (the open schema)
  scoring.py     the ranking formula (spec, shared by stub and real ranker)
  config.py      district config loader
  run.py         the Spine (CLI)
  stages/        real implementations
  stubs/         fixture stubs, one per stage
configs/       per-district config
schema/        exported JSON Schema (the DPG deliverable)
scripts/       check_access, export_schema, verify_datasets
tests/         contracts, ranking properties, spine
```

## Honest limitations

- Demand data is currently **synthetic sample data**, grounded in published grievance
  distributions. The live WhatsApp intake path is real so the pipeline can be tested directly.
- Satellite change detection works for **visible work classes** — roads, buildings, waterlogging
  extent. It does **not** work for drains, culverts, or pipelines, and the code refuses to claim
  otherwise.
- Delivery verdicts are evidence for prioritisation, not findings of wrongdoing. The output is
  framed as preventing duplicate spending, not detecting fraud.
