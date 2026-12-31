"""
Configuration, tag filtering rules, frequency reference thresholds, and
source-language self-describing label catalogs for Open Lexicon Builder.
"""

from typing import Any, Dict, List, Optional, Set, Tuple

SCHEMA_VERSION = 1

# Supported languages and their upstream Kaikki.org + Tatoeba download URLs.
# Adding a new language only requires appending an entry here and adding its
# source-language labels to LABEL_CATALOG below.
LANGUAGES: Dict[str, Dict[str, Any]] = {
    "de": {
        "name": "German",
        "native_name": "Deutsch",
        "kaikki_url": "https://kaikki.org/dictionary/German/kaikki.org-dictionary-German.jsonl.gz",
        "kaikki_filename": "kaikki.org-dictionary-German.jsonl.gz",
        "tatoeba_url": "https://downloads.tatoeba.org/exports/per_language/deu/deu_sentences_detailed.tsv.bz2",
        "tatoeba_filename": "deu_sentences_detailed.tsv.bz2",
    },
    "en": {
        "name": "English",
        "native_name": "English",
        "kaikki_url": "https://kaikki.org/dictionary/English/kaikki.org-dictionary-English.jsonl.gz",
        "kaikki_filename": "kaikki.org-dictionary-English.jsonl.gz",
        "tatoeba_url": "https://downloads.tatoeba.org/exports/per_language/eng/eng_sentences_detailed.tsv.bz2",
        "tatoeba_filename": "eng_sentences_detailed.tsv.bz2",
    },
    "es": {
        "name": "Spanish",
        "native_name": "Español",
        "kaikki_url": "https://kaikki.org/dictionary/Spanish/kaikki.org-dictionary-Spanish.jsonl.gz",
        "kaikki_filename": "kaikki.org-dictionary-Spanish.jsonl.gz",
        "tatoeba_url": "https://downloads.tatoeba.org/exports/per_language/spa/spa_sentences_detailed.tsv.bz2",
        "tatoeba_filename": "spa_sentences_detailed.tsv.bz2",
    },
    "pt": {
        "name": "Portuguese",
        "native_name": "Português",
        "kaikki_url": "https://kaikki.org/dictionary/Portuguese/kaikki.org-dictionary-Portuguese.jsonl.gz",
        "kaikki_filename": "kaikki.org-dictionary-Portuguese.jsonl.gz",
        "tatoeba_url": "https://downloads.tatoeba.org/exports/per_language/por/por_sentences_detailed.tsv.bz2",
        "tatoeba_filename": "por_sentences_detailed.tsv.bz2",
    },
}

# Universal noise, template, compound, and non-canonical tags excluded from `forms[]`
# (derived from upstream tatuylonen/wiktextract `src/wiktextract/tags.py`).
EXCLUDED_FORM_TAGS: Set[str] = {
    # Wiktionary template, meta, and CJK lookup code rows
    "table-tags",
    "inflection-template",
    "class",
    "auxiliary",
    "Wiktionary-specific",
    "conjugation-type",
    "declension-pattern-of",
    "accent-paradigm",
    "cangjie-input",
    "four-corner",
    "radical",
    "radical+strokes",
    # Analytic multi-word, article-expanded, and enclitic clitic combinations
    "multiword-construction",
    "includes-article",
    "combined-form",
    # Archaic, dialectal, humorous, diminutive, or non-canonical variants
    "archaic",
    "obsolete",
    "dated",
    "rare",
    "historical",
    "dialectal",
    "regional",
    "nonstandard",
    "humorous",
    "colloquial",
    "pronunciation-spelling",
    "alternative",
    "Internet",
    "slang",
    "vulgar",
    "diminutive",
    "predicative",
    "apocopic",
    # Duplicate Spanish -se subjunctive variant (keeps standard -ra imperfect subjunctive)
    "imperfect-se",
}

EXCLUDED_FORM_PREFIXES: Tuple[str, ...] = ("dummy-", "error-")

# Adjective declension-grid tags pruned to prevent 170+ form explosions in inflected languages
ADJ_EXCLUDED_GRID_TAGS: Set[str] = {
    "weak",
    "mixed",
    "without-article",
    "definite",
    "indefinite",
}
CASE_GENDER_NUMBER_TAGS: Set[str] = {
    "nominative",
    "genitive",
    "dative",
    "accusative",
    "masculine",
    "feminine",
    "neuter",
    "singular",
    "plural",
}

# Tags extracted cleanly from `sense.tags`
REGISTER_TAGS: Set[str] = {
    "formal",
    "informal",
    "colloquial",
    "slang",
    "vulgar",
    "offensive",
    "derogatory",
    "polite",
    "honorific",
    "literary",
    "poetic",
    "humorous",
    "archaic",
    "obsolete",
    "dated",
    "rare",
    "jargon",
    "familiar",
}

GENDER_TAG_MAP: Dict[str, str] = {
    "masculine": "m",
    "feminine": "f",
    "neuter": "n",
    "common-gender": "c",
}

# Paradigm/inflection class markers stripped from `sense.tags`
SENSE_TAG_STRIP: Set[str] = {
    "strong",
    "weak",
    "mixed",
    "class-1",
    "class-2",
    "class-3",
    "class-4",
    "class-5",
    "class-6",
    "class-7",
    "regular",
    "irregular",
}

# Sense quality scoring penalties (strongly prefers primary index 0 when clean)
HEAVY_PENALTY_SENSE_TAGS: Set[str] = {
    "archaic",
    "obsolete",
    "historical",
    "dated",
    "rare",
}
MODERATE_PENALTY_SENSE_TAGS: Set[str] = {
    "dialectal",
    "regional",
    "slang",
    "vulgar",
    "offensive",
    "colloquial",
    "figurative",
    "humorous",
    "jocular",
    "nonstandard",
}
META_GLOSS_PREFIXES: Tuple[str, ...] = (
    "alternative spelling of",
    "alternative form of",
    "eye dialect of",
    "misspelling of",
    "obsolete spelling of",
    "archaic spelling of",
    "dated form of",
    "clipping of",
    "ellipsis of",
)

# Wikimedia internal maintenance category substrings to always drop
CATEGORY_BLOCKLIST_SUBSTRINGS: Tuple[str, ...] = (
    "incorrect language header",
    "pages with",
    "entries with",
    "requests for",
    "terms with",
    "terms derived",
    "terms borrowed",
    "terms inherited",
    "lemmas",
    "non-lemma",
    "links with",
    "redlinks",
    "rhymes",
)

# Output caps per entry
MAX_RELATED_WORDS = 5
MAX_EXAMPLES = 3
MAX_SYNONYMS = 5
MAX_ANTONYMS = 5

# ---------------------------------------------------------------------------
# Reference Zipf Frequency Bands (CEFR-aligned reference thresholds)
#
# Zipf scale = log10(occurrences per 1,000,000,000 words) computed by summing
# linear wordfreq probabilities across {lemma} U {canonical inflected forms}:
#   8.0  -> ~1 in 10 words        (high-frequency function words)
#   6.0  -> ~1 in 1,000 words     (core A1)
#   5.0  -> ~1 in 10,000 words    (A1 - A2)
#   4.0  -> ~1 in 100,000 words   (B1 - B2)
#   3.0  -> ~1 in 1,000,000 words (C1)
#   <2.6 -> rare / specialist     (C2)
#   0.0  -> not present in wordfreq corpus (unranked)
#
# Downstream consumers can map the stored `zipf` column into discrete bands:
#   A1: zipf >= 5.1   (~top 1,000 lemmas)
#   A2: zipf >= 4.5   (~top 1,000 - 2,500)
#   B1: zipf >= 3.9   (~top 2,500 - 5,500)
#   B2: zipf >= 3.3   (~top 5,500 - 12,000)
#   C1: zipf >= 2.6   (~top 12,000 - 25,000)
#   C2: 0.0 < zipf < 2.6 (>25,000)
# ---------------------------------------------------------------------------
CEFR_ZIPF_THRESHOLDS: List[Tuple[str, float]] = [
    ("A1", 5.1),
    ("A2", 4.5),
    ("B1", 3.9),
    ("B2", 3.3),
    ("C1", 2.6),
    ("C2", 0.01),
]

CEFR_ORDER: List[str] = ["A1", "A2", "B1", "B2", "C1", "C2", "Unranked"]


def zipf_to_cefr(zipf: float) -> str:
    """Maps a summed-lemma Zipf score to its reference CEFR frequency band."""
    if zipf <= 0.0:
        return "Unranked"
    for level, min_zipf in CEFR_ZIPF_THRESHOLDS:
        if zipf >= min_zipf:
            return level
    return "C2"

# Source-language self-describing display labels per language pack:
# (scope, key) -> (sort_order, label, native_cue)
# Only rows referenced by entries in the built database are written to `labels`.
LABEL_CATALOG: Dict[str, Dict[Tuple[str, str], Tuple[int, str, Optional[str]]]] = {
    "de": {
        ("gender", "m"): (1, "Maskulin", "der"),
        ("gender", "f"): (2, "Feminin", "die"),
        ("gender", "n"): (3, "Neutrum", "das"),
        ("pos", "noun"): (1, "Nomen", None),
        ("pos", "verb"): (2, "Verb", None),
        ("pos", "adj"): (3, "Adjektiv", None),
        ("pos", "adv"): (4, "Adverb", None),
        ("pos", "prep"): (5, "Präposition", None),
        ("pos", "pron"): (6, "Pronomen", None),
        ("pos", "conj"): (7, "Konjunktion", None),
        ("pos", "intj"): (8, "Interjektion", None),
        ("pos", "name"): (9, "Eigenname", None),
        ("pos", "num"): (10, "Numerale", None),
        ("pos", "article"): (11, "Artikel", None),
        ("pos", "particle"): (12, "Partikel", None),
        ("pos", "phrase"): (13, "Redewendung", None),
        ("group", "non_finite"): (10, "Grundformen", None),
        ("group", "pres_ind"): (20, "Präsens", None),
        ("group", "past_ind"): (30, "Präteritum", None),
        ("group", "imp"): (40, "Imperativ", None),
        ("group", "subj_1"): (50, "Konjunktiv I", None),
        ("group", "subj_2"): (60, "Konjunktiv II", None),
        ("group", "sg"): (10, "Singular", None),
        ("group", "pl"): (20, "Plural", None),
        ("slot", "inf"): (1, "Infinitiv", None),
        ("slot", "part_pres"): (2, "Partizip I", None),
        ("slot", "part_past"): (3, "Partizip II", None),
        ("slot", "1s"): (1, "1. Pers. Sg.", "ich"),
        ("slot", "2s"): (2, "2. Pers. Sg.", "du"),
        ("slot", "3s"): (3, "3. Pers. Sg.", "er/sie/es"),
        ("slot", "1p"): (4, "1. Pers. Pl.", "wir"),
        ("slot", "2p"): (5, "2. Pers. Pl.", "ihr"),
        ("slot", "3p"): (6, "3. Pers. Pl.", "sie/Sie"),
        ("slot", "nom"): (1, "Nominativ", None),
        ("slot", "gen"): (2, "Genitiv", None),
        ("slot", "dat"): (3, "Dativ", None),
        ("slot", "acc"): (4, "Akkusativ", None),
        ("slot", "base"): (1, "Grundform", None),
    },
    "en": {
        ("pos", "noun"): (1, "Noun", None),
        ("pos", "verb"): (2, "Verb", None),
        ("pos", "adj"): (3, "Adjective", None),
        ("pos", "adv"): (4, "Adverb", None),
        ("pos", "prep"): (5, "Preposition", None),
        ("pos", "pron"): (6, "Pronoun", None),
        ("pos", "conj"): (7, "Conjunction", None),
        ("pos", "intj"): (8, "Interjection", None),
        ("pos", "name"): (9, "Proper Noun", None),
        ("pos", "num"): (10, "Numeral", None),
        ("pos", "det"): (11, "Determiner", None),
        ("pos", "particle"): (12, "Particle", None),
        ("pos", "phrase"): (13, "Phrase", None),
        ("group", "non_finite"): (10, "Base Forms", None),
        ("group", "pres_ind"): (20, "Present", None),
        ("group", "past_ind"): (30, "Simple Past", None),
        ("group", "imp"): (40, "Imperative", None),
        ("group", "subj_pres"): (50, "Subjunctive", None),
        ("slot", "inf"): (1, "Infinitive", None),
        ("slot", "part_pres"): (2, "Present Participle", None),
        ("slot", "part_past"): (3, "Past Participle", None),
        ("slot", "1s"): (1, "1st sg", "I"),
        ("slot", "2s"): (2, "2nd sg", "you"),
        ("slot", "3s"): (3, "3rd sg", "he/she/it"),
        ("slot", "1p"): (4, "1st pl", "we"),
        ("slot", "2p"): (5, "2nd pl", "you"),
        ("slot", "3p"): (6, "3rd pl", "they"),
        ("slot", "base"): (1, "Base", None),
    },
    "es": {
        ("gender", "m"): (1, "Masculino", "el"),
        ("gender", "f"): (2, "Femenino", "la"),
        ("pos", "noun"): (1, "Sustantivo", None),
        ("pos", "verb"): (2, "Verbo", None),
        ("pos", "adj"): (3, "Adjetivo", None),
        ("pos", "adv"): (4, "Adverbio", None),
        ("pos", "prep"): (5, "Preposición", None),
        ("pos", "pron"): (6, "Pronombre", None),
        ("pos", "conj"): (7, "Conjunción", None),
        ("pos", "intj"): (8, "Interjección", None),
        ("pos", "name"): (9, "Nombre propio", None),
        ("pos", "num"): (10, "Numeral", None),
        ("pos", "det"): (11, "Determinante", None),
        ("pos", "phrase"): (12, "Frase", None),
        ("group", "non_finite"): (10, "Formas no personales", None),
        ("group", "pres_ind"): (20, "Presente", None),
        ("group", "pret_ind"): (30, "Pretérito indefinido", None),
        ("group", "impf_ind"): (40, "Pretérito imperfecto", None),
        ("group", "fut_ind"): (50, "Futuro", None),
        ("group", "cond"): (60, "Condicional", None),
        ("group", "subj_pres"): (70, "Presente de subjuntivo", None),
        ("group", "subj_impf"): (80, "Imperfecto de subjuntivo", None),
        ("group", "subj_fut"): (90, "Futuro de subjuntivo", None),
        ("group", "imp"): (100, "Imperativo", None),
        ("group", "imp_neg"): (110, "Imperativo negativo", None),
        ("group", "adj_forms"): (10, "Concordancia", None),
        ("slot", "inf"): (1, "Infinitivo", None),
        ("slot", "ger"): (2, "Gerundio", None),
        ("slot", "part_past"): (3, "Participio", None),
        ("slot", "1s"): (1, "1.ª sg.", "yo"),
        ("slot", "2s"): (2, "2.ª sg.", "tú"),
        ("slot", "2s_vos"): (3, "2.ª sg. (vos)", "vos"),
        ("slot", "3s"): (4, "3.ª sg.", "él/ella/Ud."),
        ("slot", "1p"): (5, "1.ª pl.", "nosotros"),
        ("slot", "2p"): (6, "2.ª pl.", "vosotros"),
        ("slot", "3p"): (7, "3.ª pl.", "ellos/Uds."),
        ("slot", "f"): (1, "Femenino", None),
        ("slot", "mp"): (2, "Masc. pl.", None),
        ("slot", "fp"): (3, "Fem. pl.", None),
        ("slot", "pl"): (4, "Plural", None),
        ("slot", "base"): (1, "Base", None),
    },
    "pt": {
        ("gender", "m"): (1, "Masculino", "o"),
        ("gender", "f"): (2, "Feminino", "a"),
        ("pos", "noun"): (1, "Substantivo", None),
        ("pos", "verb"): (2, "Verbo", None),
        ("pos", "adj"): (3, "Adjetivo", None),
        ("pos", "adv"): (4, "Advérbio", None),
        ("pos", "prep"): (5, "Preposição", None),
        ("pos", "pron"): (6, "Pronome", None),
        ("pos", "conj"): (7, "Conjunção", None),
        ("pos", "intj"): (8, "Interjeição", None),
        ("pos", "name"): (9, "Nome próprio", None),
        ("pos", "num"): (10, "Numeral", None),
        ("pos", "det"): (11, "Determinante", None),
        ("pos", "phrase"): (12, "Expressão", None),
        ("group", "non_finite"): (10, "Formas nominais", None),
        ("group", "inf_pers"): (15, "Infinitivo pessoal", None),
        ("group", "pres_ind"): (20, "Presente", None),
        ("group", "pret_ind"): (30, "Pretérito perfeito", None),
        ("group", "impf_ind"): (40, "Pretérito imperfeito", None),
        ("group", "plup_ind"): (45, "Mais-que-perfeito", None),
        ("group", "fut_ind"): (50, "Futuro do presente", None),
        ("group", "cond"): (60, "Futuro do pretérito", None),
        ("group", "subj_pres"): (70, "Presente do subjuntivo", None),
        ("group", "subj_impf"): (80, "Imperfeito do subjuntivo", None),
        ("group", "subj_fut"): (90, "Futuro do subjuntivo", None),
        ("group", "imp"): (100, "Imperativo", None),
        ("group", "imp_neg"): (110, "Imperativo negativo", None),
        ("group", "adj_forms"): (10, "Concordância", None),
        ("slot", "inf"): (1, "Infinitivo", None),
        ("slot", "ger"): (2, "Gerúndio", None),
        ("slot", "part_past"): (3, "Particípio", None),
        ("slot", "1s"): (1, "1.ª sg.", "eu"),
        ("slot", "2s"): (2, "2.ª sg.", "tu"),
        ("slot", "3s"): (3, "3.ª sg.", "ele/ela/você"),
        ("slot", "1p"): (4, "1.ª pl.", "nós"),
        ("slot", "2p"): (5, "2.ª pl.", "vós"),
        ("slot", "3p"): (6, "3.ª pl.", "eles/vocês"),
        ("slot", "f"): (1, "Feminino", None),
        ("slot", "mp"): (2, "Masc. pl.", None),
        ("slot", "fp"): (3, "Fem. pl.", None),
        ("slot", "pl"): (4, "Plural", None),
        ("slot", "base"): (1, "Base", None),
    },
}
