"""Offline regressions for the Musgrave recovery paths."""
import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from multilang.domain.definitions import DefinitionConsistencyRequest, DefinitionConsistencyVerdict
from multilang.domain.exporting import ExportCardIdentity, ExportCardRow, match_highlight_guids
from multilang.services.provider_retry import (
    ProviderCircuitBreaker,
    ProviderRetryContext,
    retry_provider_call,
)
from multilang.services.provider_text_adapters import LiteLLMSentenceAdapter
from multilang.services.text_generation import SentenceGenerationRequest
from multilang.settings import Settings


def adapter(payload, calls, strategy="dual"):
    def complete(**kwargs):
        calls.append(kwargs)
        return {"choices": [{"message": {"content": json.dumps(payload)}}],
                "usage": {"prompt_tokens": 31, "completion_tokens": 6, "cost": 0.00014}}

    return LiteLLMSentenceAdapter(Settings(
        _env_file=None, text_generation_model="openrouter/google/gemini-2.5-flash-lite",
        highlight_de_candidates=strategy,
    ), completion_func=complete)


def test_cached_structured_mismatch_retains_grammar_and_part_of_speech():
    from multilang.services.text_generation import TextGenerationService

    calls, entries = [], {}
    provider = adapter(dict(sense="consistent", grammar="mismatch", part_of_speech="mismatch"), calls)
    cache = SimpleNamespace(get=entries.get, put=lambda key, value, **kw: entries.update({
        key: SimpleNamespace(response=json.loads(json.dumps(value))),
    }))
    service = TextGenerationService(sentence_adapter=provider, translation_adapter=None, provider_cache=cache)
    request = DefinitionConsistencyRequest(
        source_language="fr", definition_language="fr", display_form="marche", lemma="marche",
        definition="Nom. Déplacement à pied.", sentence="Elle marche dans le parc.",
    )
    live = service.review_definition(request)
    cached = service.review_definition(request)
    assert len(calls) == 1
    assert live == cached and cached.assessment.grammar == cached.assessment.part_of_speech == "mismatch"


def test_invalid_verdict_releases_probe():
    circuit = ProviderCircuitBreaker(failure_threshold=1, cooldown_seconds=1)
    context = ProviderRetryContext(provider="offline", operation="definition_consistency")
    circuit.record_failure(context, now=0)
    with pytest.raises(ValidationError):
        retry_provider_call(lambda: DefinitionConsistencyVerdict.model_validate({"extra": "403"}),
                            context=context, circuit_breaker=circuit, monotonic_clock=lambda: 2)
    assert circuit.state_for(context) == "closed"


@pytest.mark.parametrize("field,value", [("sense", "mismatch"), ("part_of_speech", "uncertain"), ("grammar", "mismatch")])
def test_german_review_requires_all_three_criteria(field, value):
    calls = []
    payload = dict.fromkeys(("sense", "part_of_speech", "grammar"), "consistent")
    payload[field] = value
    result = adapter(payload, calls).review_definition(DefinitionConsistencyRequest(
        study_form=True, source_language="de", definition_language="de", display_form="neben", lemma="neben",
        definition="Präp. Zusätzlich zu", sentence="Neben dem Buch liegt ein Stift.",
    ))
    assert result.decision == value
    assert result.provenance["estimated_cost"] == 0.00014
    assert set(calls[0]["response_format"]["json_schema"]["schema"]["required"]) == set(payload)


@pytest.mark.parametrize("strategy", ["single", "dual", "on_repair"])
def test_strategy_uses_complete_alternative_only_when_requested(strategy):
    calls = []
    payload = {"sentence": "Ich sage, dass ich komme.", "alternative": "Heute gehe ich nach Hause."}
    request = SentenceGenerationRequest(display_form="ich", lemma="ich", target_language="de",
                                        translation_target_language="de", require_study_form=True,
                                        source_type="kindle-highlights", definitions_html="Pron. Sprecher")
    result = adapter(payload, calls, strategy).generate_sentence(request)
    assert result.sentence == payload["alternative" if strategy == "dual" else "sentence"]
    assert len(calls) == 1


def test_update_preserves_only_matching_notes_and_refuses_ambiguity():
    def row(job, index, key):
        return ExportCardRow(identity=ExportCardIdentity(language="de", source_type="kindle-highlights",
                             job_id=job, item_key=key, lemma_key="bank", sort_index=index),
                             word="Bank", front_of_card="Bank", definitions="Sitz", example_sentence="Hier steht eine Bank.")
    old, current, new = row("old", 1, "a"), row("new", 2, "a"), row("new", 1, "b")
    result = match_highlight_guids([current, new], [old])
    assert [r.note_guid for r in result] == [old.note_guid, new.note_guid]
    with pytest.raises(ValueError):
        match_highlight_guids([current], [old, old])
    with pytest.raises(ValueError):
        match_highlight_guids([current], [old], current_senses={"a": "finance"}, previous_senses={"a": "seat"})
    with pytest.raises(ValueError):
        match_highlight_guids([current.model_copy(update={"definitions": "Geldinstitut"})], [old])


def test_lexical_preview_only_uses_local_records(tmp_path, monkeypatch):
    from multilang.domain.jobs import SupportedLanguage
    from multilang.studio.sources import _lexical_preview

    monkeypatch.setenv("MULTILANG_LEXICON_DATA_DIR", str(tmp_path))
    (tmp_path / "de").mkdir()
    (tmp_path / "de/lexical-index.json").write_text("{}", encoding="utf8")
    candidate = SimpleNamespace(lemma_key="haus", display_form="Haus")
    result = _lexical_preview([candidate], SupportedLanguage.DE)
    assert result["lexical_missing"] == 1
    assert result["lexical_ready"] == 0


def test_invalid_response_still_records_billed_usage_once():
    from multilang.services.text_generation import TextGenerationService

    calls, logs = [], []
    service = TextGenerationService(sentence_adapter=adapter({"decision": "consistent"}, calls),
                                    translation_adapter=None, provider_call_logger=SimpleNamespace(insert=logs.append))
    with pytest.raises(ValidationError):
        service.review_definition(DefinitionConsistencyRequest(
            study_form=True, source_language="de", definition_language="de", display_form="bei", lemma="bei",
            definition="Präp. Zeitspanne", sentence="Wir treffen uns bei meiner Tante.",
        ), job_id="sample", item_key="target")
    assert len(calls) == len(logs) == 1
    assert logs[0].estimated_cost == 0.00014 and logs[0].total_tokens == 37
    assert logs[0].status == "failure"


def test_uncertain_verdict_preserves_saved_text_for_review():
    from multilang.domain.text_quality import (
        ConfidenceLabel,
        ValidationFlag,
        ValidationFlagCode,
        ValidationStatus,
    )
    from multilang.services.text_validation import TextValidationResult

    for code in (ValidationFlagCode.DEFINITION_UNCERTAIN, ValidationFlagCode.DEFINITION_CHECK_UNAVAILABLE):
        result = TextValidationResult(validation_status=ValidationStatus.FAILED,
                                      validation_flags=[ValidationFlag(code=code, detail="review")],
                                      confidence_score=0, confidence_label=ConfidenceLabel.LOW)
        assert not result.needs_text_repair


@pytest.mark.parametrize("language", ["es", "fr", "pt", "zh", "ja", "ru"])
def test_shared_review_does_not_apply_german_rules(language):
    calls = []
    response = dict(sense="consistent", grammar="consistent", part_of_speech="mismatch")
    result = adapter(response, calls).review_definition(DefinitionConsistencyRequest(
        source_language=language, definition_language="pt", display_form="a", lemma="a",
        definition="example", sentence="a sample sentence",
    ))
    assert result.decision == "mismatch"
    assert "neben" not in calls[0]["messages"][0]["content"]


@pytest.mark.parametrize("source", ["word-list", "kindle-highlights"])
def test_guid_matches_are_scoped_to_language_source_and_reading(source):
    def row(language, job, reading=None):
        return ExportCardRow(identity=ExportCardIdentity(language=language, source_type=source,
                             job_id=job, item_key="a", lemma_key="a", sort_index=1),
                             word="a", word_reading=reading, front_of_card="a", definitions="def",
                             example_sentence="sample")

    old = row("es", "old")
    assert match_highlight_guids([row("es", "new")], [old])[0].note_guid == old.note_guid
    with pytest.raises(ValueError):
        match_highlight_guids([row("fr", "new")], [old])
    with pytest.raises(ValueError):
        match_highlight_guids([row("ja", "new", "あ")], [row("ja", "old", "い")])
    with pytest.raises(ValueError):
        match_highlight_guids([row("ko", "new")], [row("ko", "old")])
