"""
Configuration, tag filtering rules, frequency reference thresholds, and
source-language self-describing label catalogs for Open Lexicon Builder.
"""

from typing import Any, Dict, List, Optional, Set, Tuple

SCHEMA_VERSION = 1

# Supported languages and their upstream Kaikki.org + Tatoeba download URLs.
# Optional per-language processing flags tailor tokenization, orthographic
# normalization, reading extraction, and non-lemma filtering to each language.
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
    "fr": {
        "name": "French",
        "native_name": "Français",
        "kaikki_url": "https://kaikki.org/dictionary/French/kaikki.org-dictionary-French.jsonl.gz",
        "kaikki_filename": "kaikki.org-dictionary-French.jsonl.gz",
        "tatoeba_url": "https://downloads.tatoeba.org/exports/per_language/fra/fra_sentences_detailed.tsv.bz2",
        "tatoeba_filename": "fra_sentences_detailed.tsv.bz2",
    },
    "it": {
        "name": "Italian",
        "native_name": "Italiano",
        "kaikki_url": "https://kaikki.org/dictionary/Italian/kaikki.org-dictionary-Italian.jsonl.gz",
        "kaikki_filename": "kaikki.org-dictionary-Italian.jsonl.gz",
        "tatoeba_url": "https://downloads.tatoeba.org/exports/per_language/ita/ita_sentences_detailed.tsv.bz2",
        "tatoeba_filename": "ita_sentences_detailed.tsv.bz2",
        # Strip Wiktionary pronunciation-guide stress accents from inflected forms
        # (e.g. parlàre -> parlare, pàrlo -> parlo) while preserving final accents.
        "strip_editorial_accents": True,
        # Exclude clitic-attached verb compound stubs (e.g. parlarmi, dallo) from lemmas.
        "skip_compound_of_only": True,
        # Skip malformed poetic/apocopic truncation sub-tables in conjugation blocks.
        "skip_inflection_templates": ("m",),
    },
    "ja": {
        "name": "Japanese",
        "native_name": "日本語",
        "kaikki_url": "https://kaikki.org/dictionary/Japanese/kaikki.org-dictionary-Japanese.jsonl.gz",
        "kaikki_filename": "kaikki.org-dictionary-Japanese.jsonl.gz",
        "tatoeba_url": "https://downloads.tatoeba.org/exports/per_language/jpn/jpn_sentences_detailed.tsv.bz2",
        "tatoeba_filename": "jpn_sentences_detailed.tsv.bz2",
        # Non-whitespace-delimited script: tokenize Tatoeba sentences via wordfreq (MeCab).
        "use_wordfreq_tokenize": True,
        # Skip pure soft-redirects and standalone rōmaji transcription stub entries.
        "skip_pos": ("soft-redirect", "romanization"),
        # Skip classical Japanese (bungo) and extended/malformed conjugation sub-tables.
        "skip_inflection_templates": ("ja-conj-bungo", "ja-conj-ex"),
        # Extract kana reading (from canonical ruby or sounds) and primary romanization.
        "extract_reading": "ja_kana",
    },
    "pt": {
        "name": "Portuguese",
        "native_name": "Português",
        "kaikki_url": "https://kaikki.org/dictionary/Portuguese/kaikki.org-dictionary-Portuguese.jsonl.gz",
        "kaikki_filename": "kaikki.org-dictionary-Portuguese.jsonl.gz",
        "tatoeba_url": "https://downloads.tatoeba.org/exports/per_language/por/por_sentences_detailed.tsv.bz2",
        "tatoeba_filename": "por_sentences_detailed.tsv.bz2",
    },
    "zh": {
        "name": "Chinese",
        "native_name": "中文",
        "kaikki_url": "https://kaikki.org/dictionary/Chinese/kaikki.org-dictionary-Chinese.jsonl.gz",
        "kaikki_filename": "kaikki.org-dictionary-Chinese.jsonl.gz",
        "tatoeba_url": "https://downloads.tatoeba.org/exports/per_language/cmn/cmn_sentences_detailed.tsv.bz2",
        "tatoeba_filename": "cmn_sentences_detailed.tsv.bz2",
        # Non-whitespace-delimited script: tokenize Tatoeba sentences via wordfreq (jieba).
        "use_wordfreq_tokenize": True,
        # Exclude simplified->traditional soft-redirect stubs from lemmas (resolved into form_lookup).
        "skip_pos": ("soft-redirect",),
        # Extract Standard Mandarin Pinyin reading from sounds[].
        "extract_reading": "zh_pinyin",
        # Exclude entries whose glossed senses belong exclusively to non-Mandarin varieties.
        "exclude_non_mandarin_only": True,
        # wordfreq internally maps Traditional/Simplified to the same frequency bucket;
        # summing across script variants would double-count probabilities.
        "sum_form_zipf": False,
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
    # Archaic, dialectal, literary, humorous, affective, or non-canonical variants
    "archaic",
    "obsolete",
    "dated",
    "rare",
    "uncommon",
    "historical",
    "dialectal",
    "regional",
    "nonstandard",
    "proscribed",
    "misspelling",
    "misconstruction",
    "humorous",
    "colloquial",
    "literary",
    "poetic",
    "pronunciation-spelling",
    "alternative",
    "Internet",
    "slang",
    "vulgar",
    "diminutive",
    "augmentative",
    "pejorative",
    "endearing",
    "derogatory",
    "predicative",
    "apocopic",
    "contraction",
    "short-form",
    # Language-specific non-standard or historical orthography variants
    "imperfect-se",                     # Duplicate Spanish -se subjunctive variant
    "Traditional",                      # Italian traditional accent/spelling variants
    "Second-Round-Simplified-Chinese",  # Obsolete 1977 PRC draft characters
    "kyūjitai",                         # Pre-1946 Japanese kanji forms
    "ateji",                            # Phonetic kanji spellings
}

EXCLUDED_FORM_PREFIXES: Tuple[str, ...] = ("dummy-", "error-")

# Bare articles guarded against malformed Wiktionary article-split noun rows
BARE_ARTICLES: frozenset[str] = frozenset(
    {
        # German
        "der", "die", "das", "den", "dem", "des",
        "ein", "eine", "einen", "einem", "einer", "eines",
        # English
        "the",
        # Spanish
        "el", "la", "los", "las", "un", "una", "unos", "unas",
        # Portuguese
        "o", "a", "os", "as", "um", "uma", "uns", "umas",
        # French
        "le", "les", "une", "des", "du", "au", "aux", "l'",
        # Italian
        "il", "lo", "i", "gli", "uno", "un'",
    }
)

# Italian monosyllables that Wiktionary marks with an editorial stress accent
# even though standard Italian orthography writes them unaccented.
ITALIAN_UNACCENTED_MONOSYLLABLES: Dict[str, str] = {
    "dò": "do",
    "fà": "fa",
    "fù": "fu",
    "hà": "ha",
    "hò": "ho",
    "sà": "sa",
    "sò": "so",
    "stà": "sta",
    "stò": "sto",
    "và": "va",
}

# Japanese classical bound-stem / bungo tags pruned from verb and adjective forms
JA_EXCLUDED_STEM_TAGS: Set[str] = {
    "imperfective",
    "terminative",
    "attributive",
    "irrealis",
    "realis",
    "contrastive",
    "perfect",
}

# Non-Mandarin Sinitic variety tags used to filter Chinese dialect-only entries
# and penalize non-Mandarin senses when selecting the primary gloss.
ZH_NON_MANDARIN_TAGS: Set[str] = {
    "Cantonese",
    "Hokkien",
    "Hakka",
    "Min-Nan",
    "Min",
    "Wu",
    "Teochew",
    "Min-Dong",
    "Min-Bei",
    "Xiang",
    "Gan",
    "Jin",
    "Puxian-Min",
    "Taishanese",
    "Shanghainese",
    "Taiwanese-Hokkien",
    "Zhangzhou-Hokkien",
    "Quanzhou",
    "Xiamen",
    "Hong-Kong",
    "Macau",
    "Leizhou",
    "Hainanese",
    "Sichuanese",
    "Dungan",
    "Literary-Chinese",
    "Classical-Chinese",
}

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
    "humble",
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
    "figuratively",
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
    "fr": {
        ("gender", "m"): (1, "Masculin", "le"),
        ("gender", "f"): (2, "Féminin", "la"),
        ("pos", "noun"): (1, "Nom", None),
        ("pos", "verb"): (2, "Verbe", None),
        ("pos", "adj"): (3, "Adjectif", None),
        ("pos", "adv"): (4, "Adverbe", None),
        ("pos", "prep"): (5, "Préposition", None),
        ("pos", "pron"): (6, "Pronom", None),
        ("pos", "conj"): (7, "Conjonction", None),
        ("pos", "intj"): (8, "Interjection", None),
        ("pos", "name"): (9, "Nom propre", None),
        ("pos", "num"): (10, "Numéral", None),
        ("pos", "det"): (11, "Déterminant", None),
        ("pos", "article"): (12, "Article", None),
        ("pos", "phrase"): (13, "Locution", None),
        ("pos", "proverb"): (14, "Proverbe", None),
        ("pos", "prep_phrase"): (15, "Locution prépositive", None),
        ("pos", "prefix"): (16, "Préfixe", None),
        ("pos", "suffix"): (17, "Suffixe", None),
        ("pos", "character"): (18, "Caractère", None),
        ("pos", "contraction"): (19, "Contraction", None),
        ("pos", "interfix"): (20, "Interfixe", None),
        ("pos", "particle"): (21, "Particule", None),
        ("pos", "postp"): (22, "Postposition", None),
        ("pos", "punct"): (23, "Ponctuation", None),
        ("pos", "symbol"): (24, "Symbole", None),
        ("group", "non_finite"): (10, "Modes impersonnels", None),
        ("group", "pres_ind"): (20, "Présent", None),
        ("group", "impf_ind"): (30, "Imparfait", None),
        ("group", "past_ind"): (40, "Passé simple", None),
        ("group", "fut_ind"): (50, "Futur simple", None),
        ("group", "cond"): (60, "Conditionnel présent", None),
        ("group", "subj_pres"): (70, "Subjonctif présent", None),
        ("group", "subj_impf"): (80, "Subjonctif imparfait", None),
        ("group", "imp"): (90, "Impératif", None),
        ("group", "adj_forms"): (10, "Accord", None),
        ("group", "sg"): (10, "Singulier", None),
        ("group", "pl"): (20, "Pluriel", None),
        ("slot", "inf"): (1, "Infinitif", None),
        ("slot", "part_pres"): (2, "Participe présent", None),
        ("slot", "part_past"): (3, "Participe passé", None),
        ("slot", "ger"): (4, "Gérondif", None),
        ("slot", "1s"): (1, "1re pers. sg.", "je"),
        ("slot", "2s"): (2, "2e pers. sg.", "tu"),
        ("slot", "3s"): (3, "3e pers. sg.", "il/elle/on"),
        ("slot", "1p"): (4, "1re pers. pl.", "nous"),
        ("slot", "2p"): (5, "2e pers. pl.", "vous"),
        ("slot", "3p"): (6, "3e pers. pl.", "ils/elles"),
        ("slot", "nom"): (1, "Nominatif", None),
        ("slot", "gen"): (2, "Génitif", None),
        ("slot", "dat"): (3, "Datif", None),
        ("slot", "acc"): (4, "Accusatif", None),
        ("slot", "f"): (1, "Féminin", None),
        ("slot", "mp"): (2, "Masc. pl.", None),
        ("slot", "fp"): (3, "Fém. pl.", None),
        ("slot", "pl"): (4, "Pluriel", None),
        ("slot", "m_prevocalic"): (5, "Masc. devant voyelle", None),
        ("slot", "base"): (1, "Base", None),
    },
    "it": {
        ("gender", "m"): (1, "Maschile", "il"),
        ("gender", "f"): (2, "Femminile", "la"),
        ("pos", "noun"): (1, "Sostantivo", None),
        ("pos", "verb"): (2, "Verbo", None),
        ("pos", "adj"): (3, "Aggettivo", None),
        ("pos", "adv"): (4, "Avverbio", None),
        ("pos", "prep"): (5, "Preposizione", None),
        ("pos", "pron"): (6, "Pronome", None),
        ("pos", "conj"): (7, "Congiunzione", None),
        ("pos", "intj"): (8, "Interiezione", None),
        ("pos", "name"): (9, "Nome proprio", None),
        ("pos", "num"): (10, "Numerale", None),
        ("pos", "det"): (11, "Determinante", None),
        ("pos", "article"): (12, "Articolo", None),
        ("pos", "phrase"): (13, "Locuzione", None),
        ("pos", "proverb"): (14, "Proverbio", None),
        ("pos", "prep_phrase"): (15, "Locuzione preposizionale", None),
        ("pos", "prefix"): (16, "Prefisso", None),
        ("pos", "suffix"): (17, "Suffisso", None),
        ("pos", "character"): (18, "Carattere", None),
        ("pos", "contraction"): (19, "Contrazione", None),
        ("pos", "particle"): (20, "Particella", None),
        ("pos", "punct"): (21, "Punteggiatura", None),
        ("pos", "symbol"): (22, "Simbolo", None),
        ("group", "non_finite"): (10, "Modi indefiniti", None),
        ("group", "pres_ind"): (20, "Presente", None),
        ("group", "impf_ind"): (30, "Imperfetto", None),
        ("group", "past_ind"): (40, "Passato remoto", None),
        ("group", "fut_ind"): (50, "Futuro semplice", None),
        ("group", "cond"): (60, "Condizionale presente", None),
        ("group", "subj_pres"): (70, "Congiuntivo presente", None),
        ("group", "subj_impf"): (80, "Congiuntivo imperfetto", None),
        ("group", "imp"): (90, "Imperativo", None),
        ("group", "imp_neg"): (100, "Imperativo negativo", None),
        ("group", "adj_forms"): (10, "Accordo", None),
        ("slot", "inf"): (1, "Infinito", None),
        ("slot", "ger"): (2, "Gerundio", None),
        ("slot", "part_pres"): (3, "Participio presente", None),
        ("slot", "part_past"): (4, "Participio passato", None),
        ("slot", "1s"): (1, "1ª pers. sg.", "io"),
        ("slot", "2s"): (2, "2ª pers. sg.", "tu"),
        ("slot", "3s"): (3, "3ª pers. sg.", "lui/lei"),
        ("slot", "1p"): (4, "1ª pers. pl.", "noi"),
        ("slot", "2p"): (5, "2ª pers. pl.", "voi"),
        ("slot", "3p"): (6, "3ª pers. pl.", "loro"),
        ("slot", "f"): (1, "Femminile", None),
        ("slot", "mp"): (2, "Masc. pl.", None),
        ("slot", "fp"): (3, "Fem. pl.", None),
        ("slot", "pl"): (4, "Plurale", None),
        ("slot", "base"): (1, "Base", None),
    },
    "ja": {
        ("pos", "noun"): (1, "名詞", None),
        ("pos", "verb"): (2, "動詞", None),
        ("pos", "adj"): (3, "形容詞", None),
        ("pos", "adv"): (4, "副詞", None),
        ("pos", "pron"): (5, "代名詞", None),
        ("pos", "conj"): (6, "接続詞", None),
        ("pos", "intj"): (7, "感動詞", None),
        ("pos", "name"): (8, "固有名詞", None),
        ("pos", "num"): (9, "数詞", None),
        ("pos", "particle"): (10, "助詞", None),
        ("pos", "postp"): (11, "助詞", None),
        ("pos", "counter"): (12, "助数詞", None),
        ("pos", "det"): (13, "連体詞", None),
        ("pos", "phrase"): (14, "成句", None),
        ("pos", "proverb"): (15, "ことわざ", None),
        ("pos", "character"): (16, "漢字", None),
        ("pos", "prefix"): (17, "接頭辞", None),
        ("pos", "suffix"): (18, "接尾辞", None),
        ("pos", "affix"): (19, "接辞", None),
        ("pos", "syllable"): (20, "音節", None),
        ("pos", "adnominal"): (21, "連体詞", None),
        ("pos", "combining_form"): (22, "結合形", None),
        ("pos", "infix"): (23, "接中辞", None),
        ("pos", "punct"): (24, "約物", None),
        ("pos", "symbol"): (25, "記号", None),
        ("group", "ja_basic"): (10, "基本活用", None),
        ("group", "ja_voice"): (20, "態・法", None),
        ("group", "ja_plain"): (10, "普通形", None),
        ("group", "ja_polite"): (20, "丁寧形", None),
        ("group", "ja_adj_other"): (30, "その他活用", None),
        ("slot", "polite"): (1, "丁寧形", "〜ます"),
        ("slot", "past"): (2, "過去形", "〜た"),
        ("slot", "negative"): (3, "否定形", "〜ない"),
        ("slot", "te"): (4, "て形", "〜て"),
        ("slot", "stem"): (5, "連用形", None),
        ("slot", "neg_cont"): (6, "否定連用", "〜ず"),
        ("slot", "potential"): (1, "可能形", None),
        ("slot", "passive"): (2, "受身形", None),
        ("slot", "causative"): (3, "使役形", None),
        ("slot", "volitional"): (4, "意向形", None),
        ("slot", "conditional"): (5, "仮定形", "〜ば"),
        ("slot", "imperative"): (6, "命令形", None),
        ("slot", "pres"): (1, "現在", None),
        ("slot", "neg"): (2, "否定", None),
        ("slot", "neg_past"): (3, "過去否定", None),
        ("slot", "cond"): (1, "条件（ば）", None),
        ("slot", "cond_past"): (2, "条件（たら）", None),
        ("slot", "adv"): (3, "副詞形", None),
        ("slot", "adnom"): (4, "連体形", None),
        ("slot", "vol"): (5, "推量", None),
        ("slot", "noun"): (6, "名詞化", "〜さ"),
        ("slot", "base"): (1, "基本形", None),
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
    "zh": {
        ("pos", "noun"): (1, "名词", None),
        ("pos", "verb"): (2, "动词", None),
        ("pos", "adj"): (3, "形容词", None),
        ("pos", "adv"): (4, "副词", None),
        ("pos", "prep"): (5, "介词", None),
        ("pos", "pron"): (6, "代词", None),
        ("pos", "conj"): (7, "连词", None),
        ("pos", "intj"): (8, "感叹词", None),
        ("pos", "name"): (9, "专有名词", None),
        ("pos", "num"): (10, "数词", None),
        ("pos", "classifier"): (11, "量词", None),
        ("pos", "particle"): (12, "助词", None),
        ("pos", "det"): (13, "限定词", None),
        ("pos", "postp"): (14, "后置词", None),
        ("pos", "circumpos"): (15, "框式介词", None),
        ("pos", "phrase"): (16, "短语", None),
        ("pos", "idiom"): (17, "成语", None),
        ("pos", "proverb"): (18, "谚语", None),
        ("pos", "character"): (19, "汉字", None),
        ("pos", "prefix"): (20, "前缀", None),
        ("pos", "suffix"): (21, "后缀", None),
        ("pos", "affix"): (22, "词缀", None),
        ("pos", "punct"): (23, "标点", None),
        ("pos", "symbol"): (24, "符号", None),
    },
}
