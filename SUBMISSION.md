# GroundTruth Submission

## Project Description (for submission form)

**GroundTruth** turns unstructured citizen voices into a costed, ranked, delivery-aware project list for constituency budget planning. 

When an MP receives an annual MPLADS allocation, the demand comes from thousands of WhatsApp voice notes, paper requests, and phone calls across multiple languages. GroundTruth ingests these, extracts the core request (e.g., "no drainage"), and groups them geographically and semantically into demand clusters. It then fuses this demand with ward-level demographic data (population served, deprivation index) to weight the need.

The differentiator is the delivery verification layer. Before recommending a new drain, GroundTruth checks the MPLADS register for prior sanctions in that ward. It then uses Gemini vision capabilities to compare dated satellite imagery spanning the sanction period. If the work was paid for but the problem persists visibly on the ground, the ward is not penalized for being "already covered"—it is flagged as **FUNDED BUT UNDELIVERED**, multiplying its urgency score. 

The system operates strictly on free services, using DuckDB for fusion, Nominatim for keyless geocoding, and Gemini Flash models for multimodal extraction, works parsing, and imagery assessment. It refuses to invent data: if a work is too small to see in available imagery (e.g., a village road in 10m/px Sentinel-2 data), it refuses to issue a verdict rather than guessing. 

The output is a deterministic ranked list where every score term is transparent, and every recommendation traces back to the original citizen voices and government records that justify it.

---

## Artifact Links

- **Repository:** [GroundTruth Repository](https://github.com/your-username/GroundTruth)
- **Deployed Application:** [Hugging Face Space](https://huggingface.co/spaces/your-username/groundtruth)
- **Demo Video:** [YouTube/Drive Link]

---

## Spec Alignment Check (Constituency Development Planning)

> **"Build a solution that analyzes citizen feedback (e.g., complaints, requests) to prioritize public works projects in a constituency."**
> ✅ **Check:** The pipeline takes simulated multilingual citizen feedback (WhatsApp text, voice notes), structures it, clusters it by ward and category, and produces a ranked list of public works projects.

> **"The solution should consider factors like population density, existing infrastructure, and urgency of the need."**
> ✅ **Check:** The deterministic scoring formula (`need x persistence x delivery_multiplier / estimated_cost`) explicitly factors in `population_served`, `deprivation_index` (surrogate for existing infrastructure need), and `mean_severity` (urgency).

> **"It must cross-reference citizen requests with the government's official register of sanctioned/completed works."**
> ✅ **Check:** Stage 7 (Fusion) joins the demand clusters with the real ODbL MPLADS works register, extracting sanctions that match the requested category in the same ward.

> **"Crucially, it should identify discrepancies (e.g., citizens complaining about a lack of water supply where a project is marked 'completed' in official records)."**
> ✅ **Check:** Stage 9 (Verify) explicitly checks these matching sanctions against dated before/after satellite imagery. If a project is claimed "Completed" on the portal but imagery analysis shows no visible change, it applies a 2.5x urgency multiplier and flags it `FUNDED BUT UNDELIVERED`.
