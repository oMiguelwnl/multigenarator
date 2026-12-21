"""Azure-first audio synthesis, normalization, and integrity validation."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from html import escape
from pathlib import Path
from time import perf_counter
from typing import Protocol

from multilang.domain.audio import (
    AudioAssetKind,
    AudioAssetRecord,
    AudioFormat,
    AudioProvenance,
    AudioProvider,
    AudioSynthesisStatus,
    NormalizedTtsInput,
)
from multilang.domain.jobs import SupportedLanguage
from multilang.domain.text_quality import ReviewStatus, TextQualityRecord, ValidationStatus
from multilang.repositories.provider_call_log_repository import ProviderCallLogCreate
from multilang.services.audio.integrity import assert_same_voice, normalize_tts_text
from multilang.services.audio.media_validation import AudioMediaInfo, inspect_local_mp3
from multilang.services.audio_voice_registry import (
    VoiceSelection,
    VoiceSelectionError,
    select_voice,
)
from multilang.services.provider_retry import (
    ProviderCircuitBreaker,
    ProviderCircuitOpenError,
    ProviderRetryContext,
    ProviderRetryError,
    classify_provider_error,
    retry_provider_call,
    safe_provider_error_summary,
)
from multilang.settings import Settings


@dataclass(frozen=True, slots=True)
class AudioSynthesisResponse:
    storage_path: Path
    byte_size: int
    duration_ms: int | None
    provider: AudioProvider | None = None
    voice_id: str | None = None
    locale: str | None = None
    audio_format: AudioFormat | None = None
    fallback_used: bool | None = None


class AudioSynthesisAdapter(Protocol):
    def available_voice_ids(self) -> set[str] | None: ...

    def synthesize(
        self,
        *,
        ssml_text: str,
        voice_id: str,
        locale: str,
        output_path: Path,
        audio_format: str,
    ) -> AudioSynthesisResponse: ...


@dataclass(frozen=True, slots=True)
class AudioSynthesisBundle:
    word_asset: AudioAssetRecord
    sentence_asset: AudioAssetRecord


class AudioSynthesisService:
    """Build and validate separate word and sentence audio assets."""

    def __init__(self, *, adapter: AudioSynthesisAdapter, settings: Settings | None = None, provider_call_logger: object | None = None, circuit_breaker: ProviderCircuitBreaker | None = None, mandarin_review_service: object | None = None) -> None:
        self.adapter = adapter
        self.settings = settings or Settings()
        self.provider_call_logger = provider_call_logger
        self.circuit_breaker = circuit_breaker
        from multilang.services.mandarin_pronunciation_store import load_pronunciation_store
        self.mandarin_review_service = mandarin_review_service or load_pronunciation_store(
            self.settings.mandarin_review_bundle_path, self.settings.mandarin_review_bundle_sha256,
        )

    def synthesize_item(
        self,
        *,
        language: SupportedLanguage,
        display_word: str,
        text_record: TextQualityRecord,
    ) -> AudioSynthesisBundle:
        prepared = self.prepare_item_assets(
            language=language,
            display_word=display_word,
            text_record=text_record,
        )
        word_asset = self.synthesize_prepared_asset(prepared.word_asset)
        sentence_asset = self.synthesize_prepared_asset(prepared.sentence_asset)
        if (word_asset.provenance.status is AudioSynthesisStatus.SYNTHESIZED
                and sentence_asset.provenance.status is AudioSynthesisStatus.SYNTHESIZED):
            assert_same_voice(word_asset.provenance, sentence_asset.provenance)
        return AudioSynthesisBundle(word_asset=word_asset, sentence_asset=sentence_asset)

    def prepare_item_assets(
        self,
        *,
        language: SupportedLanguage,
        display_word: str,
        text_record: TextQualityRecord,
        japanese_reading: str | None = None,
    ) -> AudioSynthesisBundle:
        spoken = (None, None)
        if language is SupportedLanguage.ZH:
            spoken = self.mandarin_review_service.spoken(
                word=display_word, sentence=text_record.example_sentence or "",
            )
        if japanese_reading is not None:
            from multilang.services.japanese_analysis import validate_japanese_reading
            if language is not SupportedLanguage.JA:
                raise ValueError("Japanese reading requires Japanese audio")
            japanese_reading = validate_japanese_reading(japanese_reading)
        try:
            voice = self._select_voice(language) if self._is_accepted(text_record) else None
        except VoiceSelectionError:
            voice = None
        if voice is None:
            return AudioSynthesisBundle(
                word_asset=self._failed_asset(
                    job_id=text_record.job_id,
                    item_key=text_record.item_key,
                    asset_kind=AudioAssetKind.WORD,
                    display_text=display_word,
                    reason_text=display_word,
                ),
                sentence_asset=self._failed_asset(
                    job_id=text_record.job_id,
                    item_key=text_record.item_key,
                    asset_kind=AudioAssetKind.SENTENCE,
                    display_text=text_record.example_sentence or "",
                    reason_text=text_record.example_sentence or "",
                ),
            )

        return AudioSynthesisBundle(
            word_asset=self._prepare_asset(
                voice=voice,
                job_id=text_record.job_id,
                item_key=text_record.item_key,
                asset_kind=AudioAssetKind.WORD,
                display_text=display_word,
                japanese_reading=japanese_reading,
                mandarin_spoken_pinyin=spoken[0],
            ),
            sentence_asset=self._prepare_asset(
                voice=voice,
                job_id=text_record.job_id,
                item_key=text_record.item_key,
                asset_kind=AudioAssetKind.SENTENCE,
                display_text=text_record.example_sentence or "",
                mandarin_spoken_pinyin=spoken[1],
            ),
        )

    def synthesize_prepared_asset(self, prepared_asset: AudioAssetRecord) -> AudioAssetRecord:
        if prepared_asset.provenance.status is AudioSynthesisStatus.FAILED:
            return prepared_asset

        output_path = Path(prepared_asset.provenance.storage_path)
        started = perf_counter()
        try:
            success_attempt = 1

            def record_success_attempt(attempt: int) -> None:
                nonlocal success_attempt
                success_attempt = attempt

            retry_context = ProviderRetryContext(
                provider=str(self._provider().value),
                operation=f"audio_{prepared_asset.asset_kind.value}",
                voice_id=prepared_asset.provenance.voice_id,
                job_id=prepared_asset.job_id,
                item_key=prepared_asset.item_key,
            )
            response = retry_provider_call(
                lambda: self.adapter.synthesize(
                    ssml_text=prepared_asset.normalized_input.ssml_text or prepared_asset.normalized_input.tts_text,
                    voice_id=prepared_asset.provenance.voice_id,
                    locale=prepared_asset.provenance.locale,
                    output_path=output_path,
                    audio_format=self._audio_format().value,
                ),
                attempts=self.settings.default_retry_attempts,
                base_delay_seconds=self.settings.provider_retry_base_delay_seconds,
                max_delay_seconds=self.settings.provider_retry_max_delay_seconds,
                jitter_ratio=self.settings.provider_retry_jitter_ratio,
                context=retry_context,
                circuit_breaker=self.circuit_breaker,
                call_logger=self.provider_call_logger,
                success_attempt_callback=record_success_attempt,
            )
        except Exception as exc:
            if not isinstance(exc, (ProviderCircuitOpenError, ProviderRetryError)):
                self._log_provider_call(
                    prepared_asset=prepared_asset,
                    status="failure",
                    latency_ms=_elapsed_ms(started),
                    error_code=type(exc).__name__,
                    error_summary=safe_provider_error_summary(exc),
                )
            failed = self._build_record(
                job_id=prepared_asset.job_id,
                item_key=prepared_asset.item_key,
                asset_kind=prepared_asset.asset_kind,
                display_text=prepared_asset.display_text,
                normalized_input=prepared_asset.normalized_input,
                voice_id=prepared_asset.provenance.voice_id,
                locale=prepared_asset.provenance.locale,
                storage_path=str(output_path),
                byte_size=0,
                duration_ms=None,
                status=AudioSynthesisStatus.FAILED,
                fallback_used=prepared_asset.provenance.fallback_used,
            )

            # Only a rejected request or a local circuit block is safe to replay.
            cause = exc.__cause__ or exc
            if (isinstance(exc, ProviderCircuitOpenError) and exc.__cause__ is None
                    or classify_provider_error(cause) == "rate_limited"):
                return failed.model_copy(update={"retryable_throttle": True})
            return failed

        media_info = self._inspect_media(expected_path=output_path, response=response)
        if media_info is None:
            self._log_provider_call(
                prepared_asset=prepared_asset,
                status="failure",
                latency_ms=_elapsed_ms(started),
                error_code="invalid_media",
                error_summary="provider returned missing, inconsistent, or undecodable media",
            )
            return self._build_record(
                job_id=prepared_asset.job_id,
                item_key=prepared_asset.item_key,
                asset_kind=prepared_asset.asset_kind,
                display_text=prepared_asset.display_text,
                normalized_input=prepared_asset.normalized_input,
                voice_id=prepared_asset.provenance.voice_id,
                locale=prepared_asset.provenance.locale,
                storage_path=str(output_path),
                byte_size=0,
                duration_ms=None,
                status=AudioSynthesisStatus.FAILED,
                fallback_used=prepared_asset.provenance.fallback_used,
            )

        self._log_provider_call(
            prepared_asset=prepared_asset,
            status="success",
            attempt=success_attempt,
            latency_ms=_elapsed_ms(started),
            response_hash=_safe_hash(response.storage_path.name),
        )
        return self._build_record(
            job_id=prepared_asset.job_id,
            item_key=prepared_asset.item_key,
            asset_kind=prepared_asset.asset_kind,
            display_text=prepared_asset.display_text,
            normalized_input=prepared_asset.normalized_input,
            voice_id=response.voice_id or prepared_asset.provenance.voice_id,
            locale=response.locale or prepared_asset.provenance.locale,
            storage_path=str(response.storage_path),
            byte_size=media_info.byte_size,
            duration_ms=media_info.duration_ms,
            status=AudioSynthesisStatus.SYNTHESIZED,
            fallback_used=response.fallback_used
            if response.fallback_used is not None
            else prepared_asset.provenance.fallback_used,
            provider=response.provider,
            audio_format=response.audio_format,
            artifact_sha256=media_info.artifact_sha256,
        )

    def _prepare_asset(
        self,
        *,
        voice: VoiceSelection,
        job_id: str,
        item_key: str,
        asset_kind: AudioAssetKind,
        display_text: str,
        japanese_reading: str | None = None,
        mandarin_spoken_pinyin: str | None = None,
    ) -> AudioAssetRecord:
        normalized_input = self._normalize_input(display_text, asset_kind=asset_kind,
            japanese_reading=japanese_reading, mandarin_spoken_pinyin=mandarin_spoken_pinyin)

        output_path = self._build_storage_path(
            asset_kind=asset_kind,
            normalized_input=normalized_input,
            voice_id=voice.voice_id,
            locale=voice.locale,
            registry_version=voice.registry_version,
        )

        return self._build_record(
            job_id=job_id,
            item_key=item_key,
            asset_kind=asset_kind,
            display_text=display_text,
            normalized_input=normalized_input,
            voice_id=voice.voice_id,
            locale=voice.locale,
            storage_path=str(output_path),
            byte_size=0,
            duration_ms=None,
            status=AudioSynthesisStatus.PENDING,
            fallback_used=voice.fallback_used,
        )

    def _failed_asset(
        self,
        *,
        job_id: str,
        item_key: str,
        asset_kind: AudioAssetKind,
        display_text: str,
        reason_text: str,
    ) -> AudioAssetRecord:
        display = display_text or reason_text or asset_kind.value
        normalized_input = self._normalize_input(display, asset_kind=asset_kind)
        return self._build_record(
            job_id=job_id,
            item_key=item_key,
            asset_kind=asset_kind,
            display_text=display,
            normalized_input=normalized_input,
            voice_id="unresolved",
            locale="unresolved",
            storage_path=str(self._build_storage_path(
                asset_kind=asset_kind,
                normalized_input=normalized_input,
                voice_id="unresolved",
                locale="unresolved",
                registry_version="unresolved",
            )),
            byte_size=0,
            duration_ms=None,
            status=AudioSynthesisStatus.FAILED,
            fallback_used=False,
        )

    def _build_record(
        self,
        *,
        job_id: str,
        item_key: str,
        asset_kind: AudioAssetKind,
        display_text: str,
        normalized_input: NormalizedTtsInput,
        voice_id: str,
        locale: str,
        storage_path: str,
        byte_size: int,
        duration_ms: int | None,
        status: AudioSynthesisStatus,
        fallback_used: bool,
        provider: AudioProvider | None = None,
        audio_format: AudioFormat | None = None,
        artifact_sha256: str | None = None,
    ) -> AudioAssetRecord:
        return AudioAssetRecord(
            job_id=job_id,
            item_key=item_key,
            asset_kind=asset_kind,
            display_text=display_text,
            normalized_input=normalized_input,
            provenance=AudioProvenance(
                provider=provider or self._provider(),
                voice_id=voice_id,
                locale=locale,
                format=audio_format or self._audio_format(),
                text_hash=normalized_input.text_hash or "",
                ssml_hash=normalized_input.ssml_hash or "",
                storage_path=storage_path,
                byte_size=byte_size,
                duration_ms=duration_ms,
                status=status,
                fallback_used=fallback_used,
                artifact_sha256=artifact_sha256,
            ),
        )

    def _select_voice(self, language: SupportedLanguage) -> VoiceSelection:
        adapter_selector = getattr(self.adapter, "select_voice", None)
        if callable(adapter_selector):
            return adapter_selector(language)
        return select_voice(
            language,
            available_voice_ids=self.adapter.available_voice_ids(),
        )

    def _provider(self) -> AudioProvider:
        return AudioProvider(getattr(self.adapter, "provider", AudioProvider.AZURE))

    def _audio_format(self) -> AudioFormat:
        return AudioFormat(getattr(self.adapter, "audio_format", self.settings.azure_speech_output_format))

    def _normalize_input(self, display_text: str, *, asset_kind: AudioAssetKind,
                         japanese_reading: str | None = None,
                         mandarin_spoken_pinyin: str | None = None) -> NormalizedTtsInput:
        normalized = normalize_tts_text(display_text)
        escaped = escape(normalized, quote=True)
        if mandarin_spoken_pinyin is not None:
            from multilang.services.mandarin_pronunciation_store import mandarin_phoneme_body
            escaped = mandarin_phoneme_body(normalized, mandarin_spoken_pinyin)
        if japanese_reading is not None:
            from multilang.services.japanese_analysis import validate_japanese_reading
            reading = validate_japanese_reading(japanese_reading)
            katakana = "".join(chr(ord(c) + 0x60) if 'ぁ' <= c <= 'ゖ' else c for c in reading)
            escaped = f'<phoneme alphabet="sapi" ph="{katakana}">{escaped}</phoneme>'
        if asset_kind is AudioAssetKind.WORD:
            ssml_text = (
                '<speak version="1.0"><prosody rate="-10%" pitch="+8%" volume="+20%">'
                f"{escaped}"
                "</prosody></speak>"
            )
        else:
            ssml_text = f'<speak version="1.0">{escaped}</speak>'
        return NormalizedTtsInput(
            display_text=display_text,
            tts_text=normalized,
            ssml_text=ssml_text,
        )

    def _build_storage_path(
        self,
        *,
        asset_kind: AudioAssetKind,
        normalized_input: NormalizedTtsInput,
        voice_id: str,
        locale: str,
        registry_version: str,
    ) -> Path:
        return (
            self.settings.audio_storage_dir
            / asset_kind.value
            / registry_version
            / locale
            / f"{voice_id}-{normalized_input.text_hash}-{normalized_input.ssml_hash}.mp3"
        )

    def _is_valid_media(self, *, expected_path: Path, response: AudioSynthesisResponse) -> bool:
        return self._inspect_media(expected_path=expected_path, response=response) is not None

    def _inspect_media(self, *, expected_path: Path, response: AudioSynthesisResponse) -> AudioMediaInfo | None:
        if response.storage_path != expected_path:
            return None
        return inspect_local_mp3(response.storage_path, expected_byte_size=response.byte_size)

    def _is_accepted(self, text_record: TextQualityRecord) -> bool:
        return (
            text_record.review_status is ReviewStatus.ACCEPTED
            and text_record.validation_status is ValidationStatus.PASSED
            and bool(text_record.example_sentence)
        )

    def _log_provider_call(
        self,
        *,
        prepared_asset: AudioAssetRecord,
        status: str,
        attempt: int = 1,
        latency_ms: int,
        error_code: str | None = None,
        error_summary: str | None = None,
        response_hash: str | None = None,
    ) -> None:
        logger = getattr(self.provider_call_logger, "insert", None)
        if not callable(logger):
            return
        logger(
            ProviderCallLogCreate(
                job_id=prepared_asset.job_id,
                item_key=prepared_asset.item_key,
                operation=f"audio_{prepared_asset.asset_kind.value}",
                provider=str(self._provider().value),
                voice_id=prepared_asset.provenance.voice_id,
                attempt=attempt,
                latency_ms=latency_ms,
                status=status,
                error_code=error_code,
                error_summary=error_summary,
                prompt_hash=_safe_hash(prepared_asset.normalized_input.tts_text),
                response_hash=response_hash,
            )
        )


def _safe_hash(payload: object) -> str:
    return sha256(repr(payload).encode("utf-8")).hexdigest()


def _elapsed_ms(started: float) -> int:
    return max(0, int((perf_counter() - started) * 1000))


__all__ = [
    "AudioSynthesisAdapter",
    "AudioSynthesisBundle",
    "AudioSynthesisResponse",
    "AudioSynthesisService",
]
