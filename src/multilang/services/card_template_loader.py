"""Source-profile-aware Anki card template loading and validation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib.resources import files
from importlib.resources.abc import Traversable

from multilang.domain.exporting import (
    JAPANESE_EXPORT_CARD_FIELD_NAMES,
    JAPANESE_HIGHLIGHT_EXPORT_CARD_FIELD_NAMES,
    MANDARIN_EXPORT_CARD_FIELD_NAMES,
    export_field_names_for_language_and_source,
)
from multilang.domain.jobs import SupportedLanguage, SupportLanguage
from multilang.domain.source_profiles import get_source_profile

TEMPLATE_ROOT: Traversable = files("multilang").joinpath("templates")

_SECTION_RE = re.compile(
    r"## Front Template\s+```html\n(?P<front>.*?)```.*?"
    r"## Back Template\s+```html\n(?P<back>.*?)```.*?"
    r"## Styling \(CSS\)\s+```css\n(?P<css>.*?)```",
    re.DOTALL,
)
_ANKI_REFERENCE_RE = re.compile(r"{{\s*(?P<prefix>[#/^]?)(?P<name>[^{}]+?)\s*}}")
_ALLOWED_NON_FIELD_HELPERS = frozenset({"FrontSide"})
_TEMPLATE_FILES = {
    "normal_card": "normal_card.md",
    "frequency_card": "frequency_card.md",
    "highlight_card": "highlight_card.md",
    "latin_mvp_card": "latin_mvp_card.md",
    "japanese_card": "japanese_card.md",
    "japanese_frequency_card": "japanese_frequency_card.md",
    "mandarin_card": "mandarin_card.md",
}

_HIGHLIGHT_AUDIO_LABELS = {
    "pt": ("Palavra", "Frase"), "es": ("Palabra", "Frase"), "en": ("Word", "Sentence"),
    "de": ("Wort", "Satz"), "fr": ("Mot", "Phrase"), "it": ("Parola", "Frase"),
    "nl": ("Woord", "Zin"), "pl": ("Słowo", "Zdanie"), "ru": ("Слово", "Фраза"),
    "tr": ("Kelime", "Cümle"), "ro": ("Cuvânt", "Frază"), "el": ("Λέξη", "Πρόταση"),
    "da": ("Ord", "Sætning"), "nb": ("Ord", "Setning"), "sv": ("Ord", "Mening"),
    "fi": ("Sana", "Lause"), "hu": ("Szó", "Mondat"), "cs": ("Slovo", "Věta"),
    "hr": ("Riječ", "Rečenica"), "ja": ("単語", "文"), "zh": ("词语", "句子"),
    "ko": ("단어", "문장"),
}


@dataclass(frozen=True, slots=True)
class CardTemplate:
    front: str
    back: str
    css: str
    source_template_name: str


def load_card_template(
    source_type: str,
    *,
    language: SupportedLanguage | None = None,
    support_language: SupportLanguage | None = None,
) -> CardTemplate:
    """Load and validate the card template selected by a source profile."""

    if source_type == "korean-grammar" and language != SupportedLanguage.KO:
        raise ValueError("Korean grammar requires language ko")

    # For Latin (la), always use the dedicated template (supports Definition + Grammar).
    # This works for both legacy latin-mvp and dynamic flows (word-list etc.),
    # allowing drop of frozen data dependency while preserving Latin card structure.
    is_la = language is not None and (language == "la" or getattr(language, "value", None) == "la")
    is_ja = (
        source_type in {"frequency", "kindle-highlights"}
        and language is not None
        and (language == "ja" or getattr(language, "value", None) == "ja")
    )
    is_zh = (
        source_type in {"frequency", "word-list"}
        and language is not None
        and (language == "zh" or getattr(language, "value", None) == "zh")
    )
    if is_zh:
        template_path = TEMPLATE_ROOT.joinpath(_TEMPLATE_FILES["mandarin_card"])
        mandarin_template = _parse_card_template(
            template_path.read_text(encoding="utf-8"),
            template_path=template_path,
            source_template_name="mandarin_card",
        )
        base_name = "frequency_card" if source_type == "frequency" else "normal_card"
        base_path = TEMPLATE_ROOT.joinpath(_TEMPLATE_FILES[base_name])
        base_template = _parse_card_template(
            base_path.read_text(encoding="utf-8"),
            template_path=base_path,
            source_template_name=base_name,
        )
        frequency_css = (
            "\n\n" + TEMPLATE_ROOT.joinpath("mandarin_frequency.css").read_text(encoding="utf-8").strip()
            if source_type == "frequency" else ""
        )
        template = CardTemplate(
            front=mandarin_template.front,
            back=mandarin_template.back,
            css=f"{base_template.css}\n\n{mandarin_template.css}{frequency_css}",
            source_template_name="mandarin_card",
        )
        if support_language is not None:
            template = _localize_support_language(template, support_language)
        validate_template_references(template, field_names=MANDARIN_EXPORT_CARD_FIELD_NAMES)
        return template
    if is_ja:
        template_name = "japanese_frequency_card" if source_type == "frequency" else "japanese_card"
        template_path = TEMPLATE_ROOT.joinpath(_TEMPLATE_FILES[template_name])
        content = template_path.read_text(encoding="utf-8")
        template = _parse_card_template(
            content,
            template_path=template_path,
            source_template_name=template_name,
        )
        if source_type == "frequency":
            template = CardTemplate(
                front=template.front,
                back=template.back,
                css=f"{load_card_template('frequency').css}\n\n{template.css}",
                source_template_name=template.source_template_name,
            )
        if source_type == "kindle-highlights":
            # Shared visual shell; highlights intentionally have no translation
            # field. The separate schema/model prevents changing other languages.
            template = CardTemplate(
                front=template.front.replace("{{Sentence Translation}}", ""),
                back=template.back.replace("{{Sentence Translation}}", ""),
                css=template.css, source_template_name="japanese_highlight_card",
            )
        if support_language is not None:
            template = _localize_support_language(template, support_language)
        validate_template_references(template, field_names=(
            JAPANESE_HIGHLIGHT_EXPORT_CARD_FIELD_NAMES if source_type == "kindle-highlights"
            else JAPANESE_EXPORT_CARD_FIELD_NAMES))
        return template
    if is_la:
        source_type = "latin-mvp"
    profile = get_source_profile(source_type)
    template_name = profile.template_name
    template_path = TEMPLATE_ROOT.joinpath(_TEMPLATE_FILES[template_name])
    content = template_path.read_text(encoding="utf-8")
    template = _parse_card_template(
        content,
        template_path=template_path,
        source_template_name=template_name,
    )
    if template_name == "highlight_card":
        code = SupportedLanguage(language or "en").value
        word, sentence = _HIGHLIGHT_AUDIO_LABELS[code]
        template = CardTemplate(
            front=template.front.replace('lang="en"', f'lang="{code}"')
                .replace('title="Word"', f'title="{word}"').replace('title="Sentence"', f'title="{sentence}"'),
            back=template.back.replace('lang="en"', f'lang="{code}"'),
            css=template.css.replace('content: "Word"', f'content: "{word}"')
                .replace('content: "Sentence"', f'content: "{sentence}"'),
            source_template_name=template_name,
        )
    if profile.source_type == "frequency" and language is SupportedLanguage.EN:
        template = _localize_english_frequency_labels(template)
    if language == SupportedLanguage.KO:
        korean_font = (
            '"Noto Serif KR", "Nanum Myeongjo", Batang, serif'
            if profile.source_type == "frequency"
            else '"Noto Sans KR", "Apple SD Gothic Neo", "Malgun Gothic", sans-serif'
        )
        template = CardTemplate(
            front=template.front,
            back=template.back,
            css=template.css + '\n\n.card, .card * {\n'
            f'  font-family: {korean_font};\n'
            '  word-break: keep-all;\n  overflow-wrap: anywhere;\n}\n',
            source_template_name=template.source_template_name,
        )
    if support_language is not None:
        template = _localize_support_language(template, support_language)
    field_names = export_field_names_for_language_and_source(
        language=SupportedLanguage.LA if is_la else language or SupportedLanguage.EN,
        source_type=profile.source_type,
    )
    validate_template_references(
        template,
        field_names=field_names,
    )
    return template


def validate_template_references(template: CardTemplate, field_names: tuple[str, ...]) -> None:
    """Fail closed if a template references fields outside the exported note schema."""

    allowed_fields = set(field_names)
    invalid_references: list[str] = []
    for reference in _iter_template_references(template):
        if reference in allowed_fields or reference in _ALLOWED_NON_FIELD_HELPERS:
            continue
        invalid_references.append(reference)

    if invalid_references:
        invalid = ", ".join(dict.fromkeys(invalid_references))
        allowed = ", ".join((*field_names, *_ALLOWED_NON_FIELD_HELPERS))
        raise ValueError(
            "card template references fields that are not exported: "
            f"{invalid}; allowed references: {allowed}"
        )


def _parse_card_template(
    content: str, *, template_path: Traversable, source_template_name: str
) -> CardTemplate:
    match = _SECTION_RE.search(content)
    if match is None:
        raise ValueError(f"unable to parse card template from {template_path}")
    return CardTemplate(
        front=match.group("front").strip(),
        back=match.group("back").strip(),
        css=match.group("css").strip(),
        source_template_name=source_template_name,
    )


def _localize_english_frequency_labels(template: CardTemplate) -> CardTemplate:
    return CardTemplate(
        front=template.front.replace(
            '<div class="header">Definition:</div>',
            '<div class="header">Definição:</div>',
        ).replace(
            '<div class="header">example:</div>',
            '<div class="header">Exemplo:</div>',
        ).replace(
            '<div class="translationLabel">Translation</div>',
            '<div class="translationLabel">Tradução</div>',
        ),
        back=template.back,
        css=template.css,
        source_template_name=template.source_template_name,
    )


def _localize_support_language(
    template: CardTemplate,
    support_language: SupportLanguage,
) -> CardTemplate:
    labels = {
        SupportLanguage.EN: ("Definition:", "Example:", "Translation"),
        SupportLanguage.PT: ("Definição:", "Exemplo:", "Tradução"),
        SupportLanguage.ES: ("Definición:", "Ejemplo:", "Traducción"),
    }
    definition, example, translation = labels[support_language]
    replacements = {
        '<div class="header">Definition:</div>': f'<div class="header">{definition}</div>',
        '<div class="header">Definição:</div>': f'<div class="header">{definition}</div>',
        '<div class="header">Definición:</div>': f'<div class="header">{definition}</div>',
        '<div class="header">example:</div>': f'<div class="header">{example}</div>',
        '<div class="header">Example:</div>': f'<div class="header">{example}</div>',
        '<div class="header">Exemplo:</div>': f'<div class="header">{example}</div>',
        '<div class="header">Ejemplo:</div>': f'<div class="header">{example}</div>',
        '<div class="translationLabel">Translation</div>':
            f'<div class="translationLabel">{translation}</div>',
        '<div class="translationLabel">Tradução</div>':
            f'<div class="translationLabel">{translation}</div>',
        '<div class="translationLabel">Traducción</div>':
            f'<div class="translationLabel">{translation}</div>',
    }
    front = template.front
    for source, target in replacements.items():
        front = front.replace(source, target)
    return CardTemplate(
        front=front,
        back=template.back,
        css=template.css,
        source_template_name=template.source_template_name,
    )


def _iter_template_references(template: CardTemplate) -> list[str]:
    markup = "\n".join((template.front, template.back))
    references: list[str] = []
    for match in _ANKI_REFERENCE_RE.finditer(markup):
        reference = _normalize_anki_reference(match.group("name").strip())
        if reference:
            references.append(reference)
    return references


def _normalize_anki_reference(reference: str) -> str:
    if ":" not in reference:
        return reference
    return reference.rsplit(":", 1)[-1].strip()


__all__ = [
    "CardTemplate",
    "load_card_template",
    "validate_template_references",
]
