"""Coordinate accepted-text audio generation and deterministic reuse."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass
from hashlib import sha256
from threading import Lock
from types import SimpleNamespace
from typing import Any

from multilang.domain.audio import AudioAssetKind, AudioAssetRecord, AudioSynthesisStatus
from multilang.domain.exporting import export_field_names_for_language_and_source
from multilang.domain.jobs import JobStage, SupportedLanguage
from multilang.domain.korean import KOREAN_PROVIDER_LOCALE
from multilang.services.audio.integrity import (
    AudioIntegrityError,
    assert_same_voice,
    assert_sentence_audio_matches_sentence,
    assert_word_audio_matches_word,
)
from multilang.services.audio.media_validation import inspect_local_mp3
from multilang.services.generation_progress import metrics
from multilang.services.korean_audio import korean_audio_asset_reusable
from multilang.services.korean_frequency_ordering import require_candidate_frequency_ordering


@dataclass(slots=True)
class GenerateAudioItemsResult:
    processed_items: int = 0
    reused_items: int = 0
    fallback_items: int = 0
    failed_items: int = 0
    throttled_items: int = 0


class GenerateAudioItemsService:
    """Turn accepted text rows into reusable word and sentence audio assets."""

    def __init__(
        self,
        *,
        job_repository: Any,
        lexical_repository: Any,
        text_repository: Any,
        audio_repository: Any,
        audio_synthesis_service: Any,
    ) -> None:
        self.job_repository = job_repository
        self.lexical_repository = lexical_repository
        self.text_repository = text_repository
        self.audio_repository = audio_repository
        self.audio_synthesis_service = audio_synthesis_service

    @contextmanager
    def audio_window(self, language, *, overlap=False, source_type=None):
        from multilang.services.azure_speech_adapter import AzureSpeechAdapter

        service = self.audio_synthesis_service
        if not isinstance(getattr(service, "adapter", None), AzureSpeechAdapter):
            yield None
            return
        settings = service.settings
        legacy = language is SupportedLanguage.DE and source_type in (None, "kindle-highlights")
        workers = max(settings.audio_workers, settings.highlight_audio_workers if legacy else 1)
        enabled = settings.overlap_audio or (legacy and settings.highlight_overlap_audio)
        if not (enabled if overlap else workers == 2):
            yield None
            return
        with ThreadPoolExecutor(max_workers=workers) as pool:
            window = _AudioWindow(self, pool, language, workers)
            # Never publish pending files after rollback or loss of the text lease.
            yield window
            window.finish()

    def execute(
        self, *, job_id: str, deck_language: SupportedLanguage,
        item_keys: set[str] | None = None, missing_only: bool = False,
        fallback_only: bool = False, max_items: int | None = None,
    ) -> GenerateAudioItemsResult:
        with self.audio_window(deck_language) as window:
            return self._execute(
                job_id=job_id, deck_language=deck_language, window=window, item_keys=item_keys,
                missing_only=missing_only, fallback_only=fallback_only, max_items=max_items,
            )

    def _execute(
        self,
        *,
        job_id: str,
        deck_language: SupportedLanguage,
        window: _AudioWindow | None,
        item_keys: set[str] | None = None,
        missing_only: bool = False,
        fallback_only: bool = False,
        max_items: int | None = None,
    ) -> GenerateAudioItemsResult:
        if max_items is not None and max_items < 1:
            raise ValueError("max_items must be greater than or equal to 1")
        result = GenerateAudioItemsResult()
        processed_records = 0
        if metrics is not None:
            metrics.publish(audio=0, failedAudio=0, reusedAudio=0)

        records = self.text_repository.list_accepted_records(job_id)
        bulk = getattr(self.lexical_repository, "audio_candidates", None)
        prefetched = None
        if (deck_language not in {SupportedLanguage.JA, SupportedLanguage.KO}
                and callable(bulk) and max_items is None and records):
            keys = [r.item_key for r in records if item_keys is None or r.item_key in item_keys]
            prefetched = {}
            for start in range(0, len(keys), 500):
                prefetched.update(bulk(job_id, keys[start:start + 500]))

        for text_record in records:
            if item_keys is not None and text_record.item_key not in item_keys:
                continue
            lexical_candidate = (prefetched.get(text_record.item_key) if prefetched is not None
                                 else self.lexical_repository.get_candidate_for_item(job_id, text_record.item_key))
            if lexical_candidate is None:
                continue

            require_candidate_frequency_ordering(lexical_candidate, deck_language=deck_language)

            from multilang.services.japanese_analysis import candidate_japanese_reading
            reading = candidate_japanese_reading(lexical_candidate) if deck_language is SupportedLanguage.JA else None
            prepared_bundle = self.audio_synthesis_service.prepare_item_assets(
                language=deck_language,
                display_word=getattr(lexical_candidate, "display_form"),
                text_record=text_record,
                **({"japanese_reading": reading} if reading else {}),
            )
            field_names = export_field_names_for_language_and_source(
                language=deck_language,
                source_type=_candidate_source_type(lexical_candidate),
            )
            assets = []
            if "word_audio" in field_names:
                assets.append(prepared_bundle.word_asset)
            if "sentence_audio" in field_names:
                assets.append(prepared_bundle.sentence_asset)
            if missing_only or fallback_only:
                assets = [
                    asset
                    for asset in assets
                    if self._needs_audio_retry(
                        asset,
                        fallback_only=fallback_only,
                    )
                ]
                if not assets:
                    continue
            if max_items is not None and processed_records >= max_items:
                break
            processed_records += 1

            source = _candidate_source_type(lexical_candidate)
            if (window is not None and len(assets) == 2 and source in PAIR_SOURCES
                    and (source == "kindle-highlights" or self.audio_synthesis_service.settings.audio_workers == 2)):
                window.start(assets)
                pair = window.collect()
            else:
                pair = [self._materialize_asset(asset) for asset in assets]
            if "word_audio" in field_names and "sentence_audio" in field_names:
                recordings = {asset.asset_kind: asset for asset, _ in pair}
                for kind in (AudioAssetKind.WORD, AudioAssetKind.SENTENCE):
                    if kind not in recordings:
                        recordings[kind] = self.audio_repository.get_asset(job_id, text_record.item_key, kind)
                word, sentence = recordings[AudioAssetKind.WORD], recordings[AudioAssetKind.SENTENCE]
                if (word and sentence and word.provenance.status is AudioSynthesisStatus.SYNTHESIZED
                        and sentence.provenance.status is AudioSynthesisStatus.SYNTHESIZED):
                    assert_same_voice(word.provenance, sentence.provenance)
                    if metrics is not None:
                        metrics.pairs += 1

            for final_asset, reused in pair:
                self.audio_repository.upsert_audio_asset(final_asset)
                result.processed_items += 1
                if reused:
                    result.reused_items += 1
                if final_asset.provenance.fallback_used:
                    result.fallback_items += 1
                if final_asset.provenance.status is AudioSynthesisStatus.FAILED:
                    result.failed_items += 1
                    result.throttled_items += int(final_asset.retryable_throttle)

            if all(asset.provenance.status is AudioSynthesisStatus.SYNTHESIZED for asset, _ in pair):
                self.job_repository.record_item_success(
                    job_id, item_key=text_record.item_key, completed_stage=JobStage.SYNTHESIZE_AUDIO,
                )
            if metrics is not None:
                metrics.publish(audio=result.processed_items, failedAudio=result.failed_items,
                                reusedAudio=result.reused_items, perCard=len(assets) if not missing_only else 0)

        return result

    def _needs_audio_retry(self, prepared_asset: AudioAssetRecord, *, fallback_only: bool = False) -> bool:
        existing = self.audio_repository.get_asset(prepared_asset.job_id, prepared_asset.item_key, prepared_asset.asset_kind)
        if existing is None:
            return not fallback_only
        if fallback_only:
            return bool(existing.provenance.fallback_used)
        return not _can_reuse_asset(prepared_asset, existing)

    def _materialize_asset(self, prepared_asset: AudioAssetRecord) -> tuple[AudioAssetRecord, bool]:
        cached = self._resolve_asset(prepared_asset)
        if cached is not None:
            return cached
        return self.audio_synthesis_service.synthesize_prepared_asset(prepared_asset), False

    def _resolve_asset(self, prepared_asset: AudioAssetRecord) -> tuple[AudioAssetRecord, bool] | None:
        reusable = self.audio_repository.get_reusable_asset(
            asset_kind=prepared_asset.asset_kind,
            text_hash=prepared_asset.normalized_input.text_hash or "",
            ssml_hash=prepared_asset.normalized_input.ssml_hash or "",
            voice_id=prepared_asset.provenance.voice_id,
            format=prepared_asset.provenance.format,
        )
        if reusable is not None and _can_reuse_asset(prepared_asset, reusable):
            return reusable.model_copy(
                update={
                    "job_id": prepared_asset.job_id,
                    "item_key": prepared_asset.item_key,
                    "display_text": prepared_asset.display_text,
                }
            ), True

        if prepared_asset.provenance.status is AudioSynthesisStatus.FAILED:
            return prepared_asset, False

        return None


PAIR_SOURCES = frozenset({"word-list", "frequency", "kindle-highlights"})


class _AudioWindow:
    """At most one pair in flight. Only the calling thread touches repositories."""

    def __init__(self, owner: GenerateAudioItemsService, pool: ThreadPoolExecutor, language: SupportedLanguage,
                 workers: int):
        self.language = language
        self.owner = owner
        self.pool = pool
        self.workers = workers
        self.pending = []
        self._serial = None
        self.completed: set[str] = set()
        self.result = GenerateAudioItemsResult()

    def accept(self, record, candidate, source_type):
        if source_type not in PAIR_SOURCES:
            raise ValueError("Unsupported audio overlap source")
        require_candidate_frequency_ordering(candidate, deck_language=self.language, source_type=source_type)
        fields = export_field_names_for_language_and_source(language=self.language, source_type=source_type)
        if not {"word_audio", "sentence_audio"}.issubset(fields):
            raise ValueError("Audio overlap requires two audio fields")
        self.finish()
        options = {}
        if self.language is SupportedLanguage.JA:
            from multilang.services.japanese_analysis import candidate_japanese_reading

            reading = candidate_japanese_reading(candidate)
            if reading:
                options["japanese_reading"] = reading
        prepared = self.owner.audio_synthesis_service.prepare_item_assets(
            language=self.language, display_word=candidate.display_form, text_record=record, **options,
        )
        self.start([prepared.word_asset, prepared.sentence_asset])

    def start(self, assets):
        resolved = [(asset, self.owner._resolve_asset(asset)) for asset in assets]
        for asset, cached in resolved:
            logs = []
            future = None
            if cached is None:
                worker = copy(self.owner.audio_synthesis_service)
                worker.provider_call_logger = SimpleNamespace(insert=logs.append)
                future = self.pool.submit(self._synthesize, worker, asset)
            self.pending.append((cached, future, logs))

    def _synthesize(self, worker, asset):
        if self._serial is None:
            return worker.synthesize_prepared_asset(asset)
        with self._serial:
            return worker.synthesize_prepared_asset(asset)

    def collect(self):
        pending, self.pending = self.pending, []
        logger = self.owner.audio_synthesis_service.provider_call_logger
        pair = []
        for cached, future, logs in pending:
            pair.append(cached if cached is not None else (future.result(), False))
            if logger is not None:
                for log in logs:
                    logger.insert(log)
        # A recovered SDK retry also signals saturation. Only change subsequent pairs,
        # after both workers have finished, and leave retry budgets to the adapter.
        if self.workers > 1 and self._serial is None and (
            any(asset.retryable_throttle for asset, _ in pair)
            or any(getattr(log, "error_code", None) == "rate_limited" for _, _, logs in pending for log in logs)
        ):
            self._serial = Lock()
            if metrics is not None:
                metrics.audioReduced = True
        return pair

    def finish(self):
        if not self.pending:
            return
        pair = self.collect()
        word, sentence = (asset for asset, _ in pair)
        if all(a.provenance.status is AudioSynthesisStatus.SYNTHESIZED for a, _ in pair):
            assert_same_voice(word.provenance, sentence.provenance)
            self.completed.add(word.item_key)
            if metrics is not None:
                metrics.pairs += 1
        for asset, reused in pair:
            self.owner.audio_repository.upsert_audio_asset(asset)
            self.result.processed_items += 1
            self.result.failed_items += int(asset.provenance.status is AudioSynthesisStatus.FAILED)
            self.result.reused_items += int(reused)
            self.result.throttled_items += int(asset.retryable_throttle)
            self.result.fallback_items += int(asset.provenance.fallback_used)


def _candidate_source_type(candidate: object) -> str:
    source_type = getattr(candidate, "source_type", None)
    if source_type:
        return str(source_type)
    if getattr(candidate, "frequency_rank", None) is not None or getattr(candidate, "frequency_level", None) is not None:
        return "frequency"
    return "word-list"


def _can_reuse_asset(prepared_asset: AudioAssetRecord, reusable: AudioAssetRecord) -> bool:
    requested = prepared_asset.provenance
    stored = reusable.provenance
    if prepared_asset.asset_kind is not reusable.asset_kind:
        return False
    if stored.status is not AudioSynthesisStatus.SYNTHESIZED:
        return False
    if any(getattr(requested, field) != getattr(stored, field) for field in (
        "provider", "voice_id", "locale", "format", "fallback_used", "text_hash", "ssml_hash",
    )):
        return False
    if prepared_asset.normalized_input.tts_text != reusable.normalized_input.tts_text:
        return False
    if prepared_asset.normalized_input.ssml_text != reusable.normalized_input.ssml_text:
        return False
    for asset in (prepared_asset, reusable):
        normalized = asset.normalized_input
        for value, input_hash, provenance_hash in (
            (normalized.tts_text, normalized.text_hash, asset.provenance.text_hash),
            (normalized.ssml_text or normalized.tts_text, normalized.ssml_hash, asset.provenance.ssml_hash),
        ):
            if input_hash != sha256(value.encode("utf-8")).hexdigest() or provenance_hash != input_hash:
                return False
    if requested.locale == KOREAN_PROVIDER_LOCALE or stored.locale == KOREAN_PROVIDER_LOCALE:
        if not korean_audio_asset_reusable(prepared_asset, reusable):
            return False
    else:
        try:
            if prepared_asset.asset_kind is AudioAssetKind.WORD:
                assert_word_audio_matches_word(reusable, prepared_asset.display_text)
            else:
                assert_sentence_audio_matches_sentence(reusable, prepared_asset.display_text)
        except AudioIntegrityError:
            return False
    media = inspect_local_mp3(
        stored.storage_path, expected_byte_size=stored.byte_size,
        artifact_hash_prefix=b"artifact:"
        if stored.locale == KOREAN_PROVIDER_LOCALE and stored.audio_review_status is not None else b"",
    )
    return media is not None and (
        stored.artifact_sha256 is None or media.artifact_sha256 == stored.artifact_sha256
    )


__all__ = ["GenerateAudioItemsResult", "GenerateAudioItemsService"]
