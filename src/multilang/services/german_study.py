"""Narrow German vocabulary checks. Unrecognized constructions still go to the judge."""

import re

from multilang.domain.highlights import highlight_target_pattern
from multilang.domain.text_quality import ValidationFlagCode as Code

# Restrict corrections to audited source glosses, never rewrite example text.
GLOSS_FIXES = {
    (
        "versetzen",
        "vor einer Stelle zu einer anderen bewegen",
    ): "von einer Stelle zu einer anderen bewegen",
    (
        "ausstrecken",
        "einen Körperteil möglichst gerade von Körper wegbewegen",
    ): "einen Körperteil möglichst gerade vom Körper wegbewegen",
}

_DATIVES = {"tode", "schlosse", "rande"}
_HINTS = {
    "wesens": "Genitiv Singular nach eines. Nicht das Wesens.",
    "geringeres": "Substantiviertes Adjektiv nach etwas oder nichts, ohne bestimmten Artikel.",
    "jahrhunderten": "Dativ Plural, etwa mit seit oder vor.",
    "witternd": "Partizipialgruppe mit vorangestelltem Objekt.",
    "ausstreckend": "Partizipialgruppe mit vorangestelltem Körperteil.",
    "geborenen": "Verwende einen passenden Dativ mit bestimmtem Artikel.",
    "unreinlich": "Verwende die Form prädikativ nach sein.",
    "polizeilich": "Verwende die Form adverbial, etwa mit untersuchen.",
}

_SENSE_HINTS = {
    "treten": ("fußsohle", "Nutze den Infinitiv nach einem Modalverb, mit einer Fläche als Ziel."),
    "angetan": ("berührt", "Die beeindruckte Person ist Subjekt. Verwende von mit Dativ."),
    "daran": ("berührung", "Zeige körperlichen Kontakt mit einem zuvor genannten Gegenstand."),
    "welcher": ("indefinitpronomen", "Beziehe dich auf eine unbestimmte Menge, ohne Frage."),
    "maße": ("einheit", "Nenne konkrete Maßeinheiten, keine Abmessungen eines Raumes."),
    "untereinander": ("gruppe", "Zeige eine wechselseitige Handlung in der Gruppe."),
    "neben": ("zusätzlich", "Nenne eine weitere Möglichkeit, keine räumliche Lage."),
    "bedienung": ("person", "Beschreibe, was die Person im Restaurant für die Gäste tut."),
    "bei": ("zeitspanne", "Wähle einen Zeitpunkt, keine Wetterbedingung."),
    "dadurch": ("räumlich", "Beschreibe eine Bewegung durch eine zuvor genannte Öffnung."),
    "heizung": ("prozess des heizens", "Beschreibe den Vorgang, nicht die Anlage."),
    "schritte": ("aufsetzen eines fußes", "Beschreibe echte Fußbewegungen, keine Projektphasen."),
    "selbst": ("sogar", "Nutze selbst im Sinn von sogar, nicht reflexiv."),
    "aufzuzeichnen": (
        "auf etwas zeichnen",
        "Nutze versuchen mit einem zu-Infinitiv und zeichne eine Form auf Papier.",
    ),
}


def _zu_infinitive(word: str, lemma: str) -> bool:
    # Require an inserted zu relative to the lemma, not a substring in e.g. zuhören.
    return word.endswith("zuzeichnen") or (
        word.endswith(("en", "eln", "ern"))
        and len(word) == len(lemma) + 2
        and any(
            word[: m.start()] + word[m.end() :] == lemma
            for m in re.finditer("zu", word)
            if m.start()
        )
    )


def construction_hint(form: str, lemma: str, definition: str) -> str:
    word = form.lower()
    if word in _DATIVES:
        return "Nutze den Dativ Singular nach dem oder einer passenden Präposition mit Dativ."
    if word in _HINTS:
        return _HINTS[word]
    if word in _SENSE_HINTS:
        marker, hint = _SENSE_HINTS[word]
        if marker in definition.lower():
            return hint
    if _zu_infinitive(word, lemma.lower()):
        return "Nutze versuchen mit Komma und zu-Infinitiv. Beachte die genaue Bedeutung."
    if definition.lower().startswith(("adjective:", "adj.")) and word != lemma.lower():
        if word.endswith("es"):
            return "Nutze ein mit einem passenden sächlichen Nomen im Nominativ."
        if word.endswith("er"):
            return "Nutze ein mit einem passenden männlichen Nomen im Nominativ."
    return ""


def _wrong_sense(word: str, gloss: str, left: str, right: str) -> bool:
    if word == "daran" and "berührung" in gloss:
        return bool(
            re.search(r"\b(?:dachte|dachten|denke|denkt|erinnerte sich|erinnert sich)$", left)
            and right.startswith(",")
        )
    if word == "dadurch" and "räumlich" in gloss:
        return right.startswith(", dass ") or right.startswith((" wurde ", " wird "))
    if word == "welcher" and "indefinitpronomen" in gloss:
        return bool(re.search(r"\b(?:weiß|wissen|wusste|frage|fragt|fragte)\b[^,]*,$", left))
    if word == "untereinander" and "gruppe" in gloss:
        return "liste" in right or ("namen" in left and "aufgelistet" in right)
    if word == "neben" and "zusätzlich" in gloss:
        return bool(
            re.match(
                r" (?:dem|der|einem|einer)(?: \w+en)? \w+ (?:steht|liegt|befindet sich) ", right
            )
        )
    if word == "bedienung" and "person" in gloss:
        return bool(re.match(r" (?:des|eines) (?:geräts|gerätes|automaten|computers)\b", right))
    if word == "maße" and "einheit" in gloss:
        return bool(
            re.match(
                r" (?:des|eines|für den) (?:neuen )?(?:hauses|raumes|raums|stoffes|stoffs|anzug)\b",
                right,
            )
        )
    if word == "aufzuzeichnen" and "etwas auf etwas zeichnen" in gloss:
        return bool(re.search(r"\b(?:musik|unterrichtsstunde|gespräch|tonspur|fakten)$", left))
    if word == "heizung" and "prozess des heizens" in gloss:
        return bool(re.match(r" (?:des \w+ )?(?:ist|war) (?:kaputt|defekt)\b", right))
    if word == "schritte" and "aufsetzen eines fußes" in gloss:
        return left.endswith("nächsten") and bool(re.search(r"\bprojekt\b", right))
    if word == "selbst" and "sogar" in gloss:
        return left.endswith(" sich") and not right.startswith((" der ", " die ", " das "))
    return False


def study_issue(form: str, sentence: str, definition: str, *, lemma: str = "") -> Code | None:
    match = highlight_target_pattern(form).search(sentence)
    if not match:
        return Code.MISSING_TARGET_LEMMA
    word, gloss = form.lower(), definition.lower()
    left = sentence[: match.start()].lower().rstrip()
    right = sentence[match.end() :].lower()
    before = left.split()[-1] if left else ""
    # German common nouns retain uppercase inside a sentence. A capitalized
    # infinitive following an article is nominal, unlike a sentence-initial verb.
    if gloss.startswith(("noun:", "subst.")) and form[0].isupper() and match[0][0].islower():
        return Code.PART_OF_SPEECH_MISMATCH
    if (
        gloss.startswith(("verb:", "v."))
        and match[0][0].isupper()
        and re.search(r"\b(?:das|dem|den|ein|eine|einen|einem|beim|zum)(?: \w+e[nmsr]?)?$", left)
    ):
        return Code.PART_OF_SPEECH_MISMATCH
    if word in {"ansicht", "meinung"} and right.startswith(" nach "):
        if re.fullmatch(r"(?:meine|deine|seine|ihre|unsere|eure)", left):
            return Code.GRAMMAR_MISMATCH
    if (
        word == "das"
        and gloss.startswith(("article:", "art."))
        and right.startswith((" ist ", " sind "))
    ):
        return Code.PART_OF_SPEECH_MISMATCH
    # "der Tode" may be a legitimate genitive plural after a noun.
    if word == "tode" and before == "der" and left != "der":
        return None
    if word in _DATIVES and re.search(r"\b(?:der|das|den|ein)(?: \w+en?)?$", left):
        return Code.GRAMMAR_MISMATCH
    if word == "wesens" and before in {"das", "ein", "wahre"}:
        return Code.GRAMMAR_MISMATCH
    if word == "geringeres" and before == "das":
        return Code.GRAMMAR_MISMATCH
    if word == "jahrhunderten" and before == "über" and right.startswith(" hinweg"):
        return Code.GRAMMAR_MISMATCH
    if (
        word == "angetan"
        and "berührt" in gloss
        and re.search(r"\b(?:war|ist|bin) (?:mir|dir|ihm|ihr) (?:sehr|tief)$", left)
    ):
        return Code.GRAMMAR_MISMATCH
    if word == "witternd" and right.startswith(" gefahr"):
        return Code.GRAMMAR_MISMATCH
    if gloss.startswith(("adjective:", "adj.")) and re.match(
        r" [A-ZÄÖÜ]\w+", sentence[match.end() :]
    ):
        if (word.endswith("es") and before in {"das", "eine", "der"}) or (
            word.endswith("er") and before == "der"
        ):
            return Code.GRAMMAR_MISMATCH
    if _zu_infinitive(word, lemma.lower()) and re.match(r"[.!?]?$", right):
        # Only a direct governor with a simple object. Embedded clauses and
        # other verbs between governor and target require contextual judgment.
        clause = re.split(r"[,;:.!?]", sentence[: match.start()].rstrip())[-1]
        if re.search(
            r"\b(?i:werde|wirst|wird|werden|werdet|muss|müssen|musst|kann|können|soll|sollen)"
            r"(?:(?: (?:heute|morgen|jetzt))? (?:das|den|die|ein|eine|einen|mein|meine)"
            r"(?: [a-zäöüß]+(?:e|en|es))? [A-ZÄÖÜ]\w*(?: auf (?:dem |das )?[A-ZÄÖÜ]\w*)?"
            r"| von (?:mir|dir|uns|euch|ihm|ihr|ihnen)(?: noch einmal)?)$",
            clause,
        ):
            return Code.GRAMMAR_MISMATCH
    if _wrong_sense(word, gloss, left, right):
        return Code.DEFINITION_MISMATCH
    return None
