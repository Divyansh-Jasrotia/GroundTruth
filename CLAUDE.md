# CLAUDE.md — GroundTruth build repo

You are building GroundTruth: citizen voices → ranked, costed, delivery-aware project
recommendations for constituency budget planning. The product spec is
`docs/GroundTruth-Execution-Plan-v2.md` and it is LAW.

## The one rule above all rules
Work ONLY on the current side plan in `BUILD-PLAN.md`. The current side plan is whatever
`PROGRESS.md` says it is. Nothing else exists. If a task seems useful but belongs to
another side plan, do not do it — note it in `PROGRESS.md` under "parked" and continue.

## Session ritual (every session, no exceptions)
1. Read `PROGRESS.md` first — current side plan, what's done, what's next.
2. Read that side plan in `BUILD-PLAN.md`, including exit criteria and its NOT-list.
3. Do the work.
4. Before ending: update `PROGRESS.md`. Never mark a side plan done unless its Test AND
   its Demo have been RUN and their real output pasted in. Not implemented — demonstrated.

## Evidence rule (from Ranvir's global agreement — non-negotiable)
- Never say code works without showing the command and its real output.
- "Should work" / "this will fix it" / "tests should pass" are banned. Run it, or say you didn't.
- Never paraphrase command output. Paste it.
- When you finish, state what you did NOT verify.

## Spec authority
- `docs/*.md` is read-only. Never edit it. Never contradict it.
- If an implementation detail conflicts with the spec, STOP and write it into
  `DEVIATIONS.md`, then ask Ranvir. Do not silently pick a side.
- If something isn't covered, the default is: smallest thing that passes the exit criteria.

## Deviations protocol
Any departure from the spec or plan (different library, changed interface, skipped task):
1. Append one entry to `DEVIATIONS.md`: date, what changed, why, what it affects.
2. If it changes an exit criterion, an interface, or anything in the spec → STOP and ask.
3. Small internal implementation choices need only the log line.

## Hard prohibitions
- No secrets in code or commits. Keys live in `.env`, which is gitignored. Verify before commit.
- No overclaiming in any user-facing artifact (video, deck, README). Specifically: the
  verification layer works for VISIBLE work classes (roads, buildings, waterlogging extent).
  Never claim it detects drains or culverts. Spec §11.
- Synthetic demand data must be labelled as sample data everywhere it surfaces. Spec §11.
- No individual-level data in any public output. Citizen IDs hashed, location generalised
  to ward. Spec §6.
- No black-box scores. Every recommendation traces to citizen evidence. Spec §4.
- Frame outputs as "prevent duplicate spending", never "detect fraud". Spec §11.

## Engineering defaults
- Windows 11, PowerShell default shell. Python 3.12.10, Node 24.
- Every stage runs standalone from the CLI before it is wired into anything.
- The Spine must always run. A stage that isn't built yet falls back to its stub.
- Contracts in `contracts.py` are the interface between side plans — changing one is a
  DEVIATIONS-worthy event.
- Commit per side plan task, message prefixed with the task ID (e.g. `S4.2: gemini audio extraction`).

## Repo map
```
docs/           read-only spec (LAW)
src/groundtruth/
  contracts.py    typed contracts + scoring constants (the DPG schema)
  config.py       district config loader
  run.py          the Spine — CLI entrypoint
  stages/         real implementations (one per side plan)
  stubs/          fixture-returning stubs; every stage has one
  fixtures/       golden test data
configs/        per-district config — ALL district-specific values live here, never in src/
scripts/        check_access.py, verify_datasets.py, dpg_check.py
tests/          contracts, property tests, golden sets
BUILD-PLAN.md   side plans + exit criteria (Ranvir edits, you follow)
PROGRESS.md     current state (you maintain)
DEVIATIONS.md   plan departures (you append)
```
