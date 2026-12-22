"""Tests for accepted-text audio orchestration and reuse."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest
from support.audio import SILENT_MP3

from multilang.domain.audio import (
    AudioAssetKind,
    AudioAssetRecord,
    AudioFormat,
    AudioProvenance,
    AudioProvider,
    AudioSynthesisStatus,
    NormalizedTtsInput,
)
from multilang.domain.jobs import JobStage, SupportedLanguage
from multilang.domain.lexicon import (
    DefinitionRecord,
    GroundingStatus,
    LexicalCardCandidate,
    LexicalProvenance,
)
from multilang.domain.text_quality import (
    ConfidenceLabel,
    ReviewStatus,
    TextGenerationStatus,
    TextProvenance,
    TextQualityRecord,
    ValidationStatus,
)
from multilang.services.audio_synthesis import AudioSynthesisBundle
from multilang.services.generate_audio_items import GenerateAudioItemsService, _can_reuse_asset


@pytest.fixture(autouse=True)
def isolated_audio_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def make_text_record(*, item_key: str, review_status: ReviewStatus) -> TextQualityRecord:
    return TextQualityRecord(
        job_id="job-1",
        item_key=item_key,
        lexical_candidate_id=f"lex-{item_key}",
        example_sentence=f"I use {item_key} every day.",
        translation_text="Eu uso isto todos os dias.",
        generation_status=TextGenerationStatus.GENERATED,
        validation_status=ValidationStatus.PASSED,
        review_status=review_status,
        repair_attempt_count=0,
        confidence_score=0.95,
        confidence_label=ConfidenceLabel.HIGH,
        validation_flags=[],
        review_reason=None,
        sentence_provenance=TextProvenance(source="generator", provider="local"),
        translation_provenance=TextProvenance(source="translator", provider="local"),
    )


def make_candidate(*, item_key: str, source_type: str = "frequency") -> object:
    candidate = LexicalCardCandidate(
        submitted_form=item_key,
        display_form=item_key,
        lemma=item_key,
        lemma_key=f"en:{item_key}",
        frequency_rank=1 if source_type == "frequency" else None,
        frequency_level=1 if source_type == "frequency" else None,
        definitions_html=f"definition for {item_key}",
        definition_language="en",
        translation_target_language="pt",
        grounding_status=GroundingStatus.GROUNDED,
        provenance=LexicalProvenance(source="manual", definition=DefinitionRecord(source="manual", value=f"definition for {item_key}")),
    )
    if source_type == "frequency":
        return candidate
    return SimpleNamespace(**candidate.model_dump(), source_type=source_type)


def make_asset(*, item_key: str, asset_kind: AudioAssetKind, status: AudioSynthesisStatus, fallback_used: bool = False) -> AudioAssetRecord:
    text = item_key if asset_kind is AudioAssetKind.WORD else f"I use {item_key} every day."
    normalized = NormalizedTtsInput(
        display_text=text,
        tts_text=text,
        ssml_text=f"<speak version=\"1.0\">{text}</speak>",
    )
    path = Path(f"audio/{asset_kind.value}/{item_key}.mp3")
    if status is AudioSynthesisStatus.SYNTHESIZED:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(SILENT_MP3)
    return AudioAssetRecord(
        job_id="job-1",
        item_key=item_key,
        asset_kind=asset_kind,
        display_text=normalized.display_text,
        normalized_input=normalized,
        provenance=AudioProvenance(
            provider=AudioProvider.AZURE,
            voice_id="en-US-JennyNeural",
            locale="en-US",
            format=AudioFormat.AUDIO_24KHZ_48KBITRATE_MONO_MP3,
            text_hash=normalized.text_hash or "",
            ssml_hash=normalized.ssml_hash or "",
            storage_path=f"audio/{asset_kind.value}/{item_key.replace(':', '_')}.mp3",
            byte_size=len(SILENT_MP3) if status is AudioSynthesisStatus.SYNTHESIZED else 0,
            duration_ms=800 if status is AudioSynthesisStatus.SYNTHESIZED else None,
            status=status,
            fallback_used=fallback_used,
        ),
    )


@dataclass
class FakeTextRepository:
    accepted_records: list[TextQualityRecord]

    def list_accepted_records(self, job_id: str) -> list[TextQualityRecord]:
        return [record for record in self.accepted_records if record.job_id == job_id]


@dataclass
class FakeLexicalRepository:
    candidates: dict[str, object]

    def get_candidate_for_item(self, job_id: str, item_key: str) -> object | None:
        return self.candidates.get(item_key)


@dataclass
class FakeAudioRepository:
    reusable_assets: dict[tuple[str, str, str, str, str], AudioAssetRecord] = field(default_factory=dict)
    existing_assets: dict[tuple[str, str, str], AudioAssetRecord] = field(default_factory=dict)
    saved_assets: list[AudioAssetRecord] = field(default_factory=list)

    def get_reusable_asset(self, *, asset_kind: AudioAssetKind, text_hash: str, ssml_hash: str, voice_id: str, format: AudioFormat) -> AudioAssetRecord | None:
        return self.reusable_assets.get((asset_kind.value, text_hash, ssml_hash, voice_id, format.value))

    def upsert_audio_asset(self, record: AudioAssetRecord) -> AudioAssetRecord:
        self.saved_assets.append(record)
        return record

    def get_asset(self, job_id: str, item_key: str, asset_kind: AudioAssetKind) -> AudioAssetRecord | None:
        return self.existing_assets.get((job_id, item_key, asset_kind.value))


@dataclass
class FakeJobRepository:
    successes: list[tuple[str, str, JobStage]] = field(default_factory=list)

    def record_item_success(self, job_id: str, *, item_key: str, completed_stage: JobStage) -> None:
        self.successes.append((job_id, item_key, completed_stage))


@dataclass
class FakeAudioSynthesisService:
    prepared: dict[str, AudioSynthesisBundle]
    synthesized: list[AudioAssetRecord] = field(default_factory=list)

    def prepare_item_assets(self, *, language: SupportedLanguage, display_word: str, text_record: TextQualityRecord) -> AudioSynthesisBundle:
        return self.prepared[text_record.item_key]

    def synthesize_prepared_asset(self, prepared_asset: AudioAssetRecord) -> AudioAssetRecord:
        path = Path(prepared_asset.provenance.storage_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(SILENT_MP3)
        synthesized = prepared_asset.model_copy(
            update={
                "provenance": prepared_asset.provenance.model_copy(
                    update={
                        "status": AudioSynthesisStatus.SYNTHESIZED,
                        "byte_size": len(SILENT_MP3),
                        "duration_ms": 900,
                    }
                )
            }
        )
        self.synthesized.append(synthesized)
        return synthesized


def test_generate_audio_items_service_reuses_existing_assets() -> None:
    existing_word = make_asset(
        item_key="alpha",
        asset_kind=AudioAssetKind.WORD,
        status=AudioSynthesisStatus.SYNTHESIZED,
    ).model_copy(update={"job_id": "old-job", "item_key": "old-item"})
    prepared_word = make_asset(item_key="alpha", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING)
    prepared_sentence = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING)
    audio_repository = FakeAudioRepository(
        reusable_assets={
            (
                AudioAssetKind.WORD.value,
                prepared_word.normalized_input.text_hash or "",
                prepared_word.normalized_input.ssml_hash or "",
                prepared_word.provenance.voice_id,
                prepared_word.provenance.format.value,
            ): existing_word
        }
    )
    synthesis = FakeAudioSynthesisService(
        prepared={"alpha": AudioSynthesisBundle(word_asset=prepared_word, sentence_asset=prepared_sentence)}
    )

    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={"alpha": make_candidate(item_key="alpha")}),
        text_repository=FakeTextRepository(accepted_records=[make_text_record(item_key="alpha", review_status=ReviewStatus.ACCEPTED)]),
        audio_repository=audio_repository,
        audio_synthesis_service=synthesis,
    )

    result = service.execute(job_id="job-1", deck_language=SupportedLanguage.EN)

    assert result.processed_items == 2
    assert result.reused_items == 1
    assert result.failed_items == 0
    assert len(audio_repository.saved_assets) == 2
    assert audio_repository.saved_assets[0].job_id == "job-1"
    assert audio_repository.saved_assets[0].item_key == "alpha"
    assert audio_repository.saved_assets[0].provenance.storage_path == existing_word.provenance.storage_path
    assert synthesis.synthesized[0].asset_kind is AudioAssetKind.SENTENCE


def test_word_list_audio_contract_is_language_aware_for_mandarin() -> None:
    observed: dict[SupportedLanguage, set[AudioAssetKind]] = {}
    for language in (SupportedLanguage.ZH, SupportedLanguage.EN):
        item_key = f"item-{language.value}"
        prepared_word = make_asset(item_key=item_key, asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING)
        prepared_sentence = make_asset(item_key=item_key, asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING)
        audio_repository = FakeAudioRepository()
        service = GenerateAudioItemsService(
            job_repository=FakeJobRepository(),
            lexical_repository=FakeLexicalRepository(
                candidates={item_key: make_candidate(item_key=item_key, source_type="word-list")}
            ),
            text_repository=FakeTextRepository(
                accepted_records=[make_text_record(item_key=item_key, review_status=ReviewStatus.ACCEPTED)]
            ),
            audio_repository=audio_repository,
            audio_synthesis_service=FakeAudioSynthesisService(
                prepared={item_key: AudioSynthesisBundle(word_asset=prepared_word, sentence_asset=prepared_sentence)}
            ),
        )

        service.execute(job_id="job-1", deck_language=language)
        observed[language] = {asset.asset_kind for asset in audio_repository.saved_assets}

    assert observed[SupportedLanguage.ZH] == {AudioAssetKind.WORD, AudioAssetKind.SENTENCE}
    assert observed[SupportedLanguage.EN] == {AudioAssetKind.WORD, AudioAssetKind.SENTENCE}


def test_generate_audio_items_service_regenerates_mismatched_reusable_word_audio() -> None:
    prepared_word = make_asset(item_key="run", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING)
    prepared_sentence = make_asset(item_key="run", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING)
    corrupted_word = make_asset(item_key="jump", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.SYNTHESIZED).model_copy(
        update={"job_id": "old-job", "item_key": "old-item"}
    )
    audio_repository = FakeAudioRepository(
        reusable_assets={
            (
                AudioAssetKind.WORD.value,
                prepared_word.normalized_input.text_hash or "",
                prepared_word.normalized_input.ssml_hash or "",
                prepared_word.provenance.voice_id,
                prepared_word.provenance.format.value,
            ): corrupted_word
        }
    )
    synthesis = FakeAudioSynthesisService(prepared={"run": AudioSynthesisBundle(word_asset=prepared_word, sentence_asset=prepared_sentence)})
    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={"run": make_candidate(item_key="run")}),
        text_repository=FakeTextRepository(accepted_records=[make_text_record(item_key="run", review_status=ReviewStatus.ACCEPTED)]),
        audio_repository=audio_repository,
        audio_synthesis_service=synthesis,
    )

    result = service.execute(job_id="job-1", deck_language=SupportedLanguage.EN)

    assert result.processed_items == 2
    assert result.reused_items == 0
    assert audio_repository.saved_assets[0].display_text == "run"
    assert audio_repository.saved_assets[0].provenance.storage_path != corrupted_word.provenance.storage_path
    assert synthesis.synthesized[0].asset_kind is AudioAssetKind.WORD


def test_generate_audio_items_service_keeps_sentence_reuse_outside_word_gate() -> None:
    prepared_word = make_asset(item_key="alpha", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING)
    prepared_sentence = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING)
    existing_sentence = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.SYNTHESIZED).model_copy(
        update={"job_id": "old-job", "item_key": "old-item"}
    )
    audio_repository = FakeAudioRepository(
        reusable_assets={
            (
                AudioAssetKind.SENTENCE.value,
                prepared_sentence.normalized_input.text_hash or "",
                prepared_sentence.normalized_input.ssml_hash or "",
                prepared_sentence.provenance.voice_id,
                prepared_sentence.provenance.format.value,
            ): existing_sentence
        }
    )
    synthesis = FakeAudioSynthesisService(prepared={"alpha": AudioSynthesisBundle(word_asset=prepared_word, sentence_asset=prepared_sentence)})
    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={"alpha": make_candidate(item_key="alpha")}),
        text_repository=FakeTextRepository(accepted_records=[make_text_record(item_key="alpha", review_status=ReviewStatus.ACCEPTED)]),
        audio_repository=audio_repository,
        audio_synthesis_service=synthesis,
    )

    result = service.execute(job_id="job-1", deck_language=SupportedLanguage.EN)

    assert result.processed_items == 2
    assert result.reused_items == 1
    assert audio_repository.saved_assets[1].asset_kind is AudioAssetKind.SENTENCE
    assert audio_repository.saved_assets[1].provenance.storage_path == existing_sentence.provenance.storage_path
    assert [asset.asset_kind for asset in synthesis.synthesized] == [AudioAssetKind.WORD]


def test_generate_audio_items_service_skips_review_required_text_rows() -> None:
    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={"alpha": make_candidate(item_key="alpha")}),
        text_repository=FakeTextRepository(accepted_records=[]),
        audio_repository=FakeAudioRepository(),
        audio_synthesis_service=FakeAudioSynthesisService(prepared={}),
    )

    result = service.execute(job_id="job-1", deck_language=SupportedLanguage.EN)

    assert result.processed_items == 0
    assert result.reused_items == 0
    assert result.fallback_items == 0
    assert result.failed_items == 0


def test_generate_audio_items_service_tracks_fallback_and_failure_counters() -> None:
    prepared_word = make_asset(item_key="alpha", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING, fallback_used=True)
    prepared_sentence = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.FAILED)
    synthesis = FakeAudioSynthesisService(
        prepared={"alpha": AudioSynthesisBundle(word_asset=prepared_word, sentence_asset=prepared_sentence)}
    )
    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={"alpha": make_candidate(item_key="alpha")}),
        text_repository=FakeTextRepository(accepted_records=[make_text_record(item_key="alpha", review_status=ReviewStatus.ACCEPTED)]),
        audio_repository=FakeAudioRepository(),
        audio_synthesis_service=synthesis,
    )

    result = service.execute(job_id="job-1", deck_language=SupportedLanguage.EN)

    assert result.processed_items == 2
    assert result.fallback_items == 1
    assert result.failed_items == 1


@pytest.mark.parametrize(("language", "expected"), [
    (SupportedLanguage.EN, [AudioAssetKind.WORD, AudioAssetKind.SENTENCE]),
    (SupportedLanguage.DE, [AudioAssetKind.WORD, AudioAssetKind.SENTENCE]),
])
def test_generate_audio_items_service_uses_highlight_template_audio(language, expected, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    item_key = "highlight:abc:wash"
    prepared_word = make_asset(item_key=item_key, asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING)
    prepared_sentence = make_asset(item_key=item_key, asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING)
    synthesis = FakeAudioSynthesisService(
        prepared={item_key: AudioSynthesisBundle(word_asset=prepared_word, sentence_asset=prepared_sentence)}
    )
    audio_repository = FakeAudioRepository()
    job_repository = FakeJobRepository()
    service = GenerateAudioItemsService(
        job_repository=job_repository,
        lexical_repository=FakeLexicalRepository(candidates={item_key: make_candidate(item_key=item_key, source_type="kindle-highlights")}),
        text_repository=FakeTextRepository(accepted_records=[make_text_record(item_key=item_key, review_status=ReviewStatus.ACCEPTED)]),
        audio_repository=audio_repository,
        audio_synthesis_service=synthesis,
    )

    result = service.execute(job_id="job-1", deck_language=language)

    assert result.processed_items == len(expected)
    assert [asset.asset_kind for asset in audio_repository.saved_assets] == expected
    assert [asset.asset_kind for asset in synthesis.synthesized] == expected
    assert job_repository.successes == [("job-1", item_key, JobStage.SYNTHESIZE_AUDIO)]


def test_generate_audio_items_service_skips_review_required_highlight_rows() -> None:
    item_key = "highlight:abc:wash"
    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={item_key: make_candidate(item_key=item_key)}),
        text_repository=FakeTextRepository(accepted_records=[]),
        audio_repository=FakeAudioRepository(),
        audio_synthesis_service=FakeAudioSynthesisService(prepared={}),
    )

    result = service.execute(job_id="job-1", deck_language=SupportedLanguage.EN)

    assert result.processed_items == 0


def test_generate_audio_items_missing_only_skips_existing_assets() -> None:
    prepared_word = make_asset(item_key="alpha", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING)
    prepared_sentence = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING)
    existing_word = make_asset(item_key="alpha", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.SYNTHESIZED)
    audio_repository = FakeAudioRepository(existing_assets={("job-1", "alpha", AudioAssetKind.WORD.value): existing_word})
    synthesis = FakeAudioSynthesisService(prepared={"alpha": AudioSynthesisBundle(word_asset=prepared_word, sentence_asset=prepared_sentence)})
    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={"alpha": make_candidate(item_key="alpha")}),
        text_repository=FakeTextRepository(accepted_records=[make_text_record(item_key="alpha", review_status=ReviewStatus.ACCEPTED)]),
        audio_repository=audio_repository,
        audio_synthesis_service=synthesis,
    )

    result = service.execute(job_id="job-1", deck_language=SupportedLanguage.EN, missing_only=True)

    assert result.processed_items == 1
    assert {asset.asset_kind for asset in audio_repository.saved_assets} == {AudioAssetKind.SENTENCE}


def test_generate_audio_items_missing_only_retries_failed_assets() -> None:
    prepared_word = make_asset(item_key="alpha", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING)
    prepared_sentence = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING)
    failed_word = make_asset(item_key="alpha", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.FAILED)
    existing_sentence = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.SYNTHESIZED)
    audio_repository = FakeAudioRepository(
        existing_assets={
            ("job-1", "alpha", AudioAssetKind.WORD.value): failed_word,
            ("job-1", "alpha", AudioAssetKind.SENTENCE.value): existing_sentence,
        }
    )
    synthesis = FakeAudioSynthesisService(prepared={"alpha": AudioSynthesisBundle(word_asset=prepared_word, sentence_asset=prepared_sentence)})
    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={"alpha": make_candidate(item_key="alpha")}),
        text_repository=FakeTextRepository(accepted_records=[make_text_record(item_key="alpha", review_status=ReviewStatus.ACCEPTED)]),
        audio_repository=audio_repository,
        audio_synthesis_service=synthesis,
    )

    result = service.execute(job_id="job-1", deck_language=SupportedLanguage.EN, missing_only=True)

    assert result.processed_items == 1
    assert {asset.asset_kind for asset in audio_repository.saved_assets} == {AudioAssetKind.WORD}


def test_generate_audio_items_fallback_only_regenerates_only_fallback_assets() -> None:
    prepared_word = make_asset(item_key="alpha", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING)
    prepared_sentence = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING)
    fallback_word = make_asset(item_key="alpha", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.SYNTHESIZED, fallback_used=True)
    primary_sentence = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.SYNTHESIZED)
    audio_repository = FakeAudioRepository(
        existing_assets={
            ("job-1", "alpha", AudioAssetKind.WORD.value): fallback_word,
            ("job-1", "alpha", AudioAssetKind.SENTENCE.value): primary_sentence,
        }
    )
    synthesis = FakeAudioSynthesisService(prepared={"alpha": AudioSynthesisBundle(word_asset=prepared_word, sentence_asset=prepared_sentence)})
    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={"alpha": make_candidate(item_key="alpha")}),
        text_repository=FakeTextRepository(accepted_records=[make_text_record(item_key="alpha", review_status=ReviewStatus.ACCEPTED)]),
        audio_repository=audio_repository,
        audio_synthesis_service=synthesis,
    )

    result = service.execute(job_id="job-1", deck_language=SupportedLanguage.EN, fallback_only=True)

    assert result.processed_items == 1
    assert {asset.asset_kind for asset in audio_repository.saved_assets} == {AudioAssetKind.WORD}


@pytest.mark.parametrize("damage", ["deleted", "corrupt", "text", "ssml", "voice", "provider", "locale", "format", "hash"])
@pytest.mark.parametrize("missing_only", [False, True])
def test_stale_audio_is_regenerated(damage: str, missing_only: bool) -> None:
    word = make_asset(item_key="alpha", asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING)
    sentence = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING)
    existing = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.SYNTHESIZED)
    if damage == "deleted":
        Path(existing.provenance.storage_path).unlink()
    elif damage == "corrupt":
        Path(existing.provenance.storage_path).write_bytes(b"x" * len(SILENT_MP3))
    elif damage == "text":
        existing.normalized_input.tts_text = "This is an old sentence."
    elif damage == "ssml":
        existing.normalized_input.ssml_text = "<speak>This is an old sentence.</speak>"
    else:
        field_name, replacement = {
            "voice": ("voice_id", "other-voice"),
            "provider": ("provider", AudioProvider.ELEVENLABS),
            "locale": ("locale", "fr-FR"),
            "format": ("format", AudioFormat.MP3),
            "hash": ("text_hash", "stale-hash"),
        }[damage]
        setattr(existing.provenance, field_name, replacement)
    key = (sentence.asset_kind.value, sentence.normalized_input.text_hash or "", sentence.normalized_input.ssml_hash or "", sentence.provenance.voice_id, sentence.provenance.format.value)
    repository = FakeAudioRepository(
        reusable_assets={key: existing},
        existing_assets={("job-1", "alpha", AudioAssetKind.SENTENCE.value): existing},
    )
    synthesis = FakeAudioSynthesisService(prepared={"alpha": AudioSynthesisBundle(word_asset=word, sentence_asset=sentence)})
    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={"alpha": make_candidate(item_key="alpha", source_type="word-list")}),
        text_repository=FakeTextRepository(accepted_records=[make_text_record(item_key="alpha", review_status=ReviewStatus.ACCEPTED)]),
        audio_repository=repository, audio_synthesis_service=synthesis,
    )

    result = service.execute(job_id="job-1", deck_language=SupportedLanguage.EN, missing_only=missing_only)

    assert result.processed_items == 2
    assert result.reused_items == 0
    assert [asset.asset_kind for asset in synthesis.synthesized] == [AudioAssetKind.WORD, AudioAssetKind.SENTENCE]


def test_reusable_sentence_requires_its_display_text_to_match() -> None:
    prepared = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING)
    existing = make_asset(item_key="alpha", asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.SYNTHESIZED)
    existing.display_text = "A stale sentence."

    assert not _can_reuse_asset(prepared, existing)


@pytest.mark.parametrize("overlap", [False, True])
def test_rate_limit_serializes_following_pairs_without_replaying_assets(overlap, monkeypatch):
    from threading import Barrier, BrokenBarrierError
    from types import SimpleNamespace

    from multilang.services.azure_speech_adapter import AzureSpeechAdapter
    from multilang.services.generation_progress import GenerationMetrics
    from multilang.settings import Settings

    counters = GenerationMetrics()
    monkeypatch.setattr("multilang.services.generate_audio_items.metrics", counters)
    first = Barrier(2, timeout=3)
    second = Barrier(2, timeout=0.3)
    concurrent = []
    calls = []

    class Worker(FakeAudioSynthesisService):
        settings = Settings(_env_file=None, audio_workers=2, overlap_audio=overlap)
        adapter = AzureSpeechAdapter(settings)
        provider_call_logger = None

        def synthesize_prepared_asset(self, asset):
            calls.append((asset.item_key, asset.asset_kind))
            if asset.item_key == "alpha":
                first.wait()
                if asset.asset_kind is AudioAssetKind.WORD:
                    self.provider_call_logger.insert(SimpleNamespace(error_code="rate_limited"))
            else:
                try:
                    second.wait()
                    concurrent.append(asset.asset_kind)
                except BrokenBarrierError:
                    pass
            return super().synthesize_prepared_asset(asset)

    keys = ["alpha", "beta"]
    source = "word-list"
    texts = [make_text_record(item_key=k, review_status=ReviewStatus.ACCEPTED) for k in keys]
    candidates = {k: make_candidate(item_key=k, source_type=source) for k in keys}
    prepared = {k: AudioSynthesisBundle(
        word_asset=make_asset(item_key=k, asset_kind=AudioAssetKind.WORD, status=AudioSynthesisStatus.PENDING),
        sentence_asset=make_asset(item_key=k, asset_kind=AudioAssetKind.SENTENCE, status=AudioSynthesisStatus.PENDING),
    ) for k in keys}
    repo = FakeAudioRepository()
    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(), lexical_repository=FakeLexicalRepository(candidates=candidates),
        text_repository=FakeTextRepository(accepted_records=texts), audio_repository=repo,
        audio_synthesis_service=Worker(prepared=prepared),
    )
    if overlap:
        with service.audio_window(SupportedLanguage.FR, overlap=True, source_type=source) as window:
            for text in texts:
                window.accept(text, candidates[text.item_key], source)
    else:
        service.execute(job_id="job-1", deck_language=SupportedLanguage.FR)
    assert not concurrent
    assert counters.audioReduced
    assert len(set(calls)) == len(calls) == len(repo.saved_assets) == 4


@pytest.mark.parametrize("overlap", [False, True])
@pytest.mark.parametrize(("language", "source"), [
    (SupportedLanguage.DE, "kindle-highlights"),
    (SupportedLanguage.FR, "word-list"),
    (SupportedLanguage.ES, "frequency"),
    (SupportedLanguage.JA, "kindle-highlights"),
    (SupportedLanguage.ZH, "word-list"),
])
def test_audio_worker_window_keeps_writes_on_caller(overlap, language, source):
    from threading import Barrier, get_ident
    from types import SimpleNamespace

    from multilang.services.azure_speech_adapter import AzureSpeechAdapter
    from multilang.settings import Settings

    caller = get_ident()
    barrier = Barrier(2, timeout=4)
    logged = []

    class Worker(FakeAudioSynthesisService):
        settings = (Settings(_env_file=None, highlight_audio_workers=2, highlight_overlap_audio=True)
                    if language is SupportedLanguage.DE else Settings(_env_file=None, audio_workers=2, overlap_audio=True))
        adapter = AzureSpeechAdapter(settings)
        provider_call_logger = SimpleNamespace(insert=lambda event: logged.append((get_ident(), event)))

        def synthesize_prepared_asset(self, asset):
            assert get_ident() != caller
            barrier.wait()
            self.provider_call_logger.insert(asset.asset_kind)
            return super().synthesize_prepared_asset(asset)

    text = make_text_record(item_key="alpha", review_status=ReviewStatus.ACCEPTED)
    candidate = make_candidate(item_key="alpha", source_type=source)
    def asset(kind):
        return make_asset(item_key="alpha", asset_kind=kind, status=AudioSynthesisStatus.PENDING)

    service = GenerateAudioItemsService(
        job_repository=FakeJobRepository(),
        lexical_repository=FakeLexicalRepository(candidates={"alpha": candidate}),
        text_repository=FakeTextRepository(accepted_records=[text]),
        audio_repository=FakeAudioRepository(),
        audio_synthesis_service=Worker(prepared={"alpha": AudioSynthesisBundle(
            word_asset=asset(AudioAssetKind.WORD), sentence_asset=asset(AudioAssetKind.SENTENCE))}),
    )
    if overlap:
        with service.audio_window(language, overlap=True, source_type=source) as window:
            window.accept(text, candidate, source)
            assert not logged
        result = window.result
    else:
        result = service.execute(job_id="job-1", deck_language=language)
    assert result.processed_items == 2
    assert logged == [(caller, AudioAssetKind.WORD), (caller, AudioAssetKind.SENTENCE)]
