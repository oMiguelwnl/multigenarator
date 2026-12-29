"""Narrow German vocabulary checks. Unrecognized constructions still go to the judge."""

import re
from functools import lru_cache
from pathlib import Path
from threading import RLock

from multilang.domain.highlights import highlight_target_pattern
from multilang.domain.text_quality import ValidationFlagCode as Code

MIN_WORDS = 5
MAX_WORDS = 12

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
    "fror": ("kälte leiden", "Eine Person spürt Kälte. Keine Zustandsänderung von Wasser."),
    "anschließen": ("stromquelle", "Zeige die Stromversorgung, etwa über eine Steckdose."),
    "erreichte": ("ziel ankommen", "Zeige die Ankunft an einem konkreten Ort."),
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


def repair_ending(form: str, lemma: str, definition: str) -> str | None:
    """Only pin endings with a known grammatical construction for this exact form."""
    gloss = definition.lower()
    if form == "Besonderes" and gloss.startswith(("noun:", "subst.")):
        return "etwas Besonderes."
    if (gloss.startswith(("verb:", "v.")) and form == lemma and form.isalpha()
            and form.islower() and form.endswith(("en", "eln", "ern"))):
        return form + "."
    return None


# Finite verbs allowed to govern a bare infinitive in the narrow repair task.
_INFINITIVE_GOVERNORS = frozenset((
    "kann kannst können könnt konnte konntest konnten konntet könnte könntest könnten könntet "
    "soll sollst sollen sollt sollte solltest sollten solltet "
    "muss musst müssen müsst musste musstest mussten musstet "
    "darf darfst dürfen dürft durfte durftest durften durftet dürfte dürftest dürften dürftet "
    "will willst wollen wollt wollte wolltest wollten wolltet möchte möchtest möchten möchtet "
    "werde wirst wird werden werdet würde würdest würden würdet"
).split())


def complete_prefix(prefix: object, ending: str, form: str) -> str:
    """Reject completed sentences, duplicate targets and fragments without a governor."""
    if not isinstance(prefix, str):
        return ""
    text = " ".join(prefix.split())
    if (not text or not text[-1].isalnum() or re.search(r"[.!?…:;<>\[\]]", text)
            or highlight_target_pattern(form).search(text)):
        return ""
    words = text.lower().split()
    if ending == "etwas Besonderes.":
        if words[-1] in {"etwas", "nichts"}:
            return ""
    else:
        if words[-1] in {"zu", "verb", "infinitiv"} or _INFINITIVE_GOVERNORS.isdisjoint(words):
            return ""
    return f"{text} {ending}"


def construction_hint(form: str, lemma: str, definition: str) -> str:
    word = form.lower()
    if definition.lower().startswith(("noun:", "subst.")):
        if word == "besonderes":
            return "Nutze etwas oder nichts vor der unveränderten substantivierten Form."
        if word == "zuhause":
            return "Nutze das Substantiv mit einem Possessivartikel, keine Ortsangabe."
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
            if re.search(r"\b\w+er als\b", definition.lower()):
                return "Nutze den Komparativ nach sein mit einem Vergleich mit als, ohne weitere Endung."
            return "Nutze ein mit einem passenden männlichen Nomen im Nominativ."
    return ""


def _wrong_sense(word: str, gloss: str, left: str, right: str) -> bool:
    if word == "fror":
        if "kälte leiden" in gloss:
            return right.startswith(" zu eis") or left.endswith(("das wasser", "der see"))
        if "zu eis werden" in gloss:
            return right.startswith(" vor kälte")
    if word == "anschließen" and "stromquelle" in gloss:
        return bool(re.search(r"\b(?:an den|am) (?:computer|rechner|laptop)$", left)
                    and "strom" not in left)
    if word == "erreichte" and "ziel ankommen" in gloss:
        return bool(re.match(r" das (?:halb|viertel)?finale\b", right))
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
    if (re.search(r"""\b(?:verb|substantiv|adjektiv|adverb|nomen|infinitiv)\s+["'„“»«]$""", left)
            and right.startswith(('"', "'", "“", "”", "»", "«"))):
        return Code.BANNED_PATTERN
    if (word == "zuhause" and gloss.startswith(("noun:", "subst.")) and (
        (not left and re.match(r" (ist|war) es\b", right))
        or (re.search(r"\b(?:am liebsten|gern|gerne|lieber)\Z", left)
            and re.match(r" (?:auf|in|im|bei|am|an|vor|hinter|unter|neben)\b", right))
    )):
        return Code.PART_OF_SPEECH_MISMATCH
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


_syntax_lock = RLock()


@lru_cache(maxsize=1)
def _verified_parser(root, state):
    from multilang.services.language_models import load_stanza_pipeline

    pipeline = load_stanza_pipeline("de", root, german_dependencies=True)

    def parse(text):
        with _syntax_lock:
            return pipeline(text)

    return parse


def load_syntax(root):
    """Reuse a verified CPU model across validators without downloading anything."""
    try:
        root = Path(root).absolute()
        parser = root / "de/depparse/combined_nocharlm.pt"
        if not parser.is_file():
            return False
        with _syntax_lock:
            files = [root / "de.manifest.json", parser, *sorted((root / "de").glob("*/*.pt"))]
            state = tuple(
                (p, p.stat().st_size, p.stat().st_mtime_ns, p.stat().st_ino) for p in files
            )
            return _verified_parser(root, state)
    except Exception:
        # Incompatible optional native packages must not replace the original judge.
        return False


def syntax_issue(pipeline, form: str, lemma: str, text: str, definition: str) -> Code | None:
    """Bind the target by original offsets. Never infer approval from model output."""
    target = highlight_target_pattern(form).search(text)
    if not target:
        return None
    try:
        sentences = pipeline(text).sentences
    except Exception:
        return None
    if len(sentences) != 1:
        return None
    words = sentences[0].words
    matches = [
        w for w in words if (w.start_char, w.end_char) == target.span() and w.text == target[0]
    ]
    if len(matches) != 1:
        return None
    token = matches[0]
    children = [w for w in words if w.head == token.id]
    head = next((w for w in words if w.id == token.head), None)
    gloss = definition.lower()
    if token.upos == "VERB" and _zu_infinitive(form.lower(), lemma.lower()):
        if any(
            w.deprel == "aux"
            and w.lemma in {"müssen", "können", "sollen", "dürfen", "wollen", "werden"}
            for w in children
        ):
            return Code.GRAMMAR_MISMATCH
    if gloss.startswith(("verb:", "v.")):
        if token.upos == "VERB" and lemma:
            for child in children:
                if child.deprel == "compound:prt" and not lemma.lower().startswith(child.text.lower()):
                    return Code.MISSING_TARGET_LEMMA
        if token.upos == "NOUN" and any(w.deprel == "det" for w in children):
            return Code.PART_OF_SPEECH_MISMATCH
        if token.deprel == "aux:pass" and lemma.lower() == "werden" and "entwicklung" in gloss:
            return Code.DEFINITION_MISMATCH
    if (gloss.startswith(("noun:", "subst.")) and token.upos == "ADV"
            and token.deprel == "advmod"):
        return Code.PART_OF_SPEECH_MISMATCH
    if lemma.lower() == "lauschen" and "gespräch" in gloss:
        if any(
            w.deprel in {"obl:arg", "iobj", "obj"}
            and w.text.lower() in {"rascheln", "rauschen", "donner", "wind", "musik"}
            for w in children
        ):
            return Code.DEFINITION_MISMATCH
    if lemma.lower() == "raum" and "geometrisch" in gloss:
        if any(
            w.deprel == "nmod"
            and (w.lemma or "").casefold() in {"haus", "schloss", "wohnung", "gebäude", "hotel"}
            for w in children
        ):
            return Code.DEFINITION_MISMATCH
    if form.lower() == "untereinander" and "gruppe" in gloss and head and token.deprel == "advmod":
        if head.lemma in {"sitzen", "stehen", "liegen"}:
            return Code.DEFINITION_UNCERTAIN
    return None
