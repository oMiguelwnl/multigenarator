"""Export the real Anki note templates for the frontend preview fixture."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from multilang.domain.jobs import SupportedLanguage
from multilang.services.exporting.definition_labels import highlight_definition, mark_german_labels
from multilang.services.exporting.package import build_multilang_model
from multilang.services.exporting.presentation import mark_german_target
from multilang.services.japanese_kana_deck import build_kana_model
from multilang.services.korean_foundation_export import (
    build_korean_hangul_model,
    build_korean_pronunciation_model,
)
from multilang.services.latin_export import build_latin_anki_model
from multilang.services.russian_phoneme_deck import (
    build_greek_phoneme_model,
    build_polish_phoneme_model,
    build_russian_phoneme_model,
)


def _highlight_examples() -> dict[str, dict[str, str]]:
    """Static examples only. Never include imported highlights in the frontend bundle."""
    examples = {}
    for code, (word, sentence, meaning) in {
        "de": ("Haus", "Das Haus steht am Fluss.", "Ein Gebäude, in dem Menschen wohnen."),
        "en": ("house", "The house is near the river.", "A building where people live."),
        "pt": ("casa", "A casa fica perto do rio.", "Uma construção onde as pessoas moram."),
        "es": ("casa", "La casa está cerca del río.", "Un edificio donde viven personas."),
        "fr": ("maison", "La maison est près de la rivière.", "Un bâtiment où habitent des personnes."),
        "it": ("casa", "La casa è vicino al fiume.", "Un edificio in cui si abita."),
        "nl": ("huis", "Het huis staat aan de rivier.", "Een gebouw waarin mensen wonen."),
        "sv": ("hus", "Vi bor i ett hus vid floden.", "En byggnad där människor bor."),
        "da": ("hus", "Vi bor i et hus ved floden.", "En bygning, hvor mennesker bor."),
        "nb": ("hus", "Vi bor i et hus ved elva.", "En bygning der mennesker bor."),
        "fi": ("talo", "Tuo talo on joen rannalla.", "Rakennus, jossa ihmiset asuvat."),
        "pl": ("dom", "Nasz dom stoi nad rzeką.", "Budynek, w którym mieszkają ludzie."),
        "cs": ("dům", "Náš dům stojí u řeky.", "Budova, ve které bydlí lidé."),
        "hr": ("kuća", "Naša kuća je uz rijeku.", "Zgrada u kojoj ljudi žive."),
        "hu": ("ház", "A ház a folyó mellett áll.", "Épület, amelyben emberek laknak."),
        "ru": ("дом", "Наш дом стоит у реки.", "Здание, в котором живут люди."),
        "ro": ("casă", "Locuim într-o casă lângă râu.", "O clădire în care locuiesc oameni."),
        "tr": ("ev", "Bu ev nehrin yanında.", "İnsanların yaşadığı yapı."),
        "el": ("σπίτι", "Το σπίτι είναι κοντά στο ποτάμι.", "Κτίριο όπου μένουν άνθρωποι."),
        "zh": ("房子", "这座房子在河边。", "供人居住的建筑物。"),
        "ko": ("집", "우리 집은 강 근처에 있어요.", "사람이 사는 건물."),
        "ja": ("家", "家は川の近くにあります。", "人が住む建物。"),
    }.items():
        definition = highlight_definition(f"noun: {meaning}", SupportedLanguage(code))
        if code == "ja":
            examples[code] = {
                "Target Word": word, "Word Reading": "家[いえ]", "Word Romaji": "ie",
                "Sentence": sentence, "Sentence Furigana": "家[いえ]は 川[かわ]の 近[ちか]くにあります。",
                "Sentence Romaji": "Ie wa kawa no chikaku ni arimasu.", "Definition": definition,
            }
        else:
            examples[code] = {"Word": word, "Example Sentence": sentence, "Definition": definition, "IPA": ""}
    examples["de"]["IPA"] = "[haʊ̯s]"
    german = examples["de"]
    german["Example Sentence"] = mark_german_target(german["Example Sentence"], german["Word"])
    german["Definition"] = mark_german_labels(german["Definition"])
    return examples


def build_anki_template_preview_manifest() -> dict[str, Any]:
    """Return a deduplicated catalog copied from the exact models used by exporters."""

    catalog: dict[str, str] = {}
    templates: dict[str, dict[str, Any]] = {}

    def add(key: str, model: Any) -> None:
        if len(model.templates) != 1:
            raise ValueError(f"preview requires exactly one card template: {key}")
        model_template = model.templates[0]
        definition = {
            "fields": [field["name"] for field in model.fields],
            "front": model_template["qfmt"],
            "back": model_template["afmt"],
            "css": model.css,
        }
        serialized = json.dumps(definition, ensure_ascii=False, sort_keys=True)
        template_id = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]
        templates.setdefault(template_id, definition)
        catalog[key] = template_id

    for source_type in ("frequency", "word-list", "kindle-highlights"):
        for language in SupportedLanguage:
            if language == SupportedLanguage.LA and source_type != "word-list":
                continue
            add(
                f"{source_type}:{language.value}",
                build_multilang_model(source_type=source_type, language=language),
            )

    add(
        "korean-grammar:ko",
        build_multilang_model(
            source_type="korean-grammar",
            language=SupportedLanguage.KO,
        ),
    )
    add("latin-mvp:la", build_latin_anki_model())
    add("korean-hangul:ko", build_korean_hangul_model())
    add("japanese-kana:ja", build_kana_model())
    add("korean-pronunciation:ko", build_korean_pronunciation_model())
    add("phoneme:ru", build_russian_phoneme_model())
    add("phoneme:pl", build_polish_phoneme_model())
    add("phoneme:el", build_greek_phoneme_model())

    return {
        "version": 1,
        "highlightExamples": _highlight_examples(),
        "catalog": dict(sorted(catalog.items())),
        "templates": dict(sorted(templates.items())),
    }


__all__ = ["build_anki_template_preview_manifest"]
