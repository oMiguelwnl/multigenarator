"""Compact grammatical labels for the learner-facing Highlight definition."""

import re

from multilang.domain.jobs import SupportedLanguage
from multilang.services.part_of_speech import (
    CANONICAL_PART_OF_SPEECH_LABELS,
    LOCALIZED_DEFINITION_LABELS,
    canonical_part_of_speech_label,
)

# In canonical order. The last two entries are proper noun and auxiliary verb.
_SHORT_LABELS = {
    code: dict(zip(CANONICAL_PART_OF_SPEECH_LABELS, labels.split(), strict=True))
    for code, labels in {
        #     noun    verb adj    adv    art   prep    postp   conj    pron    det    part    num    interj   proper   aux
        "de": "Subst. V. Adj. Adv. Art. Präp. Postp. Konj. Pron. Det. Part. Num. Interj. Eigenname Hilfsv.",
        "en": "N. V. Adj. Adv. Art. Prep. Postp. Conj. Pron. Det. Part. Num. Interj. Prop.n. Aux.",
        "pt": "Subst. V. Adj. Adv. Art. Prep. Posp. Conj. Pron. Det. Part. Num. Interj. N.pr. Aux.",
        "es": "Sust. V. Adj. Adv. Art. Prep. Posp. Conj. Pron. Det. Part. Num. Interj. N.pr. Aux.",
        "fr": "N. V. Adj. Adv. Art. Prép. Postp. Conj. Pron. Dét. Part. Num. Interj. N.pr. Aux.",
        "it": "Sost. V. Agg. Avv. Art. Prep. Posp. Cong. Pron. Det. Part. Num. Inter. N.pr. Aus.",
        "la": "Subst. V. Adj. Adv. Art. Praep. Postp. Conj. Pron. Det. Part. Num. Interj. N.pr. Aux.",
        "ro": "Subst. V. Adj. Adv. Art. Prep. Postp. Conj. Pron. Det. Part. Num. Interj. N.pr. Aux.",
        "nl": "Zn. Ww. Bn. Bw. Lidw. Vz. Achterz. Vgw. Vnw. Det. Part. Telw. Tuss. Eigenn. Hulpww.",
        "da": "Subst. Vb. Adj. Adv. Art. Præp. Postp. Konj. Pron. Det. Part. Talord Udråbsord Egenn. Hjælpevb.",
        "nb": "Subst. V. Adj. Adv. Art. Prep. Postp. Konj. Pron. Det. Part. Tallord Interj. Egenn. Hjelpev.",
        "sv": "Subst. V. Adj. Adv. Art. Prep. Postp. Konj. Pron. Det. Part. Räkn. Interj. Egenn. Hjälpv.",
        "pl": "Rzecz. Czas. Przym. Przysł. Rodz. Przyim. Poim. Spój. Zaim. Określ. Part. Licz. Wykrz. Nazw.wł. Pos.",
        "ru": "Сущ. Гл. Прил. Нареч. Арт. Предл. Послел. Союз Мест. Детерм. Част. Числ. Межд. Им.собств. Вспом.гл.",
        "cs": "Podst.jm. Slov. Příd.jm. Přísl. Čl. Předl. Zálož. Spoj. Zájm. Det. Část. Čísl. Cit. Vl.jm. Pom.sl.",
        "hr": "Im. Gl. Prid. Pril. Čl. Prij. Posl. Vez. Zam. Det. Čest. Br. Uskl. Vl.im. Pom.gl.",
        "el": "Ουσ. Ρ. Επίθ. Επίρρ. Άρθρ. Πρόθ. Μετάθ. Σύνδ. Αντων. Προσδ. Μόρ. Αριθμ. Επιφ. Κύρ.όν. Βοηθ.ρ.",
        "fi": "Subst. V. Adj. Adv. Art. Prep. Postp. Konj. Pron. Det. Part. Num. Interj. Erisn. Apuv.",
        "hu": "Fn. Ige Mn. Hat. Névelő Elölj. Névutó Kötősz. Névm. Det. Part. Számn. Indulatszó Tul.n. Segédige",
        "tr": "İs. Fi. Sıf. Zf. Tan. Ön.ilg. Ed. Bağ. Zam. Bel. Parç. Say. Ünl. Öz.ad Yard.fi.",
        "ja": "名詞 動詞 形容詞 副詞 冠詞 前置詞 後置詞 接続詞 代名詞 限定詞 助詞 数詞 感動詞 固有名詞 助動詞",
        "zh": "名词 动词 形容词 副词 冠词 介词 后置词 连词 代词 限定词 助词 数词 叹词 专有名词 助动词",
        "ko": "명사 동사 형용사 부사 관사 전치사 후치사 접속사 대명사 한정사 조사 수사 감탄사 고유명사 조동사",
    }.items()
}

_LOCAL_NAMES = {
    name.casefold(): category
    for names in LOCALIZED_DEFINITION_LABELS.values()
    for category, name in names.items()
}
_PREFIX = re.compile(r"(^|; |<br\s*/?>)([^\W\d_]+(?:[ -][^\W\d_]+)?):\s+(\S)")
_HIGHLIGHT_LABEL = re.compile(
    r"(^|; |<br\s*/?>)("
    + "|".join(re.escape(label) for label in sorted({s for labels in _SHORT_LABELS.values() for s in labels.values()}))
    + r")(?=\s)"
)


def mark_highlight_labels(definition: str) -> str:
    return _HIGHLIGHT_LABEL.sub(r'\1<b class="hl-pos">\2</b>', definition)


def highlight_definition(value: str, language: SupportedLanguage) -> str:
    """Format recognized sense prefixes without changing stored evidence or markup."""
    def replace(match: re.Match[str]) -> str:
        separator, label, first = match.groups()
        category = canonical_part_of_speech_label(label) or _LOCAL_NAMES.get(label.casefold())
        initial = "İ" if language is SupportedLanguage.TR and first == "i" else first.upper()
        if label.casefold() == "term":
            # This fallback means the source did not supply a grammatical class.
            return separator + initial
        if category is None:
            return match.group()
        short = _SHORT_LABELS[language.value][category]
        return f"{separator}{short} {initial}"

    return _PREFIX.sub(replace, value)
