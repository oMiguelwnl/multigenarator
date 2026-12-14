"""Shared part-of-speech normalization for learner-facing card text."""

from __future__ import annotations

import unicodedata

CANONICAL_PART_OF_SPEECH_LABELS = (
    "noun",
    "verb",
    "adjective",
    "adverb",
    "article",
    "preposition",
    "postposition",
    "conjunction",
    "pronoun",
    "determiner",
    "particle",
    "numeral",
    "interjection",
    "proper noun",
    "auxiliary verb",
)

LOCALIZED_DEFINITION_LABELS = {
    "cs": {"noun": "podstatné jméno", "verb": "sloveso", "adjective": "přídavné jméno", "adverb": "příslovce"},
    "de": {"noun": "Substantiv", "verb": "Verb", "adjective": "Adjektiv", "adverb": "Adverb"},
    "el": {"noun": "ουσιαστικό", "verb": "ρήμα", "adjective": "επίθετο", "adverb": "επίρρημα"},
    "en": {"noun": "noun", "verb": "verb", "adjective": "adjective", "adverb": "adverb"},
    "es": {"noun": "sustantivo", "verb": "verbo", "adjective": "adjetivo", "adverb": "adverbio"},
    "fi": {"noun": "substantiivi", "verb": "verbi", "adjective": "adjektiivi", "adverb": "adverbi"},
    "fr": {"noun": "nom", "verb": "verbe", "adjective": "adjectif", "adverb": "adverbe"},
    "hr": {"noun": "imenica", "verb": "glagol", "adjective": "pridjev", "adverb": "prilog"},
    "hu": {"noun": "főnév", "verb": "ige", "adjective": "melléknév", "adverb": "határozószó"},
    "it": {"noun": "sostantivo", "verb": "verbo", "adjective": "aggettivo", "adverb": "avverbio"},
    "ja": {"noun": "名詞", "verb": "動詞", "adjective": "形容詞", "adverb": "副詞"},
    "nb": {"noun": "substantiv", "verb": "verb", "adjective": "adjektiv", "adverb": "adverb"},
    "nl": {"noun": "zelfstandig naamwoord", "verb": "werkwoord", "adjective": "bijvoeglijk naamwoord", "adverb": "bijwoord"},
    "pl": {"noun": "rzeczownik", "verb": "czasownik", "adjective": "przymiotnik", "adverb": "przysłówek"},
    "pt": {"noun": "substantivo", "verb": "verbo", "adjective": "adjetivo", "adverb": "advérbio"},
    "ro": {"noun": "substantiv", "verb": "verb", "adjective": "adjectiv", "adverb": "adverb"},
    "ru": {"noun": "существительное", "verb": "глагол", "adjective": "прилагательное", "adverb": "наречие"},
    "sv": {"noun": "substantiv", "verb": "verb", "adjective": "adjektiv", "adverb": "adverb"},
    "tr": {"noun": "isim", "verb": "fiil", "adjective": "sıfat", "adverb": "zarf"},
}


_GENERIC_PART_OF_SPEECH_VALUES = {"", "term", "unknown", "word"}

_PART_OF_SPEECH_ALIASES = {
    "adj": "adjective",
    "adjective": "adjective",
    "adv": "adverb",
    "adverb": "adverb",
    "article": "article",
    "aux": "auxiliary verb",
    "auxiliary": "auxiliary verb",
    "auxiliary verb": "auxiliary verb",
    "conj": "conjunction",
    "conjunction": "conjunction",
    "det": "determiner",
    "determiner": "determiner",
    "interj": "interjection",
    "interjection": "interjection",
    "noun": "noun",
    "num": "numeral",
    "number": "numeral",
    "numeral": "numeral",
    "particle": "particle",
    "postp": "postposition",
    "postposition": "postposition",
    "prep": "preposition",
    "preposition": "preposition",
    "pron": "pronoun",
    "pronoun": "pronoun",
    "proper": "proper noun",
    "propn": "proper noun",
    "adp": "preposition",
    "cconj": "conjunction",
    "sconj": "conjunction",
    "part": "particle",
    "intj": "interjection",
    "proper noun": "proper noun",
    "verb": "verb",
}


def canonical_part_of_speech_label(value: str | None) -> str | None:
    """Return the canonical POS label for a trusted source value."""

    if value is None:
        return None
    normalized = _normalize_label_key(value)
    if normalized in _GENERIC_PART_OF_SPEECH_VALUES:
        return None
    return _PART_OF_SPEECH_ALIASES.get(normalized)


def infer_function_word_part_of_speech(
    *,
    source_language: str | None,
    display_form: str,
    lemma: str,
) -> str | None:
    """Infer POS for high-confidence closed-class words in supported languages."""

    language = str(source_language or "").casefold()
    if not language:
        return None
    language_map = _FUNCTION_WORD_LABELS.get(language)
    if language_map is None:
        return None
    for value in (display_form, lemma):
        label = language_map.get(_normalize_lookup_key(value))
        if label is not None:
            return label
    return None


def resolve_part_of_speech_label(
    *,
    part_of_speech: str | None,
    source_language: str | None,
    display_form: str,
    lemma: str,
) -> str | None:
    """Resolve source POS first, then deterministic function-word inference."""

    return canonical_part_of_speech_label(part_of_speech) or infer_function_word_part_of_speech(
        source_language=source_language,
        display_form=display_form,
        lemma=lemma,
    )


def _language_map(rows: dict[str, tuple[str, ...]]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for label, words in rows.items():
        canonical_label = canonical_part_of_speech_label(label)
        if canonical_label is None:
            raise ValueError(f"unknown canonical POS label: {label}")
        for word in words:
            key = _normalize_lookup_key(word)
            existing = mapping.get(key)
            if existing is not None and existing != canonical_label:
                raise ValueError(f"ambiguous function-word POS entry: {word}")
            mapping[key] = canonical_label
    return mapping


def _normalize_label_key(value: str) -> str:
    return " ".join(value.replace("-", " ").replace("_", " ").casefold().split())


def _normalize_lookup_key(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.casefold())
    without_marks = "".join(char for char in decomposed if unicodedata.category(char) != "Mn")
    return " ".join(without_marks.split())


_FUNCTION_WORD_LABELS = {
    "pt": _language_map(
        {
            "article": ("o", "os", "um", "uma", "uns", "umas"),
            "preposition": ("em", "de", "para", "com", "por", "sem", "sobre", "entre"),
            "conjunction": ("e", "ou", "mas"),
            "pronoun": ("eu", "tu", "ele", "ela", "nos", "nós", "eles", "elas", "isso", "isto", "algo", "nada", "tudo", "alguém", "ninguém"),
            "adverb": ("não",),
        }
    ),
    "es": _language_map(
        {
            "article": ("el", "la", "los", "las", "un", "una", "unos", "unas"),
            "preposition": ("en", "de", "para", "con", "por", "sin", "sobre", "entre"),
            "conjunction": ("y", "o", "pero"),
            "pronoun": ("yo", "tú", "tu", "ella", "nosotros", "vosotros", "ellos", "ellas", "algo", "nada", "todo", "alguien", "nadie"),
            "adverb": ("no",),
        }
    ),
    "en": _language_map(
        {
            "article": ("the", "a", "an"),
            "preposition": ("in", "on", "with", "to", "from", "of", "for", "by", "between"),
            "conjunction": ("and", "or", "but"),
            "pronoun": ("i", "you", "he", "she", "it", "we", "they", "something", "nothing", "everything", "someone", "somebody", "anyone", "nobody", "no one"),
            "adverb": ("not",),
        }
    ),
    "fr": _language_map(
        {
            "article": ("le", "la", "les", "un", "une"),
            "preposition": ("dans", "sur", "avec", "de", "pour", "par", "entre", "sans"),
            "conjunction": ("et", "ou", "mais"),
            "pronoun": ("je", "tu", "il", "elle", "nous", "vous", "ils", "elles", "rien", "tout", "quelqu'un", "personne", "quelque chose"),
            "adverb": ("ne", "pas"),
        }
    ),
    "de": _language_map(
        {
            "article": ("der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "einem", "einen"),
            "preposition": ("in", "auf", "mit", "zu", "von", "für", "aus", "bei", "nach", "über", "unter"),
            "conjunction": ("und", "oder", "aber"),
            "pronoun": ("ich", "du", "er", "sie", "es", "wir", "ihr", "etwas", "nichts", "alles", "jemand", "niemand", "man"),
            "adverb": ("nicht",),
        }
    ),
    "el": _language_map(
        {
            "article": ("ο", "η", "το", "οι", "τα", "ένας", "μια", "ένα"),
            "preposition": ("σε", "με", "για", "από", "προς", "χωρίς", "μεταξύ", "κατά"),
            "conjunction": ("και", "αλλά", "ότι", "πως", "επειδή", "όταν"),
            "pronoun": ("εγώ", "εσύ", "αυτός", "αυτή", "αυτό", "εμείς", "εσείς", "αυτοί", "αυτές", "κάτι", "τίποτα", "όλα", "κάποιος", "κανείς"),
            "particle": ("δεν", "μη", "να"),
        }
    ),
    "it": _language_map(
        {
            "article": ("il", "lo", "la", "i", "gli", "le", "un", "una"),
            "preposition": ("in", "su", "con", "di", "a", "da", "per", "tra", "fra"),
            "conjunction": ("e", "o", "ma"),
            "pronoun": ("io", "tu", "lui", "lei", "noi", "voi", "loro", "qualcosa", "niente", "tutto", "qualcuno", "nessuno"),
            "adverb": ("non",),
        }
    ),
    "pl": _language_map(
        {
            "preposition": ("w", "na", "z", "do", "od", "przez", "dla"),
            "conjunction": ("i", "lub", "ale"),
            "pronoun": ("ja", "ty", "on", "ona", "ono", "my", "wy", "oni", "one", "to", "co", "coś", "nic", "wszystko", "ktoś", "nikt"),
            "particle": ("nie", "czy"),
            "adverb": ("jak",),
        }
    ),
    "tr": _language_map(
        {
            "postposition": ("için", "gibi", "kadar", "ile"),
            "conjunction": ("ve", "veya", "ama"),
            "pronoun": ("ben", "sen", "o", "biz", "siz", "onlar", "bir şey", "hiçbir şey", "her şey", "biri", "kimse"),
            "particle": ("de", "da"),
        }
    ),
    "ro": _language_map(
        {
            "article": ("un", "o"),
            "preposition": ("în", "la", "cu", "de", "pentru", "prin", "fără", "între"),
            "conjunction": ("și", "sau", "dar"),
            "pronoun": ("eu", "tu", "el", "ea", "noi", "voi", "ei", "ele", "ceva", "nimic", "tot", "cineva", "nimeni"),
            "adverb": ("nu",),
        }
    ),
    "ru": _language_map(
        {
            "preposition": ("в", "на", "с", "к", "от", "для", "по", "без", "между"),
            "conjunction": ("и", "или", "но"),
            "pronoun": ("я", "ты", "он", "она", "оно", "мы", "вы", "они", "это", "что-то", "ничто", "всё", "кто-то", "никто"),
            "particle": ("не",),
        }
    ),
    "nl": _language_map(
        {
            "article": ("de", "het", "een"),
            "preposition": ("in", "op", "met", "naar", "van", "voor", "door", "tussen", "zonder"),
            "conjunction": ("en", "of", "maar"),
            "pronoun": ("ik", "jij", "je", "hij", "zij", "we", "wij", "jullie", "iets", "niets", "alles", "iemand", "niemand"),
            "adverb": ("niet",),
        }
    ),
    "da": _language_map(
        {
            "article": ("en", "et"),
            "preposition": ("i", "på", "til", "fra", "med", "for", "mellem"),
            "conjunction": ("og", "eller", "men"),
            "pronoun": ("jeg", "du", "han", "hun", "det", "vi", "de", "noget", "intet", "alt", "nogen", "ingen"),
            "adverb": ("ikke",),
        }
    ),
    "nb": _language_map(
        {
            "article": ("en", "ei", "et"),
            "preposition": ("i", "på", "til", "fra", "med", "for", "mellom"),
            "conjunction": ("og", "eller", "men"),
            "pronoun": ("jeg", "du", "han", "hun", "det", "vi", "dere", "de", "noe", "ingenting", "alt", "noen", "ingen"),
            "adverb": ("ikke",),
        }
    ),
    "sv": _language_map(
        {
            "article": ("en", "ett"),
            "preposition": ("i", "på", "till", "från", "med", "för", "mellan"),
            "conjunction": ("och", "eller", "men"),
            "pronoun": ("jag", "du", "han", "hon", "det", "vi", "ni", "de", "något", "ingenting", "allt", "någon", "ingen"),
            "adverb": ("inte",),
        }
    ),
    "fi": _language_map(
        {
            "postposition": ("kanssa", "varten", "jälkeen", "ennen"),
            "conjunction": ("ja", "tai", "mutta"),
            "pronoun": ("minä", "sinä", "hän", "me", "te", "he", "jotakin", "joku", "kukaan", "kaikki"),
            "particle": ("ei",),
        }
    ),
    "hu": _language_map(
        {
            "article": ("a", "az"),
            "postposition": ("után", "előtt", "nélkül", "mellett", "miatt", "között"),
            "conjunction": ("és", "vagy", "de", "hogy"),
            "pronoun": ("én", "te", "ő", "mi", "ti", "ők", "ez", "valami", "semmi", "minden", "valaki", "senki"),
            "particle": ("nem",),
        }
    ),
    "cs": _language_map(
        {
            "preposition": ("v", "ve", "na", "s", "se", "z", "do", "od", "pro", "bez", "mezi", "po", "před", "za", "u"),
            "conjunction": ("a", "nebo", "ale", "že", "když", "protože"),
            "pronoun": ("já", "ty", "on", "ona", "ono", "my", "vy", "oni", "to", "něco", "nic", "všechno", "někdo", "nikdo"),
            "particle": ("ne",),
        }
    ),
    "hr": _language_map(
        {
            "preposition": ("u", "na", "s", "sa", "iz", "do", "od", "za", "bez", "među", "po", "pred", "kod"),
            "conjunction": ("i", "ili", "ali", "da", "jer", "kad", "kada"),
            "pronoun": ("ja", "ti", "on", "ona", "ono", "mi", "vi", "oni", "to", "nešto", "ništa", "sve", "netko", "nitko"),
            "particle": ("ne",),
        }
    ),
    "ja": _language_map(
        {
            "particle": ("の", "に", "は", "が", "を", "で", "と", "も", "へ", "から", "まで", "より", "ね", "よ"),
            "conjunction": ("そして", "でも", "しかし", "また", "それから"),
            "pronoun": ("私", "僕", "俺", "あなた", "彼", "彼女", "これ", "それ", "あれ", "誰", "何"),
        }
    ),
    "zh": _language_map(
        {
            "particle": ("的", "了", "着", "过", "吗", "呢", "吧"),
            "conjunction": ("和", "与", "及", "或", "但是", "因为", "所以"),
            "pronoun": ("我", "你", "他", "她", "它", "我们", "你们", "他们", "这", "那", "谁", "什么"),
            "preposition": ("在", "从", "向", "对", "给", "跟", "关于"),
        }
    ),
    "la": _language_map(
        {
            "preposition": ("in", "cum", "ad", "de", "ex", "per", "sine", "inter"),
            "conjunction": ("et", "aut", "sed"),
            "pronoun": ("ego", "tu", "nos", "vos", "is", "ea", "id", "aliquid", "nihil", "omnia", "aliquis", "nemo"),
        }
    ),
}


__all__ = [
    "CANONICAL_PART_OF_SPEECH_LABELS",
    "LOCALIZED_DEFINITION_LABELS",
    "canonical_part_of_speech_label",
    "infer_function_word_part_of_speech",
    "resolve_part_of_speech_label",
]
