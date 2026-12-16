"""Regenerate one persisted text row against stable job and item identity."""

from __future__ import annotations

from multilang.domain.jobs import JobStage, SupportedLanguage
from multilang.domain.lexicon import LexicalCardCandidate
from multilang.domain.source_profiles import get_source_profile
from multilang.domain.text_quality import (
    ReviewStatus,
    TextGenerationStatus,
    TextQualityRecord,
    ValidationStatus,
)
from multilang.services.generate_text_items import GenerateTextItemsService
from multilang.services.korean_frequency_ordering import require_candidate_frequency_ordering
from multilang.services.korean_text_generation import (
    KoreanTextGenerationSelector,
    korean_selector_history_from_record,
    with_korean_selector_history,
)
from multilang.services.rate_limit import RateLimiter
from multilang.services.text_generation import GeneratedTextBundle, requires_study_form
from multilang.services.text_validation import TextValidationResult


class RegenerateTextItemService:
    """Rerun generate -> validate -> repair for one persisted text item."""

    def __init__(
        self,
        *,
        job_repository: object,
        lexical_repository: object,
        text_repository: object,
        text_generation_service: object,
        text_validation_service: object,
    ) -> None:
        self.job_repository = job_repository
        self.lexical_repository = lexical_repository
        self.text_repository = text_repository
        self.text_generation_service = text_generation_service
        self.text_validation_service = text_validation_service

    def execute(
        self,
        *,
        job_id: str,
        item_key: str,
        deck_language: SupportedLanguage,
        rate_limiter: RateLimiter | None = None,
    ) -> TextQualityRecord:
        existing_record = self.text_repository.get_text_record(job_id, item_key)
        if existing_record is None:
            raise ValueError(f"unknown text record for job {job_id!r} item {item_key!r}")

        persisted_candidate = self.lexical_repository.get_candidate_for_item(job_id, item_key)
        if persisted_candidate is None:
            raise ValueError(f"unknown lexical candidate for job {job_id!r} item {item_key!r}")

        require_candidate_frequency_ordering(persisted_candidate, deck_language=deck_language)
        candidate = GenerateTextItemsService._to_candidate(self, persisted_candidate)
        source_type = getattr(persisted_candidate, "source_type", None)
        seen_sentences = GenerateTextItemsService._normalize_sentences(
            self.text_repository.list_example_sentences_for_job(job_id, exclude_item_key=item_key)
        )
        korean_selection = None
        if deck_language is SupportedLanguage.KO:
            existing_history = korean_selector_history_from_record(existing_record)
            selector = KoreanTextGenerationSelector(
                text_generation_service=self.text_generation_service,
                validate_bundle=self._validate_bundle,
            )
            korean_selection = selector.select(
                candidate=candidate,
                deck_language=deck_language,
                source_type=source_type,
                highlight_context=None,
                seen_sentences=seen_sentences,
                job_id=job_id,
                item_key=item_key,
                remaining_repair_budget=max(0, 1 - (existing_history.repair_attempt_count if existing_history else 0)),
                existing_history=existing_history,
            )
            generated_bundle = korean_selection.bundle
            validation = korean_selection.validation
            generation_status = korean_selection.generation_status
            repair_attempt_count = korean_selection.repair_attempt_count
        else:
            regenerate = getattr(self.text_generation_service, "regenerate_bundle", None)
            generated_bundle = (
                regenerate(candidate=candidate, deck_language=deck_language,
                           job_id=job_id, rate_limiter=rate_limiter,
                           previous_sentence=existing_record.example_sentence or "", source_type=source_type)
                if callable(regenerate)
                else self.text_generation_service.generate_bundle(candidate=candidate, deck_language=deck_language)
            )
            validation = self._validate_bundle(
                bundle=generated_bundle,
                candidate=candidate,
                seen_sentences=seen_sentences,
                source_type=source_type,
                deck_language=deck_language,
                job_id=job_id,
                item_key=item_key,
                rate_limiter=rate_limiter,
            )
            generation_status = TextGenerationStatus.GENERATED
            repair_attempt_count = 0

            if validation.needs_text_repair:
                repair_attempt_count = 1
                generation_status = TextGenerationStatus.REPAIRED
                repair = getattr(self.text_generation_service, "repair_bundle", None)
                generated_bundle = (
                    repair(candidate=candidate, deck_language=deck_language, source_type=source_type,
                           job_id=job_id, rate_limiter=rate_limiter,
                           rejected_bundle=generated_bundle,
                           rejection_codes=tuple(flag.code.value for flag in validation.validation_flags))
                    if callable(repair)
                    else self.text_generation_service.generate_bundle(candidate=candidate, deck_language=deck_language)
                )
                validation = self._validate_bundle(
                    bundle=generated_bundle,
                    candidate=candidate,
                    seen_sentences=seen_sentences,
                    source_type=source_type,
                    deck_language=deck_language,
                    job_id=job_id,
                    item_key=item_key,
                    rate_limiter=rate_limiter,
                )

        regenerated_record = self._build_record(
            existing_record=existing_record,
            bundle=generated_bundle,
            validation=validation,
            generation_status=generation_status,
            repair_attempt_count=repair_attempt_count,
        )
        if korean_selection is not None:
            regenerated_record = with_korean_selector_history(regenerated_record, korean_selection.history)
        saved_record = self.text_repository.upsert_text_record(regenerated_record)
        self.job_repository.record_item_success(
            job_id,
            item_key=item_key,
            completed_stage=JobStage.GENERATE_TEXT,
        )
        return saved_record

    def _validate_bundle(
        self,
        *,
        bundle: GeneratedTextBundle,
        candidate: LexicalCardCandidate,
        seen_sentences: set[str] | None = None,
        source_type: str | None = None,
        deck_language: SupportedLanguage,
        job_id: str | None = None,
        item_key: str | None = None,
        rate_limiter: RateLimiter | None = None,
    ) -> TextValidationResult:
        profile = get_source_profile(GenerateTextItemsService._resolve_source_type(source_type, candidate=candidate))
        curriculum = getattr(getattr(candidate, "provenance", None), "sentence_curriculum", None)
        return self.text_validation_service.validate(
            sentence=bundle.sentence,
            translation=bundle.translation,
            display_form=getattr(candidate, "display_form"),
            lemma=getattr(candidate, "lemma"),
            definitions_html=getattr(candidate, "definitions_html"),
            definition_language=getattr(candidate, "definition_language", None),
            disallowed_sentence_texts=set(seen_sentences or set()),
            **({"require_study_form": True} if requires_study_form(candidate, deck_language, profile.source_type) else {}),
            require_translation=(profile.requires_translation_validation
                                 and bundle.sentence.target_language != bundle.translation.target_language),
            min_sentence_tokens=profile.min_sentence_tokens,
            max_sentence_tokens=profile.max_sentence_tokens,
            korean_identity=getattr(candidate, "korean_identity"),
            job_id=job_id,
            item_key=item_key,
            rate_limiter=rate_limiter,
            **({"sentence_curriculum": curriculum} if curriculum is not None else {}),
        )

    def _build_record(
        self,
        *,
        existing_record: TextQualityRecord,
        bundle: GeneratedTextBundle,
        validation: TextValidationResult,
        generation_status: TextGenerationStatus,
        repair_attempt_count: int,
    ) -> TextQualityRecord:
        review_status = (
            ReviewStatus.ACCEPTED
            if validation.validation_status is ValidationStatus.PASSED
            else ReviewStatus.REVIEW_REQUIRED
        )
        review_reason = None
        if review_status is ReviewStatus.REVIEW_REQUIRED and validation.validation_flags:
            review_reason = validation.validation_flags[0].code.value

        return TextQualityRecord(
            job_id=existing_record.job_id,
            item_key=existing_record.item_key,
            lexical_candidate_id=existing_record.lexical_candidate_id,
            example_sentence=bundle.sentence.text,
            translation_text=bundle.translation.text,
            generation_status=generation_status,
            validation_status=validation.validation_status,
            review_status=review_status,
            repair_attempt_count=repair_attempt_count,
            confidence_score=validation.confidence_score,
            confidence_label=validation.confidence_label,
            validation_flags=validation.validation_flags,
            review_reason=review_reason,
            sentence_provenance=bundle.sentence.provenance,
            translation_provenance=bundle.translation.provenance,
        )


__all__ = ["RegenerateTextItemService"]
