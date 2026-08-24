"""S3 tests: the synthetic corpus is honest, reproducible, and correctly shaped.

Spec section 11 permits sample data and forbids overclaiming about it. These tests enforce
both halves: the data must be labelled everywhere, and its distributions must actually match
what the config says they are - otherwise the claim "grounded in a published distribution"
would be false even once a real distribution is plugged in.
"""

from __future__ import annotations

from collections import Counter

import pytest

from groundtruth.config import CorpusConfig, load_config
from groundtruth.contracts import Channel, DemandCategory, EvidenceType
from groundtruth.corpus import generate_corpus, summarise
from groundtruth.phrasebank import PHRASES, SUPPORTED_LANGUAGES, coverage, phrases_for

CONFIG = "configs/pune.yaml"
TOLERANCE = 0.03  # 3 percentage points on a 5,000-record draw


@pytest.fixture(scope="module")
def cfg():
    return load_config(CONFIG)


@pytest.fixture(scope="module")
def bundle(cfg):
    return generate_corpus(cfg)


# ---------------------------------------------------------------------------------------
# REPRODUCIBILITY
# ---------------------------------------------------------------------------------------

def test_corpus_is_deterministic_for_a_given_seed(cfg):
    """A demo that changes every run cannot be tested, and cannot be re-shot."""
    a = generate_corpus(cfg)
    b = generate_corpus(cfg)
    assert [s.raw_text for s in a.submissions] == [s.raw_text for s in b.submissions]
    assert [s.received_at for s in a.submissions] == [s.received_at for s in b.submissions]


def test_changing_the_seed_changes_the_corpus(cfg):
    other = cfg.model_copy(deep=True)
    other.corpus.seed = cfg.corpus.seed + 1
    assert [s.raw_text for s in generate_corpus(other).submissions] != [
        s.raw_text for s in generate_corpus(cfg).submissions
    ]


def test_corpus_size_matches_config(cfg, bundle):
    assert len(bundle.submissions) == cfg.corpus.size
    assert len(bundle.truth) == cfg.corpus.size


# ---------------------------------------------------------------------------------------
# DISTRIBUTIONS - the corpus must actually be shaped the way the config claims
# ---------------------------------------------------------------------------------------

def test_category_mix_matches_the_configured_distribution(cfg, bundle):
    counts = summarise(bundle)["category"]
    total = sum(counts.values())
    for category, expected in cfg.corpus.category_distribution.items():
        actual = counts.get(category, 0) / total
        assert abs(actual - expected) < TOLERANCE, (
            f"{category}: expected {expected:.0%}, got {actual:.1%}"
        )


def test_language_mix_matches_the_configured_distribution(cfg, bundle):
    counts = summarise(bundle)["language"]
    total = sum(counts.values())
    for language, expected in cfg.corpus.language_distribution.items():
        actual = counts.get(language, 0) / total
        assert abs(actual - expected) < TOLERANCE


def test_message_volume_is_proportional_to_ward_population(cfg, bundle):
    """Uniform volume per ward would make the demand map meaningless."""
    counts = summarise(bundle)["ward"]
    total_msgs = sum(counts.values())
    total_pop = sum(w.population for w in cfg.wards)
    for ward in cfg.wards:
        share_msgs = counts.get(ward.name, 0) / total_msgs
        share_pop = ward.population / total_pop
        assert abs(share_msgs - share_pop) < 0.02, (
            f"{ward.name}: {share_msgs:.1%} of messages vs {share_pop:.1%} of population"
        )


def test_every_configured_ward_receives_demand(cfg, bundle):
    counts = summarise(bundle)["ward"]
    missing = [w.name for w in cfg.wards if counts.get(w.name, 0) == 0]
    assert not missing, f"wards with no demand at all: {missing}"


# ---------------------------------------------------------------------------------------
# SEASONALITY - the realism claim, asserted rather than eyeballed
# ---------------------------------------------------------------------------------------

def test_drainage_complaints_concentrate_in_the_monsoon(bundle):
    months = Counter(
        r.received_at.month
        for r in bundle.truth.values()
        if r.category is DemandCategory.DRAINAGE
    )
    total = sum(months.values())
    monsoon = sum(months.get(m, 0) for m in (6, 7, 8, 9))
    assert monsoon / total > 0.5, (
        f"only {monsoon / total:.0%} of drainage demand falls in Jun-Sep"
    )


def test_water_supply_complaints_concentrate_in_summer(bundle):
    months = Counter(
        r.received_at.month
        for r in bundle.truth.values()
        if r.category is DemandCategory.WATER_SUPPLY
    )
    total = sum(months.values())
    summer = sum(months.get(m, 0) for m in (3, 4, 5))
    assert summer / total > 0.4


def test_street_lighting_has_no_seasonal_spike(bundle):
    """A category with no seasonal driver must not accidentally acquire one."""
    months = Counter(
        r.received_at.month
        for r in bundle.truth.values()
        if r.category is DemandCategory.STREET_LIGHTING
    )
    total = sum(months.values())
    peak = max(months.values()) / total
    assert peak < 0.20, f"unexpected seasonal peak of {peak:.0%}"


# ---------------------------------------------------------------------------------------
# HONESTY (spec section 11) AND PRIVACY (spec section 6)
# ---------------------------------------------------------------------------------------

def test_every_submission_is_labelled_sample_data(bundle):
    assert all(s.is_sample_data for s in bundle.submissions)
    assert all(r.is_sample_data for r in bundle.truth.values())


def test_a_corpus_cannot_be_configured_without_stating_its_provenance():
    """The point of the required field: nobody can generate data of unstated origin."""
    import pydantic

    with pytest.raises(pydantic.ValidationError):
        CorpusConfig(
            distribution_source="",  # too short - provenance not stated
            category_distribution={"drainage": 1.0},
            language_distribution={"mr": 1.0},
        )


def test_the_pune_corpus_admits_its_distribution_is_unsourced(cfg):
    """Until a real distribution is plugged in, the config must say so in plain words."""
    source = cfg.corpus.distribution_source.upper()
    assert "ASSUMPTION" in source or "CPGRAMS" in source or "PUBLISHED" in source


def test_ward_figures_state_where_they_came_from(cfg):
    assert cfg.wards_source != "unstated"
    assert len(cfg.wards_source) > 30


def test_no_raw_phone_numbers_anywhere_in_the_corpus(bundle):
    """The contract already refuses them; this proves the generator honours it at scale."""
    for submission in bundle.submissions:
        stripped = submission.citizen_ref.lstrip("+").replace("-", "").replace(" ", "")
        assert not (stripped.isdigit() and 7 <= len(stripped) <= 15)


def test_citizens_send_more_than_one_message(bundle):
    """Persistence is the repeat-demand signal the ranking uses. No repeats, no signal."""
    senders = Counter(s.citizen_ref for s in bundle.submissions)
    assert len(senders) < len(bundle.submissions)
    assert max(senders.values()) > 1


# ---------------------------------------------------------------------------------------
# INTERNAL CONSISTENCY
# ---------------------------------------------------------------------------------------

def test_ivr_submissions_are_always_voice(bundle):
    """An IVR call is a voice call by definition - the corpus must not contradict itself."""
    for s in bundle.submissions:
        if s.channel is Channel.IVR:
            assert s.evidence_type is EvidenceType.VOICE


def test_voice_share_exceeds_the_base_rate_because_ivr_forces_it(bundle):
    """Documents the coupling: base voice rate is 35%, IVR is 12%, so voice lands near 43%."""
    counts = summarise(bundle)["evidence_type"]
    voice_share = counts["voice"] / sum(counts.values())
    assert 0.38 < voice_share < 0.48


def test_truth_and_submissions_agree_on_every_shared_field(bundle):
    for submission in bundle.submissions:
        truth = bundle.truth[submission.submission_id]
        assert truth.raw_text == submission.raw_text
        assert truth.received_at == submission.received_at
        assert truth.channel is submission.channel
        assert truth.evidence_type is submission.evidence_type
        assert truth.source_language == submission.declared_language
        assert truth.citizen_ref == submission.citizen_ref


def test_severity_stays_in_range(bundle):
    assert all(1 <= r.severity <= 5 for r in bundle.truth.values())


def test_generator_refuses_a_config_with_no_wards(cfg):
    broken = cfg.model_copy(deep=True)
    broken.wards = []
    with pytest.raises(ValueError, match="wards"):
        generate_corpus(broken)


def test_generator_refuses_a_config_with_no_corpus_section(cfg):
    broken = cfg.model_copy(deep=True)
    broken.corpus = None
    with pytest.raises(ValueError, match="corpus"):
        generate_corpus(broken)


# ---------------------------------------------------------------------------------------
# PHRASE BANK
# ---------------------------------------------------------------------------------------

def test_phrasebank_covers_every_language_the_pune_config_expects(cfg):
    for language in cfg.corpus.language_distribution:
        assert language in SUPPORTED_LANGUAGES


def test_every_language_has_phrasings_for_the_configured_categories(cfg):
    for language in cfg.corpus.language_distribution:
        for category in cfg.corpus.category_distribution:
            phrases = phrases_for(language, DemandCategory(category))
            assert phrases, f"no phrasing for {language}/{category}"


def test_unknown_language_falls_back_to_english_not_to_another_indian_language():
    """Putting Bengali text in a Tamil district would misrepresent the speaker."""
    fallback = phrases_for("xx", DemandCategory.DRAINAGE)
    assert fallback == PHRASES["en"][DemandCategory.DRAINAGE]


def test_every_phrase_has_a_gloss_and_a_valid_severity():
    for language, categories in PHRASES.items():
        for category, phrases in categories.items():
            for phrase in phrases:
                assert phrase.text.strip(), f"{language}/{category}: empty text"
                assert phrase.gloss.strip(), f"{language}/{category}: missing gloss"
                assert 1 <= phrase.severity <= 5


def test_non_english_phrases_are_actually_in_a_non_latin_script():
    """Guards against transliteration creeping in - the demo must show real script."""
    for language in ("mr", "hi", "ta", "bn"):
        for phrases in PHRASES[language].values():
            for phrase in phrases:
                assert any(ord(ch) > 0x0900 for ch in phrase.text), (
                    f"{language}: {phrase.text!r} looks transliterated, not native script"
                )


def test_phrasebank_has_enough_variety_to_avoid_obvious_repetition():
    for language, count in coverage().items():
        assert count >= 8, f"{language} has only {count} phrasings"
