"""Shared static presentation for package, tabular and semantic exports."""

import re
from html import unescape

from multilang.domain.exporting import HIGHLIGHT_EXPORT_CARD_FIELD_NAMES, ExportCardRow
from multilang.services.exporting.definition_labels import (
    highlight_definition,
    mark_highlight_labels,
)
from multilang.services.mandarin_orthography import render_mandarin_sentence


def mark_highlight_target(sentence: str, word: str) -> str:
    """Mark a whole target in escaped text without rewriting cloze markup or sound tags."""
    if not word.strip() or "<" in sentence or "[sound:" in sentence:
        return sentence
    pattern = rf"(?<![\w-]){re.escape(word)}(?![\w-])"
    return re.sub(pattern, r'<u class="hl-target">\g<0></u>', sentence, flags=re.IGNORECASE)


def rendered_field_mapping(
    row: ExportCardRow,
    *,
    field_names: tuple[str, ...] | None = None,
    cloze_span: tuple[int, int] | None = None,
) -> dict[str, object]:
    """Keep snapshots immutable and format Mandarin from their saved pinyin."""
    mapping = row.ordered_field_mapping(field_names=field_names)
    if tuple(mapping) == HIGHLIGHT_EXPORT_CARD_FIELD_NAMES:
        definition = highlight_definition(row.definitions, row.identity.language)
        mapping["Definition"] = mark_highlight_labels(definition)
        mapping["Example Sentence"] = mark_highlight_target(row.example_sentence, row.word)
    elif row.identity.source_type == "kindle-highlights" and "Definition" in mapping:
        mapping["Definition"] = highlight_definition(row.definitions, row.identity.language)
    if row.identity.language.value == "zh" and "Sentence Pinyin" in mapping:
        mapping["Example Sentence"] = render_mandarin_sentence(
            sentence=unescape(row.example_sentence),
            sentence_pinyin=unescape(row.mandarin_sentence_pinyin or ""),
            cloze_span=cloze_span,
        )
    return mapping
