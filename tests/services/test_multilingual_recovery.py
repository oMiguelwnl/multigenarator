"""Offline regression probes for lexical, grammar and semantic gates."""

import json
from types import SimpleNamespace

import pytest

from multilang.domain.jobs import SupportedLanguage
from multilang.domain.lexicon import GroundingStatus, LexicalCardCandidate, LexicalProvenance
from multilang.services.generate_text_items import (
    GenerateTextItemsService,
    select_validated_example,
)
from multilang.services.morphology import OptionalStanzaMorphologicalAnalyzer
from multilang.services.provider_text_adapters import LiteLLMSentenceAdapter
from multilang.services.text_generation import (
    GeneratedSentence,
    GeneratedTranslation,
    TextGenerationService,
)
from multilang.services.text_validation import TextValidationService
from multilang.settings import Settings


def validator(check, words=None, **kwargs):
    analyzer = OptionalStanzaMorphologicalAnalyzer()
    def pipeline(_):
        return SimpleNamespace(sentences=[SimpleNamespace(words=words)])
    analyzer._pipelines = {lang.value: pipeline if words else None for lang in SupportedLanguage}
    return TextValidationService(
        morphological_analyzer=analyzer,
        language_identifier=SimpleNamespace(detect=lambda *a, **kw: SimpleNamespace(reliable=False)),
        definition_consistency_checker=check, require_definition_consistency=True, **kwargs)


def validate(service, lang, target, text, gloss):
    return service.validate(
        sentence=GeneratedSentence(text=text, target_language=lang, provenance={"source": "fixture"}),
        translation=GeneratedTranslation(text=text, target_language=lang, provenance={"source": "fixture"}),
        display_form=target, lemma=target, definitions_html=gloss, definition_language=lang,
        require_translation=False, require_study_form=lang == "de")


@pytest.mark.parametrize("lang,target,text,gloss,code", [
    ("es", "público", "Yo publico una historia nueva.", "noun: espectadores", "morphology_mismatch"),
    ("fr", "côte", "Ce mot est une cote.", "noun: rivage", "morphology_mismatch"),
    ("en", "book", "They book a room tonight.", "noun: printed work", "part_of_speech_mismatch"),
    ("pt", "canto", "Eu canto todos os dias.", "noun: esquina", "part_of_speech_mismatch"),
    ("de", "Zuhause", "Meine Familie ist gerne Zuhause.", "noun: Wohnung", "part_of_speech_mismatch"),
])
def test_local_conflicts_do_not_reach_judge(lang, target, text, gloss, code):
    calls = []
    form = {"es": "publico", "fr": "cote"}.get(lang, target)
    word = SimpleNamespace(text=form, lemma=form, upos="VERB", feats="VerbForm=Fin")
    service = validator(lambda r: calls.append(r) or {"decision": "consistent"}, [word])
    result = validate(service, lang, target, text, gloss)
    assert code in [flag.code.value for flag in result.validation_flags]
    assert not calls


@pytest.mark.parametrize("lang,subject,verb,text", [
    ("en", "She", "walk", "She walk home after school."),
    ("es", "Ella", "caminan", "Ella caminan por el parque."),
    ("fr", "Elle", "marchent", "Elle marchent dans le jardin."),
])
@pytest.mark.parametrize("number", ["Plur", "Sing", None])
def test_agreement_only_blocks_unambiguous_conflict(lang, subject, verb, text, number):
    calls = []
    words = [
        SimpleNamespace(text=subject, lemma=subject, upos="PRON", id=1, head=2, deprel="nsubj",
                        feats="Number=Sing|Person=3|PronType=Prs"),
        SimpleNamespace(text=verb, lemma=verb, upos="VERB", id=2, head=0, deprel="root",
                        feats=f"VerbForm=Fin|Person=3|Number={number}" if number else None),
    ]
    service = validator(lambda r: calls.append(r) or {"decision": "consistent"}, words)
    result = validate(service, lang, verb, text, "verb: fixture")
    assert [f.code.value for f in result.validation_flags] == (["grammar_mismatch"] if number == "Plur" else [])
    assert bool(calls) == (number != "Plur")


@pytest.mark.parametrize("language,word,first,second", [
    (SupportedLanguage.EN, "bank", "We sat on the river bank.", "The bank approved my loan today."),
    (SupportedLanguage.ES, "banco", "Nos sentamos en un banco.", "El banco aprobó mi préstamo."),
    (SupportedLanguage.FR, "place", "Cette place est encore libre.", "La place du village est animée."),
])
def test_alternative_is_checked_for_sense_before_repair(language, word, first, second):
    calls = []
    def complete(**kw):
        calls.append(kw)
        return {"choices": [{"message": {"content": json.dumps({"sentence": first, "alternative": second})}}]}
    generator = TextGenerationService(
        sentence_adapter=LiteLLMSentenceAdapter(Settings(_env_file=None,
            text_generation_model="openrouter/google/gemini-2.5-flash-lite"), completion_func=complete),
        translation_adapter=None)
    candidate = LexicalCardCandidate(submitted_form=word, display_form=word, lemma=word, lemma_key=word,
        definitions_html="noun: fixture", definition_language=language.value, translation_target_language=language.value,
        grounding_status=GroundingStatus.GROUNDED,
        provenance=LexicalProvenance(source="fixture", notes=["highlight_input=vocabulary"]))
    args = dict(candidate=candidate, deck_language=language, source_type="kindle-highlights")
    bundle = generator.generate_bundle(**args)
    checked = []
    def check(request):
        checked.append(request.sentence)
        return {"decision": "mismatch" if request.sentence == first else "consistent"}
    service = GenerateTextItemsService(job_repository=None, lexical_repository=None, text_repository=None,
        tatoeba_sentence_source=None,
        text_generation_service=generator, text_validation_service=validator(check))
    selected, result = select_validated_example(service._validate_bundle, bundle=bundle,
        seen_sentences=set(), job_id=None, item_key=None, rate_limiter=None, **args)
    assert checked == [first, second] and selected.sentence.text == second
    assert not result.validation_flags and len(calls) == 1
    assert calls[0]["response_format"]["json_schema"]["schema"]["required"] == ["sentence", "alternative"]
    repaired, result, count = service._attempt_repair_chain(
        **args, generated_bundle=bundle, validation=service._validate_bundle(bundle=bundle, **args),
        seen_sentences=set())
    assert count == 1 and repaired.sentence.text == second
    assert not result.validation_flags
    assert checked == [first, second, first, second]


def test_quoted_word_is_not_evidence_of_the_intended_sense():
    calls = []
    service = validator(lambda r: calls.append(r) or {"decision": "consistent"})
    result = validate(service, "en", "book", 'The verb "book" has four letters.', "verb: reserve")
    assert "banned_pattern" in [flag.code.value for flag in result.validation_flags]
    assert not calls
    assert not validate(service, "en", "book", 'She said, "I will book the tickets."', "verb: reserve").validation_flags


def test_stanza_accepts_canonical_accents_and_inflected_lemma():
    service = validator(lambda _: {"decision": "consistent"},
                        [SimpleNamespace(text="acheté", lemma="acheter", upos="VERB")])
    assert not validate(service, "fr", "acheter", "Il a acheté du pain.", "verb: acquérir").validation_flags
    service = validator(lambda _: {"decision": "consistent"},
                        [SimpleNamespace(text="co\u0302te", lemma="co\u0302te", upos="NOUN")])
    assert not validate(service, "fr", "côte", "Elle habite sur la côte.", "noun: rivage").validation_flags
    # A decomposed accent must not leave a second, matchable token behind.
    assert validate(service, "fr", "te", "Elle habite sur la côte.", "pronoun: toi").validation_flags


def test_coordinated_subject_does_not_trigger_singular_agreement():
    words = [
        SimpleNamespace(text="Ella", lemma="ella", upos="PRON", id=1, head=3, deprel="nsubj",
                        feats="Number=Sing|Person=3|PronType=Prs"),
        SimpleNamespace(text="Juan", lemma="Juan", upos="PROPN", id=2, head=1, deprel="conj"),
        SimpleNamespace(text="caminan", lemma="caminar", upos="VERB", id=3, head=0, deprel="root",
                        feats="VerbForm=Fin|Person=3|Number=Plur"),
    ]
    service = validator(lambda _: {"decision": "consistent"}, words)
    result = validate(service, "es", "caminar", "Ella y Juan caminan por el parque.", "verb: andar")
    assert not result.validation_flags


def test_individual_regeneration_requires_the_same_japanese_reading_as_batch():
    from multilang.services.regenerate_text_item import RegenerateTextItemService

    captured = {}
    service = RegenerateTextItemService(
        job_repository=None, lexical_repository=None, text_repository=None, text_generation_service=None,
        text_validation_service=SimpleNamespace(validate=lambda **kw: captured.update(kw)))
    candidate = SimpleNamespace(
        lemma="雨", display_form="雨", definitions_html="名詞 雨", definition_language="ja",
        korean_identity=None, spoken_form="あめ", provenance=SimpleNamespace(notes=["japanese_reading=あめ"]))
    service._validate_bundle(
        bundle=SimpleNamespace(sentence=SimpleNamespace(target_language="ja"), translation=SimpleNamespace()),
        candidate=candidate, deck_language=SupportedLanguage.JA, source_type="kindle-highlights")
    assert captured.get("japanese_reading") == "あめ"


@pytest.mark.parametrize("lang,text,valid", [
    ("es", "El caso sigue abierto hoy.", False),
    ("pt", "Esse caso foi encerrado hoje.", False),
    ("es", "Las casas tienen ventanas grandes.", True),
    ("pt", "As casas têm janelas grandes.", True),
])
def test_fallback_does_not_treat_noun_gender_as_arbitrary_suffix(lang, text, valid):
    calls = []
    service = validator(lambda r: calls.append(r) or {"decision": "consistent"})
    result = validate(service, lang, "casa", text, "noun: lugar")
    assert bool(result.validation_flags) != valid
    assert bool(calls) == valid


def test_unparsed_pronoun_agreement_requires_clear_subject_evidence():
    words = [
        SimpleNamespace(text="Elle", lemma="elle", upos="PRON", id=1, head=None, deprel=None,
                        feats="Number=Sing|Person=3|PronType=Prs|Case=Nom"),
        SimpleNamespace(text="marchent", lemma="marcher", upos="VERB", id=2, head=None, deprel=None,
                        feats="VerbForm=Fin|Person=3|Number=Plur"),
    ]
    service = validator(lambda r: {"decision": "consistent"}, words)
    result = validate(service, "fr", "marcher", "Elle marchent dans le jardin.", "verb: avancer")
    assert [f.code.value for f in result.validation_flags] == ["grammar_mismatch"]
    words[0].feats = "Number=Sing|Person=3|PronType=Prs|Case=Acc"
    assert not validate(service, "fr", "marcher", "Elle marchent dans le jardin.", "verb: avancer").validation_flags


@pytest.mark.parametrize("lang,lemma,verb,text", [
    ("en", "happen", "happen", "They happen the event tomorrow."),
    ("fr", "obéir", "obéissent", "Ils obéissent leurs parents chaque jour."),
    ("es", "carecer", "carecen", "Ellos carecen recursos para estudiar."),
])
def test_government_requires_an_attached_direct_object(lang, lemma, verb, text):
    words = [
        SimpleNamespace(id=1, head=0, text=verb, lemma=lemma, upos="VERB", deprel="root"),
        SimpleNamespace(id=2, head=1, text="object", lemma="object", upos="NOUN", deprel="obj"),
    ]
    calls = []
    service = validator(lambda r: calls.append(r) or {"decision": "consistent"}, words)
    result = validate(service, lang, lemma, text, "verb: fixture")
    assert [f.code.value for f in result.validation_flags] == ["grammar_mismatch"]
    assert not calls
    words[1].head = 3
    assert not validate(service, lang, lemma, text, "verb: fixture").validation_flags
