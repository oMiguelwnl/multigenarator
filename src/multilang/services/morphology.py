"""Optional morphology-backed target lemma validation."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

_TOKEN_RE = re.compile(r"\b[\w'-]+\b", re.UNICODE)


@dataclass(frozen=True, slots=True)
class MorphologyValidationResult:
    matched: bool
    reliable: bool
    provider: str
    detail: str
    target_pos: str | None = None
    grammar_conflict: str | None = None


def _features(word: object) -> dict[str, str]:
    return dict(part.split("=", 1) for part in (getattr(word, "feats", None) or "").split("|") if "=" in part)


_NO_DIRECT_OBJECT = {"de": {"stattfinden"}, "en": {"happen"}, "es": {"carecer"}, "fr": {"obéir"}}


def verb_conflict(words, verb, language: str) -> str | None:
    if getattr(verb, "upos", None) != "VERB" or getattr(verb, "id", None) is None:
        return None
    lemma = (getattr(verb, "lemma", None) or "").lower()
    if lemma in _NO_DIRECT_OBJECT.get(language, ()) and any(
        getattr(w, "head", None) == verb.id and getattr(w, "deprel", None) == "obj" for w in words
    ):
        return "intransitive verb has a direct object"
    if _subject_conflict(words, verb, language):
        return "finite verb disagrees with its personal subject"
    return None


def _subject_conflict(words, verb, language: str) -> bool:
    """Use only an explicit, uncoordinated personal subject of a finite verb."""
    if language not in {"de", "en", "es", "fr", "it", "pt"}:
        return False
    features = _features(verb)
    if features.get("VerbForm") != "Fin":
        return False
    children = [w for w in words if getattr(w, "head", None) == verb.id]
    subjects = [w for w in children if getattr(w, "deprel", None) == "nsubj"]
    # POS-only Stanza pipelines lack dependency arcs. Require a sentence-initial
    # personal pronoun explicitly marked nominative directly before the predicate.
    if (not getattr(verb, "deprel", None) and len(words) >= 2 and words[1] is verb
            and _features(words[0]).get("Case") == "Nom"):
        subjects = [words[0]]
    if (len(subjects) != 1 or getattr(subjects[0], "upos", None) != "PRON"
            or any((getattr(w, "deprel", None) or "").startswith("aux") for w in children)):
        return False
    subject = subjects[0]
    if any(getattr(w, "head", None) == subject.id and getattr(w, "deprel", None) == "conj" for w in words):
        return False
    pronoun = _features(subject)
    if pronoun.get("PronType") != "Prs" or pronoun.get("Polite") == "Form":
        return False
    return any(features.get(key) in values and pronoun.get(key) in values
               and features[key] != pronoun[key]
               for key, values in (("Number", {"Sing", "Plur"}), ("Person", {"1", "2", "3"})))


class MorphologicalAnalyzer(Protocol):
    def contains_target_lemma(
        self,
        *,
        sentence_text: str,
        target_language: str,
        display_form: str,
        lemma: str,
    ) -> MorphologyValidationResult: ...


class OptionalStanzaMorphologicalAnalyzer:
    """Use installed Stanza models for lemma checks; otherwise report inconclusive."""

    def __init__(self) -> None:
        self._pipelines: dict[str, object | None] = {}

    def contains_target_lemma(
        self,
        *,
        sentence_text: str,
        target_language: str,
        display_form: str,
        lemma: str,
    ) -> MorphologyValidationResult:
        pipeline = self._pipeline_for(target_language)
        if pipeline is None:
            return MorphologyValidationResult(
                matched=False,
                reliable=False,
                provider="stanza",
                detail=f"no local Stanza morphology pipeline for {target_language}",
            )

        try:
            document = pipeline(sentence_text)
        except Exception as exc:  # noqa: BLE001 - Stanza/model errors should not break fallback validation.
            return MorphologyValidationResult(
                matched=False,
                reliable=False,
                provider="stanza",
                detail=f"Stanza morphology failed: {type(exc).__name__}",
            )

        expressions = multiword_targets(display_form, lemma)
        matches = []
        if expressions:
            matched = _document_contains_expression(document, expressions)
        else:
            target_keys = _target_keys(display_form, lemma)
            for sentence in getattr(document, "sentences", []) or []:
                for word in getattr(sentence, "words", []) or []:
                    keys = _target_keys(getattr(word, "text", "") or "", getattr(word, "lemma", "") or "")
                    if not target_keys.isdisjoint(keys):
                        matches.append((sentence.words, word))
            matched = bool(matches)
        pos = None
        conflict = None
        if len(matches) == 1:
            words, word = matches[0]
            pos = getattr(word, "upos", None)
            conflict = verb_conflict(words, word, target_language)
        return MorphologyValidationResult(
            matched=matched,
            reliable=True,
            provider="stanza",
            detail="target lemma matched by Stanza" if matched else "target lemma absent from Stanza lemmas",
            target_pos=pos,
            grammar_conflict=conflict,
        )

    def _pipeline_for(self, language: str) -> object | None:
        language = language.casefold()
        if language in self._pipelines:
            return self._pipelines[language]
        try:
            import stanza  # type: ignore[import-not-found]
            from stanza.resources.common import DEFAULT_MODEL_DIR

            processors = "tokenize,pos,lemma"
            if language in _NO_DIRECT_OBJECT and any((Path(DEFAULT_MODEL_DIR) / language / "depparse").glob("*.pt")):
                try:
                    pipeline = stanza.Pipeline(lang=language, processors=processors + ",depparse",
                                               download_method=None, verbose=False)
                except Exception:
                    pipeline = None
                if pipeline is not None:
                    self._pipelines[language] = pipeline
                    return pipeline
            pipeline = stanza.Pipeline(lang=language, processors=processors, download_method=None, verbose=False)
        except Exception:  # noqa: BLE001 - unavailable package or models means deterministic fallback.
            pipeline = None
        self._pipelines[language] = pipeline
        return pipeline


def _expression_form(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).casefold().replace("’", "'").split())


def multiword_targets(*values: str) -> tuple[str, ...]:
    """Keep complete expression alternatives without accepting their components."""
    return tuple(dict.fromkeys(_expression_form(value) for value in values if len(value.split()) > 1))


def contains_whole_expression(text: str, expression: str) -> bool:
    pattern = r"(?<![\w'-])" + re.escape(expression) + r"(?![\w'-])"
    return re.search(pattern, _expression_form(text)) is not None


def _document_contains_expression(document: object, expressions: tuple[str, ...]) -> bool:
    for sentence in getattr(document, "sentences", []) or []:
        words = [
            {_expression_form(str(getattr(word, field, "") or "")) for field in ("text", "lemma")}
            for word in getattr(sentence, "words", []) or []
        ]
        for expression in expressions:
            parts = expression.split()
            for start in range(len(words) - len(parts) + 1):
                if all(part in words[start + offset] for offset, part in enumerate(parts)):
                    return True
    return False


def _target_keys(*values: str) -> set[str]:
    keys: set[str] = set()
    for value in values:
        normalized = _normalize(value)
        if normalized:
            keys.add(normalized)
            keys.update(normalized.split())
    return {key for key in keys if key}


def _normalize(value: str) -> str:
    return " ".join(_TOKEN_RE.findall(_expression_form(value)))


__all__ = ["MorphologicalAnalyzer", "MorphologyValidationResult", "OptionalStanzaMorphologicalAnalyzer"]
