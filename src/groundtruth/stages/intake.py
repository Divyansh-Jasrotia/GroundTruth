"""S3 - real intake: generate the district's synthetic demand corpus.

Replaces stubs/intake.py. The corpus is deterministic for a given seed, so the demo is
reproducible and the tests can assert its distributions.

Spec section 11: this data is synthetic and says so. Every submission carries
is_sample_data=True and the flag survives all the way into the public API response.
"""

from __future__ import annotations

from groundtruth.corpus import generate_corpus, summarise
from groundtruth.stages.base import PipelineState


def run(state: PipelineState) -> PipelineState:
    bundle = generate_corpus(state.config)
    state.submissions = bundle.submissions
    state.corpus_truth = bundle.truth

    counts = summarise(bundle)
    top_lang = sorted(counts["language"].items(), key=lambda kv: -kv[1])
    lang_summary = ", ".join(f"{k}:{v}" for k, v in top_lang)
    voice = counts["evidence_type"].get("voice", 0)

    state.notes.append(
        f"intake[real S3]: {len(bundle)} SAMPLE submissions across "
        f"{len(counts['ward'])} wards | languages {lang_summary} | {voice} voice notes | "
        f"distribution source: {state.config.corpus.distribution_source[:60]}"
    )
    return state
