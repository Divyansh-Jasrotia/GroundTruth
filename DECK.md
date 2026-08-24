# GroundTruth — Slide Deck Outline

This file contains the content and speaker notes for your slide deck. Each slide maps directly to a beat in `DEMO-SCRIPT.md`. Paste this content into your presentation tool of choice (e.g. Google Slides).

---

## Slide 1: The Problem (Beat 1, 0:00-0:30)
**Title:** The Civic Data Gap
**Visual:** A split screen showing WhatsApp voice notes in different languages on one side, and a dense, opaque government spreadsheet on the other.

**Speaker Notes:**
> An MP gets ₹5 crore a year. The requests arrive as WhatsApp voice notes in Telugu, phone calls, and paper. The record of what was already built is a spreadsheet of 288 rows where every work is called "Construction of roads, link roads, pathways".

---

## Slide 2: Structuring Demand (Beat 2, 0:30-1:10)
**Title:** From Voice to Ranked Need
**Visual:** A diagram showing "5,000 mixed messages (te, en, hi)" flowing into "15 Live Model Calls" and outputting "0 unresolved wards".
*Note: Run `python -m groundtruth.run --district configs/nalgonda.yaml --top 3` to show this live.*

**Speaker Notes:**
> Deduplication and batching, not brute force — 5,000 messages for just 15 calls. On our synthetic test set, extraction was schema-valid 100% of the time and recovered category, language, and ward accurately.

---

## Slide 3: The Differentiator (Beat 3, 1:10-1:50)
**Title:** Verifying Delivery Before Funding
**Visual:** A funnel graphic: 283 total works -> 53 sanctioned -> 52 visually verifiable -> 0 resolvable in free 10m/px imagery. Beside it, 4 curated sub-metre image pairs.
*Note: Run `python scripts/eval_verification.py --district configs/nalgonda.yaml`*

**Speaker Notes:**
> Before recommending a road, we check whether one was already paid for. Government records say what was sanctioned; imagery says whether anything was built. A village road is 3.5 metres wide — in free 10-metre imagery that is a third of a pixel, so the system refuses to judge 279 of 283 works and says why. For four works we hand-curated sub-metre imagery. On one of them — Nereducherla, seven road sanctions worth ₹28 lakh, all claiming Completed — the model sees the dirt lanes unchanged, and citizens are still asking. That ward moves to #1.
>
> An independent review of the same four image pairs could not decide on any of them. So the accuracy of that verdict is not measured, and the screen says so. What we can claim is the pipeline: sanction record, dated imagery, continuing demand, and a verdict you can open and argue with.

---

## Slide 4: Never Guessing (Beat 4, 1:50-2:40)
**Title:** Honest Geocoding
**Visual:** Metrics box: "Coverage Site Level: 38.9%" against "Data Ceiling: 58%".
*Note: Run `python scripts/eval_geocoding.py --district configs/nalgonda.yaml`*

**Speaker Notes:**
> Only 58% of these works name a village at all. We reach 39%, which is two-thirds of what the data permits. The other 42% get no coordinate — because a work placed at a mandal centroid would send a satellite to a town centre and produce a confident verdict about a road kilometres away.

---

## Slide 5: The Console (Beat 5, 2:40-3:20)
**Title:** Transparent Prioritization
**Visual:** Screenshot of the GroundTruth Console showing the ranked list, map, and the transparent score formula for the #1 recommendation.
*Note: Start `uvicorn app:app --port 8000` and click through the UI.*

**Speaker Notes:**
> Every recommendation traces back to the citizens who asked for it. No black-box score — the formula is on screen with each term filled in. *(Point to the orange banner)* Demand data is synthetic, 4 of 283 works were assessed against curated imagery, and the independent review is clearly stated. 

---

## Slide 6: Digital Public Good (Beat 6, 3:20-4:00)
**Title:** Open and Reusable
**Visual:** Terminal outputs showing `19 pass, 0 warn, 0 fail` for DPG checks, and the `prove_config_only` output.

**Speaker Notes:**
> Apache 2.0, published JSON Schema, ODbL data attributed separately. A second constituency is a config file, and that is proven by running it, not asserted.

---

## Slide 7: Honest Limitations (Beat 7, 4:00-4:30)
**Title:** What We Don't Claim
**Visual:** Bulleted list of limitations (synthetic demand, 4 curated pairs, human review unclear, placeholder populations).

**Speaker Notes:**
> - Delivery verdicts exist for 4 of 283 works, from hand-curated imagery, and I reviewed the same four pairs myself and could not decide on any — accuracy is NOT MEASURED.
> - That is desk review of screenshots, not a site visit, and the pin is a village centroid.
> - Citizen demand is synthetic and labelled everywhere it surfaces.
> - Ward populations are placeholders, though the coordinates are real.
