"""Editorial contrast probes, not an independent accuracy estimate."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from multilang.domain.jobs import SupportedLanguage
from multilang.domain.text_quality import TextProvenance
from multilang.services.lexical_grounding import LexicalGroundingService
from multilang.services.lexical_lookup import LexicalRecord
from multilang.services.text_generation import GeneratedSentence, GeneratedTranslation
from multilang.services.text_validation import TextValidationService

PAIRS = json.loads(Path(__file__).with_name("de_highlight_pairs.json").read_text(encoding="utf8"))


def validate(word, definition, text, study=True, lemma=None, metadata=None):
    checks = []
    validator = TextValidationService(
        language_identifier=SimpleNamespace(
            detect=lambda *a, **kw: SimpleNamespace(reliable=False)
        ),
        morphological_analyzer=SimpleNamespace(
            contains_target_lemma=lambda **kw: SimpleNamespace(reliable=False)
        ),
        require_definition_consistency=True,
        definition_consistency_checker=lambda req: checks.append(req) or {"decision": "consistent"},
    )
    provenance = TextProvenance(source="fixture", metadata=metadata or {})
    result = validator.validate(
        sentence=GeneratedSentence(text=text, target_language="de", provenance=provenance),
        translation=GeneratedTranslation(text=text, target_language="de", provenance=provenance),
        display_form=word,
        lemma=lemma or word,
        require_translation=False,
        require_study_form=study,
        definition_language="de",
        definitions_html=definition,
        min_sentence_tokens=4,
        max_sentence_tokens=14,
    )
    return [f.code.value for f in result.validation_flags], checks


@pytest.mark.parametrize("word,definition,bad,good", PAIRS, ids=[r[0] for r in PAIRS])
def test_contrasts_before_paid_check(word, definition, bad, good):
    flags, checks = validate(word, definition, bad)
    assert flags and not checks
    flags, checks = validate(word, definition, good)
    assert not flags and len(checks) == 1


@pytest.mark.parametrize(
    "word,definition,text",
    [
        ("aufzuzeichnen", "verb: aufnehmen", "Ich werde versuchen, die Musik aufzuzeichnen."),
        ("aufzuzeichnen", "verb: aufnehmen", "Ich muss lernen, Gespräche aufzuzeichnen."),
        ("aufzuzeichnen", "verb: aufnehmen", "Ich werde morgen beginnen die Musik aufzuzeichnen."),
        ("daran", "adverb: sich erinnern", "Ich dachte daran, die Tür zu schließen."),
        ("neben", "preposition: räumlich", "Neben dem Haus steht ein Baum."),
        ("das", "article: bestimmter Artikel", "Heute ist das Wetter besonders schön."),
        ("Tode", "noun: Tod", "Die Geschichte erzählt vom Tode des Königs."),
        (
            "kariertes",
            "adjective: mit Karos",
            "Das besonders schön karierte Kleid ersetzt mein kariertes Hemd.",
        ),
    ],
)
def test_other_constructions_still_reach_judge(word, definition, text):
    assert validate(word, definition, text)[1]


def test_non_study_profile_unchanged():
    assert validate("das", "article: bestimmter Artikel", "Das ist mein neues Fahrrad.", False)[1]


def test_wrong_sense_is_blocked_at_ingest():
    record = LexicalRecord(
        term="allem",
        display_form="allem",
        lemma="alle",
        part_of_speech="adverb",
        definition_language="de",
        definitions=["leer, nicht mehr vorrätig"],
        ipa="[a]",
    )
    service = LexicalGroundingService(SimpleNamespace(lookup=lambda **kw: record))
    result = service.ground_highlight_candidate(
        language=SupportedLanguage.DE,
        candidate=SimpleNamespace(
            item_key="highlight-vocabulary-de-123", display_form="allem", lemma_key="allem"
        ),
    )
    assert result.warning_code == "highlight_sense_conflict"
    assert not result.definitions_html


@pytest.mark.parametrize(
    ("form", "lemma", "old", "new"),
    [
        ("versetzen", "versetzen", "vor einer Stelle zu einer anderen bewegen", "von einer Stelle"),
        (
            "ausstreckend",
            "ausstrecken",
            "einen Körperteil möglichst gerade von Körper wegbewegen",
            "vom Körper",
        ),
    ],
)
def test_lexical_fixes_are_local_and_attributed(form, lemma, old, new):
    record = LexicalRecord(
        term=form,
        display_form=form,
        lemma=lemma,
        part_of_speech="verb",
        definition_language="de",
        definitions=[old],
        ipa="[a]",
    )
    service = LexicalGroundingService(SimpleNamespace(lookup=lambda **kw: record))
    result = service.ground_highlight_candidate(
        language=SupportedLanguage.DE,
        candidate=SimpleNamespace(
            item_key="highlight-vocabulary-de-123", display_form=form, lemma_key=form
        ),
    )
    assert record.definitions == [old]
    assert new in result.definitions_html
    assert "de_gloss_correction=v1" in result.provenance.notes


def test_prefers_correct_agreement_before_charging_for_review():
    from multilang.services.provider_text_adapters import LiteLLMSentenceAdapter
    from multilang.services.text_generation import SentenceGenerationRequest, SentenceRepairContext
    from multilang.settings import Settings

    calls = []

    def complete(**kw):
        calls.append(kw)
        data = dict(
            sentence="Der altmodischer Hut sieht gut aus.",
            alternative="Ein altmodischer Hut liegt im Schrank.",
        )
        return {"choices": [{"message": {"content": json.dumps(data)}}]}

    adapter = LiteLLMSentenceAdapter(
        Settings(
            _env_file=None,
            highlight_de_candidates="dual",
            text_generation_model="openrouter/google/gemini-2.5-flash-lite",
        ),
        completion_func=complete,
    )
    request = SentenceGenerationRequest(
        target_language="de",
        translation_target_language="de",
        source_type="kindle-highlights",
        require_study_form=True,
        display_form="altmodischer",
        lemma="altmodisch",
        definitions_html="adjective: aus der Mode",
        repair_context=SentenceRepairContext(
            rejected_sentence="Ein alter Hut.", rejection_codes=("missing_target_lemma",)
        ),
    )
    result = adapter.generate_sentence(request)
    assert result.sentence.startswith("Ein altmodischer") and result.provenance["used_alternative"]
    prompt = calls[0]["messages"][1]["content"]
    assert "männlichen Nomen" in prompt and "Einbettung" in prompt


@pytest.mark.parametrize(
    ("word", "gloss", "text"),
    [
        ("aufzuzeichnen", "verb: aufnehmen", "Ich werde morgen probieren die Musik aufzuzeichnen."),
        ("aufzuzeichnen", "verb: aufnehmen", "Ich werde gebeten den Vortrag aufzuzeichnen."),
        ("aufzuzeichnen", "verb: aufnehmen", "Er wird aufgefordert die Szene aufzuzeichnen."),
        ("Tode", "noun: Ende des Lebens", "Die Zahl der Tode stieg deutlich an."),
        ("das", "article: bestimmtes Nomen", "Das ist mein Haus und das ist dein Haus."),
    ],
)
def test_no_naive_rejection_of_ambiguous_structure(word, gloss, text):
    if word == "das":
        assert validate(word, gloss, text)[0] == ["missing_target_lemma"]
    else:
        assert validate(word, gloss, text)[1]


@pytest.mark.parametrize(
    ("word", "definition", "expected"),
    [
        ("daran", "adverb: unmittelbare Berührung", "Kontakt"),
        ("daran", "adverb: Bezug auf einen Gedanken", ""),
        ("treten", "verb: mit der Fußsohle berühren", "Fläche"),
        ("treten", "verb: den Ball schießen", ""),
        ("welcher", "pronoun: Indefinitpronomen für unzählbare Dinge", "Frage"),
        ("Maße", "noun: Einheit, in der etwas gemessen wird", "Maßeinheiten"),
        ("Maße", "noun: Abmessungen", ""),
    ],
)
def test_guidance_is_bound_to_the_lexical_sense(word, definition, expected):
    from multilang.services.german_study import construction_hint

    hint = construction_hint(word, word, definition)
    assert expected in hint if expected else not hint


@pytest.mark.parametrize(
    ("word", "definition", "text"),
    [
        ("aufzuzeichnen", "verb: aufnehmen", "Wir müssen die wichtigsten Punkte aufzuzeichnen."),
        ("aufzuzeichnen", "verb: aufnehmen", "Wir können die schönen Ölgemälde aufzuzeichnen."),
        ("neben", "preposition: zusätzlich zu", "Neben dem roten Auto steht ein Fahrrad."),
    ],
)
def test_inflected_context_stops_before_provider(word, definition, text):
    flags, checks = validate(word, definition, text)
    assert flags and not checks


@pytest.mark.parametrize(
    ("form", "lemma", "gloss", "negative", "positive"),
    [
        (
            "graben",
            "graben",
            "verb: eine Vertiefung ausheben",
            "Die Kinder wollen einen tiefen Graben.",
            "Die Kinder graben im Garten ein Loch.",
        ),
        (
            "essen",
            "essen",
            "verb: Nahrung aufnehmen",
            "Das Essen schmeckt uns sehr gut.",
            "Essen müssen wir heute früher als sonst.",
        ),
        (
            "Kraft",
            "Kraft",
            "noun: Stärke",
            "Die Maschine hat\nkraft\nfür schwere Arbeiten.",
            "Die Übung kostet viel Kraft.",
        ),
        (
            "Unentschlossenes",
            "Unentschlossenes",
            "noun: Zeichen der Unsicherheit",
            "Er zeigte ein unentschlossenes Zögern.",
            "Sein Blick hatte etwas Unentschlossenes.",
        ),
        (
            "abzuschreiten",
            "abschreiten",
            "verb: mit Schritten messen",
            "Die Fläche muss von uns noch einmal abzuschreiten.",
            "Sie begann, die Strecke abzuschreiten.",
        ),
        (
            "abzuholen",
            "abholen",
            "verb: jemanden holen",
            "Wir müssen das Kind abzuholen.",
            "Wir müssen versuchen, das Kind abzuholen.",
        ),
        (
            "Ansicht",
            "Ansicht",
            "noun: Meinung",
            "Meine Ansicht nach ist es zu spät.",
            "Meiner Ansicht nach ist es zu spät.",
        ),
        (
            "Meinung",
            "Meinung",
            "noun: Auffassung",
            "Seine Meinung nach stimmt die Rechnung.",
            "Seiner Meinung nach stimmt die Rechnung.",
        ),
        (
            "Maße",
            "Maß",
            "noun: Einheit, in der etwas gemessen wird",
            "Die Maße des Stoffes sind ausreichend.",
            "Meter und Zentimeter sind Maße für Längen.",
        ),
        (
            "Heizung",
            "Heizung",
            "noun: Prozess des Heizens",
            "Die Heizung des Hauses ist defekt.",
            "Die Heizung der Räume dauert lange.",
        ),
        (
            "aufzuzeichnen",
            "aufzeichnen",
            "verb: etwas auf etwas zeichnen",
            "Sie versucht, die wichtigen Fakten aufzuzeichnen.",
            "Er versucht, die Umrisse auf Papier aufzuzeichnen.",
        ),
        (
            "Schritte",
            "Schritt",
            "noun: Aufsetzen eines Fußes",
            "Die nächsten Schritte sind für das Projekt entscheidend.",
            "Ich hörte Schritte auf der Treppe.",
        ),
        (
            "selbst",
            "selbst",
            "particle: auch, sogar",
            "Er hat sich selbst geholfen.",
            "Selbst der Lehrer konnte die Frage nicht beantworten.",
        ),
    ],
)
def test_holdout_contrasts(form, lemma, gloss, negative, positive):
    flags, checks = validate(form, gloss, negative, lemma=lemma)
    assert flags and not checks
    flags, checks = validate(form, gloss, positive, lemma=lemma)
    assert not flags and checks


@pytest.mark.parametrize(
    ("word", "definition", "sentence"),
    [
        ("Graben", "noun: Vertiefung", "Dort liegt ein tiefer Graben."),
        ("Heizung", "noun: Heizgerät", "Die Heizung ist schon wieder defekt."),
        ("Ansicht", "noun: Meinung", "Ich ändere meine Ansicht nach dem Gespräch."),
        ("Laufen", "noun: Bewegung", "Das Laufen macht mir große Freude."),
        ("abzuholen", "verb: holen", "Wir werden gebeten, die Kinder abzuholen."),
        ("aufzuzeichnen", "verb: dokumentieren", "Wir versuchen, die Fakten aufzuzeichnen."),
        (
            "neben",
            "preposition: zusätzlich zu",
            "Neben dem Studium engagiert sie sich ehrenamtlich.",
        ),
    ],
)
def test_holdout_context_preserved(word, definition, sentence):
    flags, checks = validate(word, definition, sentence)
    assert not flags and checks


@pytest.mark.parametrize(
    "first",
    [
        "Die alten\nTruhen enthielten viele Kostbarkeiten.",
        "Die Truhen enthalten viele kostbarkeiten.",
    ],
)
def test_whitespace_normalized_without_changing_noun_case(first):
    from multilang.services.provider_text_adapters import LiteLLMSentenceAdapter
    from multilang.services.text_generation import SentenceGenerationRequest
    from multilang.settings import Settings

    def complete(**kw):
        data = dict(sentence=first, alternative="Im Schrank liegen\nviele wertvolle Kostbarkeiten.")
        return {"choices": [{"message": {"content": json.dumps(data)}}]}

    adapter = LiteLLMSentenceAdapter(
        Settings(
            _env_file=None,
            highlight_de_candidates="dual",
            text_generation_model="openrouter/google/gemini-2.5-flash-lite",
        ),
        completion_func=complete,
    )
    request = SentenceGenerationRequest(
        target_language="de",
        translation_target_language="de",
        source_type="kindle-highlights",
        require_study_form=True,
        display_form="Kostbarkeiten",
        lemma="Kostbarkeit",
        definitions_html="noun: etwas Wertvolles",
    )
    result = adapter.generate_sentence(request)
    assert result.sentence == (
        "Die alten Truhen enthielten viele Kostbarkeiten."
        if "Truhen enthielten" in first
        else "Im Schrank liegen viele wertvolle Kostbarkeiten."
    )
    assert "\n" not in (result.alternative or "")


@pytest.mark.parametrize(
    "target,lemma,gloss,text,parse,expected",
    [
        (
            "ward",
            "werden",
            "verb: eine Entwicklung durchmachen",
            "Das Feld ward gestern bestellt.",
            "Das/DET/det/2 Feld/NOUN/nsubj:pass/5 ward/AUX/aux:pass/5 gestern/ADV/advmod/5 bestellt/VERB/root/0",
            "definition_mismatch",
        ),
        (
            "abzuholen",
            "abholen",
            "verb: holen",
            "Er muss mich später abzuholen.",
            "Er/PRON/nsubj/5 muss/AUX/aux/5 mich/PRON/obj/5 später/ADV/advmod/5 abzuholen/VERB/root/0",
            "grammar_mismatch",
        ),
        (
            "abzuholen",
            "abholen",
            "verb: holen",
            "Er muss versuchen mich abzuholen.",
            "Er/PRON/nsubj/3 muss/AUX/aux/3 versuchen/VERB/root/0 mich/PRON/obj/5 abzuholen/VERB/xcomp/3",
            None,
        ),
        (
            "lauschte",
            "lauschen",
            "verb: heimlich einem Gespräch folgen",
            "Sie lauschte dem Rauschen aufmerksam.",
            "Sie/PRON/nsubj/2 lauschte/VERB/root/0 dem/DET/det/4 Rauschen/NOUN/obl:arg/2 aufmerksam/ADV/advmod/2",
            "definition_mismatch",
        ),
        (
            "Räume",
            "Raum",
            "noun: geometrische Größe",
            "Die Räume des Schlosses glänzen.",
            "Die/DET/det/2 Räume/NOUN/nsubj/5 des/DET/det/4 Schlosses/NOUN/nmod/2 glänzen/VERB/root/0",
            "definition_mismatch",
        ),
        (
            "untereinander",
            "untereinander",
            "adverb: in einer Gruppe aufeinander bezogen",
            "Die Kinder saßen direkt untereinander.",
            "Die/DET/det/2 Kinder/NOUN/nsubj/3 saßen/VERB/root/0 direkt/ADV/advmod/3 untereinander/ADV/advmod/3",
            "definition_uncertain",
        ),
        (
            "untereinander",
            "untereinander",
            "adverb: in einer Gruppe aufeinander bezogen",
            "Die Kinder halfen untereinander gern.",
            "Die/DET/det/2 Kinder/NOUN/nsubj/3 halfen/VERB/root/0 untereinander/ADV/advmod/3 gern/ADV/advmod/3",
            None,
        ),
        (
            "Zuhause", "Zuhause", "noun: Wohnung", "Zuhause spiele ich gerne Klavier.",
            "Zuhause/ADV/advmod/2 spiele/VERB/root/0 ich/PRON/nsubj/2 gerne/ADV/advmod/2 Klavier/NOUN/obj/2",
            "part_of_speech_mismatch",
        ),
        (
            "Zuhause", "Zuhause", "noun: Wohnung", "Das Zuhause meiner Eltern ist schön.",
            "Das/DET/det/2 Zuhause/NOUN/nsubj/6 meiner/DET/det/4 Eltern/NOUN/nmod/2 ist/AUX/cop/6 schön/ADJ/root/0",
            None,
        ),
        (
            "tauschen", "tauschen", "verb: Etwas gegen etwas anderes geben",
            "Wir tauschen die Bücher heute ein.",
            "Wir/PRON/nsubj/2 tauschen/VERB/root/0 Bücher/NOUN/obj/2 ein/ADP/compound:prt/2",
            "missing_target_lemma",
        ),
        (
            "tauschen", "tauschen", "verb: Etwas gegen etwas anderes geben",
            "Wir tauschen ein Buch gegen zwei Hefte.",
            "Wir/PRON/nsubj/2 tauschen/VERB/root/0 ein/DET/det/4 Buch/NOUN/obj/2",
            None,
        ),
        (
            "steht", "aufstehen", "verb: Sich erheben",
            "Er steht morgens sehr früh auf.",
            "Er/PRON/nsubj/2 steht/VERB/root/0 auf/ADP/compound:prt/2",
            None,
        ),
    ],
)
def test_german_dependency_scope(monkeypatch, target, lemma, gloss, text, parse, expected):
    words = []
    for i, token in enumerate(parse.split(), 1):
        value, pos, dep, head = token.split("/")
        start = text.index(value)
        words.append(
            SimpleNamespace(
                id=i,
                text=value,
                upos=pos,
                head=int(head),
                deprel=dep,
                start_char=start,
                end_char=start + len(value),
                lemma={
                    "muss": "müssen",
                    "saßen": "sitzen",
                    "Hauses": "Haus",
                    "Schlosses": "Schloß",
                }.get(value, value),
            )
        )
    monkeypatch.setattr(
        "multilang.services.german_study.load_syntax",
        lambda root: lambda sentence: SimpleNamespace(sentences=[SimpleNamespace(words=words)]),
        raising=False,
    )
    flags, checks = validate(target, gloss, text, lemma=lemma)
    assert flags == ([expected] if expected else [])
    assert bool(checks) == (expected is None)


def test_parser_is_reused_and_no_implicit_download(tmp_path, monkeypatch):
    from multilang.services import language_models
    from multilang.services.german_study import load_syntax

    calls = []

    def load(*args, **kwargs):
        calls.append(args)
        return lambda text: text

    monkeypatch.setattr(language_models, "load_stanza_pipeline", load)
    assert not load_syntax(tmp_path) and not calls
    parser = tmp_path / "de/depparse/combined_nocharlm.pt"
    parser.parent.mkdir(parents=True)
    parser.touch()
    (tmp_path / "de.manifest.json").touch()
    assert load_syntax(tmp_path)("same") == "same"
    assert load_syntax(tmp_path)("second") == "second"
    assert len(calls) == 1
    parser.write_bytes(b"changed")
    assert load_syntax(tmp_path)
    assert len(calls) == 2


def test_unavailable_optional_parser_falls_back_without_bypassing_judge(monkeypatch):
    from multilang.services.german_study import syntax_issue

    def fail(text):
        raise RuntimeError("offline")

    monkeypatch.setattr("multilang.services.german_study.load_syntax", lambda root: fail)
    flags, checks = validate("Haus", "noun: Gebäude", "Das Haus steht am Waldrand.")
    assert not flags and len(checks) == 1
    assert (
        syntax_issue(fail, "Haus", "Haus", "Das Haus steht am Waldrand.", "noun: Gebäude") is None
    )


@pytest.mark.parametrize(("word", "gloss", "bad", "good"), [
    ("fror", "verb: Unter Kälte leiden", "Das Wasser fror zu Eis.", "Ohne Mantel fror der Wanderer am Bahnhof."),
    ("fror", "verb: zu Eis werden", "Ich fror vor Kälte.", "Das Wasser fror zu Eis."),
    ("anschließen", "verb: Ein Gerät mit einer Stromquelle verbinden", "Wir müssen den Drucker an den Computer anschließen.", "Wir müssen den Herd ans Stromnetz anschließen."),
    ("erreichte", "verb: An einem Ziel ankommen", "Das Team erreichte das Finale mit Bravour.", "Der Zug erreichte den Bahnhof um fünf Uhr."),
])
def test_everyday_sense_contrasts(word, gloss, bad, good):
    flags, checks = validate(word, gloss, bad)
    assert "definition_mismatch" in flags and not checks
    assert validate(word, gloss, good)[1]


def test_computer_connection_is_valid_for_a_data_link():
    assert validate("anschließen","verb: mit einem Computer verbinden",
                    "Wir müssen den Drucker an den Computer anschließen.")[1]


def test_german_highlight_does_not_inherit_lemma_pronunciation():
    record = LexicalRecord(term="günstig", display_form="günstig", lemma="günstig",
                           part_of_speech="adjective", definition_language="de",
                           definitions=["Preiswert"], ipa="/ˈɡʏnstɪç/")
    service = LexicalGroundingService(SimpleNamespace(lookup=lambda **kw: record))
    def ground(form):
        return service.ground_highlight_candidate(
            language=SupportedLanguage.DE,
            candidate=SimpleNamespace(item_key="highlight-vocabulary-de-123",
                                      display_form=form, lemma_key="günstig"))
    different = ground("günstiger")
    assert different.display_form == "günstiger"
    assert different.ipa is None and not different.provenance.pronunciation.authoritative
    assert different.warning_code == "pronunciation_review_required"
    assert ground("günstig").ipa == record.ipa == "/ˈɡʏnstɪç/"


@pytest.mark.parametrize(("form", "lemma", "definition", "expected"), [
    ("günstiger", "günstig", "adjective: Preiswerter als etwas anderes", "Komparativ"),
    ("braten", "braten", "verb: In heißem Fett garen", "Infinitiv am Satzende"),
    ("tauschen", "tauschen", "verb: Etwas gegen etwas anderes geben", "Verbpartikel"),
])
def test_german_form_prompt(form, lemma, definition, expected):
    from multilang.services.provider_text_adapters import _sentence_prompt
    from multilang.services.text_generation import SentenceGenerationRequest

    prompt = _sentence_prompt(SentenceGenerationRequest(
        target_language="de", translation_target_language="de", source_type="kindle-highlights",
        require_study_form=True, display_form=form, lemma=lemma, definitions_html=definition))
    assert expected in prompt
    if form == "günstiger":
        assert "männlichen Nomen" not in prompt


@pytest.mark.parametrize(("word", "definition", "text", "code"), [
    ("tropfen", "verb: Tropfen fallen lassen", "Der Wasserhahn muss tropfen.", "sentence_too_short"),
    ("Zuhause", "noun: Wohnung", "Zuhause ist es am schönsten.", "part_of_speech_mismatch"),
    ("Zuhause", "noun: Wohnung", "Mein Zuhause liegt direkt am Fluss.", None),
    ("Zuhause", "noun: Wohnung", "Zuhause ist für mich ein sicherer Ort.", None),
    ("reden", "verb: sprechen", "Wir reden heute nach der Arbeit mit unseren Freunden über die lange Reise.", "sentence_too_long"),
])
def test_study_checks_precede_paid_review(word, definition, text, code):
    flags, calls = validate(word, definition, text)
    assert flags == ([code] if code else [])
    assert len(calls) == int(code is None)


def test_study_prefers_natural_alternative_and_keeps_the_other_for_validation():
    from multilang.services.provider_text_adapters import LiteLLMSentenceAdapter
    from multilang.services.text_generation import SentenceGenerationRequest
    from multilang.settings import Settings

    first = "Wir müssen über das Problem reden."
    second = "Wir reden heute über unsere Reise."
    def complete(**kwargs):
        return {"choices": [{"message": {"content": json.dumps(
            {"sentence": first, "alternative": second})}}]}
    adapter = LiteLLMSentenceAdapter(Settings(
        _env_file=None, text_generation_model="openrouter/google/gemini-2.5-flash-lite",
        highlight_de_candidates="dual"), completion_func=complete)
    request = SentenceGenerationRequest(
        target_language="de", translation_target_language="de", source_type="kindle-highlights",
        require_study_form=True, display_form="reden", lemma="reden", definitions_html="verb: sprechen")
    result = adapter.generate_sentence(request)
    assert (result.sentence, result.alternative) == (second, first)


def test_exact_highlight_record_preferred_over_base_form():
    base = LexicalRecord(term="braten", display_form="braten", lemma="braten",
                         part_of_speech="verb", definition_language="de",
                         definitions=["In Fett garen"], ipa="/ˈbʁaːtn̩/")
    exact = base.model_copy(update={"term": "brät", "display_form": "brät", "ipa": "/bʁɛːt/"})
    service = LexicalGroundingService(SimpleNamespace(
        lookup=lambda **kw: exact if kw["term"] == "brät" else base))
    result = service.ground_highlight_candidate(
        language=SupportedLanguage.DE,
        candidate=SimpleNamespace(item_key="highlight-vocabulary-de-123",
                                  display_form="brät", lemma_key="braten"))
    assert result.display_form == "brät" and result.ipa == exact.ipa
    assert result.provenance.pronunciation.authoritative


@pytest.mark.parametrize(("form", "gloss", "rejected", "prefix", "ending"), [
    ("Besonderes", "noun: das Eigene", "Das Besondere an diesem Projekt ist die innovative Herangehensweise.",
     "Zum Geburtstag bekommt sie", "etwas Besonderes."),
    ("funktionieren", "verb: vorschriftsmäßig arbeiten", "Das alte Radio funktioniert noch immer einwandfrei.",
     "Das Radio sollte wieder einwandfrei", "funktionieren."),
    ("stattfinden", "verb: sich ereignen", "Das Treffen findet nächste Woche statt.",
     "Das Treffen wird nächste Woche", "stattfinden."),
    ("tropfen", "verb: Tropfen fallen lassen", "Der Wasserhahn tropft schon seit Stunden.",
     "Der Wasserhahn könnte wieder", "tropfen."),
    ("schwächen", "verb: schwach machen", "Die Krankheit schwächt seine Kräfte.",
     "Schlafmangel kann die Abwehrkräfte", "schwächen."),
    ("schämen", "verb: Scham empfinden", "Er schämt sich für seine schlechte Leistung.",
     "Niemand sollte sich dafür", "schämen."),
])
def test_missing_form_repair_preserves_the_ending(form, gloss, rejected, prefix, ending):
    from multilang.services.provider_text_adapters import LiteLLMSentenceAdapter
    from multilang.services.text_generation import TextGenerationService
    from multilang.settings import Settings

    calls = []

    def complete(**kwargs):
        calls.append(kwargs)
        payload = ({"sentence": rejected, "alternative": rejected} if len(calls) == 1 else
                   {"prefix": rejected, "alternative_prefix": prefix})
        return {"choices": [{"message": {"content": json.dumps(payload)}}]}

    adapter = LiteLLMSentenceAdapter(Settings(
        _env_file=None, text_generation_model="openrouter/google/gemini-2.5-flash-lite",
        highlight_de_candidates="dual"), completion_func=complete)
    service = TextGenerationService(sentence_adapter=adapter, translation_adapter=None)
    record = LexicalRecord(term=form, display_form=form, lemma=form, part_of_speech=gloss.split(":")[0],
                           definitions=[gloss.split(": ")[1]], definition_language="de", ipa="/a/")
    candidate = LexicalGroundingService(SimpleNamespace(lookup=lambda **kw: record)).ground_highlight_candidate(
        language=SupportedLanguage.DE, candidate=SimpleNamespace(
            item_key="highlight-vocabulary-de-123", display_form=form, lemma_key=form.lower()))
    candidate.provenance.notes.append("highlight_input=vocabulary")
    candidate.definitions_html = gloss
    args = dict(candidate=candidate, deck_language=SupportedLanguage.DE, source_type="kindle-highlights")
    first = service.generate_bundle(**args)
    flags, checks = validate(form, gloss, first.sentence.text)
    assert flags == ["missing_target_lemma"] and not checks
    fixed = service.repair_bundle(**args, rejected_bundle=first, rejection_codes=tuple(flags))
    assert len(calls) == 2
    assert calls[0]["response_format"]["json_schema"]["schema"]["required"] == ["sentence", "alternative"]
    assert calls[1]["response_format"]["json_schema"]["schema"]["required"] == ["prefix", "alternative_prefix"]
    assert ending in calls[1]["messages"][1]["content"]
    assert fixed.sentence.text == f"{prefix} {ending}"
    assert fixed.sentence.provenance.metadata["used_alternative"]
    assert fixed.sentence.provenance.metadata["fixed_ending"]
    assert validate(form, gloss, fixed.sentence.text)[1]


@pytest.mark.parametrize(("form", "gloss", "text", "expected"), [
    ("Zuhause", "noun: Wohnung", "Meine Katze schläft am liebsten Zuhause auf dem Sofa.", "part_of_speech_mismatch"),
    ("Zuhause", "noun: Wohnung", "Die Familie sucht ein neues Zuhause auf dem Land.", None),
    ("Zuhause", "noun: Wohnung", "Sie nennt diesen Ort ihr Zuhause.", None),
    ("Zuhause", "noun: Wohnung", "Diesen Ort nenne ich am liebsten Zuhause.", None),
    ("zuhause", "adverb: daheim", "Meine Katze schläft am liebsten zuhause auf dem Sofa.", None),
    ("verbieten", "verb: untersagen", 'Das Verb "verbieten" fordert eine Unterlassung.', "banned_pattern"),
    ("schreiben", "verb: notieren", "Das Wort „schreiben“ hat neun Buchstaben.", "banned_pattern"),
    ("verbieten", "verb: untersagen", "Eltern dürfen das Schwimmen im See verbieten.", None),
    ("Wort", "noun: sprachliche Einheit", "Dieses Wort gefällt mir besonders gut.", None),
])
def test_reject_mentions_and_adverbial_usage_before_review(form, gloss, text, expected):
    flags, checks = validate(form, gloss, text)
    assert flags == ([expected] if expected else [])
    assert bool(checks) == (expected is None)


@pytest.mark.parametrize(("form", "lemma", "gloss", "code", "strategy"), [
    ("schreibt", "schreiben", "verb: verfassen", "missing_target_lemma", "dual"),
    ("aufzuhören", "aufhören", "verb: beenden", "missing_target_lemma", "dual"),
    ("gut gehen", "gut gehen", "verb: gelingen", "missing_target_lemma", "dual"),
    ("Essen", "Essen", "noun: Mahlzeit", "missing_target_lemma", "dual"),
    ("schreiben", "schreiben", "verb: verfassen", "grammar_mismatch", "dual"),
    ("schreiben", "schreiben", "verb: verfassen", "manual_regeneration", "dual"),
    ("schreiben", "schreiben", "verb: verfassen", "missing_target_lemma", "single"),
])
def test_unrelated_repairs_keep_full_sentence_contract(form, lemma, gloss, code, strategy):
    from multilang.services.provider_text_adapters import LiteLLMSentenceAdapter
    from multilang.services.text_generation import SentenceGenerationRequest, SentenceRepairContext
    from multilang.settings import Settings

    def complete(**kwargs):
        assert "prefix" not in json.dumps(kwargs["response_format"])
        return {"choices": [{"message": {"content": '{"sentence":"Original."}'}}]}

    adapter = LiteLLMSentenceAdapter(Settings(
        _env_file=None, text_generation_model="openrouter/google/gemini-2.5-flash-lite",
        highlight_de_candidates=strategy), completion_func=complete)
    request = SentenceGenerationRequest(
        target_language="de", translation_target_language="de", source_type="kindle-highlights",
        require_study_form=True, display_form=form, lemma=lemma, definitions_html=gloss,
        repair_context=SentenceRepairContext(rejected_sentence="Alt.", rejection_codes=(code,)))
    assert adapter.generate_sentence(request).sentence == "Original."


@pytest.mark.parametrize("prefix", [
    "Ich kann heute schon schwimmen", "Wir könnten im See.", "Ich will nur schnell,",
    "Das Wasser bleibt meist kalt", "Wir könnten morgen. Wir können", "Kann ich heute?",
    "Wir könnten morgen zu", "Der Lehrer könnte das Verb", "Wir wollen im See schwimmen.",
])
def test_repair_never_appends_to_a_completed_or_invalid_prefix(prefix):
    from multilang.services.german_study import complete_prefix

    assert not complete_prefix(prefix, "schwimmen.", "schwimmen")


@pytest.mark.parametrize("valid_spare", [False, True])
def test_failed_prefix_never_reintroduces_rejected_sentence_as_preferred_candidate(valid_spare):
    from multilang.services.provider_text_adapters import LiteLLMSentenceAdapter
    from multilang.services.text_generation import SentenceGenerationRequest, SentenceRepairContext
    from multilang.settings import Settings

    rejected = "Wir tauschen die Bücher heute ein."
    def complete(**kwargs):
        payload = {"prefix": rejected, "alternative_prefix": "Wir können unsere Bücher" if valid_spare else ""}
        return {"choices": [{"message": {"content": json.dumps(payload)}}]}

    adapter = LiteLLMSentenceAdapter(Settings(
        _env_file=None, text_generation_model="openrouter/google/gemini-2.5-flash-lite",
        highlight_de_candidates="on_repair"), completion_func=complete)
    result = adapter.generate_sentence(SentenceGenerationRequest(
        target_language="de", translation_target_language="de", source_type="kindle-highlights",
        require_study_form=True, display_form="tauschen", lemma="tauschen", definitions_html="verb: wechseln",
        repair_context=SentenceRepairContext(rejected_sentence=rejected,
                                             rejection_codes=("missing_target_lemma",))))
    assert result.sentence == ("Wir können unsere Bücher tauschen." if valid_spare else rejected)
    assert bool(result.provenance.get("fixed_ending")) == valid_spare
    assert result.alternative is None
    if not valid_spare:
        assert result.provenance["form_repair_failed"] is True
        flags, checks = validate("tauschen", "verb: wechseln", result.sentence, metadata=result.provenance)
        assert flags == ["missing_target_lemma"] and not checks
