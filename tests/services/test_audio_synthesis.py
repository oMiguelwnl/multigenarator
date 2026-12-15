"""Tests for Phase 4 audio synthesis boundaries."""

from __future__ import annotations

from pathlib import Path

import pytest
from support.audio import SILENT_MP3, SILENT_MP3_DURATION_MS

from multilang.domain.audio import AudioAssetKind, AudioFormat, AudioProvider, AudioSynthesisStatus
from multilang.domain.jobs import SupportedLanguage
from multilang.domain.text_quality import (
    ConfidenceLabel,
    ReviewStatus,
    TextGenerationStatus,
    TextProvenance,
    TextQualityRecord,
    ValidationStatus,
)
from multilang.services.audio_synthesis import (
    AudioSynthesisAdapter,
    AudioSynthesisBundle,
    AudioSynthesisResponse,
    AudioSynthesisService,
)
from multilang.services.audio_voice_registry import VoiceSelection
from multilang.settings import Settings


def make_text_record(**overrides: object) -> TextQualityRecord:
    payload: dict[str, object] = {
        "job_id": "job-123",
        "item_key": "item-1",
        "lexical_candidate_id": "lex-123",
        "example_sentence": "I read every night.",
        "translation_text": "Eu leio toda noite.",
        "generation_status": TextGenerationStatus.GENERATED,
        "validation_status": ValidationStatus.PASSED,
        "review_status": ReviewStatus.ACCEPTED,
        "repair_attempt_count": 0,
        "confidence_score": 0.96,
        "confidence_label": ConfidenceLabel.HIGH,
        "validation_flags": [],
        "review_reason": None,
        "sentence_provenance": TextProvenance(source="generator", provider="local"),
        "translation_provenance": TextProvenance(source="translator", provider="local"),
    }
    payload.update(overrides)
    return TextQualityRecord(**payload)


def test_mandarin_audio_blocks_unreviewed_context_before_provider_lookup(tmp_path):
    service = AudioSynthesisService(adapter=FakeAudioAdapter(tmp_path),
        settings=Settings(_env_file=None, audio_storage_dir=tmp_path))
    with pytest.raises(ValueError, match="review"):
        service.prepare_item_assets(language=SupportedLanguage.ZH, display_word="长",
            text_record=make_text_record(example_sentence="这条路很长。"))
    assert service.adapter.calls == []


def test_mandarin_audio_binds_saved_readings_to_word_and_sentence(tmp_path):
    from test_mandarin_pronunciation_store import bundle, save

    from multilang.services.mandarin_pronunciation_store import load_pronunciation_store

    path, digest = save(tmp_path, bundle())
    service = AudioSynthesisService(adapter=FakeAudioAdapter(tmp_path),
        settings=Settings(_env_file=None, audio_storage_dir=tmp_path),
        mandarin_review_service=load_pronunciation_store(path, digest))
    result = service.prepare_item_assets(language=SupportedLanguage.ZH, display_word="长",
        text_record=make_text_record(example_sentence="这条路很长。"))
    assert 'ph="chang 2"' in result.word_asset.normalized_input.ssml_text
    assert 'chang 2' in result.sentence_asset.normalized_input.ssml_text
    assert result.word_asset.normalized_input.tts_text == "长"
    assert result.sentence_asset.normalized_input.tts_text == "这条路很长。"


def test_japanese_reviewed_reading_changes_audio_identity_and_preserves_display(tmp_path):
    from multilang.services.audio.integrity import assert_word_audio_matches_word

    service = AudioSynthesisService(adapter=FakeAudioAdapter(tmp_path),
        settings=Settings(_env_file=None, audio_storage_dir=tmp_path))
    args = dict(language=SupportedLanguage.JA, display_word="人気", text_record=make_text_record())
    a = service.prepare_item_assets(**args, japanese_reading="ひとけ").word_asset
    b = service.prepare_item_assets(**args, japanese_reading="にんき").word_asset
    assert a.normalized_input.tts_text == "人気"
    assert 'alphabet="sapi"' in a.normalized_input.ssml_text
    assert 'ph="ヒトケ"' in a.normalized_input.ssml_text
    assert a.provenance.storage_path != b.provenance.storage_path
    assert_word_audio_matches_word(a, "人気", item_key=a.item_key)
    with pytest.raises(ValueError):
        service.prepare_item_assets(**args, japanese_reading='<sub alias="x">')


class FakeAudioAdapter(AudioSynthesisAdapter):
    def __init__(self, base_dir: Path, *, available_voice_ids: set[str] | None = None) -> None:
        self.base_dir = base_dir
        self._available_voice_ids = available_voice_ids
        self.calls: list[tuple[str, str, str, Path]] = []

    def available_voice_ids(self) -> set[str] | None:
        return self._available_voice_ids

    def synthesize(
        self,
        *,
        ssml_text: str,
        voice_id: str,
        locale: str,
        output_path: Path,
        audio_format: str,
    ) -> AudioSynthesisResponse:
        self.calls.append((ssml_text, voice_id, locale, output_path))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(SILENT_MP3)
        return AudioSynthesisResponse(storage_path=output_path, byte_size=output_path.stat().st_size, duration_ms=875)


class FlakyAudioAdapter(FakeAudioAdapter):
    def synthesize(
        self,
        *,
        ssml_text: str,
        voice_id: str,
        locale: str,
        output_path: Path,
        audio_format: str,
    ) -> AudioSynthesisResponse:
        self.calls.append((ssml_text, voice_id, locale, output_path))
        if len(self.calls) == 1:
            raise TimeoutError("temporary timeout api_key=secret")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(SILENT_MP3)
        return AudioSynthesisResponse(storage_path=output_path, byte_size=output_path.stat().st_size, duration_ms=875)


class RecordingProviderCallLogger:
    def __init__(self) -> None:
        self.records = []

    def insert(self, record):
        self.records.append(record)
        return record


class MissingFileAdapter(FakeAudioAdapter):
    def synthesize(
        self,
        *,
        ssml_text: str,
        voice_id: str,
        locale: str,
        output_path: Path,
        audio_format: str,
    ) -> AudioSynthesisResponse:
        self.calls.append((ssml_text, voice_id, locale, output_path))
        return AudioSynthesisResponse(storage_path=output_path, byte_size=0, duration_ms=None)


class RaisingAdapter(FakeAudioAdapter):
    def synthesize(
        self,
        *,
        ssml_text: str,
        voice_id: str,
        locale: str,
        output_path: Path,
        audio_format: str,
    ) -> AudioSynthesisResponse:
        raise RuntimeError("azure canceled")


class FakeElevenLabsAdapter(FakeAudioAdapter):
    provider = AudioProvider.ELEVENLABS
    audio_format = AudioFormat.MP3_44100_128

    def select_voice(self, language: SupportedLanguage) -> VoiceSelection:
        return VoiceSelection(
            language=language,
            voice_id="elevenlabs-voice",
            locale="pl-PL",
            registry_version="elevenlabs-test",
            fallback_used=False,
        )


def build_service(tmp_path: Path, *, available_voice_ids: set[str] | None = None) -> AudioSynthesisService:
    return AudioSynthesisService(
        adapter=FakeAudioAdapter(tmp_path, available_voice_ids=available_voice_ids),
        settings=Settings(audio_storage_dir=tmp_path / "audio"),
    )


def test_audio_synthesis_selects_voice_once_per_pair(tmp_path: Path, monkeypatch) -> None:
    service = build_service(tmp_path)
    calls = []

    def select(language):
        calls.append(language)
        return VoiceSelection(
            language=language, voice_id=f"voice-{len(calls)}", locale="en-US",
            registry_version="test", fallback_used=False,
        )

    monkeypatch.setattr(service.adapter, "select_voice", select, raising=False)
    pair = service.synthesize_item(language=SupportedLanguage.EN, display_word="read", text_record=make_text_record())
    assert calls == [SupportedLanguage.EN]
    assert pair.word_asset.provenance.voice_id == pair.sentence_asset.provenance.voice_id == "voice-1"


def test_audio_synthesis_service_rejects_review_required_text(tmp_path: Path) -> None:
    service = build_service(tmp_path)
    review_required = make_text_record(review_status=ReviewStatus.REVIEW_REQUIRED)

    bundle = service.synthesize_item(
        language=SupportedLanguage.EN,
        display_word="read",
        text_record=review_required,
    )

    assert bundle.word_asset.provenance.status is AudioSynthesisStatus.FAILED
    assert bundle.sentence_asset.provenance.status is AudioSynthesisStatus.FAILED
    assert bundle.word_asset.provenance.byte_size == 0
    assert bundle.sentence_asset.provenance.byte_size == 0


def test_audio_synthesis_service_persists_fallback_used(tmp_path: Path) -> None:
    service = build_service(tmp_path, available_voice_ids={"nl-NL-MaartenNeural", "nl-BE-DenaNeural"})

    bundle = service.synthesize_item(
        language=SupportedLanguage.NL,
        display_word="lezen",
        text_record=make_text_record(
            example_sentence="Ik lees elke avond.",
            translation_text="I read every evening.",
        ),
    )

    assert bundle.word_asset.provenance.status is AudioSynthesisStatus.SYNTHESIZED
    assert bundle.word_asset.provenance.voice_id == "nl-NL-MaartenNeural"
    assert bundle.word_asset.provenance.fallback_used is True
    assert bundle.sentence_asset.provenance.fallback_used is True


def test_audio_synthesis_service_reuses_deterministic_storage_keys(tmp_path: Path) -> None:
    service = build_service(tmp_path)
    record = make_text_record(example_sentence="I   read every night.")

    first = service.synthesize_item(
        language=SupportedLanguage.EN,
        display_word="read",
        text_record=record,
    )
    second = service.synthesize_item(
        language=SupportedLanguage.EN,
        display_word="read",
        text_record=record,
    )

    assert first.word_asset.provenance.storage_path == second.word_asset.provenance.storage_path
    assert first.sentence_asset.provenance.storage_path == second.sentence_asset.provenance.storage_path
    assert first.word_asset.display_text == "read"
    assert first.word_asset.normalized_input.tts_text == "read"
    assert first.sentence_asset.normalized_input.tts_text == "I read every night."


def test_audio_synthesis_service_rejects_missing_or_empty_media_files(tmp_path: Path) -> None:
    service = AudioSynthesisService(
        adapter=MissingFileAdapter(tmp_path),
        settings=Settings(audio_storage_dir=tmp_path / "audio"),
    )

    bundle = service.synthesize_item(
        language=SupportedLanguage.EN,
        display_word="read",
        text_record=make_text_record(),
    )

    assert bundle.word_asset.provenance.status is AudioSynthesisStatus.FAILED
    assert bundle.word_asset.provenance.byte_size == 0
    assert bundle.sentence_asset.provenance.status is AudioSynthesisStatus.FAILED


def test_audio_synthesis_service_marks_adapter_errors_as_failed(tmp_path: Path) -> None:
    service = AudioSynthesisService(
        adapter=RaisingAdapter(tmp_path),
        settings=Settings(audio_storage_dir=tmp_path / "audio"),
    )

    bundle = service.synthesize_item(
        language=SupportedLanguage.EN,
        display_word="read",
        text_record=make_text_record(),
    )

    assert bundle.word_asset.provenance.status is AudioSynthesisStatus.FAILED
    assert bundle.sentence_asset.provenance.status is AudioSynthesisStatus.FAILED


def test_audio_synthesis_service_records_elevenlabs_provider_and_format(tmp_path: Path) -> None:
    service = AudioSynthesisService(
        adapter=FakeElevenLabsAdapter(tmp_path),
        settings=Settings(audio_storage_dir=tmp_path / "audio"),
    )

    bundle = service.synthesize_item(
        language=SupportedLanguage.PL,
        display_word="dom",
        text_record=make_text_record(example_sentence="To jest duzy dom."),
    )

    assert bundle.word_asset.provenance.provider is AudioProvider.ELEVENLABS
    assert bundle.word_asset.provenance.format is AudioFormat.MP3_44100_128
    assert bundle.word_asset.provenance.voice_id == "elevenlabs-voice"
    assert "elevenlabs-test" in bundle.word_asset.provenance.storage_path


def test_audio_synthesis_service_returns_separate_word_and_sentence_assets(tmp_path: Path) -> None:
    service = build_service(tmp_path)

    bundle = service.synthesize_item(
        language=SupportedLanguage.EN,
        display_word="read",
        text_record=make_text_record(example_sentence="I read before bed."),
    )

    assert isinstance(bundle, AudioSynthesisBundle)
    assert bundle.word_asset.asset_kind is AudioAssetKind.WORD
    assert bundle.sentence_asset.asset_kind is AudioAssetKind.SENTENCE
    assert bundle.word_asset.provenance.storage_path != bundle.sentence_asset.provenance.storage_path
    assert bundle.word_asset.display_text == "read"
    assert bundle.sentence_asset.display_text == "I read before bed."


def test_audio_synthesis_service_applies_prominent_prosody_to_word_only(tmp_path: Path) -> None:
    service = build_service(tmp_path)

    bundle = service.prepare_item_assets(
        language=SupportedLanguage.EN,
        display_word="read",
        text_record=make_text_record(example_sentence="I read before bed."),
    )

    word_ssml = bundle.word_asset.normalized_input.ssml_text or ""
    sentence_ssml = bundle.sentence_asset.normalized_input.ssml_text or ""
    assert '<prosody rate="-10%" pitch="+8%" volume="+20%">read</prosody>' in word_ssml
    assert "<prosody" not in sentence_ssml


def test_audio_synthesis_service_logs_tts_provider_calls(tmp_path: Path) -> None:
    logger = RecordingProviderCallLogger()
    service = AudioSynthesisService(
        adapter=FakeAudioAdapter(tmp_path),
        settings=Settings(audio_storage_dir=tmp_path / "audio"),
        provider_call_logger=logger,
    )

    service.synthesize_item(language=SupportedLanguage.EN, display_word="read", text_record=make_text_record())

    assert [record.operation for record in logger.records] == ["audio_word", "audio_sentence"]
    assert all(record.provider == "azure" for record in logger.records)
    assert all(record.prompt_hash for record in logger.records)


def test_audio_synthesis_service_logs_successful_retry_attempt_count(tmp_path: Path) -> None:
    logger = RecordingProviderCallLogger()
    service = AudioSynthesisService(
        adapter=FlakyAudioAdapter(tmp_path),
        settings=Settings(
            audio_storage_dir=tmp_path / "audio",
            default_retry_attempts=2,
            provider_retry_base_delay_seconds=0,
        ),
        provider_call_logger=logger,
    )
    prepared = service.prepare_item_assets(
        language=SupportedLanguage.EN,
        display_word="read",
        text_record=make_text_record(),
    ).word_asset

    service.synthesize_prepared_asset(prepared)

    assert [(record.status, record.attempt) for record in logger.records] == [("failure", 1), ("success", 2)]


@pytest.mark.parametrize("payload", [b"not audio", b"ID3" + bytes(200), SILENT_MP3[:100]])
def test_synthesis_rejects_corrupt_nonempty_media(tmp_path: Path, payload: bytes) -> None:
    service = build_service(tmp_path)
    path = tmp_path / "broken.mp3"
    path.write_bytes(payload)
    response = AudioSynthesisResponse(storage_path=path, byte_size=len(payload), duration_ms=800)

    assert not service._is_valid_media(expected_path=path, response=response)


def test_synthesis_records_decoded_duration_instead_of_provider_claim(tmp_path: Path) -> None:
    bundle = build_service(tmp_path).synthesize_item(
        language=SupportedLanguage.EN, display_word="read", text_record=make_text_record(),
    )

    assert bundle.word_asset.provenance.status is AudioSynthesisStatus.SYNTHESIZED
    assert bundle.word_asset.provenance.duration_ms == SILENT_MP3_DURATION_MS


def test_synthesis_rejects_reported_size_mismatch(tmp_path: Path) -> None:
    path = tmp_path / "wrong-size.mp3"
    path.write_bytes(SILENT_MP3)
    response = AudioSynthesisResponse(storage_path=path, byte_size=len(SILENT_MP3) + 1, duration_ms=313)

    assert not build_service(tmp_path)._is_valid_media(expected_path=path, response=response)
