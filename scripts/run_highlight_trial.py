"""Text-only German benchmark. No DB, cache, translation, fallback, export or TTS."""
import argparse
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from benchmark_highlight_quality import read

from multilang.domain.jobs import SupportedLanguage
from multilang.domain.lexicon import GroundingStatus, LexicalCardCandidate, LexicalProvenance
from multilang.domain.source_profiles import get_source_profile
from multilang.services.generate_text_items import (
    GenerateTextItemsService,
    select_validated_example,
)
from multilang.services.provider_text_adapters import (
    LiteLLMSentenceAdapter,
    _usage_metadata,
    configured_completion,
)
from multilang.services.text_generation import TextGenerationService
from multilang.services.text_validation import TextValidationService
from multilang.settings import Settings

MODEL = "openrouter/google/gemini-2.5-flash-lite"


class Budget:
    """Serial calls only. Persist a conservative reservation even if the call fails."""

    def __init__(self, ledger, ceiling, input_price, output_price, complete):
        if not all(x.is_finite() and x > 0 for x in (ceiling, input_price, output_price)):
            raise ValueError("Positive, verified USD prices per million tokens required")
        self.ledger, self.ceiling = ledger, ceiling
        self.prices = input_price, output_price
        self.complete = complete
        self.spent = Decimal(0)
        self.tokens = self.calls = 0

    def __call__(self, **kwargs):
        if kwargs["model"] != MODEL or kwargs.get("num_retries") != 0:
            raise ValueError("Unexpected model or retries")
        size = len(json.dumps([kwargs["messages"], kwargs["response_format"]]).encode())
        reserve = ((size + 512) * self.prices[0] + kwargs["max_tokens"] * self.prices[1]) / 1_000_000
        if self.spent + reserve > self.ceiling:
            raise RuntimeError("Budget exhausted before submission")
        self.spent += reserve
        self.calls += 1
        self.ledger.write(json.dumps(dict(call=self.calls, reserved_total=str(self.spent))) + "\n")
        self.ledger.flush()
        start = perf_counter()
        response = self.complete(**kwargs)
        usage = _usage_metadata(response)
        if not {"estimated_cost", "input_tokens", "output_tokens"} <= usage.keys():
            raise RuntimeError("Missing cost or usage, stopping")
        actual = Decimal(str(usage["estimated_cost"]))
        self.spent += actual - reserve
        self.tokens += usage["input_tokens"] + usage["output_tokens"]
        self.ledger.write(json.dumps(dict(call=self.calls, seconds=perf_counter()-start,
                                          total=str(self.spent), **usage)) + "\n")
        self.ledger.flush()
        if actual > reserve:
            raise RuntimeError("Cost exceeded estimated reservation, check provider pricing")
        return response


def trial(rows, settings, budget):
    provider = LiteLLMSentenceAdapter(settings, completion_func=budget)
    generator = TextGenerationService(sentence_adapter=provider, translation_adapter=None, retry_attempts=1)
    validator = TextValidationService(require_definition_consistency=True,
                                      definition_consistency_checker=generator.review_definition)
    seen = set()
    profile = get_source_profile("kindle-highlights")
    for row in rows:
        word = row["palavra"]
        candidate = LexicalCardCandidate(
            submitted_form=word, display_form=word, lemma=row["lema"], lemma_key=row["lema"].casefold(),
            definitions_html=row["definicao"], definition_language="de", translation_target_language="de",
            grounding_status=GroundingStatus.GROUNDED,
            provenance=LexicalProvenance(source="manual", notes=["highlight_input=vocabulary"]))
        args = dict(candidate=candidate, source_type="kindle-highlights", deck_language=SupportedLanguage.DE)

        def validate(*, bundle, candidate, seen_sentences, **_):
            return validator.validate(sentence=bundle.sentence, translation=bundle.translation,
                display_form=candidate.display_form, lemma=candidate.lemma, definitions_html=candidate.definitions_html,
                definition_language="de", disallowed_sentence_texts=seen_sentences,
                require_translation=False, require_study_form=True, min_sentence_tokens=profile.min_sentence_tokens,
                max_sentence_tokens=profile.max_sentence_tokens)

        start, calls, tokens, spent = perf_counter(), budget.calls, budget.tokens, budget.spent
        bundle = generator.generate_bundle(**args)
        history = []
        for attempt in range(2):
            bundle, result = select_validated_example(validate, bundle=bundle, seen_sentences=seen,
                job_id=None, item_key=None, rate_limiter=None, **args)
            flags = tuple(flag.code.value for flag in result.validation_flags)
            history.append(flags)
            if not result.needs_text_repair or attempt:
                break
            bundle = generator.repair_bundle(**args, rejected_bundle=bundle, rejection_codes=flags)
        seen.add(GenerateTextItemsService._normalize_sentence_text(bundle.sentence.text))
        yield dict(palavra=word, definicao=row["definicao"], exemplo=bundle.sentence.text,
                   status="accepted" if result.validation_status.value == "passed" else "review_required",
                   reasons=history, alternative=bool(bundle.sentence.provenance.metadata.get("used_alternative")),
                   calls=budget.calls-calls, tokens=budget.tokens-tokens, cost=str(budget.spent-spent),
                   seconds=perf_counter()-start)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--prompt", choices=["current", "previous", "compact"], default="current")
    parser.add_argument("--targeted", action="store_true")
    parser.add_argument("--skip-secondary", action="store_true")
    parser.add_argument("--previous-judge", action="store_true")
    parser.add_argument("--prices", type=Decimal, nargs=2, required=True)
    parser.add_argument("--remaining-usd", type=Decimal, required=True)
    parser.add_argument("--authorized-live", action="store_true", required=True)
    args = parser.parse_args()
    rows = read(args.sample)
    if len(rows) not in (40, 100) or len({r["palavra"] for r in rows}) != len(rows):
        parser.error("Expected 40 or 100 distinct items")
    if any(not all(r.get(k) for k in ("palavra", "lema", "definicao"))
           or r.get("revisada", "1") != "1" for r in rows):
        parser.error("Missing data or unreviewed holdout")
    if not args.remaining_usd.is_finite() or args.remaining_usd > Decimal("0.05" if len(rows) == 40 else "0.10"):
        parser.error("Above phase budget")
    settings = Settings(_env_file=None, text_generation_model=MODEL, text_generation_transport="api",
        studio_connections_enabled=False, tatoeba_enabled=False, highlight_de_candidates="dual",
        highlight_de_prompt=args.prompt, highlight_de_targeted_repair=args.targeted,
        highlight_de_secondary=not args.skip_secondary, highlight_de_previous_judge=args.previous_judge)
    if not settings.openrouter_api_key or settings.litellm_api_key:
        parser.error("Provide only the configured OpenRouter credential for the trial")
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = dict(model=MODEL, prompt=args.prompt, targeted=args.targeted, secondary=not args.skip_secondary,
                    previous_judge=args.previous_judge, prices=list(map(str, args.prices)),
                    budget=str(args.remaining_usd), sample=hashlib.sha256(args.sample.read_bytes()).hexdigest())
    (args.output / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    with (args.output / "calls.jsonl").open("x", encoding="utf8") as ledger, (
        args.output / "results.jsonl").open("x", encoding="utf8") as output:
        budget = Budget(ledger, args.remaining_usd, *args.prices, configured_completion(settings))
        for result in trial(rows, settings, budget):
            output.write(json.dumps(result, ensure_ascii=False) + "\n")
            output.flush()


if __name__ == "__main__":
    main()
