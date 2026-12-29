"""Language-specific grammar checks for sentence repair and review."""

_LANGUAGE_GRAMMAR = {
    "pt": "Check person and number in conjugation, reflexive clitics and the required preposition or contraction.",
    "es": "Check conjugation, clitics, personal a and the preposition required by the chosen sense.",
    "en": "Check subject agreement, auxiliary choice, phrasal particles and infinitive versus gerund complements.",
    "fr": "Check conjugation, object pronoun order, elision and whether the verb requires à, de or no preposition.",
    "de": "Check finite verb position and conjugation, governed cases, reflexives and separable particles.",
    "el": "Check person, aspect, voice and the case required by the verb or preposition.",
    "it": "Check conjugation, auxiliary and clitic choice, agreement and articulated prepositions.",
    "pl": "Check aspect, conjugation, governed case, negation and reflexive się.",
    "tr": "Check object case, person and tense suffixes, vowel harmony and predicate placement.",
    "ro": "Check conjugation, object clitics, pe marking and prepositions required by the verb.",
    "ru": "Check verbal aspect, conjugation, case after verbs and prepositions, and reflexive forms.",
    "nl": "Check verb agreement, main versus subordinate word order, separable verbs and fixed prepositions.",
    "da": "Check tense, finite verb position, negation and governed prepositions.",
    "nb": "Use Bokmål forms. Check verb position, tense, reflexives and governed prepositions.",
    "sv": "Check tense, finite verb placement, particles and fixed prepositions.",
    "fi": "Check personal endings, object case, partitive under negation and governed local cases.",
    "hu": "Check definite versus indefinite conjugation, case suffixes and verbal prefix position.",
    "cs": "Check conjugation, aspect, governed case and placement of se or si.",
    "hr": "Check agreement, aspect, governed cases and clitic order.",
    "la": "Check conjugation, voice, mood, agreement and case government in Classical Latin.",
    "ja": "Check topic and argument particles, transitive versus intransitive verb pairs, inflection and politeness.",
    "zh": "Check aspect markers, word order, classifiers and complements. Do not add person or tense endings.",
    "ko": "Check subject and object particles, predicate endings, honorifics and speech level. "
          "Preserve the trusted morphological identity.",
}


def grammar_guidance(language: str) -> str:
    return _LANGUAGE_GRAMMAR.get(language, "Check the language's inflection and agreement rules.")


def sentence_repair_guidance(language: str) -> str:
    return (
        "Write a different complete sentence from scratch. Choose a subject that fits the intended sense, "
        "implicit where natural. Check transitivity and the required complements. "
        "Do not attach the target to a fragment or change the required sense. "
        + grammar_guidance(language)
    )
