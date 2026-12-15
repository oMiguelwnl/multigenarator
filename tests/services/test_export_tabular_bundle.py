"""Tests for CSV/TSV export fallback bundles."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from multilang.domain.exporting import (
    FREQUENCY_EXPORT_CARD_FIELD_NAMES,
    HIGHLIGHT_EXPORT_CARD_FIELD_NAMES,
    MANDARIN_EXPORT_CARD_FIELD_NAMES,
    ExportArtifactFormat,
    ExportCardIdentity,
    ExportCardRow,
)
from multilang.domain.jobs import SupportedLanguage
from multilang.services.export_tabular_bundle import write_export_tabular_bundle

_HASH_A = "a" * 64
_HASH_B = "b" * 64
_HASH_C = "c" * 64
_HASH_D = "d" * 64


def make_row(
    *,
    item_key: str,
    sort_index: int,
    translation: str,
    definitions: str,
    source_type: str = "frequency",
) -> ExportCardRow:
    return ExportCardRow(
        identity=ExportCardIdentity(
            language=SupportedLanguage.RU,
            source_type=source_type,
            job_id="job-1",
            item_key=item_key,
            lemma_key=f"ru:{item_key}",
            sort_index=sort_index,
        ),
        word=item_key,
        front_of_card=f"{item_key} front",
        ipa=f"/{item_key}/",
        definitions=definitions,
        example_sentence=f"Пример, {item_key}\nв строке два",
        translation=translation,
        word_audio=f"[sound:{item_key}.mp3]",
        sentence_audio=f"[sound:{item_key}-sentence.mp3]",
    )


def make_mandarin_row(*, source_type: str) -> ExportCardRow:
    return ExportCardRow(
        identity=ExportCardIdentity(
            language=SupportedLanguage.ZH,
            source_type=source_type,
            job_id="job-zh",
            item_key="中国",
            lemma_key="zh:中国",
            sort_index=1,
        ),
        word="中国",
        front_of_card="中国",
        definitions="proper noun: China",
        example_sentence="我去银行。",
        translation="I go to the bank.",
        word_audio="[sound:zh-word.mp3]",
        sentence_audio="[sound:zh-sentence.mp3]",
        mandarin_word_pinyin="zhōng guó",
        mandarin_word_traditional="中國",
        mandarin_sentence_pinyin="wǒ qù yín háng。",
        mandarin_sentence_traditional="我去銀行。",
    )


def make_korean_row(*, item_key: str, sort_index: int, frequency_level: int | None) -> ExportCardRow:
    return ExportCardRow(
        identity=ExportCardIdentity(
            language=SupportedLanguage.KO,
            source_type="frequency",
            job_id="job-ko",
            item_key=item_key,
            lemma_key=f"ko:{item_key}",
            sort_index=sort_index,
        ),
        sort_index=sort_index,
        frequency_level=frequency_level,
        frequency_bundle_sha256=_HASH_A,
        export_gate_receipt_sha256=_HASH_B,
        text_review_receipt_sha256=_HASH_C,
        word_audio_artifact_sha256=_HASH_D,
        sentence_audio_artifact_sha256=_HASH_D,
        word=item_key,
        front_of_card=item_key,
        ipa=f"/{item_key}/",
        definitions="substantivo: fixture",
        example_sentence=f"{item_key}을 봐요.",
        translation="Eu vejo o item.",
        word_audio=f"[sound:{item_key}-word.mp3]",
        sentence_audio=f"[sound:{item_key}-sentence.mp3]",
    )


@pytest.mark.parametrize("source_type", ["frequency", "word-list"])
@pytest.mark.parametrize("export_format", [ExportArtifactFormat.CSV, ExportArtifactFormat.TSV])
def test_mandarin_tabular_exports_exact_utf8_contract(
    tmp_path: Path,
    source_type: str,
    export_format: ExportArtifactFormat,
) -> None:
    row = make_mandarin_row(source_type=source_type)
    result = write_export_tabular_bundle(
        rows=[row],
        export_format=export_format,
        output_dir=tmp_path,
        deck_name="Multilang Mandarin Chinese",
        note_type_name="Multilang::Mandarin Card",
    )
    content = result.output_path.read_text(encoding="utf-8")
    lines = content.splitlines()
    delimiter = "," if export_format is ExportArtifactFormat.CSV else "\t"
    parsed = list(csv.reader(lines[5:], delimiter=delimiter))[0]

    assert lines[:4] == [
        f"#separator:{'Comma' if delimiter == ',' else 'Tab'}",
        "#html:true",
        "#notetype:Multilang::Mandarin Card",
        "#deck:Multilang Mandarin Chinese",
    ]
    assert lines[4] == f"#columns:{delimiter.join(MANDARIN_EXPORT_CARD_FIELD_NAMES)}"
    assert parsed == [
        "1",
        "中国",
        "zhōng guó",
        "中國",
        "proper noun: China",
        '<ruby class="mandarin-ruby tone-3">我<rt>wǒ</rt></ruby>'
        '<ruby class="mandarin-ruby tone-4">去<rt>qù</rt></ruby>'
        '<ruby class="mandarin-ruby tone-2">银<rt>yín</rt></ruby>'
        '<ruby class="mandarin-ruby tone-2">行<rt>háng</rt></ruby>。',
        "wǒ qù yín háng。",
        "我去銀行。",
        "I go to the bank.",
        "[sound:zh-word.mp3]",
        "[sound:zh-sentence.mp3]",
        "",
    ]


def test_korean_frequency_tabular_export_requires_exact_explicit_level_counts_without_internal_columns(
    tmp_path: Path,
) -> None:
    rows = [
        make_korean_row(item_key="어휘1", sort_index=1, frequency_level=1),
        make_korean_row(item_key="어휘2", sort_index=1001, frequency_level=2),
        make_korean_row(item_key="어휘3", sort_index=2001, frequency_level=3),
    ]

    result = write_export_tabular_bundle(
        rows=rows,
        export_format=ExportArtifactFormat.CSV,
        output_dir=tmp_path,
        deck_name="Multilang Korean::Frequency",
        note_type_name="Multilang::Card",
        cards_per_level=1,
        expected_items=3,
    )
    content = result.output_path.read_text(encoding="utf-8")
    lines = content.splitlines()

    assert lines[4] == "#columns:" + ",".join(FREQUENCY_EXPORT_CARD_FIELD_NAMES)
    assert "frequency_bundle_sha256" not in content
    assert _HASH_A not in content
    assert result.card_count == 3


def test_korean_frequency_tabular_export_rejects_partial_or_inferred_levels_before_writing(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "multilang-export.csv"
    output_path.write_text("sentinel", encoding="utf-8")

    with pytest.raises(ValueError, match="explicit frequency level"):
        write_export_tabular_bundle(
            rows=[make_korean_row(item_key="어휘1", sort_index=1, frequency_level=None)],
            export_format=ExportArtifactFormat.CSV,
            output_dir=tmp_path,
            deck_name="Multilang Korean::Frequency",
            note_type_name="Multilang::Card",
            cards_per_level=1,
            expected_items=1,
        )

    assert output_path.read_text(encoding="utf-8") == "sentinel"


def test_write_export_tabular_bundle_writes_tsv_with_anki_headers(tmp_path: Path) -> None:
    output = write_export_tabular_bundle(
        rows=[make_row(item_key="alpha", sort_index=2, translation="Перевод", definitions="sense one<br>sense two")],
        export_format=ExportArtifactFormat.TSV,
        output_dir=tmp_path,
        deck_name="English::Level 1",
        note_type_name="Multilang::Card",
    )

    content = output.output_path.read_text(encoding="utf-8")

    assert output.output_path.suffix == ".tsv"
    assert content.startswith("#separator:Tab\n#html:true\n#notetype:Multilang::Card\n#deck:English::Level 1\n#columns:SortIndex\tword\tIPA\tDefinitions\tExample Sentence\tTranslation\tword_audio\tsentence_audio\tImage\n")


def test_write_export_tabular_bundle_writes_utf8_csv_with_fixed_field_order(tmp_path: Path) -> None:
    output = write_export_tabular_bundle(
        rows=[make_row(item_key="beta", sort_index=1, translation='texto, "traduzido"', definitions="um<br>dois")],
        export_format=ExportArtifactFormat.CSV,
        output_dir=tmp_path,
        deck_name="Deck",
        note_type_name="Multilang::Card",
    )

    lines = output.output_path.read_text(encoding="utf-8").splitlines()
    parsed = list(csv.reader(output.output_path.read_text(encoding="utf-8").splitlines()[5:]))[0]

    assert output.output_path.suffix == ".csv"
    assert lines[0] == "#separator:Comma"
    assert parsed == [
        "1",
        "beta",
        "/beta/",
        "um<br>dois",
        "Пример, beta<br>в строке два",
        'texto, "traduzido"',
        "[sound:beta.mp3]",
        "[sound:beta-sentence.mp3]",
        "",
    ]


def test_write_export_tabular_bundle_round_trips_non_latin_text_and_br_values(tmp_path: Path) -> None:
    output = write_export_tabular_bundle(
        rows=[
            make_row(item_key="ёж", sort_index=1, translation="日本語, português, \"quoted\"", definitions="значение<br>ещё одно"),
            make_row(item_key="zeta", sort_index=2, translation="segunda linha", definitions="line 1<br>line 2"),
        ],
        export_format=ExportArtifactFormat.TSV,
        output_dir=tmp_path,
        deck_name="Mixed",
        note_type_name="Multilang::Card",
    )

    parsed_rows = list(csv.reader(output.output_path.read_text(encoding="utf-8").splitlines()[5:], delimiter="\t"))

    assert parsed_rows[0][1] == "ёж"
    assert parsed_rows[0][5] == '日本語, português, "quoted"'
    assert parsed_rows[0][3] == "значение<br>ещё одно"


def test_write_export_tabular_bundle_uses_highlight_fields_for_manual_word_lists(tmp_path: Path) -> None:
    output = write_export_tabular_bundle(
        rows=[
            make_row(
                item_key="мир",
                sort_index=1,
                translation="world",
                definitions="значение",
                source_type="word-list",
            )
        ],
        export_format=ExportArtifactFormat.TSV,
        output_dir=tmp_path,
        deck_name="Manual Russian",
        note_type_name="Multilang::Manual Card",
    )

    content = output.output_path.read_text(encoding="utf-8")
    parsed_rows = list(csv.reader(content.splitlines()[5:], delimiter="\t"))

    assert content.splitlines()[4] == "#columns:" + "\t".join(HIGHLIGHT_EXPORT_CARD_FIELD_NAMES)
    assert "Translation" not in content.splitlines()[4]
    assert parsed_rows[0] == [
        "1",
        "мир",
        "/мир/",
        'Пример, <u class="hl-target">мир</u><br>в строке два',
        "[sound:мир-sentence.mp3]",
        "значение",
        "",
        "[sound:мир.mp3]",
    ]
    assert content.splitlines()[2] == "#notetype:Multilang::Manual Card"


def test_write_highlight_tsv_uses_strict_anki_headers(tmp_path: Path) -> None:
    output = write_export_tabular_bundle(
        rows=[
            make_row(
                item_key="luz",
                sort_index=3,
                translation="must not export",
                definitions="visible meaning",
                source_type="kindle-highlights",
            )
        ],
        export_format=ExportArtifactFormat.TSV,
        output_dir=tmp_path,
        deck_name="Portuguese::Highlights",
        note_type_name="Multilang::Highlight Card",
    )

    lines = output.output_path.read_text(encoding="utf-8").splitlines()

    assert lines[:5] == [
        "#separator:Tab",
        "#html:true",
        "#notetype:Multilang::Highlight Card",
        "#deck:Portuguese::Highlights",
        "#columns:" + "\t".join(HIGHLIGHT_EXPORT_CARD_FIELD_NAMES),
    ]
    assert lines[4] == (
        "#columns:SortIndex\tWord\tIPA\tExample Sentence\t"
        "sentence_audio\tDefinition\tImage\tword_audio"
    )


def test_write_highlight_csv_omits_translation_and_legacy_field_names(tmp_path: Path) -> None:
    output = write_export_tabular_bundle(
        rows=[
            make_row(
                item_key="casa",
                sort_index=1,
                translation="must not export",
                definitions="home definition",
                source_type="kindle-highlights",
            )
        ],
        export_format=ExportArtifactFormat.CSV,
        output_dir=tmp_path,
        deck_name="Portuguese::Highlights",
        note_type_name="Multilang::Highlight Card",
    )

    lines = output.output_path.read_text(encoding="utf-8").splitlines()

    assert lines[0] == "#separator:Comma"
    assert lines[4] == "#columns:" + ",".join(HIGHLIGHT_EXPORT_CARD_FIELD_NAMES)
    assert "Translation" not in lines[4]
    assert "word," not in lines[4]
    assert "Definitions" not in lines[4]


def test_write_highlight_rows_serialize_safe_fields_and_blank_image(tmp_path: Path) -> None:
    output = write_export_tabular_bundle(
        rows=[
            make_row(
                item_key="ponte",
                sort_index=2,
                translation="must not export",
                definitions="bridge definition",
                source_type="kindle-highlights",
            )
        ],
        export_format=ExportArtifactFormat.TSV,
        output_dir=tmp_path,
        deck_name="Portuguese::Highlights",
        note_type_name="Multilang::Highlight Card",
    )

    parsed_rows = list(
        csv.reader(output.output_path.read_text(encoding="utf-8").splitlines()[5:], delimiter="\t")
    )

    assert parsed_rows == [
        [
            "2",
            "ponte",
            "/ponte/",
            'Пример, <u class="hl-target">ponte</u><br>в строке два',
            "[sound:ponte-sentence.mp3]",
            "bridge definition",
            "",
            "[sound:ponte.mp3]",
        ]
    ]


@pytest.mark.parametrize("other_source", ["frequency", "word-list"])
def test_write_highlight_tabular_bundle_rejects_mixed_source_rows(
    tmp_path: Path, other_source: str
) -> None:
    highlight = make_row(
        item_key="luz",
        sort_index=1,
        translation="must not export",
        definitions="visible meaning",
        source_type="kindle-highlights",
    )
    other = make_row(
        item_key="run",
        sort_index=2,
        translation="translation remains source-specific",
        definitions="move fast",
        source_type=other_source,
    )

    with pytest.raises(ValueError, match="mixed source types"):
        write_export_tabular_bundle(
            rows=[highlight, other],
            export_format=ExportArtifactFormat.CSV,
            output_dir=tmp_path,
            deck_name="Mixed",
            note_type_name="Multilang::Highlight Card",
        )


def test_write_export_tabular_bundle_preserves_translation_for_frequency_decks(tmp_path: Path) -> None:
    output = write_export_tabular_bundle(
        rows=[
            make_row(
                item_key="run",
                sort_index=1,
                translation="run translation",
                definitions="move fast",
            )
        ],
        export_format=ExportArtifactFormat.CSV,
        output_dir=tmp_path,
        deck_name="Frequency English",
        note_type_name="Multilang::Card",
    )

    lines = output.output_path.read_text(encoding="utf-8").splitlines()
    parsed_rows = list(csv.reader(lines[5:]))

    assert ",Translation," in lines[4]
    assert parsed_rows[0][5] == "run translation"
