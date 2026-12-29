import json
from pathlib import Path

import pytest

from multilang.domain.definitions import DefinitionConsistencyRequest
from multilang.domain.jobs import SupportedLanguage
from multilang.services.provider_text_adapters import LiteLLMSentenceAdapter
from multilang.services.text_generation import SentenceGenerationRequest, SentenceRepairContext
from multilang.settings import Settings


def generate(word="kariertes", first="Ein kariertes Hemd hängt im Schrank.", repair=False, **options):
    calls = []

    def complete(**kwargs):
        calls.append(kwargs)
        data = {"sentence": first, "alternative": "Er trägt ein kariertes Hemd."}
        return {"choices": [{"message": {"content": json.dumps(data)}}]}

    settings = Settings(_env_file=None, text_generation_model="openrouter/google/gemini-2.5-flash-lite",
                        highlight_de_candidates="dual", **options)
    adapter = LiteLLMSentenceAdapter(settings, completion_func=complete)
    request = SentenceGenerationRequest(
        target_language="de", translation_target_language="de", source_type="kindle-highlights",
        require_study_form=True, display_form=word, lemma=word, definitions_html="Adjektiv: mit Karos",
        repair_context=SentenceRepairContext(rejected_sentence="Das karierte Hemd gefällt mir.",
                                             rejection_codes=("missing_target_lemma",)) if repair else None)
    result = adapter.generate_sentence(request)
    return calls[0]["messages"][1]["content"], result


def test_compact_and_previous_prompts_are_independent():
    current, _ = generate()
    previous, _ = generate(highlight_de_prompt="previous")
    compact, _ = generate(highlight_de_prompt="compact")
    assert len(compact) < len(previous) < len(current)
    assert "kariertes" in compact and "mit Karos" in compact
    assert "aufzuzeichnen" not in previous
    assert "aufzuzeichnen" in current


def test_disabled_secondary_review_still_allows_local_replacement():
    assert generate()[1].alternative
    assert generate(highlight_de_secondary=False)[1].alternative is None
    assert generate(first="Das karierte Hemd gefällt mir.", highlight_de_secondary=False)[1].sentence == (
        "Er trägt ein kariertes Hemd."
    )


def test_targeted_repair_keeps_correct_form_and_rejected_sentence_separate():
    text, _ = generate(repair=True, highlight_de_targeted_repair=True)
    assert "kariertes" in text and "Das karierte Hemd" in text and "Einbettung" in text
    assert generate(highlight_de_targeted_repair=True)[0] == generate()[0]


def test_length_repair_without_a_lexical_hint_is_actionable():
    from multilang.services.provider_text_adapters import _sentence_prompt

    request = SentenceGenerationRequest(
        target_language="de", translation_target_language="de", source_type="kindle-highlights",
        require_study_form=True, display_form="Freude", lemma="Freude", definitions_html="noun: positives Gefühl",
        repair_context=SentenceRepairContext(rejected_sentence="Die Freude war groß.",
                                             rejection_codes=("sentence_too_short",)))
    assert "Ort, Zeit oder Anlass" in _sentence_prompt(request, Settings(_env_file=None))


@pytest.mark.parametrize("source", ["frequency", "word-list", "kindle-highlights"])
@pytest.mark.parametrize("language", [lang.value for lang in SupportedLanguage if lang is not SupportedLanguage.KO])
def test_sentence_repairs_keep_lexical_rules_and_use_language_guidance(language, source):
    from multilang.services.provider_text_adapters import _sentence_prompt

    initial = SentenceGenerationRequest(
        target_language=language, translation_target_language="pt", source_type=source,
        display_form="target", lemma="target", definitions_html="verb: fixture")
    context = SentenceRepairContext(rejected_sentence="Previous output", rejection_codes=("grammar_mismatch",))
    prompt = _sentence_prompt(initial.model_copy(update={"repair_context": context}))
    assert "complete sentence" in prompt and "subject" in prompt and "transitivity" in prompt
    assert "grammar_mismatch" in prompt and "Previous output" in prompt
    assert context.attempt_id not in prompt and "Previous output" not in _sentence_prompt(initial)
    assert "Pflichtausdruck" not in prompt
    if language == "zh":
        assert "aspect" in prompt and "Simplified Chinese" in prompt and "pinyin" in prompt
        assert "conjugate" not in prompt
    elif language == "ja":
        assert "particles" in prompt and "politeness" in prompt
    elif language == "la":
        assert "case" in prompt and "mood" in prompt
    elif language == "pt":
        assert "preposition" in prompt and "conjugation" in prompt


@pytest.mark.parametrize("model", ["openrouter/google/gemini-2.5-flash-lite", "openai/gpt-6-luna"])
@pytest.mark.parametrize(("language", "check"), [
    ("pt", "preposition"), ("de", "separable"), ("ja", "particles"), ("zh", "aspect"),
])
def test_review_checks_the_construction_in_the_target_language(model, language, check):
    calls = []

    def complete(**kwargs):
        calls.append(kwargs)
        data = ({"grammar": "mismatch", "part_of_speech": "consistent", "sense": "consistent"}
                if kwargs["response_format"]["type"] == "json_schema" else {"decision": "mismatch"})
        return {"choices": [{"message": {"content": json.dumps(data)}}]}

    adapter = LiteLLMSentenceAdapter(Settings(_env_file=None, text_generation_model=model),
                                     completion_func=complete)
    result = adapter.review_definition(DefinitionConsistencyRequest(
        source_language=language, definition_language=language, lemma="target", display_form="target",
        definition="verb: fixture", sentence="A test with the target."))
    assert result.verdict.decision == "mismatch"
    prompt = calls[0]["messages"][0]["content"]
    assert "transitivity" in prompt and "subject" in prompt and check in prompt
    assert "spelling" in prompt and "morphology" in prompt and "agreement" in prompt
    if language != "de":
        assert "die Beweisen" not in prompt


def test_every_language_has_an_explicit_grammar_rule():
    from multilang.services.sentence_grammar import grammar_guidance

    fallback = grammar_guidance("unknown")
    for language in SupportedLanguage:
        assert grammar_guidance(language.value) != fallback, language


@pytest.mark.parametrize("payload", [
    {"prefix": "Der Termin wird", "alternative_prefix": "Das Treffen kann"},
    {"sentence": {"prefix": "Der Termin wird"}, "alternative": None},
    {"sentence": ["Das Treffen wird"], "alternative": []},
])
def test_malformed_repair_is_never_converted_to_a_sentence(payload):
    adapter = LiteLLMSentenceAdapter(Settings(
        _env_file=None, text_generation_model="openrouter/google/gemini-2.5-flash-lite",
        highlight_de_candidates="on_repair"),
        completion_func=lambda **kw: {"choices": [{"message": {"content": json.dumps(payload)}}]})
    request = SentenceGenerationRequest(
        target_language="de", translation_target_language="de", source_type="kindle-highlights",
        require_study_form=True, display_form="stattfinden", lemma="stattfinden",
        definitions_html="verb: sich ereignen",
        repair_context=SentenceRepairContext(rejected_sentence="Das Treffen findet statt.",
                                             rejection_codes=("missing_target_lemma",)))
    with pytest.raises(ValueError, match="sentence"):
        adapter.generate_sentence(request)


def test_repair_cache_is_versioned_separately_from_first_attempts():
    from multilang.services.text_generation import _cache_key_for_request

    request = SentenceGenerationRequest(target_language="fr", translation_target_language="pt",
                                        display_form="agir", lemma="agir", source_type="word-list")
    repair = request.model_copy(update={"repair_context": SentenceRepairContext(
        rejected_sentence="Agir.", rejection_codes=("sentence_too_short",))})
    args = dict(adapter=object(), prompt_version="base")
    assert _cache_key_for_request("sentence", request, **args).prompt_version == "base"
    assert _cache_key_for_request("sentence", repair, **args).prompt_version != "base"


@pytest.mark.parametrize("language", ["de", "fr"])
def test_previous_judge_applies_only_to_german_study_forms(language):
    calls = []
    def complete(**kwargs):
        calls.append(kwargs)
        data = dict.fromkeys(["sense", "grammar", "part_of_speech"], "consistent")
        return {"choices": [{"message": {"content": json.dumps(data)}}]}
    for previous in (True, False):
        adapter = LiteLLMSentenceAdapter(Settings(_env_file=None, highlight_de_previous_judge=previous,
            text_generation_model="openrouter/google/gemini-2.5-flash-lite"), completion_func=complete)
        adapter.review_definition(DefinitionConsistencyRequest(
            study_form=language=="de", source_language=language, definition_language=language,
            display_form="Bank", lemma="Bank", definition="Sitz", sentence="Hier steht eine Bank."))
    assert (calls[0]["messages"] != calls[1]["messages"]) == (language == "de")


@pytest.fixture(autouse=True)
def script_path(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))


def test_pair_runs_refuses_unmatched_entries(tmp_path):
    from benchmark_highlight_quality import pair_runs, read

    a, b = tmp_path / "a", tmp_path / "b"
    lines = [json.dumps(dict(palavra=str(i), definicao="noun", exemplo="a", status="accepted",
                             cost="0.0001")) for i in range(40)]
    a.write_text("\n".join(lines))
    b.write_text("\n".join(reversed(lines)))
    with pytest.raises(ValueError, match="Mismatched"):
        pair_runs([a, b], tmp_path / "bad")
    b.write_text("\n".join(lines))
    assert pair_runs([a, b], tmp_path / "ok") == pytest.approx([0.004, 0.004])
    assert len(read(tmp_path / "ok/revisao-cega.csv")) == 40


def test_blind_review_is_paired_and_rejects_missing_judgments():
    from random import Random

    import benchmark_highlight_quality as quality

    rows = [dict(palavra="Haus", definicao="Gebäude", exemplo_anterior="A", exemplo_atual="B",
                 status_anterior="review_required", status_atual="accepted")]
    reviews = quality.blind(rows, Random(4))
    assert len(reviews) == 2 and "status_atual" not in reviews[0]
    with pytest.raises(ValueError):
        quality.score(rows, reviews, [1, 1])
    for row in reviews:
        row.update(dict.fromkeys(quality.FIELDS, "1"))
    result = quality.score(rows, reviews, [1, 1])
    assert result["anterior"]["false_rejections"] == 1
    assert result["paired_difference_95_pp"] == [100, 100]


def test_trial_reserves_before_call_and_stops_on_missing_cost():
    from decimal import Decimal
    from io import StringIO

    from run_highlight_trial import MODEL, Budget

    calls = []
    budget = Budget(StringIO(), Decimal("0.01"), Decimal(1), Decimal(1), lambda **kw: calls.append(kw))
    req = dict(model=MODEL, messages=[], response_format={}, num_retries=0)
    with pytest.raises(RuntimeError, match="exhausted"):
        budget(**req, max_tokens=10000)
    assert not calls
    with pytest.raises(RuntimeError, match="Missing"):
        budget(**req, max_tokens=50)
    assert len(calls) == 1 and budget.spent > 0


def test_text_trial_records_live_equivalent_cost_with_fake_transport(monkeypatch):
    from decimal import Decimal
    from io import StringIO
    from types import SimpleNamespace

    from run_highlight_trial import MODEL, Budget, trial

    monkeypatch.setattr("multilang.services.text_validation.CorpusLanguageIdentifier",
                        lambda: SimpleNamespace(detect=lambda *a, **kw: SimpleNamespace(reliable=False)))

    def complete(**kw):
        payload = (dict.fromkeys(["sense", "grammar", "part_of_speech"], "consistent")
                   if "definition_consistency" in str(kw["response_format"])
                   else dict(sentence="Der Bauer schlägt den Pflock ein.", alternative="Der Pflock hält das Zelt fest."))
        return dict(choices=[dict(message=dict(content=json.dumps(payload)))],
                    usage=dict(prompt_tokens=20, completion_tokens=10, cost=0.00002))

    budget = Budget(StringIO(), Decimal("0.01"), Decimal(1), Decimal(1), complete)
    settings = Settings(_env_file=None, text_generation_model=MODEL, highlight_de_candidates="dual")
    row, = trial([dict(palavra="Pflock", lema="Pflock", definicao="noun: kurzer Pfahl")], settings, budget)
    assert row["status"] == "accepted" and row["calls"] == 2 and row["tokens"] == 60
    assert Decimal(row["cost"]) == Decimal("0.00004")
