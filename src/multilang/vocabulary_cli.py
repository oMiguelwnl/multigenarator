"""Offline preparation is accessible before the gated production runtime is enabled."""

import json
from functools import wraps
from pathlib import Path
from typing import Annotated

import typer

from multilang.services.language_models import model_status, prepare_german_syntax, prepare_model
from multilang.services.vocabulary_preparation import (
    audit_legacy_frequency,
    prepare_vocabulary,
    source_catalog,
)
from multilang.settings import Settings


def _print(value):
    typer.echo(json.dumps(value, ensure_ascii=False, default=str))


def _guard(function):
    @wraps(function)
    def guarded(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except Exception as exc:
            typer.echo(
                f"Operation rejected ({type(exc).__name__}); validate inputs and evidence.",
                err=True,
            )
            raise typer.Exit(1) from None

    return guarded


def create_vocabulary_app(*, settings: Settings | None = None) -> typer.Typer:
    from multilang.qualification_cli import create_qualification_app

    cli = typer.Typer(
        help="Prepare and evaluate real lexical sources locally.",
        pretty_exceptions_show_locals=False,
    )
    cli.add_typer(create_qualification_app(settings=settings), name="qualification")

    def configuration():
        return settings or Settings()

    def model_options_for(language, profile):
        selected = (
            profile
            if profile is not None
            else configuration().native_language_model_profiles.get(language, "fast")
        )
        if selected not in ("fast", "balanced", "accurate"):
            raise ValueError("unsupported model profile")
        return {"profile": selected} if selected != "fast" else {}

    def analyzer_options_for(language, profile):
        profiles = dict(configuration().native_language_model_profiles)
        if profile is not None:
            model_options_for(language, profile)
            profiles[language] = profile
        return {"model_profiles": profiles} if profiles else {}

    def load_profile(path):
        from multilang.domain.language_profiles import LanguageProfile
        from multilang.services.vocabulary_review import _read_bytes

        return LanguageProfile.model_validate_json(_read_bytes(path, limit=1024**2))

    @cli.command("sources")
    @_guard
    def sources(language: str | None = None):
        _print(source_catalog(language))

    @cli.command("audit")
    @_guard
    def audit(language: str | None = None, assets: Path = Path("assets/frequency")):
        codes = [language] if language else [item["language"] for item in source_catalog()]
        _print([audit_legacy_frequency(assets, code) for code in codes])

    @cli.command("prepare-deck-inputs")
    @_guard
    def prepare_deck_inputs_command(request: Path, request_sha256: str, output: Path):
        """Consolidate existing vocabulary locally; never generate cards, audio or decks."""
        from multilang.services.deck_preparation import prepare_deck_inputs_file

        _print(prepare_deck_inputs_file(request, request_sha256, output=output))

    @cli.command("models")
    @_guard
    def models(
        language: str | None = None,
        root: Path = Path(".multilang/models/stanza-1.10.0"),
        profile: str | None = None,
    ):
        codes = [language] if language else [item["language"] for item in source_catalog()]
        _print([model_status(code, root, **model_options_for(code, profile)) for code in codes])

    @cli.command("model-options")
    @_guard
    def model_options(
        language: str | None = None,
        root: Path = Path(".multilang/models/stanza-1.10.0"),
    ):
        from multilang.services.language_models import available_model_profiles

        codes = [language] if language else [item["language"] for item in source_catalog()]
        _print([available_model_profiles(code, root) for code in codes])

    @cli.command("compare-models")
    @_guard
    def compare_models_command(request: Path, request_sha256: str, output: Path):
        from multilang.qualification_cli import _json
        from multilang.services.model_comparison import ModelComparisonRequest, compare_models

        inputs = ModelComparisonRequest.model_validate(
            _json(request, request_sha256, limit=1024**2)
        )
        _print(compare_models(inputs, output=output))

    @cli.command("diagnose")
    @_guard
    def diagnose_command(report: Path, manifest_sha256: str, output: Path):
        """Explain a local evaluation or comparison without loading models."""
        from multilang.services.vocabulary.diagnostic_reports import diagnose_report

        _print(diagnose_report(report, manifest_sha256=manifest_sha256, output=output))

    @cli.command("prepare-model")
    @_guard
    def model(
        language: str,
        root: Path = Path(".multilang/models/stanza-1.10.0"),
        profile: str | None = None,
        syntax: bool = False,
    ):
        options = model_options_for(language, profile)
        if syntax and (language != "de" or options.get("profile", "fast") != "fast"):
            raise ValueError("syntax requires German fast profile")
        status = prepare_model(language, root, **options)
        if syntax:
            prepare_german_syntax(root)
            status = {**status, "syntax": True}
        _print(status)

    @cli.command("acquire")
    @_guard
    def acquire(
        language: str,
        kind: str,
        root: Path = Path(".multilang/sources"),
        index: Annotated[int, typer.Option(min=0)] = 0,
        max_bytes: Annotated[int, typer.Option(min=1, max=8 * 1024**3)] = 4 * 1024**3,
    ):
        from multilang.services.vocabulary_acquisition import acquire_source

        _print(acquire_source(language, kind, root, index=index, max_bytes=max_bytes))

    @cli.command("split-dictionary")
    @_guard
    def split(
        dictionary: Path,
        dictionary_sha256: str,
        output: Path,
        seed_words: Annotated[int, typer.Option(min=3000, max=100000)] = 30000,
    ):
        from wordfreq import top_n_list

        from multilang.services.vocabulary_acquisition import split_wiktextract

        filters = {
            item["language"]: set(top_n_list(item["language"], seed_words))
            for item in source_catalog()
        }
        _print(split_wiktextract(dictionary, dictionary_sha256, output, filters))

    @cli.command("prepare")
    @_guard
    def prepare(
        language: str,
        dictionary: Path,
        dictionary_sha256: str,
        output: Path,
        corpus: Path | None = None,
        corpus_sha256: str | None = None,
        corpus_split: str = "test",
        dictionary_format: str = "wiktextract",
        glosses: Path | None = None,
        glosses_sha256: str | None = None,
        seed_words: Annotated[int | None, typer.Option(min=1, max=100000)] = None,
        max_bytes: Annotated[int, typer.Option(min=1)] = 512 * 1024**2,
    ):
        from multilang.services.vocabulary_sources import SourceLimits

        lemmas = None
        if seed_words is not None:
            from wordfreq import top_n_list

            lemmas = set(top_n_list(language, seed_words))

        _print(
            prepare_vocabulary(
                language=language,
                dictionary=dictionary,
                dictionary_sha256=dictionary_sha256,
                output=output,
                corpus=corpus,
                corpus_sha256=corpus_sha256,
                corpus_split=corpus_split,
                dictionary_format=dictionary_format,
                glosses=glosses,
                glosses_sha256=glosses_sha256,
                lemmas=lemmas,
                limits=SourceLimits(max_bytes=max_bytes),
            )
        )

    @cli.command("prepare-japanese")
    @_guard
    def prepare_japanese(
        dictionary: Path, dictionary_sha256: str, frequency: Path, frequency_sha256: str,
        output: Path,
        candidate_limit: Annotated[int, typer.Option(min=1, max=30000)] = 6000,
        frequency_variant: str = "unidic310-base",
    ):
        """Prepare JMdict evidence and TUBELEX/wordfreq comparison for review."""
        from multilang.services.japanese_preparation import prepare_japanese_vocabulary

        _print(prepare_japanese_vocabulary(dictionary=dictionary, dictionary_sha256=dictionary_sha256,
            frequency=frequency, frequency_sha256=frequency_sha256, output=output,
            candidate_limit=candidate_limit, frequency_variant=frequency_variant))

    def japanese_bundle(path, digest, profile_path):
        from multilang.native_runtime import _evidence_store
        from multilang.services.vocabulary_review import load_compiled_vocabulary
        profile = load_profile(profile_path)
        verifier = _evidence_store(configuration())
        bundle = load_compiled_vocabulary(path, expected_sha256=digest, profile=profile, verifier=verifier)
        return bundle, profile, verifier

    @cli.command("export-japanese-cache")
    @_guard
    def export_japanese_cache(bundle: Path, bundle_sha256: str, profile: Path, output: Path):
        """Export reviewed JMdict readings/senses for the existing generation pipeline."""
        from multilang.services.japanese_runtime_assets import export_japanese_lexical_cache
        verified, selected_profile, verifier = japanese_bundle(bundle, bundle_sha256, profile)
        _print(export_japanese_lexical_cache(bundle=verified, profile=selected_profile, verifier=verifier, output=output))

    @cli.command("japanese-frequency-review-payload")
    @_guard
    def japanese_frequency_payload(bundle: Path, bundle_sha256: str, profile: Path,
        selection: Path, selection_sha256: str, frequency_sha256: str, version: str = "tubelex-jmdict-v1"):
        """Display the exact source-redistribution review payload; never signs it."""
        from multilang.services.japanese_runtime_assets import japanese_frequency_release_payload
        from multilang.services.vocabulary_review import _read_bytes
        verified, _, _ = japanese_bundle(bundle, bundle_sha256, profile)
        _print(japanese_frequency_release_payload(bundle=verified, frequency_sha256=frequency_sha256,
            selection=json.loads(_read_bytes(selection, selection_sha256)), version=version))

    @cli.command("freeze-japanese")
    @_guard
    def freeze_japanese(bundle: Path, bundle_sha256: str, profile: Path, selection: Path,
        selection_sha256: str, frequency: Path, frequency_sha256: str, source_receipt_id: str,
        output: Path, version: str = "tubelex-jmdict-v1"):
        """Freeze exactly 3 x 1000 reviewed Japanese entries and the lexical cache."""
        from multilang.services.japanese_runtime_assets import freeze_japanese_frequency
        from multilang.services.vocabulary_review import _read_bytes
        verified, selected_profile, verifier = japanese_bundle(bundle, bundle_sha256, profile)
        report = freeze_japanese_frequency(bundle=verified, profile=selected_profile, verifier=verifier,
            selection=json.loads(_read_bytes(selection, selection_sha256)), frequency=frequency,
            frequency_sha256=frequency_sha256, source_receipt_id=source_receipt_id, output=output, version=version)
        _print({key: value for key, value in report.items() if key != "selection"})

    @cli.command("evaluate")
    @_guard
    def evaluate(
        language: str,
        corpus: Path,
        corpus_sha256: str,
        output: Path,
        model_root: Path = Path(".multilang/models/stanza-1.10.0"),
        max_sentences: Annotated[int, typer.Option(min=1, max=5000)] = 200,
        profile: str | None = None,
    ):
        from multilang.services.contextual_morphology import LocalContextualMorphologyService
        from multilang.services.vocabulary_evaluation import evaluate_corpus

        _print(
            evaluate_corpus(
                language=language,
                corpus=corpus,
                corpus_sha256=corpus_sha256,
                output=output,
                analyzer=LocalContextualMorphologyService(
                    model_root=model_root, **analyzer_options_for(language, profile)
                ),
                max_sentences=max_sentences,
            )
        )

    @cli.command("analyze")
    @_guard
    def analyze(language: str, text_file: Path, profile: str | None = None):
        from multilang.services.contextual_morphology import LocalContextualMorphologyService
        from multilang.services.vocabulary_review import _read_bytes

        text = _read_bytes(text_file, limit=64000).decode("utf-8").rstrip("\r\n")
        _print(
            LocalContextualMorphologyService(
                model_root=configuration().native_language_models_dir,
                **analyzer_options_for(language, profile),
            )
            .analyze(language, text)
            .model_dump(mode="json")
        )

    @cli.command("review-template")
    @_guard
    def review_template(preparation: Path, source_id: str, source_version: str, output: Path):
        from multilang.services.vocabulary_review import _plain_path, create_pending_review

        result = create_pending_review(
            preparation, source_id=source_id, source_version=source_version
        )
        with _plain_path(output).open("x", encoding="utf-8") as handle:
            handle.write(result.model_dump_json(indent=2) + "\n")
        _print(
            {
                "output": str(output),
                "pending_senses": len(result.senses),
                "production_eligible": False,
            }
        )

    @cli.command("compile-review")
    @_guard
    def compile_review(
        preparation: Path, decisions: Path, decisions_sha256: str, profile: Path, output: Path
    ):
        from multilang.native_runtime import _evidence_store
        from multilang.services.vocabulary_review import compile_reviewed_vocabulary

        bundle = compile_reviewed_vocabulary(
            preparation_dir=preparation,
            decisions_path=decisions,
            decisions_sha256=decisions_sha256,
            profile=load_profile(profile),
            verifier=_evidence_store(configuration()),
            output=output,
        )
        _print(
            {
                "bundle_sha256": bundle.bundle_sha256,
                "workload": bundle.workload,
                "production_eligible": False,
                "output": str(output),
            }
        )

    @cli.command("review-payloads")
    @_guard
    def review_payloads(decisions: Path, decisions_sha256: str, profile: Path):
        from multilang.services.vocabulary_review import (
            VocabularyReview,
            _read_bytes,
            decision_payload,
            policy_payload,
        )

        review = VocabularyReview.model_validate_json(_read_bytes(decisions, decisions_sha256))
        selected_profile = load_profile(profile)
        payloads = [
            {"purpose": purpose, "payload": decision_payload(review, decision, selected_profile)}
            for purpose, choices in [
                ("vocabulary-sense", review.senses),
                ("vocabulary-form", review.forms),
                ("vocabulary-form-aggregation", review.aggregations),
            ]
            for decision in choices
            if decision.decision == "accepted"
        ]
        if review.important_form_policy is not None:
            payloads.append(
                {
                    "purpose": "vocabulary-form-policy",
                    "payload": policy_payload(review, selected_profile),
                }
            )
        contextual = [
            {
                "purpose": "contextual-sense-binding",
                "payload": decision.binding.model_dump(
                    mode="json", exclude={"review_receipt_sha256"}
                ),
            }
            for decision in review.forms
            if decision.binding is not None
        ]
        _print(
            {
                "contextual_payloads": contextual,
                "unsigned_payloads": payloads,
                "signing_order": [
                    "contextual_bindings",
                    "important_form_policy",
                    "senses",
                    "forms",
                    "aggregations",
                ],
                "production_eligible": False,
            }
        )

    return cli
