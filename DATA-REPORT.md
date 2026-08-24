# DATA-REPORT — what actually downloads

S2 exit criterion (spec §5): *"Verify each one actually downloads before you architect around
it. A dataset that turns out to be aggregated to state level breaks a whole layer."*

Investigated 2026-08-21. Re-run the machine-checkable half with:

```bash
python scripts/verify_datasets.py --district configs/pune.yaml
```

---

## Summary

| Dataset | Verdict | Notes |
|---|---|---|
| MPLADS sanctioned works | **DEGRADED** | Published and work-level, but **not machine-downloadable** without a browser session or registration. Prototype runs on a structurally faithful sample. |
| Ward / population figures | **DEGRADED** | Ward names and coordinates are real Pune localities; populations are placeholders. |
| Census / SECC | ABSENT | Not yet attempted. Needed for S7 fusion. |
| NITI / NFHS district indicators | ABSENT | Not yet attempted. |
| IMD rainfall | ABSENT | Optional — drainage demand context only. |

**No layer is dead.** The differentiator (S9) has everything it structurally needs.

---

## MPLADS — the one that matters

The delivery-evidence mechanism depends entirely on this. Findings:

### Confirmed present in the published data

Work-level records exist, and they carry every field the differentiator needs:

- work name and unique work number
- nodal district and spending district
- implementing/executing agency
- sanctioned amount
- sanction / proposal date
- **latest status of works** — i.e. the portal's *claimed* completion status

That last field is the one the whole product turns on: it is the claim we check against
imagery evidence.

### Confirmed ABSENT: coordinates

**MPLADS publishes no latitude or longitude.** Location exists only as (a) a district column
and (b) free text inside the work name, e.g. `"Construction of CC road at Ward 12, …"`.

This is not a minor gap — without geocoding, sanctioned works cannot be matched to demand
clusters at all, and S9 cannot exist. It is why **S5 (Gemini work-name parsing + Nominatim
geocoding)** was added to the plan as a stage the spec does not mention.

### Access attempts, and why automation was abandoned

| Source | Result |
|---|---|
| `www.mplads.gov.in` | Connection failed (no HTTP response) |
| `mplads.mospi.gov.in` (eSAKSHI) | HTTP 200. Data sits behind a ZK-framework app. The public pre-login dashboard calls a REST API whose endpoint strings are stored **reversed** in the bundled JS (`"ataDeruneTteg/…"` → `/rest/PreLoginDashboardData/getTenureData`). A plain GET returns an HTML framework page, not JSON — the endpoints need POST plus session state. |
| `data.gov.in` (catalog pages) | HTTP 403 to automated fetchers; homepage 200 to curl |
| `data.gov.in` backend resource API | Timed out |
| `dataful.in` | Mirrors the work-level datasets; appears to require registration |

**Decision: do not scrape.** Reverse-engineering an obfuscated government portal is slow,
legally greyer than using the intended download path, and produces a demo that breaks the next
time they redeploy the page. The data is *published for download* — the intended channel is a
human with a browser.

### What to do instead — 5 minutes in a browser

The real file is a manual download, and swapping it in is a **one-line config change**:

1. Open <https://www.data.gov.in> and search **MPLADS**, or go to the eSAKSHI dashboard at
   <https://mplads.mospi.gov.in/digigov/dashboard.html> and use its export button.
2. Filter to **Maharashtra → Pune** (or whichever district S2 finally picks) and download the
   works list as CSV or XLSX. Convert XLSX to CSV if needed.
3. Save it to `data/raw/mplads_pune.csv` (`data/raw/` is gitignored — do not commit
   third-party data).
4. Change one line in `configs/pune.yaml`:
   ```yaml
   data:
     mplads_file: data/raw/mplads_pune.csv
   ```
5. Run `python scripts/verify_datasets.py --district configs/pune.yaml`.

**The loader is already built for this.** `src/groundtruth/stages/works.py` maps a wide set of
header aliases onto our contract, because real MPLADS exports come from several sources and
none of them agree on column names. It reports any column it could not match rather than
failing silently, and it parses amounts whether they are plain rupees, comma-formatted, or
"in lakh".

---

## The sample file, and why it is safe

`data/sample/mplads_pune_SAMPLE.csv` — 38 rows, structurally faithful to a real export
(same column names, same status vocabulary, same work-name phrasing, realistic amounts and
agencies).

Safeguards so it can never be mistaken for real data:

- every work ID is prefixed **`SAMPLE-`**
- the MP name column reads **`SAMPLE DATA - NOT A REAL MP`**
- the filename contains `SAMPLE`, and `verify_datasets.py` downgrades any file whose name
  contains `SAMPLE` to DEGRADED, so it can never report OK
- `sample_data: true` in the district config propagates an `is_sample_data` flag all the way
  into the public API response and the caveats on every recommendation

Current content: 36 Pune works totalling **₹12.46 crore**, 30 claimed "Completed",
**25 of 36 visually verifiable**, sanction dates spanning 2022-04-22 to 2024-05-11.

It is also shaped to carry the spec §9 demo beat: **Kasba Peth** has three works all claimed
complete, and **Yerwada** — its near-identical twin in demand terms — has none at all.

---

## Work classification, and the honesty guard

`src/groundtruth/workclass.py` decides whether a work may receive a delivery verdict at all.
The rule:

> **A work is verifiable if it contains at least one visible component.**

MPLADS work names are frequently compound — *"Construction of RCC storm water drain and
approach road"*. The drain is invisible at available resolution; the approach road is not. If
the road is missing from post-sanction imagery, the work was not delivered, and that is a
legitimate finding. So the work is classified by its visible component, and `work_class_basis`
records in plain words that the drain was **not** covered by the verdict.

A work with only invisible components — a standalone drain, a pipeline, a borewell, a street
light — gets an unverifiable class, and the `DeliveryEvidence` contract then **refuses** to let
S9 attach anything but `UNKNOWN` to it. Spec §11, enforced by the type system rather than by
remembering.

On the current sample: 25 verifiable, 11 withheld.

---

## Still to do

1. **Hand-download the real MPLADS export** (above). Highest-value 5 minutes available.
2. **Census / SECC ward populations** — replace the placeholders in `configs/pune.yaml` and
   update `wards_source`.
3. **A published grievance-category distribution** to replace the stated assumption in
   `corpus.distribution_source`. Until then the deck must not say the corpus is "grounded in
   published grievance distributions".
