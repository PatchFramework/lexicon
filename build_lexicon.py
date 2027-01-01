#!/usr/bin/env python3
"""
Open Lexicon Builder

Downloads, cleans, restructures, and enriches Kaikki.org (Wiktionary) JSONL dumps
with Tatoeba example sentences and wordfreq Zipf frequency scores into compact,
self-describing, read-only SQLite databases (`lexicon_<lang>.sqlite.gz`).

Outputs per language:
  - lexicon_<lang>.sqlite.gz (or .sqlite.zip)
  - ATTRIBUTION_<lang>.md (exact source & Tatoeba contributor attributions)
  - manifest.json (merged release index with SHA-256 checksums and sizes)
  - reports/build_report_v<version>.md (automated Markdown statistics & data quality report)

Code license: MIT (see LICENSE-CODE)
Generated data license: CC BY-SA 4.0 (see LICENSE-DATA)
"""

from __future__ import annotations

import argparse
import bz2
import datetime as dt
import gzip
import hashlib
import json
import math
import re
import shutil
import sqlite3
import unicodedata
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import requests
from tqdm import tqdm
from wordfreq import available_languages, tokenize as wf_tokenize, word_frequency, zipf_frequency

from lexicon_config import (
    ADJ_EXCLUDED_GRID_TAGS,
    BARE_ARTICLES,
    CASE_GENDER_NUMBER_TAGS,
    CATEGORY_BLOCKLIST_SUBSTRINGS,
    EXCLUDED_FORM_PREFIXES,
    EXCLUDED_FORM_TAGS,
    GENDER_TAG_MAP,
    HEAVY_PENALTY_SENSE_TAGS,
    HR_NON_CROATIAN_TAGS,
    ITALIAN_UNACCENTED_MONOSYLLABLES,
    JA_EXCLUDED_STEM_TAGS,
    LABEL_CATALOG,
    LANGUAGES,
    MAX_ANTONYMS,
    MAX_EXAMPLES,
    MAX_RELATED_WORDS,
    MAX_SYNONYMS,
    META_GLOSS_PREFIXES,
    MODERATE_PENALTY_SENSE_TAGS,
    REGISTER_TAGS,
    SCHEMA_VERSION,
    SENSE_TAG_STRIP,
    SLAVIC_LANGS,
    ZH_NON_MANDARIN_TAGS,
    zipf_to_cefr,
)
from lexicon_report import LanguageStatsCollector, write_build_report

LANG_PREFIX_RE = re.compile(r"^[a-z]{2,3}:", re.IGNORECASE)
WORD_TOKEN_RE = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", re.UNICODE)
AVAILABLE_WORDFREQ_LANGS: frozenset[str] = frozenset(available_languages())
PLACEHOLDER_FORMS: frozenset[str] = frozenset({"-", "—", "–", "―", "−", "none", "n/a", "?"})
IT_ACCENT_TRANS = str.maketrans("àèéìíòóùúÀÈÉÌÍÒÓÙÚ", "aeeiioouuAEEIIOOUU")
IPA_CHARS: frozenset[str] = frozenset("ʁɛɔɑɲʃʒəːɥŋɡʔ‿\u0303")
JA_PURE_KANA_RE = re.compile(r"^[ぁ-ゖァ-ヺー・]+$")
ZH_PINYIN_NUM_PAREN_RE = re.compile(r"\s*\([^)]*[¹²³⁴⁵0-9][^)]*\)")
DA_PAREN_AUX_RE = re.compile(r"^\([^)]+\)\s+")
CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
CJK_IDEOGRAPH_RE = re.compile(r"[\u2E80-\u9FFF\uF900-\uFAFF\U00020000-\U0003FFFF]")
AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
ASCII_LETTER_RE = re.compile(r"[A-Za-z]")
NON_INFLECTION_TAGS: frozenset[str] = frozenset(
    {"aspect-pf", "aspect-impf", "counter", "classifier"}
)
BG_CANON_SUFFIX_RE = re.compile(r"\s+first-singular\b.*$", re.IGNORECASE)
LT_CANON_GENDER_RE = re.compile(r"\s([mf])\s+stress pattern\b")
FOOTNOTE_SUFFIX_RE = re.compile(r"(?:\^\*|\^†|\^△|\*)+$")
TRAILING_PAREN_RE = re.compile(r"\s*\([^)]*\)\s*$")
RU_OPT_PREFIX_RE = re.compile(r"^\((?:по|наи)\)")

OBLIQUE_CASE_TAGS: frozenset[str] = frozenset(
    {
        "genitive",
        "dative",
        "accusative",
        "instrumental",
        "locative",
        "prepositional",
        "vocative",
        "ablative",
    }
)
FI_RARE_CASE_TAGS: frozenset[str] = frozenset({"abessive", "instructive", "comitative"})
FI_INF_OBLIQUE_CASE_TAGS: frozenset[str] = frozenset(
    {"inessive", "elative", "illative", "adessive", "abessive", "instructive"}
)
ET_INF_OBLIQUE_CASE_TAGS: frozenset[str] = frozenset(
    {"inessive", "elative", "illative", "translative", "abessive"}
)
URALIC_CASE_MAP: Dict[str, str] = {
    "nominative": "nom",
    "genitive": "gen",
    "partitive": "part",
    "accusative": "acc",
    "dative": "dat",
    "instrumental": "ins",
    "causal-final": "caus_fin",
    "translative": "transl",
    "terminative": "term",
    "essive": "ess",
    "essive-formal": "ess_form",
    "essive-modal": "ess_mod",
    "inessive": "iness",
    "superessive": "superess",
    "adessive": "adess",
    "illative": "illat",
    "sublative": "sublat",
    "allative": "allat",
    "elative": "elat",
    "delative": "delat",
    "ablative": "ablat",
    "abessive": "abess",
    "comitative": "comit",
}
SK_CASE_HEADERS: Dict[str, str] = {
    "nominative": "nominative",
    "genitive": "genitive",
    "dative": "dative",
    "accusative": "accusative",
    "vocative": "vocative",
    "locative": "locative",
    "instrumental": "instrumental",
}
SLAVIC_PERSON_SLOTS_6: Tuple[Tuple[str, ...], ...] = (
    ("first-person", "singular"),
    ("second-person", "singular"),
    ("third-person", "singular"),
    ("first-person", "plural"),
    ("second-person", "plural"),
    ("third-person", "plural"),
)
PL_PERSON_SLOTS_6: Tuple[Tuple[str, ...], ...] = (
    ("first-person", "singular"),
    ("first-person", "plural"),
    ("second-person", "singular"),
    ("second-person", "plural"),
    ("third-person", "singular"),
    ("third-person", "plural"),
)


def _wf_lang(lang_code: str) -> str:
    """Resolves the wordfreq language code (allowing aliases like hr -> sh)."""
    return LANGUAGES.get(lang_code, {}).get("wordfreq_lang", lang_code)

TR_SIMPLE_TENSES: Tuple[str, ...] = (
    "aorist",
    "continuative",
    "inferential",
    "future",
    "past",
    "necessitative",
    "conditional",
    "optative",
    "imperative",
)
TR_PERSON_TAG_SLOTS: Tuple[Tuple[str, ...], ...] = (
    ("first-person", "singular"),
    ("second-person", "singular"),
    ("third-person", "singular"),
    ("first-person", "plural"),
    ("second-person", "plural"),
    ("third-person", "plural"),
)
KO_KEEP_CONJ_TAGSETS: frozenset[frozenset[str]] = frozenset(
    {
        # Present / Non-past across 4 standard speech levels
        frozenset({"formal", "indicative", "non-past"}),
        frozenset({"indicative", "informal", "non-past"}),
        frozenset({"indicative", "informal", "non-past", "polite"}),
        frozenset({"formal", "indicative", "non-past", "polite"}),
        # Past across 4 standard speech levels
        frozenset({"formal", "indicative", "past"}),
        frozenset({"indicative", "informal", "past"}),
        frozenset({"indicative", "informal", "past", "polite"}),
        frozenset({"formal", "indicative", "past", "polite"}),
        # Core connectives, moods, nominalizer, and modifiers
        frozenset({"conjunctive", "formal"}),
        frozenset({"causative", "informal"}),
        frozenset({"conditional", "formal"}),
        frozenset({"formal", "imperative"}),
        frozenset({"formal", "hortative"}),
        frozenset({"informal", "noun-from-verb"}),
        frozenset({"determiner", "formal", "present"}),
        frozenset({"determiner", "informal", "present"}),
        frozenset({"determiner", "formal", "past"}),
        frozenset({"determiner", "formal", "future"}),
        frozenset({"determiner", "future", "informal"}),
    }
)


# ---------------------------------------------------------------------------
# Downloading & I/O helpers
# ---------------------------------------------------------------------------


def download_file(url: str, dest: Path, chunk_size: int = 1024 * 256) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        print(f"[cached] {dest} ({dest.stat().st_size / 1e6:.1f} MB)")
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        with open(tmp, "wb") as f, tqdm(
            total=total, unit="B", unit_scale=True, desc=dest.name
        ) as pbar:
            for chunk in r.iter_content(chunk_size=chunk_size):
                if chunk:
                    f.write(chunk)
                    pbar.update(len(chunk))
    tmp.rename(dest)
    return dest


def iter_kaikki_jsonl(
    gz_path: Path, limit: Optional[int] = None
) -> Iterable[Dict[str, Any]]:
    with gzip.open(gz_path, "rt", encoding="utf-8") as f:
        for i, line in enumerate(f):
            if limit is not None and i >= limit:
                break
            if line.strip():
                yield json.loads(line)


def iter_kaikki_jsonl_with_sizes(
    gz_path: Path, limit: Optional[int] = None
) -> Iterable[Tuple[Dict[str, Any], int]]:
    with gzip.open(gz_path, "rt", encoding="utf-8") as f:
        for i, line in enumerate(f):
            if limit is not None and i >= limit:
                break
            stripped = line.strip()
            if stripped:
                yield json.loads(stripped), len(stripped.encode("utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Tatoeba indexing & example selection (1+ base form, up to 2 inflected forms)
# ---------------------------------------------------------------------------


def tokenize_sentence(text: str, lang_code: str) -> List[str]:
    """Tokenizes a sentence, using wordfreq's CJK tokenizer for non-spaced scripts."""
    wf_lc = _wf_lang(lang_code)
    if (
        LANGUAGES.get(lang_code, {}).get("use_wordfreq_tokenize")
        and wf_lc in AVAILABLE_WORDFREQ_LANGS
    ):
        return wf_tokenize(text, wf_lc)
    return WORD_TOKEN_RE.findall(text)


def build_tatoeba_index(
    bz2_path: Path,
    lang_code: str,
    max_per_token: int = 25,
    stats_out: Optional[Dict[str, int]] = None,
) -> Tuple[List[Tuple[int, str, str, float]], Dict[str, List[int]]]:
    """
    Loads Tatoeba `sentences_detailed.tsv.bz2`, filters to concise sentences
    (4-14 words, <=110 chars), ranks by average wordfreq readability, and builds
    an inverted surface-token index.
    """
    wf_lc = _wf_lang(lang_code)
    has_wf = wf_lc in AVAILABLE_WORDFREQ_LANGS
    clean_sents: List[Tuple[int, str, str, float]] = []
    total_raw = 0

    with bz2.open(bz2_path, "rt", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 4:
                continue
            total_raw += 1
            sid = int(parts[0])
            text = " ".join(parts[2].split()).strip()
            user = parts[3].strip()
            tokens = tokenize_sentence(text, lang_code)
            if 4 <= len(tokens) <= 14 and len(text) <= 110:
                if has_wf:
                    avg_zipf = sum(zipf_frequency(t, wf_lc) for t in tokens) / len(
                        tokens
                    )
                else:
                    avg_zipf = 0.0
                clean_sents.append((sid, text, user, avg_zipf))

    clean_sents.sort(key=lambda x: x[3], reverse=True)

    cfg = LANGUAGES.get(lang_code, {})
    match_multiword = bool(cfg.get("match_multiword_tatoeba"))
    strip_ar = bool(cfg.get("strip_arabic_diacritics_for_lookup"))

    token_to_sents: Dict[str, List[int]] = defaultdict(list)
    for idx, (_, text, _, _) in enumerate(clean_sents):
        toks = [
            strip_arabic_diacritics(t.lower()) if strip_ar else t.lower()
            for t in tokenize_sentence(text, lang_code)
        ]
        keys: Set[str] = set(toks)
        if match_multiword:
            for n in (2, 3):
                for i in range(len(toks) - n + 1):
                    keys.add(" ".join(toks[i : i + n]))
        for tok in keys:
            if len(token_to_sents[tok]) < max_per_token:
                token_to_sents[tok].append(idx)

    print(
        f"[{lang_code}] Tatoeba indexed: total={total_raw:,} | "
        f"clean(4-14w)={len(clean_sents):,} | unique_tokens={len(token_to_sents):,}"
    )
    if stats_out is not None:
        stats_out["raw_sentences"] = total_raw
        stats_out["clean_sentences"] = len(clean_sents)
        stats_out["unique_tokens"] = len(token_to_sents)
    return clean_sents, token_to_sents


def select_tatoeba_examples(
    word: str,
    clean_forms: List[Dict[str, Any]],
    lang_code: str,
    clean_sents: List[Tuple[int, str, str, float]],
    token_to_sents: Dict[str, List[int]],
    max_total: int = MAX_EXAMPLES,
    max_inflected: int = 2,
) -> Tuple[List[str], List[Tuple[int, str]]]:
    """
    Selects up to `max_total` plain target-language sentences:
      - At least 1 containing the base lemma (if available)
      - Up to `max_inflected` (2) using distinct inflected forms (ranked by Zipf)
      - Remaining slots filled with additional base-form sentences
    Returns (sentences, [(sentence_id, username), ...]).
    """
    cfg = LANGUAGES.get(lang_code, {})
    match_multiword = bool(cfg.get("match_multiword_tatoeba"))
    strip_ar = bool(cfg.get("strip_arabic_diacritics_for_lookup"))

    base = word.strip().lower()
    if strip_ar:
        base = strip_arabic_diacritics(base)
    if not base or (not match_multiword and " " in base) or not token_to_sents:
        return [], []

    wf_lc = _wf_lang(lang_code)
    has_wf = wf_lc in AVAILABLE_WORDFREQ_LANGS
    inflected_forms: List[str] = []
    seen_forms = {base}
    for f_obj in clean_forms:
        if any(t in NON_INFLECTION_TAGS for t in (f_obj.get("tags") or ())):
            continue
        f_str = f_obj["form"].strip().lower()
        if strip_ar:
            f_str = strip_arabic_diacritics(f_str)
        if f_str and f_str not in seen_forms and (match_multiword or " " not in f_str):
            seen_forms.add(f_str)
            inflected_forms.append(f_str)

    used_idxs: Set[int] = set()
    selected_base: List[int] = []
    selected_inflected: List[int] = []

    base_candidates = token_to_sents.get(base, [])
    if base_candidates:
        selected_base.append(base_candidates[0])
        used_idxs.add(base_candidates[0])

    if has_wf and len(inflected_forms) > 1:
        inflected_forms.sort(key=lambda w: zipf_frequency(w, wf_lc), reverse=True)

    for form in inflected_forms:
        if len(selected_inflected) >= max_inflected:
            break
        for idx in token_to_sents.get(form, []):
            if idx not in used_idxs:
                selected_inflected.append(idx)
                used_idxs.add(idx)
                break

    for idx in base_candidates[1:]:
        if len(selected_base) + len(selected_inflected) >= max_total:
            break
        if idx not in used_idxs:
            selected_base.append(idx)
            used_idxs.add(idx)

    if not selected_base and len(selected_inflected) < max_total:
        for form in inflected_forms:
            if len(selected_inflected) >= max_total:
                break
            for idx in token_to_sents.get(form, []):
                if idx not in used_idxs:
                    selected_inflected.append(idx)
                    used_idxs.add(idx)
                    break

    chosen = selected_base + selected_inflected
    sentences = [clean_sents[i][1] for i in chosen]
    attributions = [(clean_sents[i][0], clean_sents[i][2]) for i in chosen]
    return sentences, attributions


# ---------------------------------------------------------------------------
# Entry sanitization & 2-layer structured transformation
# ---------------------------------------------------------------------------


def is_form_of_only_entry(entry: Dict[str, Any]) -> bool:
    senses = entry.get("senses") or []
    if not senses:
        return False
    return all(bool(s.get("form_of")) for s in senses)


def is_compound_of_only_entry(entry: Dict[str, Any]) -> bool:
    senses = entry.get("senses") or []
    if not senses:
        return False
    return all(bool(s.get("compound_of")) for s in senses)


def is_non_mandarin_only_entry(entry: Dict[str, Any]) -> bool:
    glossed = [s for s in (entry.get("senses") or []) if s.get("glosses")]
    if not glossed:
        return False
    return all(
        bool(set(s.get("tags") or []) & ZH_NON_MANDARIN_TAGS)
        and "Mandarin" not in (s.get("tags") or [])
        for s in glossed
    )


def is_non_croatian_only_entry(entry: Dict[str, Any]) -> bool:
    glossed = [s for s in (entry.get("senses") or []) if s.get("glosses")]
    if not glossed:
        return False
    return all(
        bool(set(s.get("tags") or []) & HR_NON_CROATIAN_TAGS)
        and "Croatia" not in (s.get("tags") or [])
        and "Ijekavian" not in (s.get("tags") or [])
        for s in glossed
    )


def has_cyrillic(text: str) -> bool:
    return bool(CYRILLIC_RE.search(text))


def has_cjk(text: str) -> bool:
    return bool(CJK_IDEOGRAPH_RE.search(text))


def strip_arabic_diacritics(text: str) -> str:
    """Strips Arabic vowel marks (harakāt), superscript alif, and tatweel, normalizing alif wasla."""
    return AR_DIACRITICS_RE.sub("", text).replace("\u0671", "\u0627")


def extract_form_of_targets(entry: Dict[str, Any]) -> Set[str]:
    targets: Set[str] = set()
    for s in entry.get("senses") or []:
        for fo in s.get("form_of") or []:
            w = fo.get("word", "") if isinstance(fo, dict) else str(fo)
            w = w.strip().lower()
            if w:
                targets.add(w)
    return targets


def extract_compound_of_targets(entry: Dict[str, Any]) -> Set[str]:
    targets: Set[str] = set()
    for s in entry.get("senses") or []:
        for co in s.get("compound_of") or []:
            w = co.get("word", "") if isinstance(co, dict) else str(co)
            w = w.strip().lower()
            if w:
                targets.add(w)
    return targets


def extract_redirect_targets(entry: Dict[str, Any]) -> Set[str]:
    targets: Set[str] = set()
    for r in entry.get("redirects") or []:
        w = str(r).strip().lower()
        if w:
            targets.add(w)
    return targets


def strip_italian_editorial_accents(text: str) -> str:
    """
    Removes Wiktionary pronunciation-guide stress accents from Italian inflected
    forms (e.g. 'parlàre' -> 'parlare', 'pàrlo' -> 'parlo', 'fù' -> 'fu') while
    preserving genuine final orthographic accents ('parlò', 'parlerò', 'è', 'dà').
    """
    tokens = text.split(" ")
    cleaned: List[str] = []
    for tok in tokens:
        if not tok:
            continue
        low = tok.lower()
        if low in ITALIAN_UNACCENTED_MONOSYLLABLES:
            repl = ITALIAN_UNACCENTED_MONOSYLLABLES[low]
            cleaned.append(repl.capitalize() if tok[0].isupper() else repl)
            continue
        if len(tok) > 1:
            tok = tok[:-1].translate(IT_ACCENT_TRANS) + tok[-1]
        cleaned.append(tok)
    return " ".join(cleaned)


def normalize_editorial_accents(text: str, mode: Optional[str]) -> str:
    """Strips dictionary-only editorial stress/tone/length diacritics per language."""
    if not mode or not text:
        return text
    if mode == "it":
        return strip_italian_editorial_accents(text)
    if mode == "cyrillic":
        return text.replace("\u0301", "").replace("\u0300", "")
    if mode == "hr":
        nfd = unicodedata.normalize("NFD", text)
        out: List[str] = []
        for ch in nfd:
            if ch in ("\u0300", "\u0302", "\u0303", "\u0304", "\u030F", "\u0311"):
                continue
            if ch == "\u0301":
                # Preserve Croatian ć / Ć only
                if out and out[-1] in ("c", "C"):
                    out.append(ch)
                continue
            out.append(ch)
        return unicodedata.normalize("NFC", "".join(out))
    if mode == "sl":
        s = text.replace("ł", "l").replace("Ł", "L").replace("ə", "e").replace("Ə", "E")
        nfd = unicodedata.normalize("NFD", s)
        out_sl = [
            ch
            for ch in nfd
            if ch not in ("\u0300", "\u0301", "\u0302", "\u0303", "\u0304", "\u030F", "\u0311", "\u0323")
        ]
        return unicodedata.normalize("NFC", "".join(out_sl))
    if mode == "lt":
        nfd = unicodedata.normalize("NFD", text)
        out_lt: List[str] = []
        for ch in nfd:
            if ch in ("\u0300", "\u0301", "\u0303"):
                continue
            if ch == "\u0307":
                # Preserve Lithuanian ė / Ė only (strip dot-above from i̇̀ / i̇́ / i̇̃)
                if out_lt and out_lt[-1] in ("e", "E"):
                    out_lt.append(ch)
                continue
            out_lt.append(ch)
        return unicodedata.normalize("NFC", "".join(out_lt))
    return text


def _fold_latn_ascii(text: str) -> str:
    """Folds accented Latin transliteration (e.g. 'sobáka', 'čitátʹ') to plain ASCII."""
    nfd = unicodedata.normalize("NFD", text)
    out = [
        ch
        for ch in nfd
        if not unicodedata.combining(ch) and ch not in ("ʹ", "ʼ", "'", "’")
    ]
    return "".join(out).lower().strip()


def extract_cyrillic_scripts(
    entry: Dict[str, Any], lang_code: str = ""
) -> Tuple[Optional[str], Optional[str]]:
    """
    Extracts stressed Cyrillic (when distinct from plain `word`) and primary
    Latin romanization for Cyrillic-script languages (`bg`, `ru`, `uk`).
    """
    word = (entry.get("word") or "").strip()
    pos = (entry.get("pos") or "").strip()
    stressed: Optional[str] = None
    romanization: Optional[str] = None

    for fo in entry.get("forms") or []:
        tags = fo.get("tags") or []
        fstr = (fo.get("form") or "").strip()
        if not fstr:
            continue
        if stressed is None and "canonical" in tags:
            cand = fstr
            if lang_code == "bg":
                cand = BG_CANON_SUFFIX_RE.sub("", cand).strip()
            if (
                cand != word
                and normalize_editorial_accents(cand, "cyrillic") == word
            ):
                stressed = cand
        if (
            romanization is None
            and pos != "character"
            and "romanization" in tags
            and not (set(tags) & EXCLUDED_FORM_TAGS)
        ):
            if fstr.lower() != word.lower():
                romanization = fstr

    return stressed, romanization


def extract_canonical_meta(
    entry: Dict[str, Any], lang_code: str = ""
) -> Tuple[Optional[str], List[str]]:
    """
    Extracts noun gender (`m`/`f`/`n`/`c`) and verb aspect tags (`imperfective`/
    `perfective`) from `canonical` form entries as fallback metadata.
    """
    gender: Optional[str] = None
    aspects: List[str] = []
    for fo in entry.get("forms") or []:
        tags = fo.get("tags") or []
        if "canonical" not in tags:
            continue
        for t in tags:
            if gender is None and t in GENDER_TAG_MAP:
                gender = GENDER_TAG_MAP[t]
            if t in ("imperfective", "perfective") and t not in aspects:
                aspects.append(t)
        if gender is None and lang_code == "lt":
            m_lt = LT_CANON_GENDER_RE.search((fo.get("form") or "").strip())
            if m_lt:
                gender = m_lt.group(1)
    return gender, aspects


def _is_ipa_string(text: str) -> bool:
    if (text.startswith("/") and text.endswith("/")) or (
        text.startswith("[") and text.endswith("]")
    ):
        return True
    return any(ch in IPA_CHARS for ch in text)


def extract_ja_reading_and_romanization(
    entry: Dict[str, Any],
) -> Tuple[Optional[str], Optional[str]]:
    """
    Extracts the primary Japanese kana reading (from canonical ruby annotations
    with fallback to pure-kana sounds) and primary Hepburn romanization.
    """
    word = (entry.get("word") or "").strip()
    pos = (entry.get("pos") or "").strip()
    reading: Optional[str] = None
    romanization: Optional[str] = None

    for fo in entry.get("forms") or []:
        tags = fo.get("tags") or []
        if reading is None and "canonical" in tags and fo.get("ruby"):
            form = (fo.get("form") or "").strip()
            pos_idx = 0
            chunks: List[str] = []
            ok = True
            for pair in fo["ruby"]:
                if not isinstance(pair, (list, tuple)) or len(pair) < 2:
                    ok = False
                    break
                base, rt = pair[0], pair[1]
                found = form.find(base, pos_idx)
                if found == -1:
                    ok = False
                    break
                chunks.append(form[pos_idx:found])
                chunks.append(rt)
                pos_idx = found + len(base)
            if ok:
                chunks.append(form[pos_idx:])
                cand = "".join(chunks).strip()
                if cand:
                    reading = cand
        if (
            romanization is None
            and pos != "character"
            and "romanization" in tags
        ):
            r_str = (fo.get("form") or "").strip()
            if (
                r_str
                and "kanji" not in r_str.lower()
                and r_str.lower() != word.lower()
            ):
                romanization = r_str

    if reading is None:
        for so in entry.get("sounds") or []:
            other = (so.get("other") or "").strip()
            if other and JA_PURE_KANA_RE.match(other):
                reading = other
                break

    if reading == word:
        reading = None
    return reading, romanization


def extract_zh_pinyin(entry: Dict[str, Any]) -> Optional[str]:
    """Extracts the primary Standard Mandarin Pinyin reading from Chinese sounds[]."""
    for so in entry.get("sounds") or []:
        st = set(so.get("tags") or [])
        if (
            "Mandarin" in st
            and "Pinyin" in st
            and (
                "Standard" in st
                or "Standard-Chinese" in st
                or st == {"Mandarin", "Pinyin"}
            )
        ):
            zp = (so.get("zh_pron") or "").strip()
            if zp:
                cleaned = ZH_PINYIN_NUM_PAREN_RE.sub("", zp).strip()
                if cleaned:
                    return cleaned
    return None


def extract_ko_romanization(entry: Dict[str, Any]) -> Optional[str]:
    """Extracts primary Revised Romanization from Korean forms[]."""
    word = (entry.get("word") or "").strip()
    pos = (entry.get("pos") or "").strip()
    if pos == "character":
        return None
    for fo in entry.get("forms") or []:
        tags = fo.get("tags") or []
        if "romanization" in tags and not (set(tags) & EXCLUDED_FORM_TAGS):
            r_str = (fo.get("form") or "").strip()
            if r_str and r_str.lower() != word.lower():
                return r_str
    return None


def extract_romanization_script(entry: Dict[str, Any]) -> Optional[str]:
    """Extracts primary Latin romanization from forms[] (used by Greek, Hindi, etc.)."""
    return extract_ko_romanization(entry)


def extract_arabic_scripts(
    entry: Dict[str, Any],
) -> Tuple[Optional[str], Optional[str]]:
    """
    Extracts vocalized Arabic (with harakāt/tashkīl from `canonical`) and
    primary Latin romanization for Arabic (`ar`) entries.
    """
    word = (entry.get("word") or "").strip()
    pos = (entry.get("pos") or "").strip()
    word_plain = strip_arabic_diacritics(word)
    vocalized: Optional[str] = None
    romanization: Optional[str] = None

    for fo in entry.get("forms") or []:
        tags = fo.get("tags") or []
        fstr = (fo.get("form") or "").strip()
        if not fstr:
            continue
        if vocalized is None and "canonical" in tags:
            if fstr != word and strip_arabic_diacritics(fstr) == word_plain:
                vocalized = fstr
        if (
            romanization is None
            and pos != "character"
            and "romanization" in tags
            and not (set(tags) & EXCLUDED_FORM_TAGS)
        ):
            if fstr.lower() != word.lower():
                romanization = fstr

    return vocalized, romanization


def extract_id_diacritic_script(entry: Dict[str, Any]) -> Optional[str]:
    """
    Extracts KBBI schwa/e pronunciation diacritics (e.g. `besar` -> `bêsar`,
    `pergi` -> `pêrgi`) from Indonesian `canonical` forms when they differ from
    `word` solely by combining diacritics.
    """
    word = (entry.get("word") or "").strip()
    for fo in entry.get("forms") or []:
        tags = fo.get("tags") or []
        if "canonical" not in tags:
            continue
        fstr = (fo.get("form") or "").strip()
        if not fstr or fstr == word:
            continue
        folded = "".join(
            ch for ch in unicodedata.normalize("NFD", fstr) if not unicodedata.combining(ch)
        )
        if folded == word:
            return fstr
    return None


def extract_tr_verb_forms(raw_forms: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Normalizes Turkish `tr-conj` verb tables:
      1. Keeps only the first (positive declarative) `tr-conj` block, dropping
         combinatorial negative/potentive/impotentive tables (~711 bloat rows).
      2. Fixes upstream wiktextract's 2-column person/number header shift on the
         9 simple tenses by matching each tense's exact 6-row positional block.
      3. Retains the 5 impersonal non-finite forms (infinitive, verbal noun,
         imperfective/perfective/prospective participles).
    """
    forms_list = list(raw_forms or [])
    block: List[Dict[str, Any]] = []
    headword_fallback: List[Dict[str, Any]] = []
    in_first = False
    seen_tr_conj = False

    for fo in forms_list:
        t = set(fo.get("tags") or [])
        if "table-tags" in t:
            if seen_tr_conj:
                break
            in_first = False
            continue
        if "inflection-template" in t:
            if (fo.get("form") or "").strip() == "tr-conj":
                seen_tr_conj = True
                in_first = True
            continue
        if in_first:
            block.append(fo)
        elif not seen_tr_conj and t and not (t & EXCLUDED_FORM_TAGS):
            s = (fo.get("form") or "").strip()
            if s and s.lower() not in PLACEHOLDER_FORMS:
                headword_fallback.append({"form": s, "tags": [x for x in (fo.get("tags") or []) if x]})

    if not block:
        return headword_fallback

    clean: List[Dict[str, Any]] = []
    seen_keys: Set[Tuple[str, frozenset]] = set()

    def _add(form_str: str, tags: List[str]) -> None:
        s = form_str.strip()
        if not s or s.lower() in PLACEHOLDER_FORMS:
            return
        key = (s, frozenset(tags))
        if key not in seen_keys:
            seen_keys.add(key)
            clean.append({"form": s, "tags": tags})

    for tense in TR_SIMPLE_TENSES:
        for i in range(len(block) - 5):
            if (
                set(block[i].get("tags") or []) == {tense, "singular", "third-person"}
                and set(block[i + 1].get("tags") or []) == {tense, "first-person", "plural"}
                and set(block[i + 2].get("tags") or []) == {tense, "plural", "second-person"}
                and set(block[i + 3].get("tags") or []) == {tense, "plural", "third-person"}
                and set(block[i + 4].get("tags") or []) == {tense}
                and set(block[i + 5].get("tags") or []) == {tense}
            ):
                for offset, p_tags in enumerate(TR_PERSON_TAG_SLOTS):
                    _add(block[i + offset].get("form") or "", [tense, *p_tags])
                break

    for fo in block:
        t = set(fo.get("tags") or [])
        s = (fo.get("form") or "").strip()
        if not s or s.lower() in PLACEHOLDER_FORMS:
            continue
        if "infinitive" in t:
            _add(s, ["infinitive"])
        elif "noun-from-verb" in t:
            _add(s, ["noun-from-verb"])
        elif "impersonal" in t and "participle" in t:
            if "imperfective" in t:
                _add(s, ["participle", "present"])
            elif "perfective" in t:
                _add(s, ["participle", "past"])
            elif "prospective" in t:
                _add(s, ["participle", "future"])

    return clean


def _clean_slavic_form_str(
    form_str: str, lang_code: str, accent_mode: Optional[str]
) -> str:
    s = form_str.strip()
    if not s or s.lower() in PLACEHOLDER_FORMS:
        return ""
    if s.startswith(("-", "^", "*")) or "✝" in s or ":" in s:
        return ""
    s = FOOTNOTE_SUFFIX_RE.sub("", s).strip()
    if lang_code == "sl":
        s = TRAILING_PAREN_RE.sub("", s).strip()
    elif lang_code == "ru":
        s = RU_OPT_PREFIX_RE.sub("", s).strip()
    if accent_mode:
        s = normalize_editorial_accents(s, accent_mode)
    if not s or s.lower() in PLACEHOLDER_FORMS or _is_ipa_string(s):
        return ""
    return s


def extract_sk_noun_forms(raw_forms: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Normalizes Slovak `sk-ndecl` noun tables where upstream wiktextract leaves
    table rows untagged (`tags=None`) and deduplicates identical cells. Keeps
    unambiguous `nominative` sg/pl and unambiguous 2-cell case rows, plus any
    properly tagged headword/declension forms.
    """
    clean: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, frozenset]] = set()

    def _add(form_str: str, tags: List[str]) -> None:
        s = _clean_slavic_form_str(form_str, "sk", None)
        if not s:
            return
        tset = frozenset(tags)
        key = (s, tset)
        if key not in seen:
            seen.add(key)
            clean.append({"form": s, "tags": tags})

    forms_list = list(raw_forms or [])
    in_sk_ndecl = False
    has_sg = False
    has_pl = False
    cur_case: Optional[str] = None
    case_cells: List[str] = []

    def _flush_case() -> None:
        nonlocal cur_case, case_cells
        if not cur_case or not case_cells:
            cur_case = None
            case_cells = []
            return
        if cur_case == "nominative":
            if has_sg and has_pl:
                _add(case_cells[0], ["nominative", "singular"])
                if len(case_cells) >= 2:
                    _add(case_cells[1], ["nominative", "plural"])
            elif has_sg:
                _add(case_cells[0], ["nominative", "singular"])
            elif has_pl:
                _add(case_cells[0], ["nominative", "plural"])
        elif has_sg and has_pl and len(case_cells) == 2:
            _add(case_cells[0], [cur_case, "singular"])
            _add(case_cells[1], [cur_case, "plural"])
        elif has_sg and not has_pl and len(case_cells) == 1:
            _add(case_cells[0], [cur_case, "singular"])
        elif has_pl and not has_sg and len(case_cells) == 1:
            _add(case_cells[0], [cur_case, "plural"])
        cur_case = None
        case_cells = []

    for fo in forms_list:
        tags = [t for t in (fo.get("tags") or []) if t]
        tset = frozenset(tags)
        fstr = (fo.get("form") or "").strip()

        if "table-tags" in tset:
            _flush_case()
            in_sk_ndecl = False
            has_sg = False
            has_pl = False
            continue
        if "inflection-template" in tset:
            _flush_case()
            in_sk_ndecl = fstr == "sk-ndecl"
            has_sg = False
            has_pl = False
            continue

        if in_sk_ndecl and not tags:
            low = fstr.lower()
            if low == "singular":
                has_sg = True
            elif low.startswith("plural"):
                has_pl = True
            elif low in SK_CASE_HEADERS:
                _flush_case()
                cur_case = SK_CASE_HEADERS[low]
            elif cur_case and fstr and fstr.lower() not in PLACEHOLDER_FORMS:
                case_cells.append(fstr)
            continue

        if tags:
            _flush_case()
            if (
                _is_excluded_form_tags(tset, lang_code="sk", pos="noun")
                or "canonical" in tset
                or "adjective" in tset
            ):
                continue
            if "singular-only" in tset:
                tags = ["singular" if t == "singular-only" else t for t in tags]
            elif "plural-only" in tset:
                tags = ["plural" if t == "plural-only" else t for t in tags]
            _add(fstr, tags)

    _flush_case()
    return clean


def extract_sk_verb_forms(raw_forms: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Normalizes Slovak `sk-conj` verb tables: retains infinitive, present (1s-3p),
    single-word synthetic future, imperative (2s/1p/2p), positional 4-slot
    l-participle (`m`/`f`/`n`/`pl`), active/passive participles, transgressive,
    verbal noun, and aspectual partners while dropping header-shifted multi-word
    past/pluperfect/conditional/analytic-future rows.
    """
    clean: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, frozenset]] = set()
    l_part_idx = 0
    l_part_tags = (
        ["past", "masculine", "singular"],
        ["past", "feminine", "singular"],
        ["past", "neuter", "singular"],
        ["past", "plural"],
    )

    def _add(form_str: str, tags: List[str]) -> None:
        s = _clean_slavic_form_str(form_str, "sk", None)
        if not s:
            return
        key = (s, frozenset(tags))
        if key not in seen:
            seen.add(key)
            clean.append({"form": s, "tags": tags})

    seen_sk_conj = False
    in_extra_block = False
    for fo in raw_forms or []:
        tags = [t for t in (fo.get("tags") or []) if t]
        tset = frozenset(tags)
        fstr = (fo.get("form") or "").strip()
        src = fo.get("source")

        if "table-tags" in tset:
            if seen_sk_conj:
                in_extra_block = True
            continue
        if "inflection-template" in tset:
            if fstr == "sk-conj":
                if seen_sk_conj:
                    in_extra_block = True
                else:
                    seen_sk_conj = True
            continue
        if in_extra_block:
            continue
        if not tags or "canonical" in tset:
            continue
        if _is_excluded_form_tags(tset, lang_code="sk", pos="verb"):
            continue

        # Aspectual partner in headword
        if src is None:
            if tset == frozenset({"perfective"}):
                _add(fstr, ["aspect-pf"])
                continue
            if tset == frozenset({"imperfective"}):
                _add(fstr, ["aspect-impf"])
                continue
            continue

        if "l-participle" in tset:
            if l_part_idx < 4 and " " not in fstr:
                _add(fstr, l_part_tags[l_part_idx])
                l_part_idx += 1
            continue
        if "noun-from-verb" in tset:
            if " " not in fstr:
                _add(fstr, ["noun-from-verb"])
            continue
        if "transgressive" in tset:
            if " " not in fstr:
                _add(fstr, ["adverbial", "participle", "present"])
            continue
        if "participle" in tset:
            if " " in fstr:
                continue
            if "passive" in tset:
                _add(fstr, ["participle", "passive", "past"])
            elif "active" in tset and "present" in tset:
                _add(fstr, ["active", "participle", "present"])
            continue
        if "conditional" in tset or "past" in tset or "perfect" in tset:
            continue
        if "infinitive" in tset:
            if " " not in fstr:
                _add(fstr, ["infinitive"])
            continue
        if "imperative" in tset:
            if " " not in fstr:
                _add(fstr, tags)
            continue
        if "future" in tset:
            # Keep only single-word synthetic future (e.g. byť -> budem)
            if " " not in fstr:
                _add(fstr, tags)
            continue
        if "present" in tset and "indicative" in tset:
            if " " not in fstr:
                _add(fstr, tags)
            continue

    return clean


def extract_pl_verb_forms(raw_forms: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Normalizes Polish verb tables: fixes missing 1st/2nd person tags via exact
    table order, keeps synthetic present/future/past/imperative + base active/
    passive/adverbial participles + verbal noun + aspectual partner, while
    pruning `-(e)m` clitics, analytic future/conditional/niech-imperatives, and
    participle gender-declension grids.
    """
    clean: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, frozenset]] = set()

    def _add(form_str: str, tags: List[str]) -> None:
        s = _clean_slavic_form_str(form_str, "pl", None)
        if not s:
            return
        key = (s, frozenset(tags))
        if key not in seen:
            seen.add(key)
            clean.append({"form": s, "tags": tags})

    pres_untagged: List[Tuple[str, frozenset]] = []
    fut_untagged: List[Tuple[str, frozenset]] = []
    imp_untagged: List[Tuple[str, frozenset]] = []
    past_untagged: Dict[str, List[str]] = defaultdict(list)
    seen_conj = False
    in_extra_block = False

    for fo in raw_forms or []:
        tags = [t for t in (fo.get("tags") or []) if t]
        tset = frozenset(tags)
        fstr = (fo.get("form") or "").strip()
        src = fo.get("source")

        if "table-tags" in tset:
            if seen_conj:
                in_extra_block = True
            continue
        if "inflection-template" in tset:
            if seen_conj:
                in_extra_block = True
            else:
                seen_conj = True
            continue
        if in_extra_block:
            continue
        if not tags or "canonical" in tset:
            continue
        if _is_excluded_form_tags(tset, lang_code="pl", pos="verb"):
            continue
        if not fstr or fstr.lower() in PLACEHOLDER_FORMS or fstr.startswith("-"):
            continue

        # Headword aspectual partner
        if src is None:
            if "perfective" in tset:
                _add(fstr, ["aspect-pf"])
                continue
            if "imperfective" in tset:
                _add(fstr, ["aspect-impf"])
                continue
            continue

        # Skip multi-word analytic forms (będę czytał, niech czytam, czyta się)
        if " " in fstr:
            continue
        if "conditional" in tset:
            continue

        if "infinitive" in tset:
            _add(fstr, ["infinitive"])
            continue
        if "noun-from-verb" in tset:
            _add(fstr, ["noun-from-verb"])
            continue
        if "participle" in tset:
            if "contemporary" in tset:
                _add(fstr, ["adverbial", "participle", "present"])
            elif "anterior" in tset:
                _add(fstr, ["adverbial", "participle", "past"])
            elif "active" in tset and "masculine" in tset and "singular" in tset:
                _add(fstr, ["active", "participle", "present"])
            elif "passive" in tset and "masculine" in tset and "singular" in tset:
                _add(fstr, ["participle", "passive", "past"])
            continue

        has_person = bool(tset & {"first-person", "second-person", "third-person"})
        if "present" in tset:
            if "impersonal" in tset:
                continue
            if has_person:
                _add(fstr, tags)
            else:
                pres_untagged.append((fstr, tset))
            continue
        if "future" in tset:
            if "impersonal" in tset:
                continue
            if has_person:
                _add(fstr, tags)
            else:
                fut_untagged.append((fstr, tset))
            continue
        if "imperative" in tset:
            if has_person:
                _add(fstr, tags)
            else:
                imp_untagged.append((fstr, tset))
            continue
        if "past" in tset:
            if "impersonal" in tset:
                _add(fstr, ["past", "impersonal"])
                continue
            gkey = (
                "m"
                if ("masculine" in tset and "singular" in tset)
                else "f"
                if ("feminine" in tset and "singular" in tset)
                else "n"
                if ("neuter" in tset and "singular" in tset)
                else "vir"
                if ("virile" in tset and "plural" in tset)
                else "nvir"
                if ("nonvirile" in tset and "plural" in tset)
                else None
            )
            if not gkey:
                continue
            if "third-person" in tset:
                _add(fstr, ["past", f"pl-slot-3{'s' if gkey in ('m', 'f', 'n') else 'p'}_{gkey}"])
            elif "first-person" in tset:
                if gkey != "n":
                    _add(fstr, ["past", f"pl-slot-1{'s' if gkey in ('m', 'f') else 'p'}_{gkey}"])
            elif "second-person" in tset:
                if gkey != "n":
                    _add(fstr, ["past", f"pl-slot-2{'s' if gkey in ('m', 'f') else 'p'}_{gkey}"])
            else:
                past_untagged[gkey].append(fstr)
            continue

    # Resolve positional 1st/2nd person slots in Polish `l` tables
    def _resolve_pres_or_fut(items: List[Tuple[str, frozenset]], tense: str) -> None:
        sg_list = [f for f, ts in items if "singular" in ts]
        pl_list = [f for f, ts in items if "plural" in ts]
        if len(sg_list) >= 1:
            _add(sg_list[0], [tense, "first-person", "singular"])
        if len(sg_list) >= 2:
            _add(sg_list[1], [tense, "second-person", "singular"])
        if len(pl_list) >= 1:
            _add(pl_list[0], [tense, "first-person", "plural"])
        if len(pl_list) >= 2:
            _add(pl_list[1], [tense, "second-person", "plural"])

    _resolve_pres_or_fut(pres_untagged, "present")
    _resolve_pres_or_fut(fut_untagged, "future")

    # Imperative single-word forms appear as 1p (plural), 2s (singular), 2p (plural)
    imp_sg = [f for f, ts in imp_untagged if "singular" in ts]
    imp_pl = [f for f, ts in imp_untagged if "plural" in ts]
    if imp_sg:
        _add(imp_sg[0], ["imperative", "second-person", "singular"])
    if len(imp_pl) >= 2:
        _add(imp_pl[0], ["imperative", "first-person", "plural"])
        _add(imp_pl[1], ["imperative", "second-person", "plural"])
    elif len(imp_pl) == 1:
        _add(imp_pl[0], ["imperative", "second-person", "plural"])

    # Past 1st/2nd person untagged rows appear as [1st, 2nd] per gender/virility
    for gkey, flist in past_untagged.items():
        if gkey == "n":
            continue
        num = "s" if gkey in ("m", "f") else "p"
        if len(flist) >= 1:
            _add(flist[0], ["past", f"pl-slot-1{num}_{gkey}"])
        if len(flist) >= 2:
            _add(flist[1], ["past", f"pl-slot-2{num}_{gkey}"])

    return clean


def extract_hr_verb_forms(raw_forms: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Normalizes Croatian (`sh` Latin) verb tables: resolves missing 1st/2nd person
    tags in present & imperative, recovers active l-participle (`m/f/n/pl`) and
    passive participle (`m`) from `error-unrecognized-form` gender-suffixed rows,
    keeps infinitive + verbal noun + aspectual partner, strips pitch accents, and
    drops analytic compound tenses and archaic aorist/imperfect.
    """
    clean: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, frozenset]] = set()

    def _add(form_str: str, tags: List[str]) -> None:
        s = _clean_slavic_form_str(form_str, "hr", "hr")
        if not s:
            return
        key = (s, frozenset(tags))
        if key not in seen:
            seen.add(key)
            clean.append({"form": s, "tags": tags})

    pres_sg: List[str] = []
    pres_pl: List[str] = []
    imp_sg: List[str] = []
    imp_pl: List[str] = []
    lpart_m_seen = False
    pass_part_seen = False
    has_imperf_pres = False
    raw_list = list(raw_forms or [])

    # Detect biaspectual verbs like `biti` that list both imperfective & perfective present
    for fo in raw_list:
        t = set(fo.get("tags") or [])
        if "present" in t and "imperfective" in t and "emphatic" not in t:
            has_imperf_pres = True
            break

    for fo in raw_list:
        tags = [t for t in (fo.get("tags") or []) if t]
        tset = frozenset(tags)
        fstr = (fo.get("form") or "").strip()
        src = fo.get("source")

        if "table-tags" in tset or "inflection-template" in tset or "canonical" in tset:
            continue
        if not tags or not fstr or fstr.lower() in PLACEHOLDER_FORMS:
            continue
        if "Cyrillic" in tset or "romanization" in tset:
            continue

        # Recover l-participle & passive participle from `error-unrecognized-form` gender-suffixed rows
        if "error-unrecognized-form" in tset and src == "conjugation":
            if fstr.endswith((" m", " f", " n")):
                base_f, g = fstr[:-2].strip(), fstr[-1]
                if " " in base_f:
                    continue
                if not lpart_m_seen or (
                    "singular" in tset and g in ("f", "n")
                ) or ("plural" in tset and g == "m" and not pass_part_seen):
                    if "singular" in tset and g == "m":
                        if not lpart_m_seen:
                            lpart_m_seen = True
                            _add(base_f, ["past", "masculine", "singular"])
                        elif not pass_part_seen:
                            pass_part_seen = True
                            _add(base_f, ["participle", "passive", "past"])
                    elif "singular" in tset and g == "f" and not pass_part_seen:
                        _add(base_f, ["past", "feminine", "singular"])
                    elif "singular" in tset and g == "n" and not pass_part_seen:
                        _add(base_f, ["past", "neuter", "singular"])
                    elif "plural" in tset and g == "m" and not pass_part_seen:
                        _add(base_f, ["past", "plural"])
            continue

        if _is_excluded_form_tags(tset, lang_code="hr", pos="verb"):
            continue

        # Aspectual partner in headword
        if src is None:
            if tset == frozenset({"perfective"}):
                _add(fstr, ["aspect-pf"])
                continue
            if tset == frozenset({"imperfective"}):
                _add(fstr, ["aspect-impf"])
                continue
            continue

        if " " in fstr:
            continue
        if tset & {"future", "future-i", "future-ii", "perfect", "pluperfect", "conditional", "conditional-i", "conditional-ii", "aorist", "imperfect"}:
            continue

        if "infinitive" in tset:
            _add(fstr, ["infinitive"])
            continue
        if "noun-from-verb" in tset:
            _add(fstr, ["noun-from-verb"])
            continue
        if "present" in tset:
            if has_imperf_pres and "imperfective" not in tset:
                continue
            if "third-person" in tset:
                num = "plural" if "plural" in tset else "singular"
                _add(fstr, ["present", "third-person", num])
            elif "singular" in tset:
                pres_sg.append(fstr)
            elif "plural" in tset:
                pres_pl.append(fstr)
            continue
        if "imperative" in tset:
            if "third-person" in tset:
                continue
            if "singular" in tset:
                imp_sg.append(fstr)
            elif "plural" in tset:
                imp_pl.append(fstr)
            continue

    if len(pres_sg) >= 1:
        _add(pres_sg[0], ["present", "first-person", "singular"])
    if len(pres_sg) >= 2:
        _add(pres_sg[1], ["present", "second-person", "singular"])
    if len(pres_pl) >= 1:
        _add(pres_pl[0], ["present", "first-person", "plural"])
    if len(pres_pl) >= 2:
        _add(pres_pl[1], ["present", "second-person", "plural"])

    if imp_sg:
        _add(imp_sg[0], ["imperative", "second-person", "singular"])
    if len(imp_pl) >= 2:
        _add(imp_pl[0], ["imperative", "first-person", "plural"])
        _add(imp_pl[1], ["imperative", "second-person", "plural"])
    elif len(imp_pl) == 1:
        _add(imp_pl[0], ["imperative", "second-person", "plural"])

    return clean


def _clean_hu_verb_str(text: str) -> str:
    s = text.strip()
    if s.endswith(" or"):
        s = s[:-3].strip()
    if not s or s.lower() in PLACEHOLDER_FORMS:
        return ""
    if s.startswith(
        (
            "or ",
            "e.g.",
            "Future ",
            "Two ",
            "Indicative ",
            "The ",
            "intransitive",
            "definite",
            "(",
            "-",
        )
    ):
        return ""
    if " " in s or "." in s or "," in s or ":" in s:
        return ""
    return s


def _clean_hu_adv_part(text: str) -> str:
    s = text.strip().split(" / ")[0].strip()
    s = TRAILING_PAREN_RE.sub("", s).strip()
    return _clean_hu_verb_str(s)


def extract_hu_verb_forms(raw_forms: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Normalizes Hungarian `hu-conj-*` verb tables:
      1. Keeps only the primary conjugation block (dropping secondary potential
         `-hat/-het` derivative tables that double the row count).
      2. Handles both clean non-shifted tables (e.g. `hu-conj-van`) and standard
         `hu-conj-*` tables where wiktextract tags rows `error-unrecognized-form`
         and shifts person/number column headers by 1 slot.
      3. Drops embedded English prose explanations, archaic past/future tenses,
         and multi-word analytic forms while keeping present/past indefinite &
         definite, conditional, imperative/subjunctive, and non-finite forms.
    """
    forms_list = list(raw_forms or [])
    block: List[Dict[str, Any]] = []
    seen_table = False
    in_first = False

    for fo in forms_list:
        t = set(fo.get("tags") or [])
        if "table-tags" in t:
            if seen_table:
                break
            seen_table = True
            in_first = True
            continue
        if "inflection-template" in t:
            continue
        if in_first:
            block.append(fo)

    if not block:
        return []

    clean: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, frozenset]] = set()

    def _add(form_str: str, tags: List[str], adv_part: bool = False) -> None:
        s = _clean_hu_adv_part(form_str) if adv_part else _clean_hu_verb_str(form_str)
        if not s:
            return
        key = (s, frozenset(tags))
        if key not in seen:
            seen.add(key)
            clean.append({"form": s, "tags": tags})

    is_clean = any(
        "indicative" in (fo.get("tags") or ())
        and "error-unrecognized-form" not in (fo.get("tags") or ())
        for fo in block
    )

    if is_clean:
        for fo in block:
            tags = [x for x in (fo.get("tags") or []) if x]
            t = set(tags)
            fstr = (fo.get("form") or "").strip()
            if not t or not fstr:
                continue
            if "adverbial" in t and "participle" in t:
                _add(fstr, ["adverbial", "participle", "present"], adv_part=True)
                continue
            if "noun-from-verb" in t:
                _add(fstr, ["noun-from-verb"])
                continue
            if "infinitive" in t:
                if not (t & {"first-person", "second-person", "third-person"}):
                    _add(fstr, ["infinitive"])
                continue
            if "participle" in t:
                if "present" in t:
                    _add(fstr, ["participle", "present"])
                elif "past" in t:
                    _add(fstr, ["participle", "past"])
                continue
            if "potential" in t or "causative" in t:
                continue
            if "formal" in t and "second-person" in t:
                continue
            pslot_tags = [
                x
                for x in tags
                if x
                in (
                    "first-person",
                    "second-person",
                    "third-person",
                    "singular",
                    "plural",
                )
            ]
            if len(pslot_tags) < 2:
                continue
            if "indicative" in t:
                tense = (
                    "past"
                    if "past" in t
                    else "future"
                    if "future" in t
                    else "present"
                    if "present" in t
                    else None
                )
                if not tense:
                    continue
                if "definite" in t:
                    if tense in ("present", "past"):
                        _add(fstr, [tense, "definite", *pslot_tags])
                else:
                    _add(fstr, [tense, *pslot_tags])
            elif "conditional" in t and "past" not in t and "definite" not in t:
                _add(fstr, ["conditional", *pslot_tags])
            elif (
                ("subjunctive" in t or "imperative" in t)
                and "past" not in t
                and "definite" not in t
            ):
                _add(fstr, ["imperative", *pslot_tags])
        return clean

    # Standard shifted `hu-conj-*` tables
    section = "pres_past"
    prev_tset: frozenset[str] = frozenset()
    got_inf = False
    got_part_pres = False
    got_part_past = False

    def _shifted_person_tags(tset: frozenset[str]) -> Optional[Tuple[str, ...]]:
        if "second-person-semantically" in tset or "formal" in tset:
            return None
        if "informal" in tset and "second-person" in tset and "singular" in tset:
            return ("first-person", "singular")
        if "third-person" in tset and "singular" in tset:
            return ("second-person", "singular")
        if "first-person" in tset and "plural" in tset:
            return ("third-person", "singular")
        if "informal" in tset and "second-person" in tset and "plural" in tset:
            return ("first-person", "plural")
        if "third-person" in tset and "plural" in tset:
            return ("second-person", "plural")
        if not (tset & {"first-person", "second-person", "third-person", "singular", "plural"}):
            return ("third-person", "plural")
        return None

    for fo in block:
        tags = [x for x in (fo.get("tags") or []) if x]
        tset = frozenset(tags)
        fstr = (fo.get("form") or "").strip()

        if fstr.startswith(("Future is expressed", "Two additional past")):
            section = "skip_archaic"
            prev_tset = tset
            continue
        if fstr.startswith("Indicative past forms followed by volna"):
            section = "imp"
            prev_tset = tset
            continue
        if fstr.startswith("Indicative past forms followed by l"):
            section = "non_finite"
            prev_tset = tset
            continue

        if section == "skip_archaic":
            if (
                tset
                == frozenset(
                    {
                        "error-unrecognized-form",
                        "indefinite",
                        "informal",
                        "second-person",
                        "singular",
                    }
                )
                and prev_tset != frozenset({"error-unrecognized-form", "future", "indefinite"})
            ):
                section = "cond"
            else:
                prev_tset = tset
                continue

        if section == "pres_past":
            if "indefinite" not in tset and "definite" not in tset:
                prev_tset = tset
                continue
            pt = _shifted_person_tags(tset)
            if pt:
                tense = "past" if "past" in tset else "present"
                if "definite" in tset:
                    _add(fstr, [tense, "definite", *pt])
                else:
                    _add(fstr, [tense, *pt])
        elif section == "cond":
            if "indefinite" in tset and "definite" not in tset and "future" not in tset:
                pt = _shifted_person_tags(tset)
                if pt:
                    _add(fstr, ["conditional", *pt])
        elif section == "imp":
            if "indefinite" in tset and "definite" not in tset:
                pt = _shifted_person_tags(tset)
                if pt:
                    _add(fstr, ["imperative", *pt])
        elif section == "non_finite":
            if "adverbial" in tset and "participle" in tset:
                _add(fstr, ["adverbial", "participle", "present"], adv_part=True)
            elif "noun-from-verb" in tset:
                _add(fstr, ["noun-from-verb"])
            elif not got_inf and tset == frozenset({"error-unrecognized-form", "infinitive"}):
                s = _clean_hu_verb_str(fstr)
                if s:
                    got_inf = True
                    _add(s, ["infinitive"])
            elif not got_part_pres and tset == frozenset({"error-unrecognized-form", "future"}):
                s = _clean_hu_verb_str(fstr)
                if s:
                    got_part_pres = True
                    _add(s, ["participle", "present"])
            elif (
                got_part_pres
                and not got_part_past
                and tset == frozenset({"error-unrecognized-form"})
            ):
                s = _clean_hu_verb_str(fstr)
                if s:
                    got_part_past = True
                    _add(s, ["participle", "past"])

        prev_tset = tset

    return clean


def extract_lt_verb_forms(
    raw_forms: Iterable[Dict[str, Any]], word: str = ""
) -> List[Dict[str, Any]]:
    """
    Normalizes Lithuanian `lt-conj-*` verb tables where finite rows are tagged
    `error-unrecognized-form` across 6 sequential tense/mood blocks (present,
    past, past frequentative [skipped], future, conditional, imperative), plus
    participle & half-participle blocks. Strips editorial pitch accents.
    """
    clean: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, frozenset]] = set()

    def _add(form_str: str, tags: List[str]) -> None:
        s = normalize_editorial_accents(form_str.strip(), "lt")
        if not s or s.lower() in PLACEHOLDER_FORMS or " " in s:
            return
        key = (s, frozenset(tags))
        if key not in seen:
            seen.add(key)
            clean.append({"form": s, "tags": tags})

    blocks: List[List[Dict[str, Any]]] = [[]]
    for fo in raw_forms or []:
        t = set(fo.get("tags") or [])
        if "table-tags" in t:
            blocks.append([])
            continue
        if "inflection-template" in t:
            continue
        blocks[-1].append(fo)

    headword = blocks[0]
    finite_rows = blocks[1] if len(blocks) > 1 else []

    # Split Block 1 into tense/mood sub-blocks terminated by (`plural`, `third-person`)
    subblocks: List[List[Tuple[str, frozenset[str]]]] = []
    cur: List[Tuple[str, frozenset[str]]] = []
    in_end_3p = False
    for fo in finite_rows:
        tset = frozenset(x for x in (fo.get("tags") or []) if x)
        fstr = (fo.get("form") or "").strip()
        is_3p = "plural" in tset and "third-person" in tset
        if in_end_3p and not is_3p:
            subblocks.append(cur)
            cur = []
            in_end_3p = False
        cur.append((fstr, tset))
        if is_3p:
            in_end_3p = True
    if cur:
        subblocks.append(cur)

    # Map standard 6-block layout: 0=pres, 1=past, 2=freq(skip), 3=fut, 4=cond, 5=imp
    block_tense_map = {
        0: "present",
        1: "past",
        3: "future",
        4: "conditional",
        5: "imperative",
    }
    has_finite = False
    for b_idx, sb in enumerate(subblocks):
        tense = block_tense_map.get(b_idx)
        if not tense:
            continue
        stage = 0  # 0=before 2s, 1=in 2s, 2=between 2s & 2p (3s+1p), 3=in 2p, 4=in 3p
        s1_list: List[str] = []
        s2_list: List[str] = []
        mid_list: List[str] = []
        p2_list: List[str] = []
        p3_list: List[str] = []
        for fstr, tset in sb:
            is_2s = "second-person" in tset and "plural" not in tset
            is_2p = "second-person" in tset and "plural" in tset
            is_3p = "third-person" in tset and "plural" in tset
            if is_3p:
                stage = 4
                p3_list.append(fstr)
            elif is_2p:
                stage = 3
                p2_list.append(fstr)
            elif is_2s:
                stage = 1
                s2_list.append(fstr)
            else:
                if stage == 0:
                    s1_list.append(fstr)
                elif stage in (1, 2):
                    stage = 2
                    mid_list.append(fstr)

        if tense == "imperative":
            if s2_list:
                _add(s2_list[0], ["imperative", "second-person", "singular"])
                has_finite = True
            # 1p imperative ends in -me / -mės (skipping 3rd-person te- permissive rows)
            imp_1p = next(
                (
                    f
                    for f in mid_list
                    if normalize_editorial_accents(f, "lt").endswith(("me", "mės"))
                ),
                None,
            )
            if imp_1p:
                _add(imp_1p, ["imperative", "first-person", "plural"])
            if p2_list:
                _add(p2_list[0], ["imperative", "second-person", "plural"])
        else:
            if s1_list:
                _add(s1_list[0], [tense, "first-person", "singular"])
                has_finite = True
            if s2_list:
                _add(s2_list[0], [tense, "second-person", "singular"])
            if len(mid_list) >= 1:
                _add(mid_list[0], [tense, "third-person", "singular"])
            if len(mid_list) >= 2:
                _add(mid_list[1], [tense, "first-person", "plural"])
            if p2_list:
                _add(p2_list[0], [tense, "second-person", "plural"])
            if p3_list:
                _add(p3_list[0], [tense, "third-person", "plural"])

    # Participles & adverbial half-participles from remaining blocks
    pres_act_cands: List[str] = []
    for extra_blk in blocks[2:]:
        for fo in extra_blk:
            tset = frozenset(x for x in (fo.get("tags") or []) if x)
            fstr = (fo.get("form") or "").strip()
            if not fstr or fstr.lower() in PLACEHOLDER_FORMS:
                continue
            if tset & {"frequentative", "necessitative", "adverbial-manner", "special", "future"}:
                continue
            if "adverbial" in tset and "half-participle" in tset:
                if "present" in tset:
                    _add(fstr, ["adverbial", "participle", "present"])
                elif "past" in tset:
                    _add(fstr, ["adverbial", "participle", "past"])
            elif "participle" in tset:
                if "active" in tset and "present" in tset:
                    pres_act_cands.append(fstr)
                elif "passive" in tset and "present" in tset:
                    _add(fstr, ["participle", "passive", "present"])
                elif "active" in tset and "past" in tset:
                    _add(fstr, ["active", "participle", "past"])
                elif "passive" in tset and "past" in tset:
                    _add(fstr, ["participle", "passive", "past"])

    if pres_act_cands:
        # Prefer standard full -ntis form (e.g. skaitantis) over short -ąs form (skaitąs)
        best_pres_part = next(
            (
                c
                for c in pres_act_cands
                if normalize_editorial_accents(c, "lt").endswith(("ntis", "ntysis"))
            ),
            pres_act_cands[0],
        )
        _add(best_pres_part, ["active", "participle", "present"])

    # Headword fallback when no conjugation table is present
    if not has_finite:
        for fo in headword:
            tset = frozenset(x for x in (fo.get("tags") or []) if x)
            fstr = (fo.get("form") or "").strip()
            if "canonical" in tset or _is_excluded_form_tags(tset, lang_code="lt", pos="verb"):
                continue
            if "present" in tset and "third-person" in tset:
                _add(fstr, ["present", "third-person", "singular"])
            elif "past" in tset and "third-person" in tset:
                _add(fstr, ["past", "third-person", "singular"])

    return clean


def extract_hi_verb_forms(
    raw_forms: Iterable[Dict[str, Any]], word: str = ""
) -> List[Dict[str, Any]]:
    """
    Normalizes Hindi `hi-conj` verb tables:
      1. Drops ~200+ multi-word periphrastic auxiliary rows (habitual/progressive/
         perfective compound tenses) by keeping only synthetic forms with at most
         as many spaces as the lemma (preserving conjunct verbs like `घृणा करना`).
      2. Drops untagged Latin romanization duplicates leaked inside `hi-conj`
         imperatives, Urdu script forms, counterfactual/presumptive/prospective
         bloat, and redundant formal 2p duplicates.
      3. Retains core learner forms: stem, oblique infinitive, conjunctive (`-के`),
         habitual & perfective participles (m/f), synthetic present (`होना`),
         simple past (`m_s`/`m_p`/`f_s`/`f_p`), synthetic future (m & f),
         subjunctive, and 3-level imperative (`तू`/`तुम`/`आप`).
    """
    max_spaces = word.strip().count(" ")
    clean: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, frozenset]] = set()
    conj_cands: List[str] = []
    imperf_rows: List[Tuple[str, str]] = []
    perf_rows: List[Tuple[str, str]] = []
    subj_pres_rows: List[Tuple[str, str]] = []
    subj_fut_rows: List[Tuple[str, str]] = []

    def _add(form_str: str, tags: List[str]) -> None:
        s = form_str.strip()
        if not s or s.lower() in PLACEHOLDER_FORMS:
            return
        key = (s, frozenset(tags))
        if key not in seen:
            seen.add(key)
            clean.append({"form": s, "tags": tags})

    def _hi_person_slot(tset: frozenset[str]) -> Optional[str]:
        if "formal" in tset:
            return None
        if "first-person" in tset and "singular" in tset:
            return "1s"
        if "second-person" in tset and "singular" in tset and "third-person" in tset:
            return "2s_3s"
        if "second-person" in tset and "plural" in tset and "first-person" not in tset and "third-person" not in tset:
            return "2p"
        if "first-person" in tset and "plural" in tset and "third-person" in tset:
            return "1p_3p"
        return None

    def _hi_gender_num_slot(tset: frozenset[str]) -> Optional[str]:
        if "formal" in tset:
            return None
        if "masculine" in tset:
            if "singular" in tset:
                return "m_s"
            if "plural" in tset:
                return "m_p"
        elif "feminine" in tset:
            if "singular" in tset and "first-person" in tset and "third-person" in tset:
                return "f_s"
            if "plural" in tset and "first-person" in tset and "third-person" in tset:
                return "f_p"
        return None

    for fo in raw_forms or []:
        tags = [t for t in (fo.get("tags") or []) if t]
        tset = frozenset(tags)
        fstr = (fo.get("form") or "").strip()
        if not tags or "canonical" in tset or "romanization" in tset:
            continue
        if _is_excluded_form_tags(tset, lang_code="hi", pos="verb"):
            continue
        if not fstr or fstr.lower() in PLACEHOLDER_FORMS or _is_ipa_string(fstr):
            continue
        if ASCII_LETTER_RE.search(fstr):
            continue
        if fstr.count(" ") > max_spaces:
            continue
        if tset & {"counterfactual", "presumptive", "agentive", "prospective", "progressive"}:
            continue

        if tset == frozenset({"stem"}):
            _add(fstr, ["hi-nf-stem"])
        elif tset == frozenset({"infinitive", "oblique"}):
            _add(fstr, ["hi-nf-inf_obl"])
        elif tset == frozenset({"conjunctive"}):
            conj_cands.append(fstr)
        elif tset == frozenset({"direct", "habitual", "masculine", "singular"}):
            _add(fstr, ["hi-nf-part_hab"])
        elif tset == frozenset({"feminine", "habitual", "singular"}):
            _add(fstr, ["hi-nf-part_hab_f"])
        elif tset == frozenset({"direct", "masculine", "perfective", "singular"}):
            _add(fstr, ["hi-nf-part_perf"])
        elif tset == frozenset({"feminine", "perfective", "singular"}):
            _add(fstr, ["hi-nf-part_perf_f"])
        elif "indicative" in tset and "present" in tset:
            ps = _hi_person_slot(tset)
            if ps:
                _add(fstr, [f"hi-pres-{ps}"])
        elif "indicative" in tset and "imperfect" in tset:
            gs = _hi_gender_num_slot(tset)
            if gs:
                imperf_rows.append((gs, fstr))
        elif "indicative" in tset and "perfect" in tset:
            gs = _hi_gender_num_slot(tset)
            if gs:
                perf_rows.append((gs, fstr))
        elif "indicative" in tset and "future" in tset:
            ps = _hi_person_slot(tset)
            if ps:
                if "masculine" in tset:
                    _add(fstr, [f"hi-fut-m-{ps}"])
                elif "feminine" in tset:
                    _add(fstr, [f"hi-fut-f-{ps}"])
        elif "subjunctive" in tset:
            ps = _hi_person_slot(tset)
            if ps:
                if "present" in tset:
                    subj_pres_rows.append((ps, fstr))
                elif "future" in tset:
                    subj_fut_rows.append((ps, fstr))
        elif "imperative" in tset and "present" in tset and "future" not in tset:
            if "second-person" in tset and "singular" in tset:
                _add(fstr, ["hi-imp-2s_int"])
            elif "formal" in tset and "second-person" in tset and "plural" in tset:
                _add(fstr, ["hi-imp-2p_pol"])
            elif (
                "second-person" in tset
                and "plural" in tset
                and "formal" not in tset
                and "third-person" not in tset
            ):
                _add(fstr, ["hi-imp-2p_fam"])

    if conj_cands:
        best_conj = next((c for c in conj_cands if c.endswith("के")), conj_cands[0])
        _add(best_conj, ["hi-nf-conj"])

    for gs, fstr in (imperf_rows if imperf_rows else perf_rows):
        _add(fstr, [f"hi-past-{gs}"])

    for ps, fstr in (subj_pres_rows if subj_pres_rows else subj_fut_rows):
        _add(fstr, [f"hi-subj-{ps}"])

    return clean


def extract_ar_verb_forms(raw_forms: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Normalizes Arabic `ar-conj` verb tables:
      1. Retains active past (perfective), active present/non-past (indicative),
         active imperative, verbal noun (maṣdar), and active/passive participles.
      2. Drops passive finite grids, dual conjugations, classical jussive &
         subjunctive mood grids, and duplicate feminine 1st-person rows
         (reducing ~135-496 raw forms down to ~27 clean learner forms).
    """
    clean: List[Dict[str, Any]] = []
    seen: Set[Tuple[str, frozenset]] = set()
    raw_list = list(raw_forms or [])
    has_conj = any(fo.get("source") == "conjugation" for fo in raw_list)

    def _add(form_str: str, tags: List[str]) -> None:
        s = form_str.strip()
        if not s or s.lower() in PLACEHOLDER_FORMS or _is_ipa_string(s):
            return
        key = (s, frozenset(tags))
        if key not in seen:
            seen.add(key)
            clean.append({"form": s, "tags": tags})

    def _ar_slot(tset: frozenset[str]) -> Optional[str]:
        if "dual" in tset:
            return None
        num = "s" if "singular" in tset else ("p" if "plural" in tset else None)
        if not num:
            return None
        if "first-person" in tset:
            if "feminine" in tset and "masculine" not in tset:
                return None
            return f"1{num}"
        g = "m" if "masculine" in tset else ("f" if "feminine" in tset else None)
        if not g:
            return None
        if "second-person" in tset:
            return f"2{num}_{g}"
        if "third-person" in tset:
            return f"3{num}_{g}"
        return None

    for fo in raw_list:
        tags = [t for t in (fo.get("tags") or []) if t]
        tset = frozenset(tags)
        fstr = (fo.get("form") or "").strip()
        src = fo.get("source")

        if not tags or "canonical" in tset or "romanization" in tset:
            continue
        if _is_excluded_form_tags(tset, lang_code="ar", pos="verb"):
            continue
        if not fstr or fstr.lower() in PLACEHOLDER_FORMS:
            continue

        if "noun-from-verb" in tset:
            _add(fstr, ["ar-nf-vn"])
            continue
        if "participle" in tset:
            if "active" in tset:
                _add(fstr, ["ar-nf-part_act"])
            elif "passive" in tset:
                _add(fstr, ["ar-nf-part_pass"])
            continue

        if src is None:
            if not has_conj:
                if tset == frozenset({"non-past"}):
                    _add(fstr, ["ar-pres-3s_m"])
                elif "first-person" in tset and "past" in tset and "singular" in tset:
                    _add(fstr, ["ar-past-1s"])
            continue

        if "passive" in tset or "dual" in tset or "jussive" in tset or "subjunctive" in tset:
            continue
        if "active" not in tset:
            continue
        slot = _ar_slot(tset)
        if not slot:
            continue
        if "past" in tset and "indicative" in tset:
            _add(fstr, [f"ar-past-{slot}"])
        elif "non-past" in tset and "indicative" in tset:
            _add(fstr, [f"ar-pres-{slot}"])
        elif "imperative" in tset:
            _add(fstr, [f"ar-imp-{slot}"])

    return clean


def _is_excluded_form_tags(
    tset: frozenset, lang_code: str = "", pos: str = ""
) -> bool:
    # In Japanese verbs, `['colloquial', 'imperative']` is the standard modern spoken imperative
    if (
        lang_code == "ja"
        and pos == "verb"
        and tset == frozenset({"colloquial", "imperative"})
    ):
        return False
    # Exclude Dutch partitive -s adjective variants while preserving Finnish/Estonian partitive case
    if "partitive" in tset and lang_code not in ("fi", "et"):
        return True
    if tset & EXCLUDED_FORM_TAGS:
        return True
    return any(t.startswith(EXCLUDED_FORM_PREFIXES) for t in tset)


def filter_forms(
    raw_forms: Iterable[Dict[str, Any]],
    pos: str,
    lang_code: str = "",
    word: str = "",
) -> List[Dict[str, Any]]:
    if lang_code == "tr" and pos == "verb":
        return extract_tr_verb_forms(raw_forms)
    if lang_code == "sk" and pos == "noun":
        return extract_sk_noun_forms(raw_forms)
    if lang_code == "sk" and pos == "verb":
        return extract_sk_verb_forms(raw_forms)
    if lang_code == "pl" and pos == "verb":
        return extract_pl_verb_forms(raw_forms)
    if lang_code == "hr" and pos == "verb":
        return extract_hr_verb_forms(raw_forms)
    if lang_code == "hu" and pos == "verb":
        return extract_hu_verb_forms(raw_forms)
    if lang_code == "lt" and pos == "verb":
        return extract_lt_verb_forms(raw_forms, word=word)
    if lang_code == "hi" and pos == "verb":
        return extract_hi_verb_forms(raw_forms, word=word)
    if lang_code == "ar" and pos == "verb":
        return extract_ar_verb_forms(raw_forms)

    cfg = LANGUAGES.get(lang_code, {})
    skip_templates: Set[str] = set(cfg.get("skip_inflection_templates") or ())
    accent_mode: Optional[str] = cfg.get("accent_normalization") or (
        "it" if cfg.get("strip_editorial_accents") else None
    )
    drop_latin_in_cyr = bool(cfg.get("drop_latin_in_cyrillic_tables")) and has_cyrillic(word)
    is_slavic = lang_code in SLAVIC_LANGS

    raw_list = list(raw_forms or [])
    has_lv_conj = lang_code == "lv" and pos == "verb" and any(
        fo.get("source") == "conjugation" for fo in raw_list
    )
    has_el_conj = lang_code == "el" and pos == "verb" and any(
        fo.get("source") == "conjugation" for fo in raw_list
    )
    has_el_active_conj = has_el_conj and any(
        fo.get("source") == "conjugation" and "active" in (fo.get("tags") or ())
        for fo in raw_list
    )

    candidates: List[Tuple[str, List[str], frozenset]] = []
    seen: Set[Tuple[str, frozenset]] = set()
    ja_seen_conj_tsets: Set[frozenset] = set()
    ko_seen_conj_tsets: Set[frozenset] = set()
    ko_conj_blocks = 0
    fi_inf_long_past_count = 0
    lt_adj_degree: Optional[str] = None
    lt_last_m_nom_sg: Optional[str] = None
    el_adj_deg_count = 0
    current_template: Optional[str] = None

    for f_obj in raw_list:
        tags = [t for t in (f_obj.get("tags") or []) if t]
        tset = frozenset(tags)
        form_str = (f_obj.get("form") or "").strip()
        src = f_obj.get("source")

        if "table-tags" in tset:
            current_template = None
            continue
        if "inflection-template" in tset:
            current_template = form_str
            if lang_code == "ko" and form_str.startswith("ko-conj"):
                ko_conj_blocks += 1
            continue
        if current_template and current_template in skip_templates:
            continue
        if lang_code == "ko" and ko_conj_blocks > 1 and current_template and current_template.startswith("ko-conj"):
            # Skip secondary honorific (-시-) conjugation blocks in Korean entries
            continue
        if not tags or "canonical" in tset:
            continue
        if not form_str or form_str.lower() in PLACEHOLDER_FORMS:
            continue

        # Recover Polish `pl-adecl` nominative rows mis-tagged `error-unrecognized-form`
        if (
            lang_code == "pl"
            and pos == "adj"
            and current_template == "pl-adecl"
            and "error-unrecognized-form" in tset
            and not (tset & OBLIQUE_CASE_TAGS)
        ):
            tags = [t for t in tags if t != "error-unrecognized-form"] + ["nominative"]
            tset = frozenset(tags)

        # Recover Latvian `infinitive` and `noun-from-verb` rows mis-tagged `error-unrecognized-form`
        if lang_code == "lv" and pos == "verb" and "error-unrecognized-form" in tset:
            if tset == frozenset({"error-unrecognized-form", "infinitive"}):
                tags = ["infinitive"]
                tset = frozenset(tags)
            elif tset == frozenset({"error-unrecognized-form", "noun-from-verb"}):
                tags = ["noun-from-verb"]
                tset = frozenset(tags)

        if _is_excluded_form_tags(tset, lang_code=lang_code, pos=pos):
            continue
        # Strip Lithuanian pitch/circumflex diacritics (incl. U+0303) before IPA char check
        if accent_mode == "lt":
            form_str = normalize_editorial_accents(form_str, "lt")
            if not form_str or form_str.lower() in PLACEHOLDER_FORMS:
                continue
        if _is_ipa_string(form_str):
            continue

        if is_slavic:
            if "romanization" in tset or "Cyrillic" in tset or "adjective" in tset:
                continue
            if form_str.startswith(("-", "^", "*")) or "✝" in form_str or ":" in form_str:
                continue
            if drop_latin_in_cyr and src in ("conjugation", "declension") and not has_cyrillic(form_str):
                continue
            form_str = _clean_slavic_form_str(form_str, lang_code, accent_mode)
            if not form_str:
                continue

            # Headword aspectual partner (`perfective` / `imperfective`) on Slavic verbs
            if pos == "verb" and src is None:
                if tset == frozenset({"perfective"}):
                    tags = ["aspect-pf"]
                    tset = frozenset(tags)
                elif tset == frozenset({"imperfective"}):
                    tags = ["aspect-impf"]
                    tset = frozenset(tags)
                else:
                    continue

            # Noun declension cleanup across Slavic
            if pos in ("noun", "name", "pron"):
                # Drop headword bare `['genitive']` summary rows without number
                if src is None and tset == frozenset({"genitive"}):
                    continue
                if "singular-only" in tset:
                    tags = ["singular" if t == "singular-only" else t for t in tags]
                    tset = frozenset(tags)
                elif "plural-only" in tset:
                    tags = ["plural" if t == "plural-only" else t for t in tags]
                    tset = frozenset(tags)

            # Slavic verb pruning per language
            if pos == "verb" and src is not None:
                if " " in form_str:
                    # Drop multi-word analytic tenses (ru буду читать, bg би бил, etc.)
                    continue
                if lang_code == "bg":
                    if "participle" in tset:
                        if "adverbial" in tset:
                            if not ("indefinite" in tset and "masculine" in tset):
                                continue
                            tags = ["adverbial", "participle", "present"]
                            tset = frozenset(tags)
                        elif not ("indefinite" in tset and "masculine" in tset):
                            continue
                        elif "imperfect" in tset and "past" in tset:
                            # Keep active aorist past participle, skip redundant imperfect participle
                            continue
                    elif "noun-from-verb" in tset:
                        if not ("indefinite" in tset and "neuter" in tset):
                            continue
                        tags = ["noun-from-verb"]
                        tset = frozenset(tags)
                    elif tset & {"conditional", "future", "perfect", "pluperfect"}:
                        continue
                elif lang_code == "cs":
                    if "transgressive" in tset:
                        continue
                    if "participle" in tset and "passive" in tset:
                        if "adjectival" in tset:
                            tags = ["participle", "passive", "past"]
                            tset = frozenset(tags)
                        elif not ("masculine" in tset and "singular" in tset and "inanimate" not in tset):
                            continue
                        else:
                            tags = ["participle", "passive", "past"]
                            tset = frozenset(tags)
                    elif "participle" in tset and "past" in tset:
                        if "inanimate" in tset:
                            continue
                        if "plural" in tset and "masculine" not in tset:
                            continue
                elif lang_code in ("ru", "uk"):
                    if "past" in tset and "plural" in tset and (tset & {"feminine", "neuter"}):
                        continue
                elif lang_code == "sl":
                    if "imperative" in tset:
                        if not (tset & {"first-person", "second-person", "third-person"}):
                            # Drop sl-infl-verb-2-pres participles mis-tagged imperative
                            continue
                        if "third-person" in tset or (
                            "first-person" in tset and "singular" in tset
                        ):
                            # Drop spanned 1s/3s/3d/3p cells in Slovene imperative tables
                            continue
                        if "neuter" in tset:
                            tags = [t for t in tags if t != "neuter"]
                            tset = frozenset(tags)
                    elif "l-participle" in tset:
                        if "dual" in tset:
                            continue
                        if "plural" in tset and "masculine" not in tset:
                            continue
                        if "converb" in tset:
                            tags = [t for t in tags if t != "converb"]
                            tset = frozenset(tags)
                    elif "converb" in tset:
                        continue

            # Slavic adjective declension grid pruning: keep comparative, superlative,
            # and nominative positive agreement forms only (drops 25-120+ oblique rows).
            if pos == "adj":
                # Bulgarian non-comparable `bg-adecl` blocks are mis-tagged `comparative` by
                # wiktextract; genuine Bulgarian comparatives always begin with `по-`.
                if (
                    lang_code == "bg"
                    and "comparative" in tset
                    and src == "declension"
                    and not form_str.lower().startswith("по-")
                ):
                    tags = [t for t in tags if t != "comparative"]
                    tset = frozenset(tags)
                if "comparative" in tset:
                    if src is None:
                        tags = ["comparative"]
                        tset = frozenset(tags)
                    elif lang_code == "bg" and tset == frozenset(
                        {"comparative", "indefinite", "masculine", "singular"}
                    ):
                        tags = ["comparative"]
                        tset = frozenset(tags)
                    elif (
                        "masculine" in tset
                        and "nominative" in tset
                        and "singular" in tset
                        and "definite" not in tset
                    ):
                        tags = ["comparative"]
                        tset = frozenset(tags)
                    else:
                        continue
                elif "superlative" in tset:
                    if src is None:
                        tags = ["superlative"]
                        tset = frozenset(tags)
                    elif lang_code == "bg" and tset == frozenset(
                        {"superlative", "indefinite", "masculine", "singular"}
                    ):
                        tags = ["superlative"]
                        tset = frozenset(tags)
                    elif (
                        "masculine" in tset
                        and "nominative" in tset
                        and "singular" in tset
                        and "definite" not in tset
                    ):
                        tags = ["superlative"]
                        tset = frozenset(tags)
                    else:
                        continue
                else:
                    if (tset & OBLIQUE_CASE_TAGS) or "dual" in tset:
                        continue
                    if lang_code == "bg":
                        if tset == frozenset(
                            {"definite", "masculine", "singular", "subjective"}
                        ):
                            tags = ["adj-m-def"]
                            tset = frozenset(tags)
                        elif "definite" in tset or "objective" in tset or "subjective" in tset:
                            continue
                        elif "masculine" in tset and "singular" in tset:
                            continue
                    elif lang_code == "hr":
                        if src is None and tset == frozenset({"definite"}):
                            tags = ["adj-m-def"]
                            tset = frozenset(tags)
                        elif "definite" in tset:
                            continue
                        elif "nominative" not in tset:
                            continue
                        elif "masculine" in tset and "singular" in tset:
                            continue
                        elif "plural" in tset and "masculine" not in tset:
                            continue
                    else:
                        if "nominative" not in tset:
                            continue
                        if "masculine" in tset and "singular" in tset:
                            continue
                        if lang_code == "cs":
                            if "inanimate" in tset or ("neuter" in tset and "plural" in tset):
                                continue
                            if "feminine" in tset and "singular" not in tset:
                                # Czech `['feminine', 'nominative']` is nominative plural (non-virile)
                                tags = ["nominative", "plural"]
                                tset = frozenset(tags)
                        elif lang_code == "sk":
                            if "nonvirile" in tset:
                                tags = ["nominative", "plural"]
                                tset = frozenset(tags)
                            elif "masculine" in tset and "virile" in tset:
                                tags = ["nominative", "plural", "virile"]
                                tset = frozenset(tags)
                        elif lang_code == "sl":
                            if "plural" in tset and "masculine" not in tset:
                                continue

        elif lang_code == "ja":
            if "romanization" in tset or "shinjitai" in tset or (tset & JA_EXCLUDED_STEM_TAGS):
                continue
            if tset in (
                frozenset({"hypothetical"}),
                frozenset({"hypothetical", "stem"}),
                frozenset({"continuative", "stem"}),
                frozenset({"imperative", "stem"}),
            ):
                continue
            if src in ("conjugation", "inflection"):
                # Skip romaji triplicates inside Japanese conjugation/inflection tables
                if form_str.isascii() or all(
                    ord(ch) < 0x0300 for ch in form_str if not ch.isspace()
                ):
                    continue
                # Keep only the primary (first) script form per tag combination
                if tset in ja_seen_conj_tsets:
                    continue
                ja_seen_conj_tsets.add(tset)
        elif lang_code == "ko":
            if "romanization" in tset or "hangeul" in tset:
                continue
            if pos in ("verb", "adj"):
                if "hanja" not in tset:
                    if tset not in KO_KEEP_CONJ_TAGSETS:
                        continue
                    if tset in ko_seen_conj_tsets:
                        continue
                    ko_seen_conj_tsets.add(tset)
        elif lang_code == "zh":
            if "romanization" in tset or (tset & ZH_NON_MANDARIN_TAGS):
                continue
        elif lang_code == "tr":
            # Skip raw tr-conj verb tables attached to non-verb (e.g. phrase) entries
            if current_template == "tr-conj":
                continue
            # Drop predicative copula (-dir) rows on Turkish nouns/names/adjectives
            if pos in ("noun", "name", "adj") and (
                tset & {"first-person", "second-person", "third-person"}
            ):
                continue
        elif lang_code in ("da", "sv"):
            if pos == "verb":
                if "perfect" in tset:
                    continue
                if "participle" in tset and "past" in tset and (
                    tset & {"common-gender", "neuter", "plural"}
                ):
                    continue
                if lang_code == "da":
                    if "participle" in tset and "past" in tset:
                        form_str = DA_PAREN_AUX_RE.sub("", form_str).strip()
                    elif "infinitive" in tset and form_str.startswith("at "):
                        form_str = form_str[3:].strip()
        elif lang_code == "nl":
            if pos == "verb":
                if "gerund" in tset or "formal" in tset or "Flanders" in tset:
                    continue
        elif lang_code == "fi":
            if pos in ("noun", "name", "pron"):
                # Drop redundant nominative/genitive accusative rows; keep true pronoun accusatives
                if "accusative" in tset and (tset & {"nominative", "genitive"}):
                    continue
                if pos in ("noun", "name") and (tset & FI_RARE_CASE_TAGS):
                    continue
            elif pos == "adj":
                if "comparative" in tset:
                    if src is None or ("nominative" in tset and "singular" in tset):
                        tags = ["comparative"]
                        tset = frozenset(tags)
                    else:
                        continue
                elif "superlative" in tset:
                    if src is None or ("nominative" in tset and "singular" in tset):
                        tags = ["superlative"]
                        tset = frozenset(tags)
                    else:
                        continue
                elif "accusative" in tset:
                    continue
                elif "genitive" in tset and "singular" in tset:
                    tags = ["adj-gen"]
                    tset = frozenset(tags)
                elif "partitive" in tset and "singular" in tset:
                    tags = ["adj-part"]
                    tset = frozenset(tags)
                elif "nominative" in tset and "plural" in tset:
                    tags = ["plural"]
                    tset = frozenset(tags)
                else:
                    continue
            elif pos == "verb":
                if " " in form_str:
                    continue
                if "noun-from-verb" in tset:
                    tags = ["noun-from-verb"]
                    tset = frozenset(tags)
                elif tset == frozenset({"infinitive-i-long", "past"}):
                    fi_inf_long_past_count += 1
                    if fi_inf_long_past_count == 1:
                        tags = ["active", "participle", "past"]
                    elif fi_inf_long_past_count == 2:
                        tags = ["participle", "passive", "past"]
                    else:
                        continue
                    tset = frozenset(tags)
                elif tset & ({"negative", "perfect", "pluperfect", "potential", "agent"} | FI_INF_OBLIQUE_CASE_TAGS):
                    continue
                elif "imperative" in tset and (
                    "third-person" in tset or "passive" in tset or ("first-person" in tset and "singular" in tset)
                ):
                    continue
        elif lang_code == "et":
            if pos in ("noun", "name", "pron"):
                if "accusative" in tset and (tset & {"nominative", "genitive"}):
                    continue
            elif pos == "adj":
                if "comparative" in tset:
                    tags = ["comparative"]
                    tset = frozenset(tags)
                elif "superlative" in tset:
                    tags = ["superlative"]
                    tset = frozenset(tags)
                elif "accusative" in tset:
                    continue
                elif "genitive" in tset and ("singular" in tset or src is None):
                    tags = ["adj-gen"]
                    tset = frozenset(tags)
                elif "partitive" in tset and ("singular" in tset or src is None):
                    tags = ["adj-part"]
                    tset = frozenset(tags)
                elif "nominative" in tset and "plural" in tset:
                    tags = ["plural"]
                    tset = frozenset(tags)
                else:
                    continue
            elif pos == "verb":
                if " " in form_str:
                    continue
                if tset & {"negative", "perfect", "pluperfect"}:
                    continue
                if "infinitive-ma" in tset:
                    if (tset & ET_INF_OBLIQUE_CASE_TAGS) or "passive" in tset:
                        continue
                elif "infinitive-da" in tset:
                    if "past" in tset:
                        continue
                elif "imperative" in tset and (
                    "third-person" in tset or "impersonal" in tset or ("first-person" in tset and "singular" in tset)
                ):
                    continue
        elif lang_code == "hu":
            if pos == "adj":
                if "comparative" in tset:
                    tags = ["comparative"]
                    tset = frozenset(tags)
                elif "superlative" in tset:
                    tags = ["superlative"]
                    tset = frozenset(tags)
                elif "nominative" in tset and "plural" in tset:
                    tags = ["plural"]
                    tset = frozenset(tags)
                else:
                    continue
        elif lang_code == "lt":
            if pos == "adj":
                if src is None:
                    if "comparative" in tset:
                        tags = ["comparative"]
                        tset = frozenset(tags)
                    elif "superlative" in tset:
                        tags = ["superlative"]
                        tset = frozenset(tags)
                    elif not (tset & {"feminine", "neuter", "plural"}):
                        continue
                else:
                    if "comparative" in tset:
                        if lt_adj_degree is None:
                            lt_adj_degree = "comp"
                        if (
                            lt_adj_degree == "comp"
                            and "masculine" in tset
                            and "nominative" in tset
                            and "singular" in tset
                        ):
                            tags = ["comparative"]
                            tset = frozenset(tags)
                            lt_adj_degree = "comp_done"
                        else:
                            continue
                    elif (
                        lt_adj_degree == "comp"
                        and "masculine" in tset
                        and "nominative" in tset
                        and "singular" in tset
                    ):
                        tags = ["comparative"]
                        tset = frozenset(tags)
                        lt_adj_degree = "comp_done"
                    elif "superlative" in tset:
                        if lt_adj_degree != "sup_done":
                            if (
                                "masculine" in tset
                                and "nominative" in tset
                                and "singular" in tset
                            ):
                                tags = ["superlative"]
                                tset = frozenset(tags)
                                lt_adj_degree = "sup_done"
                            elif lt_last_m_nom_sg:
                                form_str = lt_last_m_nom_sg
                                tags = ["superlative"]
                                tset = frozenset(tags)
                                lt_adj_degree = "sup_done"
                            else:
                                continue
                        else:
                            continue
                    elif (
                        lt_adj_degree == "comp_done"
                        and "masculine" in tset
                        and "nominative" in tset
                        and "singular" in tset
                    ):
                        lt_last_m_nom_sg = form_str
                        continue
                    elif lt_adj_degree is None:
                        if (tset & OBLIQUE_CASE_TAGS) or "definite" in tset:
                            continue
                        if "neuter" in tset:
                            tags = ["neuter"]
                            tset = frozenset(tags)
                        elif "nominative" not in tset:
                            continue
                        elif "masculine" in tset and "singular" in tset:
                            continue
                    else:
                        continue
        elif lang_code == "lv":
            if pos == "adj":
                if "comparative" in tset:
                    tags = ["comparative"]
                    tset = frozenset(tags)
                elif "superlative" in tset:
                    tags = ["superlative"]
                    tset = frozenset(tags)
                elif src is None and tset == frozenset({"definite"}):
                    tags = ["adj-m-def"]
                    tset = frozenset(tags)
                elif (
                    "definite" in tset
                    and "masculine" in tset
                    and "nominative" in tset
                    and "singular" in tset
                ):
                    tags = ["adj-m-def"]
                    tset = frozenset(tags)
                elif (tset & OBLIQUE_CASE_TAGS) or "definite" in tset:
                    continue
                elif "nominative" not in tset:
                    continue
                elif "masculine" in tset and "singular" in tset:
                    continue
            elif pos == "verb":
                if current_template == "lv-decl-part":
                    if (tset & OBLIQUE_CASE_TAGS) or "definite" in tset:
                        continue
                    if "nominative" not in tset:
                        continue
                    if "masculine" in tset and "singular" in tset:
                        continue
                    tags = ["lv-part-adj", *tags]
                    tset = frozenset(tags)
                else:
                    if form_str.lower() == "conjugation" or " " in form_str:
                        continue
                    if src is None and has_lv_conj:
                        continue
                    # Drop Latvian pronoun header cells (`es`, `tu`, `viņš`, ...)
                    if "indicative" in tset and not (
                        tset & {"present", "past", "future", "debitive"}
                    ):
                        continue
                    if "participle" in tset and "active" in tset and "past" in tset:
                        tags = ["active", "participle", "past"]
                        tset = frozenset(tags)
        elif lang_code == "ro":
            if form_str.startswith("equivalent "):
                form_str = form_str[len("equivalent "):].strip()
                if not form_str:
                    continue
            if pos == "verb":
                if "infinitive" in tset and form_str.startswith("a "):
                    form_str = form_str[2:].strip()
                elif (
                    src is None
                    and "subjunctive" in tset
                    and not (tset & {"singular", "plural"})
                ):
                    continue
        elif lang_code == "el":
            if "romanization" in tset or "literally" in tset or "abbreviation" in tset:
                continue
            if form_str.startswith(("-", "\u2011", "–", "—")) or form_str.endswith(("'", "’")):
                continue
            if pos == "adj":
                if (tset & {"comparative", "superlative"}):
                    if "masculine" in tset and "nominative" in tset and "singular" in tset:
                        el_adj_deg_count += 1
                        if el_adj_deg_count == 1:
                            tags = ["comparative"]
                        elif el_adj_deg_count == 2:
                            tags = ["superlative"]
                        else:
                            continue
                        tset = frozenset(tags)
                    elif src is None and "comparative" in tset:
                        tags = ["comparative"]
                        tset = frozenset(tags)
                    elif src is None and "superlative" in tset:
                        tags = ["superlative"]
                        tset = frozenset(tags)
                    else:
                        continue
                else:
                    if (tset & OBLIQUE_CASE_TAGS) or "dual" in tset:
                        continue
                    if src == "declension" and "nominative" not in tset:
                        continue
                    if "masculine" in tset and "singular" in tset:
                        continue
            elif pos == "verb":
                if current_template == "el-decl-adj":
                    if (tset & OBLIQUE_CASE_TAGS) or "dual" in tset or (tset & {"comparative", "superlative"}):
                        continue
                    if src == "declension" and "nominative" not in tset:
                        continue
                    if "masculine" in tset and "singular" in tset:
                        continue
                    tags = ["el-part-adj", *tags]
                    tset = frozenset(tags)
                else:
                    if " " in form_str:
                        continue
                    if tset & {"future", "continuative", "progressive"}:
                        continue
                    if src is None:
                        if tset == frozenset({"passive"}):
                            tags = ["el-nf-pass_pres"]
                            tset = frozenset(tags)
                        elif tset == frozenset({"passive", "past"}):
                            tags = ["el-nf-pass_past"]
                            tset = frozenset(tags)
                        elif tset == frozenset({"participle", "passive", "perfect"}):
                            tags = ["el-nf-part_pass"]
                            tset = frozenset(tags)
                        elif not has_el_conj and tset == frozenset({"past"}):
                            tags = ["aorist", "first-person", "singular"]
                            tset = frozenset(tags)
                        elif not has_el_conj and tset == frozenset({"imperfect"}):
                            tags = ["imperfect", "first-person", "singular"]
                            tset = frozenset(tags)
                        else:
                            continue
                    else:
                        if "participle" in tset:
                            if "active" in tset and "present" in tset:
                                tags = ["el-nf-part_pres"]
                                tset = frozenset(tags)
                            elif "passive" in tset and "past" in tset:
                                tags = ["el-nf-part_pass"]
                                tset = frozenset(tags)
                            else:
                                continue
                        elif "infinitive-aorist" in tset:
                            if has_el_active_conj and "passive" in tset:
                                continue
                            tags = ["el-nf-inf_aor"]
                            tset = frozenset(tags)
                        elif has_el_active_conj and "passive" in tset:
                            # On active verbs, keep only passive present 1s & passive past 1s as non-finite links
                            if "first-person" in tset and "singular" in tset and "indicative" in tset:
                                if "present" in tset:
                                    tags = ["el-nf-pass_pres"]
                                    tset = frozenset(tags)
                                elif "past" in tset and "perfective" in tset:
                                    tags = ["el-nf-pass_past"]
                                    tset = frozenset(tags)
                                else:
                                    continue
                            else:
                                continue
            elif pos in ("noun", "name", "pron"):
                if "dative" in tset:
                    continue
                if src is None and tset == frozenset({"neuter"}):
                    continue
        elif lang_code == "hi":
            if "romanization" in tset or pos == "suffix":
                continue
            if pos == "adj":
                if "comparative" in tset:
                    tags = ["comparative"]
                    tset = frozenset(tags)
                elif "superlative" in tset:
                    tags = ["superlative"]
                    tset = frozenset(tags)
                elif (
                    ("direct" in tset and "feminine" in tset and "singular" in tset)
                    or (src is None and tset == frozenset({"feminine"}))
                ):
                    tags = ["hi-adj-f"]
                    tset = frozenset(tags)
                elif "direct" in tset and "masculine" in tset and "plural" in tset:
                    tags = ["hi-adj-m-obl-pl"]
                    tset = frozenset(tags)
                else:
                    continue
            elif pos in ("noun", "name", "pron"):
                if "adessive" in tset:
                    continue
                if "formal" in tset and "plural" in tset:
                    tags = ["plural"]
                    tset = frozenset(tags)
        elif lang_code == "ar":
            if tset & {"romanization", "construct", "paucal", "Classical", "unknown"}:
                continue
            if pos not in ("noun", "name", "pron", "verb", "adj"):
                continue
            if pos in ("noun", "name", "pron"):
                if src == "declension":
                    if "dual" in tset:
                        if "indefinite" in tset and "nominative" in tset:
                            tags = ["ar-du-nom"]
                            tset = frozenset(tags)
                        elif "indefinite" in tset and "informal" in tset:
                            tags = ["ar-du-obl"]
                            tset = frozenset(tags)
                        else:
                            continue
                    elif "informal" in tset and ("indefinite" in tset or "definite" in tset):
                        num = "pl" if "plural" in tset else "sg"
                        st = "def" if "definite" in tset else "indef"
                        tags = [f"ar-{num}-{st}"]
                        tset = frozenset(tags)
                    else:
                        continue
                else:
                    if tset & {"nominative", "accusative", "genitive"}:
                        continue
                    if "singulative" in tset:
                        tags = ["ar-sing"]
                        tset = frozenset(tags)
                    elif "collective" in tset:
                        tags = ["ar-coll"]
                        tset = frozenset(tags)
                    elif "dual" in tset:
                        tags = ["ar-du-nom"]
                        tset = frozenset(tags)
                    elif not (tset & {"plural", "feminine", "masculine"}):
                        continue
            elif pos == "adj":
                if "elative" in tset:
                    tags = ["comparative"]
                    tset = frozenset(tags)
                elif src is None:
                    if "dual" in tset or "informal" in tset:
                        continue
                    if not (tset & {"feminine", "masculine", "plural", "common"}):
                        continue
                else:
                    # Fallback from declension table: informal indefinite feminine & plurals only
                    if "informal" not in tset or "indefinite" not in tset or "dual" in tset:
                        continue
                    if "masculine" in tset and "singular" in tset:
                        continue
                    if "feminine" in tset and "singular" in tset:
                        tags = ["feminine"]
                        tset = frozenset(tags)
                    elif "masculine" in tset and "plural" in tset:
                        tags = ["masculine", "plural"]
                        tset = frozenset(tags)
                    elif "feminine" in tset and "plural" in tset:
                        tags = ["feminine", "plural"]
                        tset = frozenset(tags)
                    else:
                        continue
        elif lang_code == "vi":
            if "romanization" in tset:
                continue
            if not (pos == "noun" and "classifier" in tset):
                continue
        elif lang_code == "id":
            if tset & {"root", "causative", "abbreviation", "acronym", "initialism", "used-in-the-form"}:
                continue
            if pos == "verb":
                if "nominative" in tset:
                    continue
                if not (tset & {"active", "passive", "imperative", "jussive"}):
                    continue
            elif pos == "adj":
                if not (tset & {"comparative", "superlative", "equative"}):
                    continue
            elif pos in ("noun", "name", "pron"):
                if tset != frozenset({"plural"}):
                    continue

        if pos == "adj" and not is_slavic and lang_code not in ("fi", "et", "hu", "lt", "lv", "el", "hi", "ar", "id"):
            if lang_code == "nl":
                # Keep bare comparative/superlative and single inflected (-e) positive form
                if tset == frozenset({"definite", "positive"}):
                    pass
                elif tset & ADJ_EXCLUDED_GRID_TAGS:
                    continue
                elif (tset & {"comparative", "superlative"}) and (
                    tset & CASE_GENDER_NUMBER_TAGS
                ):
                    continue
            elif lang_code in ("da", "sv"):
                # Keep positive neuter & positive plural while dropping degree declension grids
                if "positive" in tset and (
                    ("neuter" in tset and "singular" in tset)
                    or ("plural" in tset and "masculine" not in tset)
                ):
                    pass
                elif tset == frozenset({"attributive", "plural"}):
                    pass
                elif tset & ADJ_EXCLUDED_GRID_TAGS:
                    continue
                elif (tset & {"comparative", "superlative"}) and (
                    tset & CASE_GENDER_NUMBER_TAGS
                ):
                    continue
            else:
                if tset & ADJ_EXCLUDED_GRID_TAGS:
                    continue
                if (tset & {"comparative", "superlative"}) and (
                    tset & CASE_GENDER_NUMBER_TAGS
                ):
                    continue

        if accent_mode and not is_slavic and accent_mode != "lt":
            form_str = normalize_editorial_accents(form_str, accent_mode)

        # Guard against malformed Wiktionary article-split rows (e.g. 'der'/'die' attached to 'CIA')
        if pos in ("noun", "name") and form_str.lower() in BARE_ARTICLES:
            continue
        dedup_key = (form_str, tset)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        candidates.append((form_str, tags, tset))

    by_form: Dict[str, List[frozenset]] = defaultdict(list)
    for form_str, _, tset in candidates:
        by_form[form_str].append(tset)

    clean_forms: List[Dict[str, Any]] = []
    for form_str, tags, tset in candidates:
        if tset and any(
            tset < other and ("negative" in tset) == ("negative" in other)
            for other in by_form[form_str]
        ):
            continue
        item: Dict[str, Any] = {"form": form_str}
        if tags:
            item["tags"] = tags
        clean_forms.append(item)
    return clean_forms


def _extract_person_slot(tset: Set[str]) -> Optional[str]:
    num = (
        "s"
        if "singular" in tset
        else ("d" if "dual" in tset else ("p" if "plural" in tset else None))
    )
    if not num:
        return None
    if "first-person" in tset:
        return f"1{num}"
    if "second-person" in tset:
        if num == "s" and ("vos-form" in tset or "with-vos" in tset):
            return "2s_vos"
        return f"2{num}"
    if "third-person" in tset:
        return f"3{num}"
    return None


def structure_forms(
    clean_forms: List[Dict[str, Any]],
    pos: str,
    word: str,
    lang_code: str = "",
    unmapped_out: Optional[List[Tuple[str, Tuple[str, ...]]]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, str]]]:
    """
    Converts flat `clean_forms` into:
      - `headline`: promoted top-level keys (`plural`, `comparative`, `superlative`,
        `principal`, `feminine`, `masculine`, `counter`, plus `scripts` map for
        script variants extracted from `forms[]`)
      - `inflections`: grouped `{group_key: {slot_key: surface_form}}`
    """
    headline: Dict[str, Any] = {}
    form_scripts: Dict[str, str] = {}
    inflections: Dict[str, Dict[str, str]] = defaultdict(dict)
    plural_from_table = False

    def _put(group: str, slot: str, form: str) -> None:
        if slot not in inflections[group]:
            inflections[group][slot] = form

    def _record_unmapped(form: str, tags: List[str]) -> None:
        if unmapped_out is not None:
            unmapped_out.append((form, tuple(tags)))

    for f_obj in clean_forms:
        form = f_obj["form"]
        tags = f_obj.get("tags") or []
        tset = set(tags)

        # Chinese script counterparts (Simplified / Traditional)
        if "Simplified-Chinese" in tset:
            if form != word and "hans" not in form_scripts:
                form_scripts["hans"] = form
            continue
        if "Traditional-Chinese" in tset:
            if form != word and "hant" not in form_scripts:
                form_scripts["hant"] = form
            continue

        # Japanese, Korean & Vietnamese noun counters/classifiers / Korean hanja script counterpart
        if lang_code in ("ja", "ko") and "counter" in tset:
            if "counter" not in headline:
                headline["counter"] = form
            continue
        if lang_code == "vi" and "classifier" in tset:
            if "counter" not in headline:
                headline["counter"] = form
            continue
        if lang_code == "ko" and "hanja" in tset:
            if form != word and "hanja" not in form_scripts:
                form_scripts["hanja"] = form
            continue

        if "comparative" in tset:
            if "comparative" not in headline or (
                " " in headline["comparative"] and " " not in form
            ):
                headline["comparative"] = form
            continue
        if "superlative" in tset:
            if "superlative" not in headline or (
                " " in headline["superlative"] and " " not in form
            ):
                headline["superlative"] = form
            continue

        # Korean verbs and adjectives
        if lang_code == "ko" and pos in ("verb", "adj"):
            if "indicative" in tset and "non-past" in tset:
                if "polite" in tset:
                    _put("ko_pres", "formal" if "formal" in tset else "polite", form)
                else:
                    _put("ko_pres", "plain" if "formal" in tset else "informal", form)
            elif "indicative" in tset and "past" in tset:
                if "polite" in tset:
                    _put("ko_past", "formal" if "formal" in tset else "polite", form)
                else:
                    _put("ko_past", "plain" if "formal" in tset else "informal", form)
            elif "conjunctive" in tset:
                _put("ko_forms", "conj", form)
            elif "causative" in tset:
                _put("ko_forms", "cause", form)
            elif "conditional" in tset:
                _put("ko_forms", "cond", form)
            elif "imperative" in tset:
                _put("ko_forms", "imp", form)
            elif "hortative" in tset:
                _put("ko_forms", "hort", form)
            elif "noun-from-verb" in tset:
                _put("ko_forms", "nom", form)
            elif "determiner" in tset:
                if "present" in tset:
                    _put("ko_forms", "det_pres", form)
                elif "past" in tset:
                    _put("ko_forms", "det_past", form)
                elif "future" in tset:
                    _put("ko_forms", "det_fut", form)
            else:
                _record_unmapped(form, tags)
            continue

        # Danish & Swedish verbs (voice-based, no person/number inflection)
        if lang_code in ("da", "sv") and pos == "verb":
            if "participle" in tset:
                if "present" in tset:
                    _put("non_finite", "part_pres", form)
                elif "past" in tset:
                    _put("non_finite", "part_past", form)
                elif "gerund" in tset:
                    _put("non_finite", "ger", form)
                else:
                    _record_unmapped(form, tags)
                continue
            if "gerund" in tset:
                _put("non_finite", "ger", form)
                continue
            vgrp = "passive" if "passive" in tset else "active"
            if "infinitive" in tset:
                _put(vgrp, "inf", form)
            elif "supine" in tset:
                _put(vgrp, "supine", form)
            elif "present" in tset:
                _put(vgrp, "pres", form)
            elif "past" in tset or "preterite" in tset:
                _put(vgrp, "past", form)
            elif "imperative" in tset:
                _put(vgrp, "imp", form)
            else:
                _record_unmapped(form, tags)
            continue

        # Danish & Swedish nouns (indefinite/definite x nominative/genitive x sg/pl)
        if lang_code in ("da", "sv") and pos in ("noun", "name", "pron"):
            if tset & {"definite", "indefinite", "nominative", "genitive"}:
                num_grp = "pl" if "plural" in tset else "sg"
                is_gen = "genitive" in tset
                is_def = "definite" in tset
                slot = (
                    "gen_def"
                    if (is_gen and is_def)
                    else "gen_indef"
                    if is_gen
                    else "def"
                    if is_def
                    else "indef"
                )
                _put(num_grp, slot, form)
                if num_grp == "pl" and slot == "indef" and "plural" not in headline:
                    headline["plural"] = form
                continue

        # Japanese verbs and adjectives
        if lang_code == "ja":
            if pos == "verb":
                if "formal" in tset:
                    _put("ja_basic", "polite", form)
                elif "perfective" in tset or "past" in tset:
                    _put("ja_basic", "past", form)
                elif "continuative" in tset and "negative" in tset:
                    _put("ja_basic", "neg_cont", form)
                elif "negative" in tset:
                    _put("ja_basic", "negative", form)
                elif "conjunctive" in tset:
                    _put("ja_basic", "te", form)
                elif "continuative" in tset or "stem" in tset:
                    _put("ja_basic", "stem", form)
                elif "potential" in tset:
                    _put("ja_voice", "potential", form)
                elif "passive" in tset:
                    _put("ja_voice", "passive", form)
                elif "causative" in tset:
                    _put("ja_voice", "causative", form)
                elif "volitional" in tset:
                    _put("ja_voice", "volitional", form)
                elif "conditional" in tset:
                    _put("ja_voice", "conditional", form)
                elif "imperative" in tset:
                    _put("ja_voice", "imperative", form)
                else:
                    _record_unmapped(form, tags)
                continue

            if pos == "adj":
                if "formal" in tset:
                    if "negative" in tset and "past" in tset:
                        _put("ja_polite", "neg_past", form)
                    elif "negative" in tset:
                        _put("ja_polite", "neg", form)
                    elif "past" in tset:
                        _put("ja_polite", "past", form)
                    else:
                        _put("ja_polite", "pres", form)
                elif "informal" in tset:
                    if "negative" in tset and "past" in tset:
                        _put("ja_plain", "neg_past", form)
                    elif "negative" in tset:
                        _put("ja_plain", "neg", form)
                    elif "past" in tset:
                        _put("ja_plain", "past", form)
                    else:
                        _record_unmapped(form, tags)
                elif "conjunctive" in tset:
                    _put("ja_adj_other", "te", form)
                elif "conditional" in tset and "past" in tset:
                    _put("ja_adj_other", "cond_past", form)
                elif "conditional" in tset:
                    _put("ja_adj_other", "cond", form)
                elif "adverbial" in tset:
                    _put("ja_adj_other", "adv", form)
                elif "adnominal" in tset:
                    _put("ja_adj_other", "adnom", form)
                elif "volitional" in tset:
                    _put("ja_adj_other", "vol", form)
                elif "noun-from-adj" in tset:
                    _put("ja_adj_other", "noun", form)
                elif "past" in tset:
                    _put("ja_plain", "past", form)
                else:
                    _record_unmapped(form, tags)
                continue

        if pos == "verb":
            # Hindi normalized verb tags
            if lang_code == "hi":
                tag0 = tags[0] if tags else ""
                if tag0.startswith("hi-nf-"):
                    _put("non_finite", tag0[6:], form)
                elif tag0.startswith("hi-pres-"):
                    _put("pres_ind", tag0[8:], form)
                elif tag0.startswith("hi-past-"):
                    _put("past_ind", tag0[8:], form)
                elif tag0.startswith("hi-fut-m-"):
                    _put("fut_ind", tag0[9:], form)
                elif tag0.startswith("hi-fut-f-"):
                    _put("fut_f", tag0[9:], form)
                elif tag0.startswith("hi-subj-"):
                    _put("subj_pres", tag0[8:], form)
                elif tag0.startswith("hi-imp-"):
                    _put("imp", tag0[7:], form)
                else:
                    _record_unmapped(form, tags)
                continue

            # Arabic normalized verb tags
            if lang_code == "ar":
                tag0 = tags[0] if tags else ""
                if tag0.startswith("ar-nf-"):
                    _put("non_finite", tag0[6:], form)
                elif tag0.startswith("ar-past-"):
                    _put("past_ind", tag0[8:], form)
                elif tag0.startswith("ar-pres-"):
                    _put("pres_ind", tag0[8:], form)
                elif tag0.startswith("ar-imp-"):
                    _put("imp", tag0[7:], form)
                else:
                    _record_unmapped(form, tags)
                continue

            # Indonesian voice-based verb forms
            if lang_code == "id":
                if "passive" in tset and "reflexive" in tset:
                    _put("voice", "pass_ter", form)
                elif "active" in tset:
                    _put("voice", "act", form)
                elif "passive" in tset:
                    _put("voice", "pass", form)
                elif "imperative" in tset:
                    _put("voice", "imp", form)
                elif "jussive" in tset:
                    _put("voice", "juss", form)
                else:
                    _record_unmapped(form, tags)
                continue

            # Greek standalone participle entries (`el-decl-adj`) & non-finite / aspectual forms
            if lang_code == "el":
                if "el-part-adj" in tset:
                    if "neuter" in tset and "plural" in tset:
                        _put("adj_forms", "np", form)
                    elif "feminine" in tset and "plural" in tset:
                        _put("adj_forms", "fp", form)
                    elif "masculine" in tset and "plural" in tset:
                        _put("adj_forms", "mp", form)
                    elif "feminine" in tset:
                        _put("adj_forms", "f", form)
                    elif "neuter" in tset:
                        _put("adj_forms", "n", form)
                    continue
                tag0 = tags[0] if tags else ""
                if tag0.startswith("el-nf-"):
                    _put("non_finite", tag0[6:], form)
                    continue
                pslot_el = _extract_person_slot(tset)
                if "imperative" in tset:
                    grp_el = "imp_impf" if "imperfective" in tset else "imp"
                    if pslot_el:
                        _put(grp_el, pslot_el, form)
                    elif "plural" in tset:
                        _put(grp_el, "2p", form)
                    else:
                        _put(grp_el, "2s", form)
                    continue
                if "dependent" in tset and pslot_el:
                    _put("dep", pslot_el, form)
                    continue
                if "imperfect" in tset and pslot_el:
                    _put("impf_ind", pslot_el, form)
                    continue
                if ("past" in tset or "aorist" in tset) and pslot_el:
                    _put("aorist", pslot_el, form)
                    continue
                if "present" in tset and pslot_el:
                    _put("pres_ind", pslot_el, form)
                    continue
                _record_unmapped(form, tags)
                continue

            # Latvian standalone participle entries (`lv-decl-part`)
            if "lv-part-adj" in tset:
                if "feminine" in tset and "plural" in tset:
                    _put("adj_forms", "fp", form)
                elif "masculine" in tset and "plural" in tset:
                    _put("adj_forms", "mp", form)
                elif "feminine" in tset:
                    _put("adj_forms", "f", form)
                continue

            # Slavic aspectual counterpart (`aspect: {pf|impf: form}`)
            if "aspect-pf" in tset:
                _put("aspect", "pf", form)
                continue
            if "aspect-impf" in tset:
                _put("aspect", "impf", form)
                continue

            pslot = _extract_person_slot(tset)
            if pslot is None and lang_code == "nl" and "plural" in tset:
                pslot = "pl"
            if pslot is None and lang_code == "fi" and "passive" in tset and "participle" not in tset:
                pslot = "pass"
            if pslot is None and lang_code == "et" and "impersonal" in tset and "participle" not in tset:
                pslot = "impers"

            if "infinitive-da" in tset and lang_code == "et":
                _put("non_finite", "inf_da", form)
                continue
            if "infinitive" in tset:
                if pslot:
                    _put("inf_pers", pslot, form)
                else:
                    _put("non_finite", "inf", form)
                continue
            if "supine" in tset and lang_code == "sl":
                _put("non_finite", "supine", form)
                continue
            if "debitive" in tset and lang_code == "lv":
                _put("non_finite", "deb", form)
                continue
            if "noun-from-verb" in tset and (
                lang_code in ("tr", "fi", "hu", "lv") or lang_code in SLAVIC_LANGS
            ):
                _put("non_finite", "vn", form)
                continue

            # Polish synthetic past slots (`pl-slot-1s_m`, ..., `impersonal`)
            if lang_code == "pl" and "past" in tset:
                if "impersonal" in tset:
                    _put("past_ind", "impers", form)
                    continue
                pl_slot = next((t[8:] for t in tset if t.startswith("pl-slot-")), None)
                if pl_slot:
                    _put("past_ind", pl_slot, form)
                    continue

            # Slavic l-participle / gender-marked past (`m`, `f`, `n`, `pl`)
            if lang_code in SLAVIC_LANGS and (
                "l-participle" in tset
                or (
                    "past" in tset
                    and (
                        (lang_code == "cs" and "participle" in tset and "passive" not in tset)
                        or (lang_code in ("ru", "uk", "sk", "hr") and "participle" not in tset and not pslot and "passive" not in tset and "active" not in tset and "adverbial" not in tset)
                    )
                )
            ):
                if "plural" in tset:
                    _put("past_ind", "pl", form)
                elif "masculine" in tset:
                    _put("past_ind", "m", form)
                elif "feminine" in tset:
                    _put("past_ind", "f", form)
                elif "neuter" in tset:
                    _put("past_ind", "n", form)
                else:
                    _record_unmapped(form, tags)
                continue

            # Adverbial & active/passive participles (Slavic, Baltic, Uralic)
            if (lang_code in SLAVIC_LANGS or lang_code in ("fi", "et", "hu", "lt", "lv")) and (
                "participle" in tset
                or (
                    lang_code == "uk"
                    and (tset & {"adverbial", "active", "passive"})
                    and not pslot
                )
            ):
                if "adverbial" in tset:
                    if "past" in tset:
                        _put("non_finite", "adv_past", form)
                    else:
                        _put("non_finite", "adv_pres", form)
                    continue
                if "passive" in tset:
                    if "present" in tset:
                        _put("non_finite", "part_pass_pres", form)
                    else:
                        _put("non_finite", "part_pass", form)
                    continue
                if "present" in tset or ("active" in tset and "past" not in tset):
                    _put("non_finite", "part_pres", form)
                    continue
                if "past" in tset:
                    _put("non_finite", "part_past", form)
                    continue

            if "participle" in tset:
                if "present" in tset:
                    _put("non_finite", "part_pres", form)
                    continue
                if "past" in tset:
                    if not (tset & {"feminine", "plural"}):
                        _put("non_finite", "part_past", form)
                    continue
                if "future" in tset:
                    _put("non_finite", "part_fut", form)
                    continue
            if "gerund" in tset:
                _put("non_finite", "ger", form)
                continue

            if "imperative" in tset:
                grp = "imp_neg" if "negative" in tset else "imp"
                if pslot:
                    _put(grp, pslot, form)
                elif "singular" in tset:
                    _put(grp, "2s", form)
                elif "plural" in tset:
                    _put(grp, "2p", form)
                else:
                    _put(grp, "base", form)
                continue

            if "subjunctive" in tset or "subjunctive-i" in tset or "subjunctive-ii" in tset:
                if "subjunctive-i" in tset:
                    grp = "subj_1"
                elif "subjunctive-ii" in tset:
                    grp = "subj_2"
                elif "imperfect" in tset or "past" in tset:
                    grp = "subj_impf"
                elif "future" in tset:
                    grp = "subj_fut"
                else:
                    grp = "subj_pres"
                if pslot:
                    _put(grp, pslot, form)
                    continue

            if "continuative" in tset and pslot:
                _put("pres_cont", pslot, form)
                continue
            if "aorist" in tset and pslot:
                _put("aorist", pslot, form)
                continue
            if "inferential" in tset and pslot:
                _put("past_inf", pslot, form)
                continue
            if "necessitative" in tset and pslot:
                _put("nec", pslot, form)
                continue
            if "optative" in tset and pslot:
                _put("opt", pslot, form)
                continue
            if "conditional" in tset:
                if pslot:
                    _put("cond", pslot, form)
                    continue
                if lang_code == "lv":
                    _put("cond", "base", form)
                    continue
            if "pluperfect" in tset and pslot:
                _put("plup_ind", pslot, form)
                continue
            if "imperfect" in tset and pslot:
                _put("impf_ind", pslot, form)
                continue
            if "preterite" in tset and pslot:
                _put("pret_ind", pslot, form)
                continue
            if lang_code == "ro" and "perfect" in tset and "indicative" in tset and pslot:
                _put("pret_ind", pslot, form)
                continue
            if "future" in tset and pslot:
                _put("fut_ind", pslot, form)
                continue
            if "past" in tset:
                if lang_code == "hu" and "definite" in tset and pslot:
                    _put("past_def", pslot, form)
                else:
                    _put("past_ind", pslot or "base", form)
                continue
            if "present" in tset and pslot:
                if lang_code == "hu" and "definite" in tset:
                    _put("pres_def", pslot, form)
                else:
                    _put("pres_ind", pslot, form)
                continue
            # Czech `být`/`jít` and Ukrainian biaspectual verbs emit synthetic future
            # rows with person+number tags only.
            if lang_code in ("cs", "uk") and pslot and tset <= {"first-person", "second-person", "third-person", "singular", "plural"}:
                _put("fut_ind", pslot, form)
                continue
            _record_unmapped(form, tags)
            continue

        if pos in ("noun", "name", "pron"):
            # Hindi 3-case noun paradigm (`direct`, `oblique`, `vocative` x sg/pl)
            if lang_code == "hi":
                hi_case = (
                    "dir"
                    if "direct" in tset
                    else "obl"
                    if "oblique" in tset
                    else "voc"
                    if "vocative" in tset
                    else None
                )
                if hi_case:
                    num_grp = "pl" if "plural" in tset else "sg"
                    _put(num_grp, hi_case, form)
                    if num_grp == "pl" and hi_case == "dir" and not plural_from_table:
                        headline["plural"] = form
                        plural_from_table = True
                    continue

            # Arabic pausal indefinite/definite + dual + singulative/collective noun paradigm
            if lang_code == "ar":
                tag0 = tags[0] if tags else ""
                if tag0 == "ar-sg-indef":
                    _put("sg", "indef", form)
                    continue
                if tag0 == "ar-sg-def":
                    _put("sg", "def", form)
                    continue
                if tag0 == "ar-pl-indef":
                    _put("pl", "indef", form)
                    if not plural_from_table:
                        headline["plural"] = form
                        plural_from_table = True
                    continue
                if tag0 == "ar-pl-def":
                    _put("pl", "def", form)
                    continue
                if tag0 == "ar-du-nom":
                    _put("du", "nom", form)
                    continue
                if tag0 == "ar-du-obl":
                    _put("du", "obl", form)
                    continue
                if tag0 == "ar-sing":
                    _put("sg", "sing", form)
                    continue
                if tag0 == "ar-coll":
                    _put("sg", "coll", form)
                    continue

            # Bulgarian definiteness / count-form / vocative noun paradigm
            if lang_code == "bg":
                num_grp = "pl" if "plural" in tset else "sg"
                if "count-form" in tset:
                    _put(num_grp, "count", form)
                    continue
                if "vocative" in tset:
                    _put(num_grp, "voc", form)
                    continue
                if "definite" in tset:
                    if "subjective" in tset:
                        _put(num_grp, "def_subj", form)
                    elif "objective" in tset:
                        _put(num_grp, "def_obj", form)
                    else:
                        _put(num_grp, "def", form)
                    continue
                if "indefinite" in tset:
                    _put(num_grp, "indef", form)
                    if num_grp == "pl" and "plural" not in headline:
                        headline["plural"] = form
                    continue

            # Romanian definiteness x case + vocative noun paradigm
            if lang_code == "ro":
                num_grp = "pl" if "plural" in tset else "sg"
                if "vocative" in tset:
                    _put(num_grp, "voc", form)
                    continue
                if tset & {"definite", "indefinite"}:
                    is_def = "definite" in tset
                    is_gd = bool(tset & {"dative", "genitive"})
                    slot = (
                        "gen_dat_def"
                        if (is_gd and is_def)
                        else "gen_dat_indef"
                        if is_gd
                        else "def"
                        if is_def
                        else "indef"
                    )
                    _put(num_grp, slot, form)
                    if num_grp == "pl" and slot == "indef" and not plural_from_table:
                        headline["plural"] = form
                        plural_from_table = True
                    continue

            # Uralic case paradigm (`fi`, `et`, `hu`)
            if lang_code in ("fi", "et", "hu"):
                u_case = next((URALIC_CASE_MAP[t] for t in tags if t in URALIC_CASE_MAP), None)
                if u_case:
                    num_grp = "pl" if "plural" in tset else "sg"
                    _put(num_grp, u_case, form)
                    if num_grp == "pl" and u_case == "nom" and not plural_from_table:
                        headline["plural"] = form
                        plural_from_table = True
                    continue

            case_key = (
                "nom"
                if "nominative" in tset
                else "gen"
                if "genitive" in tset
                else "dat"
                if "dative" in tset
                else "acc"
                if "accusative" in tset
                else "voc"
                if "vocative" in tset
                else "loc"
                if "locative" in tset
                else "prep"
                if "prepositional" in tset
                else "ins"
                if "instrumental" in tset
                else "abl"
                if "ablative" in tset
                else None
            )
            if case_key:
                num_grp = "du" if "dual" in tset else ("pl" if "plural" in tset else "sg")
                _put(num_grp, case_key, form)
                if num_grp == "pl" and case_key == "nom" and not plural_from_table:
                    headline["plural"] = form
                    plural_from_table = True
                continue
            if "plural" in tset:
                if "plural" not in headline:
                    headline["plural"] = form
                continue
            # Gendered noun counterparts (e.g., Lehrer -> Lehrerin, profesor -> profesora)
            if "canonical" not in tset and form.lower() != word.lower():
                if "feminine" in tset and "feminine" not in headline:
                    headline["feminine"] = form
                    continue
                if "masculine" in tset and "masculine" not in headline:
                    headline["masculine"] = form
                    continue
            _record_unmapped(form, tags)
            continue

        if pos == "adj":
            if lang_code == "hi":
                if "hi-adj-f" in tset:
                    _put("adj_forms", "f", form)
                    continue
                if "hi-adj-m-obl-pl" in tset:
                    _put("adj_forms", "m_obl_pl", form)
                    continue
                _record_unmapped(form, tags)
                continue
            if lang_code == "id":
                if "equative" in tset:
                    _put("adj_forms", "eq", form)
                    continue
                _record_unmapped(form, tags)
                continue
            if lang_code == "el":
                if "neuter" in tset and "plural" in tset:
                    _put("adj_forms", "np", form)
                    continue
                if "feminine" in tset and "plural" in tset:
                    _put("adj_forms", "fp", form)
                    continue
                if "masculine" in tset and "plural" in tset:
                    _put("adj_forms", "mp", form)
                    continue
                if "feminine" in tset:
                    _put("adj_forms", "f", form)
                    continue
                if "neuter" in tset:
                    _put("adj_forms", "n", form)
                    continue
                if "plural" in tset:
                    _put("adj_forms", "pl", form)
                    continue
                _record_unmapped(form, tags)
                continue
            if lang_code == "ar":
                if "feminine" in tset and "plural" in tset:
                    _put("adj_forms", "fp", form)
                    continue
                if "masculine" in tset and "plural" in tset:
                    _put("adj_forms", "mp", form)
                    continue
                if "feminine" in tset:
                    _put("adj_forms", "f", form)
                    continue
                if "plural" in tset:
                    _put("adj_forms", "pl", form)
                    continue
                _record_unmapped(form, tags)
                continue
            if lang_code in ("fi", "et"):
                if "adj-gen" in tset:
                    _put("adj_forms", "gen", form)
                    continue
                if "adj-part" in tset:
                    _put("adj_forms", "part", form)
                    continue
                if "plural" in tset:
                    _put("adj_forms", "pl", form)
                    continue
                _record_unmapped(form, tags)
                continue
            if lang_code == "hu":
                if "plural" in tset:
                    _put("adj_forms", "pl", form)
                    continue
                _record_unmapped(form, tags)
                continue
            if lang_code in ("lt", "lv"):
                if "adj-m-def" in tset:
                    _put("adj_forms", "m_def", form)
                    continue
                if "feminine" in tset and "plural" in tset:
                    _put("adj_forms", "fp", form)
                    continue
                if "masculine" in tset and "plural" in tset:
                    _put("adj_forms", "mp", form)
                    continue
                if "feminine" in tset:
                    _put("adj_forms", "f", form)
                    continue
                if "neuter" in tset:
                    _put("adj_forms", "n", form)
                    continue
                if "plural" in tset:
                    _put("adj_forms", "pl", form)
                    continue
                _record_unmapped(form, tags)
                continue
            if lang_code in SLAVIC_LANGS:
                if "adj-m-def" in tset:
                    _put("adj_forms", "m_def", form)
                    continue
                if "plural" in tset:
                    if ("virile" in tset or ("animate" in tset and "masculine" in tset)) and lang_code in ("cs", "pl", "sk"):
                        _put("adj_forms", "pl_vir", form)
                    else:
                        _put("adj_forms", "pl", form)
                    continue
                if "feminine" in tset:
                    _put("adj_forms", "f", form)
                    continue
                if "neuter" in tset:
                    _put("adj_forms", "n", form)
                    continue
                if "masculine" in tset and "nominative" in tset:
                    continue
                _record_unmapped(form, tags)
                continue
            if lang_code == "nl" and "definite" in tset and "positive" in tset:
                _put("adj_forms", "infl", form)
                continue
            if lang_code in ("da", "sv"):
                if "neuter" in tset:
                    _put("adj_forms", "n", form)
                    continue
                if "plural" in tset:
                    _put("adj_forms", "pl", form)
                    continue
            if "before-vowel" in tset:
                _put("adj_forms", "m_prevocalic", form)
                continue
            if "feminine" in tset and "plural" in tset:
                _put("adj_forms", "fp", form)
                continue
            if "masculine" in tset and "plural" in tset:
                _put("adj_forms", "mp", form)
                continue
            if "feminine" in tset:
                _put("adj_forms", "f", form)
                continue
            if "plural" in tset:
                _put("adj_forms", "pl", form)
                continue
            if "strong" in tset and "nominative" in tset:
                continue
            _record_unmapped(form, tags)
            continue

        _record_unmapped(form, tags)

    if pos == "verb":
        if lang_code == "ja":
            jb = inflections.get("ja_basic", {})
            parts = [
                p
                for p in (jb.get("polite"), jb.get("past"), jb.get("te"))
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "ko":
            parts = [
                p
                for p in (
                    inflections.get("ko_pres", {}).get("polite"),
                    inflections.get("ko_past", {}).get("polite"),
                    inflections.get("ko_forms", {}).get("conj"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code in ("da", "sv"):
            act = inflections.get("active", {})
            nf = inflections.get("non_finite", {})
            parts = [
                p
                for p in (
                    act.get("pres"),
                    act.get("past"),
                    act.get("supine") or nf.get("part_past"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "tr":
            parts = [
                p
                for p in (
                    inflections.get("pres_cont", {}).get("3s"),
                    inflections.get("aorist", {}).get("3s"),
                    inflections.get("past_ind", {}).get("3s"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "bg":
            parts = [
                p
                for p in (
                    inflections.get("pres_ind", {}).get("3s"),
                    inflections.get("aorist", {}).get("1s"),
                    inflections.get("non_finite", {}).get("part_past"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code in SLAVIC_LANGS:
            pres_or_fut = inflections.get("pres_ind") or inflections.get("fut_ind") or {}
            past_grp = inflections.get("past_ind") or {}
            parts = [
                p
                for p in (
                    pres_or_fut.get("1s"),
                    pres_or_fut.get("3s"),
                    past_grp.get("m") or past_grp.get("3s_m"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "fi":
            parts = [
                p
                for p in (
                    inflections.get("pres_ind", {}).get("1s"),
                    inflections.get("past_ind", {}).get("1s"),
                    inflections.get("non_finite", {}).get("part_past"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "et":
            parts = [
                p
                for p in (
                    inflections.get("non_finite", {}).get("inf_da"),
                    inflections.get("pres_ind", {}).get("1s"),
                    inflections.get("past_ind", {}).get("1s"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "hu":
            parts = [
                p
                for p in (
                    inflections.get("non_finite", {}).get("inf"),
                    inflections.get("pres_ind", {}).get("1s"),
                    inflections.get("past_ind", {}).get("3s"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "lt":
            parts = [
                p
                for p in (
                    inflections.get("pres_ind", {}).get("3s"),
                    inflections.get("past_ind", {}).get("3s"),
                    inflections.get("fut_ind", {}).get("3s"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "lv":
            parts = [
                p
                for p in (
                    inflections.get("pres_ind", {}).get("1s"),
                    inflections.get("past_ind", {}).get("1s"),
                    inflections.get("fut_ind", {}).get("1s"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "ro":
            parts = [
                p
                for p in (
                    inflections.get("pres_ind", {}).get("1s"),
                    inflections.get("pres_ind", {}).get("3s"),
                    inflections.get("non_finite", {}).get("part_past"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "el":
            parts = [
                p
                for p in (
                    inflections.get("aorist", {}).get("1s")
                    or inflections.get("impf_ind", {}).get("1s"),
                    inflections.get("dep", {}).get("1s"),
                    inflections.get("non_finite", {}).get("part_pass"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "hi":
            nf = inflections.get("non_finite", {})
            parts = [
                p
                for p in (
                    nf.get("stem"),
                    nf.get("part_hab"),
                    nf.get("part_perf"),
                )
                if p and p.lower() != word.lower()
            ]
        elif lang_code == "ar":
            nf = inflections.get("non_finite", {})
            parts = [
                p
                for p in (
                    inflections.get("pres_ind", {}).get("3s_m"),
                    nf.get("vn"),
                    nf.get("part_act"),
                )
                if p and strip_arabic_diacritics(p) != strip_arabic_diacritics(word)
            ]
        elif lang_code == "id":
            vc = inflections.get("voice", {})
            parts = [
                p
                for p in (vc.get("act"), vc.get("pass"))
                if p and p.lower() != word.lower()
            ]
        else:
            p1 = inflections.get("pres_ind", {}).get("3s") or inflections.get(
                "pres_ind", {}
            ).get("1s")
            p2 = (
                inflections.get("past_ind", {}).get("3s")
                or inflections.get("past_ind", {}).get("base")
                or inflections.get("pret_ind", {}).get("1s")
            )
            p3 = (
                inflections.get("non_finite", {}).get("part_past")
                or inflections.get("non_finite", {}).get("ger")
                or inflections.get("non_finite", {}).get("part_pres")
            )
            parts = [p for p in (p1, p2, p3) if p and p.lower() != word.lower()]
        if parts:
            headline["principal"] = list(dict.fromkeys(parts))

    if form_scripts:
        headline["scripts"] = form_scripts

    final_inflections = {g: slots for g, slots in inflections.items() if slots}
    return headline, final_inflections


def extract_clean_category_names(raw_categories: Iterable[Any]) -> List[str]:
    result: List[str] = []
    seen: Set[str] = set()
    for cat in raw_categories or []:
        name = cat.get("name", "") if isinstance(cat, dict) else str(cat)
        name = name.strip()
        if not name:
            continue
        if any(bad in name.lower() for bad in CATEGORY_BLOCKLIST_SUBSTRINGS):
            continue
        name = LANG_PREFIX_RE.sub("", name).strip()
        if not name or len(name.split()) != 1:
            continue
        key = name.lower()
        if key not in seen:
            seen.add(key)
            result.append(name)
    return result


def _extract_word_list(
    items: Iterable[Any],
    exclude_lower: Optional[str] = None,
    accent_mode: Optional[str] = None,
) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    meta_headers = {"phrases", "see also", "derived terms", "related terms", "synonyms", "antonyms"}
    for item in items or []:
        w = item.get("word", "") if isinstance(item, dict) else str(item)
        w = w.strip()
        if not w or w.startswith(("For pronunciation", "Alternative spelling", "[", "【")):
            continue
        if w.lower() in meta_headers:
            continue
        if accent_mode:
            w = normalize_editorial_accents(w, accent_mode).strip()
        if DEVANAGARI_RE.search(w):
            w = TRAILING_PAREN_RE.sub("", w).strip()
        if not w:
            continue
        wl = w.lower()
        if exclude_lower and wl == exclude_lower:
            continue
        if wl not in seen:
            seen.add(wl)
            out.append(w)
    return out


def compute_summed_lemma_zipf(
    word: str, clean_forms: List[Dict[str, Any]], lang_code: str
) -> float:
    """
    Computes total lexeme Zipf frequency by summing linear probabilities across
    the deduplicated set `{lemma} U {canonical inflected surface forms}` and
    converting back via log10(total_prob * 1e9). For languages where wordfreq
    already merges script variants (e.g. zh), uses the lemma probability directly.
    """
    wf_lc = _wf_lang(lang_code)
    if wf_lc not in AVAILABLE_WORDFREQ_LANGS:
        return 0.0
    cfg = LANGUAGES.get(lang_code, {})
    if not cfg.get("sum_form_zipf", True):
        z = zipf_frequency(word, wf_lc)
        return round(z, 2) if z > 0 else 0.0
    strip_ar = bool(cfg.get("strip_arabic_diacritics_for_lookup"))
    base = strip_arabic_diacritics(word.lower()) if strip_ar else word.lower()
    surface_forms = {base}
    for f_obj in clean_forms:
        if any(t in NON_INFLECTION_TAGS for t in (f_obj.get("tags") or ())):
            continue
        f_str = f_obj.get("form", "").strip()
        if f_str and " " not in f_str:
            norm = strip_arabic_diacritics(f_str.lower()) if strip_ar else f_str.lower()
            if norm:
                surface_forms.add(norm)
    total_prob = sum(word_frequency(f, wf_lc) for f in surface_forms)
    return round(math.log10(total_prob * 1e9), 2) if total_prob > 0 else 0.0


def select_best_sense(
    raw_senses: Iterable[Dict[str, Any]],
    tatoeba_examples: Optional[List[str]] = None,
    meta_out: Optional[Dict[str, Any]] = None,
    lang_code: str = "",
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    scored: List[Tuple[float, int, Dict[str, Any], Optional[str], List[str]]] = []
    use_tatoeba = bool(tatoeba_examples)
    all_wikt_examples: List[str] = []

    for idx, s in enumerate(raw_senses or []):
        glosses = [
            g.strip()
            for g in (s.get("glosses") or [])
            if isinstance(g, str) and g.strip()
        ]
        if not glosses:
            continue
        s_tags = [t for t in (s.get("tags") or []) if t]
        tset = set(s_tags)

        score = 100.0 - 2.0 * idx
        if s.get("form_of") or s.get("alt_of"):
            score -= 200.0
        if tset & HEAVY_PENALTY_SENSE_TAGS:
            score -= 100.0
        if tset & MODERATE_PENALTY_SENSE_TAGS:
            score -= 30.0
        if (
            lang_code == "zh"
            and (tset & ZH_NON_MANDARIN_TAGS)
            and "Mandarin" not in tset
        ):
            score -= 30.0
        if (
            lang_code == "hr"
            and (tset & HR_NON_CROATIAN_TAGS)
            and "Croatia" not in tset
            and "Ijekavian" not in tset
        ):
            score -= 30.0
        if glosses[0].lower().startswith(META_GLOSS_PREFIXES):
            score -= 20.0
        if len(glosses[0]) > 180:
            score -= 5.0

        gender: Optional[str] = None
        register: Optional[str] = None
        regions: List[str] = []
        remaining_tags: List[str] = []
        for t in s_tags:
            if t in GENDER_TAG_MAP:
                gender = gender or GENDER_TAG_MAP[t]
            elif t in REGISTER_TAGS:
                register = register or t
            elif t[0].isupper() and t != "Internet":
                if t not in regions:
                    regions.append(t)
            elif t.startswith(EXCLUDED_FORM_PREFIXES):
                continue
            elif t not in SENSE_TAG_STRIP:
                remaining_tags.append(t)

        s_examples: List[str] = []
        if not use_tatoeba:
            for ex in s.get("examples") or []:
                txt = (ex.get("text") if isinstance(ex, dict) else str(ex)) or ""
                txt = " ".join(txt.split()).strip()
                if txt:
                    s_examples.append(txt)
                    if len(all_wikt_examples) < MAX_EXAMPLES:
                        all_wikt_examples.append(txt)

        clean_s: Dict[str, Any] = {"glosses": glosses}
        if register:
            clean_s["register"] = register
        if regions:
            clean_s["region"] = regions
        if remaining_tags:
            clean_s["tags"] = remaining_tags
        scored.append((score, idx, clean_s, gender, s_examples))

    if not scored:
        if meta_out is not None:
            meta_out["selected_index"] = -1
        return None, None

    scored.sort(key=lambda item: (-item[0], item[1]))
    _, win_idx, best_sense, gender, win_examples = scored[0]
    if meta_out is not None:
        meta_out["selected_index"] = win_idx

    if use_tatoeba:
        best_sense["examples"] = tatoeba_examples[:MAX_EXAMPLES]
    else:
        chosen_ex = (
            win_examples[:MAX_EXAMPLES]
            if win_examples
            else all_wikt_examples[:MAX_EXAMPLES]
        )
        if chosen_ex:
            best_sense["examples"] = chosen_ex

    return best_sense, gender


def transform_entry(
    entry: Dict[str, Any],
    lang_code: str,
    clean_sents: List[Tuple[int, str, str, float]],
    token_to_sents: Dict[str, List[int]],
    diagnostics_out: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], float, List[Tuple[int, str]]]:
    """
    Returns:
      (structured_entry_dict, clean_forms, zipf_score, tatoeba_attributions)
    """
    word = (entry.get("word") or "").strip()
    word_lower = word.lower()
    pos = (entry.get("pos") or "").strip()
    wf_lc = _wf_lang(lang_code)
    has_wf = wf_lc in AVAILABLE_WORDFREQ_LANGS

    cfg = LANGUAGES.get(lang_code, {})
    raw_forms = entry.get("forms") or []
    clean_forms = filter_forms(raw_forms, pos=pos, lang_code=lang_code, word=word)
    zipf = compute_summed_lemma_zipf(word, clean_forms, lang_code)
    unmapped_forms: Optional[List[Tuple[str, Tuple[str, ...]]]] = (
        [] if diagnostics_out is not None else None
    )
    headline, inflections = structure_forms(
        clean_forms, pos=pos, word=word, lang_code=lang_code, unmapped_out=unmapped_forms
    )

    scripts: Dict[str, str] = {}
    scripts_mode = cfg.get("extract_scripts")
    if scripts_mode == "ja":
        kana, latn = extract_ja_reading_and_romanization(entry)
        if kana:
            scripts["kana"] = kana
        if latn:
            scripts["latn"] = latn
    elif scripts_mode == "zh":
        pinyin = extract_zh_pinyin(entry)
        if pinyin:
            scripts["pinyin"] = pinyin
    elif scripts_mode == "ko":
        latn = extract_ko_romanization(entry)
        if latn:
            scripts["latn"] = latn
    elif scripts_mode == "romanization":
        latn = extract_romanization_script(entry)
        if latn:
            scripts["latn"] = latn
    elif scripts_mode == "arabic":
        vocalized, latn = extract_arabic_scripts(entry)
        if vocalized:
            scripts["vocalized"] = vocalized
        if latn:
            scripts["latn"] = latn
    elif scripts_mode == "id":
        diac = extract_id_diacritic_script(entry)
        if diac:
            scripts["diacritic"] = diac
    elif scripts_mode == "cyrillic":
        stressed, latn = extract_cyrillic_scripts(entry, lang_code=lang_code)
        if stressed:
            scripts["stressed"] = stressed
        if latn:
            scripts["latn"] = latn
    for sk, sval in (headline.get("scripts") or {}).items():
        if sk not in scripts:
            scripts[sk] = sval

    canonical_gender, canonical_aspects = extract_canonical_meta(entry, lang_code=lang_code)

    tat_sents, tat_attrs = select_tatoeba_examples(
        word=word,
        clean_forms=clean_forms,
        lang_code=lang_code,
        clean_sents=clean_sents,
        token_to_sents=token_to_sents,
    )

    raw_senses = entry.get("senses") or []
    raw_antonyms: List[Any] = list(entry.get("antonyms") or [])
    raw_synonyms: List[Any] = list(entry.get("synonyms") or [])
    raw_related: List[Any] = (
        list(entry.get("hyponyms") or [])
        + list(entry.get("related") or [])
        + list(entry.get("derived") or [])
    )
    raw_categories: List[Any] = list(entry.get("categories") or [])
    had_wikt_ex = False
    for s in raw_senses:
        if not had_wikt_ex and s.get("examples"):
            had_wikt_ex = True
        raw_antonyms.extend(s.get("antonyms") or [])
        raw_synonyms.extend(s.get("synonyms") or [])
        raw_related.extend(s.get("hyponyms") or [])
        raw_related.extend(s.get("related") or [])
        raw_related.extend(s.get("derived") or [])
        raw_categories.extend(s.get("categories") or [])

    sense_meta: Optional[Dict[str, Any]] = {} if diagnostics_out is not None else None
    best_sense, gender = select_best_sense(
        raw_senses,
        tatoeba_examples=tat_sents,
        meta_out=sense_meta,
        lang_code=lang_code,
    )
    if gender is None and canonical_gender is not None:
        gender = canonical_gender
    if best_sense and pos == "verb" and canonical_aspects:
        stags = list(best_sense.get("tags") or [])
        for asp in canonical_aspects:
            if asp not in stags:
                stags.append(asp)
        if stags:
            best_sense["tags"] = stags

    if diagnostics_out is not None:
        diagnostics_out["raw_form_count"] = len(raw_forms)
        diagnostics_out["unmapped_forms"] = unmapped_forms or []
        diagnostics_out["raw_sense_count"] = len(raw_senses)
        diagnostics_out["selected_sense_index"] = (
            sense_meta.get("selected_index", -1) if sense_meta else -1
        )
        diagnostics_out["had_wikt_ex"] = had_wikt_ex
        diagnostics_out["used_tatoeba_ex"] = bool(tat_sents)

    accent_mode: Optional[str] = cfg.get("accent_normalization") or (
        "it" if cfg.get("strip_editorial_accents") else None
    )
    antonyms = _extract_word_list(
        raw_antonyms, exclude_lower=word_lower, accent_mode=accent_mode
    )[:MAX_ANTONYMS]
    synonyms = _extract_word_list(
        raw_synonyms, exclude_lower=word_lower, accent_mode=accent_mode
    )[:MAX_SYNONYMS]
    related = _extract_word_list(
        raw_related, exclude_lower=word_lower, accent_mode=accent_mode
    )
    if has_wf and len(related) > MAX_RELATED_WORDS:
        related.sort(key=lambda w: zipf_frequency(w, wf_lc), reverse=True)
    related = related[:MAX_RELATED_WORDS]
    categories = extract_clean_category_names(raw_categories)

    out: Dict[str, Any] = {"word": word, "pos": pos}
    if zipf > 0:
        out["zipf"] = zipf
    if scripts:
        out["scripts"] = scripts
    if (
        pos == "noun"
        and gender
        and ("gender", gender) in LABEL_CATALOG.get(lang_code, {})
    ):
        out["gender"] = gender
    for hk in (
        "plural",
        "feminine",
        "masculine",
        "comparative",
        "superlative",
        "principal",
        "counter",
    ):
        if hk in headline:
            out[hk] = headline[hk]
    if best_sense:
        out["sense"] = best_sense
    if inflections:
        out["inflections"] = inflections
    if synonyms:
        out["synonyms"] = synonyms
    if antonyms:
        out["antonyms"] = antonyms
    if related:
        out["related"] = related
    if categories:
        out["categories"] = categories

    return out, clean_forms, zipf, tat_attrs


# ---------------------------------------------------------------------------
# SQLite generation, compression, attribution, and manifest updates
# ---------------------------------------------------------------------------


def init_sqlite(db_path: Path) -> sqlite3.Connection:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA page_size = 4096;")
    conn.execute("PRAGMA journal_mode = OFF;")
    conn.execute("PRAGMA synchronous = OFF;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.executescript(
        """
        CREATE TABLE meta (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE labels (
            scope      TEXT NOT NULL,
            key        TEXT NOT NULL,
            sort_order INTEGER NOT NULL,
            label      TEXT NOT NULL,
            native_cue TEXT,
            PRIMARY KEY (scope, key)
        );

        CREATE TABLE lemmas (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            word       TEXT NOT NULL,
            word_lower TEXT NOT NULL,
            pos        TEXT NOT NULL,
            gender     TEXT,
            zipf       REAL NOT NULL DEFAULT 0.0,
            entry_json TEXT NOT NULL
        );

        CREATE TABLE form_lookup (
            surface_lower TEXT NOT NULL,
            lemma_id      INTEGER NOT NULL
        );
        """
    )
    return conn


def build_pack_labels(
    lang_code: str,
    used_keys: Set[Tuple[str, str]],
    fallback_out: Optional[List[Tuple[str, str]]] = None,
) -> List[Tuple[str, str, int, str, Optional[str]]]:
    catalog = LABEL_CATALOG.get(lang_code, {})
    rows: List[Tuple[str, str, int, str, Optional[str]]] = []
    for scope, key in sorted(used_keys):
        if (scope, key) in catalog:
            sort_order, label, native_cue = catalog[(scope, key)]
        else:
            sort_order, label, native_cue = (999, key.replace("_", " ").title(), None)
            if fallback_out is not None:
                fallback_out.append((scope, key))
        rows.append((scope, key, sort_order, label, native_cue))
    rows.sort(key=lambda r: (r[0], r[2], r[1]))
    return rows


def write_attribution_file(
    dest: Path,
    lang_code: str,
    lang_name: str,
    pack_version: str,
    tatoeba_contributors: Set[str],
    tatoeba_sentence_count: int,
) -> None:
    named_users = sorted(u for u in tatoeba_contributors if u and u != r"\N")
    lines = [
        f"# Data Attributions — {lang_name} (`{lang_code}`) Lexicon Pack v{pack_version}",
        "",
        "This lexical database pack is distributed under the **Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)** license.",
        "It incorporates and transforms data from the following open-source projects:",
        "",
        "## 1. Wiktionary & Kaikki.org (`wiktextract`)",
        "- **Source:** English Wiktionary via [Kaikki.org](https://kaikki.org/dictionary/) (`wiktextract` by Tatu Ylonen).",
        "- **License:** [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) and GFDL.",
        "- **Attribution:** Wiktionary contributors (https://en.wiktionary.org).",
        "",
        "## 2. `wordfreq` Frequency Data",
        "- **Source:** [wordfreq](https://github.com/rspeer/wordfreq) by Robyn Speer.",
        "- **License:** Data under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); software under Apache 2.0.",
        "",
        "## 3. Tatoeba Example Sentences",
        "- **Source:** [Tatoeba Project](https://tatoeba.org) (`sentences_detailed` export).",
        "- **License:** [CC BY 2.0 FR](https://creativecommons.org/licenses/by/2.0/fr/).",
        f"- **Included Sentences:** {tatoeba_sentence_count:,} unique example sentences.",
    ]
    if named_users:
        lines.extend(
            [
                f"- **Contributors ({len(named_users):,}):** "
                + ", ".join(named_users),
            ]
        )
    else:
        lines.append("- **Contributors:** Tatoeba community contributors.")
    lines.append("")
    dest.write_text("\n".join(lines), encoding="utf-8")


def compress_sqlite(sqlite_path: Path, archive_format: str) -> Path:
    if archive_format == "gz":
        out_path = sqlite_path.with_suffix(".sqlite.gz")
        with open(sqlite_path, "rb") as f_in, gzip.open(
            out_path, "wb", compresslevel=9
        ) as f_out:
            shutil.copyfileobj(f_in, f_out, length=1024 * 1024)
        return out_path
    if archive_format == "zip":
        out_path = sqlite_path.with_suffix(".sqlite.zip")
        with zipfile.ZipFile(
            out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
        ) as zf:
            zf.write(sqlite_path, arcname=sqlite_path.name)
        return out_path
    raise ValueError(f"Unsupported archive format: {archive_format}")


def build_language_pack(
    lang_code: str,
    cache_dir: Path,
    output_dir: Path,
    pack_version: str,
    archive_format: str = "gz",
    keep_sqlite: bool = False,
    min_zipf: float = 0.0,
    limit: Optional[int] = None,
    use_tatoeba: bool = True,
    base_url: Optional[str] = None,
    stats_out: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if lang_code not in LANGUAGES:
        raise ValueError(
            f"Unsupported language '{lang_code}'. Configured: {sorted(LANGUAGES)}"
        )
    cfg = LANGUAGES[lang_code]
    output_dir.mkdir(parents=True, exist_ok=True)

    kaikki_path = download_file(cfg["kaikki_url"], cache_dir / cfg["kaikki_filename"])
    tatoeba_path: Optional[Path] = None
    clean_sents: List[Tuple[int, str, str, float]] = []
    token_to_sents: Dict[str, List[int]] = {}
    tatoeba_index_stats: Dict[str, int] = {}
    if use_tatoeba:
        tatoeba_path = download_file(
            cfg["tatoeba_url"], cache_dir / cfg["tatoeba_filename"]
        )
        clean_sents, token_to_sents = build_tatoeba_index(
            tatoeba_path, lang_code, stats_out=tatoeba_index_stats
        )

    collector = LanguageStatsCollector(
        lang_code=lang_code,
        lang_name=cfg["name"],
        native_name=cfg["native_name"],
        pack_version=pack_version,
        archive_format=archive_format,
        keep_sqlite=keep_sqlite,
        min_zipf=min_zipf,
        limit=limit,
        use_tatoeba=use_tatoeba,
        kaikki_path=kaikki_path,
        kaikki_url=cfg["kaikki_url"],
        tatoeba_path=tatoeba_path,
        tatoeba_url=cfg["tatoeba_url"] if use_tatoeba else None,
    )
    if tatoeba_index_stats:
        collector.set_tatoeba_index_stats(
            raw_sentences=tatoeba_index_stats["raw_sentences"],
            clean_sentences=tatoeba_index_stats["clean_sentences"],
            unique_tokens=tatoeba_index_stats["unique_tokens"],
        )

    sqlite_path = output_dir / f"lexicon_{lang_code}.sqlite"
    conn = init_sqlite(sqlite_path)
    cur = conn.cursor()

    used_label_keys: Set[Tuple[str, str]] = set()
    word_lower_to_ids: Dict[str, List[int]] = defaultdict(list)
    deferred_form_of: List[Tuple[str, Set[str]]] = []
    form_lookup_pairs: Set[Tuple[str, int]] = set()

    tatoeba_used_ids: Set[int] = set()
    tatoeba_contributors: Set[str] = set()
    lemma_count = 0
    skipped_low_zipf = 0

    skip_pos: Set[str] = set(cfg.get("skip_pos") or ())
    skip_compound_only = bool(cfg.get("skip_compound_of_only"))
    exclude_non_mandarin = bool(cfg.get("exclude_non_mandarin_only"))
    require_latin = bool(cfg.get("require_latin_script"))
    exclude_non_croatian = bool(cfg.get("exclude_non_croatian_only"))
    exclude_cjk = bool(cfg.get("exclude_cjk_script"))
    strip_ar_lookup = bool(cfg.get("strip_arabic_diacritics_for_lookup"))

    for entry, raw_bytes in tqdm(
        iter_kaikki_jsonl_with_sizes(kaikki_path, limit=limit),
        desc=f"Building lexicon_{lang_code}",
    ):
        collector.record_raw_entry(raw_bytes)
        word = (entry.get("word") or "").strip()
        if not word:
            collector.skipped_empty_word += 1
            continue
        if require_latin and has_cyrillic(word):
            collector.skipped_no_sense += 1
            continue
        if exclude_cjk and has_cjk(word):
            collector.skipped_no_sense += 1
            continue
        word_lower = word.lower()
        pos = (entry.get("pos") or "").strip()

        if pos in skip_pos:
            collector.form_of_only_entries += 1
            targets = extract_redirect_targets(entry)
            if targets:
                deferred_form_of.append((word_lower, targets))
            continue

        if is_form_of_only_entry(entry):
            collector.form_of_only_entries += 1
            targets = extract_form_of_targets(entry)
            if targets:
                deferred_form_of.append((word_lower, targets))
            continue

        if skip_compound_only and is_compound_of_only_entry(entry):
            collector.form_of_only_entries += 1
            targets = extract_compound_of_targets(entry)
            if targets:
                deferred_form_of.append((word_lower, targets))
            continue

        if exclude_non_mandarin and is_non_mandarin_only_entry(entry):
            collector.skipped_no_sense += 1
            continue

        if exclude_non_croatian and is_non_croatian_only_entry(entry):
            collector.skipped_no_sense += 1
            continue

        # Resolve entries that carry redirects without any glosses (e.g. zh simplified character stubs)
        raw_senses = entry.get("senses") or []
        if entry.get("redirects") and not any(s.get("glosses") for s in raw_senses):
            collector.form_of_only_entries += 1
            targets = extract_redirect_targets(entry)
            if targets:
                deferred_form_of.append((word_lower, targets))
            continue

        diag: Dict[str, Any] = {}
        struct, clean_forms, zipf, tat_attrs = transform_entry(
            entry=entry,
            lang_code=lang_code,
            clean_sents=clean_sents,
            token_to_sents=token_to_sents,
            diagnostics_out=diag,
        )
        if not struct.get("sense"):
            collector.skipped_no_sense += 1
            continue
        if min_zipf > 0.0 and zipf < min_zipf:
            skipped_low_zipf += 1
            collector.skipped_low_zipf += 1
            continue

        entry_json = json.dumps(struct, ensure_ascii=False, separators=(",", ":"))
        cur.execute(
            "INSERT INTO lemmas (word, word_lower, pos, gender, zipf, entry_json) VALUES (?, ?, ?, ?, ?, ?)",
            (
                struct["word"],
                word_lower,
                struct["pos"],
                struct.get("gender"),
                zipf,
                entry_json,
            ),
        )
        lemma_id = cur.lastrowid
        assert lemma_id is not None
        lemma_count += 1
        word_lower_to_ids[word_lower].append(lemma_id)

        collector.record_lemma(
            raw_bytes=raw_bytes,
            struct=struct,
            entry_json_bytes=len(entry_json.encode("utf-8")),
            clean_forms=clean_forms,
            zipf=zipf,
            cefr_bucket=zipf_to_cefr(zipf),
            raw_form_count=diag["raw_form_count"],
            unmapped_forms=diag["unmapped_forms"],
            raw_sense_count=diag["raw_sense_count"],
            selected_sense_index=diag["selected_sense_index"],
            had_wikt_ex=diag["had_wikt_ex"],
            used_tatoeba_ex=diag["used_tatoeba_ex"],
        )

        # Register reverse surface-form lookup entries from this lemma's own inflections & scripts
        for f_obj in clean_forms:
            if any(t in NON_INFLECTION_TAGS for t in (f_obj.get("tags") or ())):
                continue
            surf = f_obj["form"].strip().lower()
            if surf and surf != word_lower:
                form_lookup_pairs.add((surf, lemma_id))
                if strip_ar_lookup:
                    unvoc = strip_arabic_diacritics(surf)
                    if unvoc and unvoc != surf and unvoc != word_lower:
                        form_lookup_pairs.add((unvoc, lemma_id))
        for hk in (
            "plural",
            "feminine",
            "masculine",
            "comparative",
            "superlative",
        ):
            val = struct.get(hk)
            if isinstance(val, str):
                surf = val.strip().lower()
                if surf and surf != word_lower:
                    form_lookup_pairs.add((surf, lemma_id))
                    if strip_ar_lookup:
                        unvoc = strip_arabic_diacritics(surf)
                        if unvoc and unvoc != surf and unvoc != word_lower:
                            form_lookup_pairs.add((unvoc, lemma_id))
        for sk, sval in (struct.get("scripts") or {}).items():
            surf = sval.strip().lower()
            if not surf or surf == word_lower or sk in ("pinyin", "stressed", "diacritic"):
                continue
            if sk == "latn" and len(surf) < 2:
                continue
            form_lookup_pairs.add((surf, lemma_id))
            if sk == "latn":
                folded = _fold_latn_ascii(surf)
                if len(folded) >= 2 and folded != surf and folded != word_lower:
                    form_lookup_pairs.add((folded, lemma_id))

        # Track referenced self-describing label keys
        if struct.get("pos"):
            used_label_keys.add(("pos", struct["pos"]))
        if struct.get("gender"):
            used_label_keys.add(("gender", struct["gender"]))
        for sk in struct.get("scripts") or {}:
            used_label_keys.add(("script", sk))
        for grp, slots in (struct.get("inflections") or {}).items():
            used_label_keys.add(("group", grp))
            for slot in slots:
                used_label_keys.add(("slot", slot))

        for sid, user in tat_attrs:
            tatoeba_used_ids.add(sid)
            if user:
                tatoeba_contributors.add(user)

    # Resolve standalone Kaikki `form_of` redirects into `form_lookup`
    inflection_lookup_count = len(form_lookup_pairs)
    resolved_redirects = 0
    for surf_lower, targets in deferred_form_of:
        matched_any = False
        surf_plain = strip_arabic_diacritics(surf_lower) if strip_ar_lookup else surf_lower
        for target_lower in targets:
            t_key = strip_arabic_diacritics(target_lower) if strip_ar_lookup else target_lower
            for lid in word_lower_to_ids.get(t_key, ()):
                if surf_lower != t_key:
                    form_lookup_pairs.add((surf_lower, lid))
                    if strip_ar_lookup and surf_plain and surf_plain != surf_lower and surf_plain != t_key:
                        form_lookup_pairs.add((surf_plain, lid))
                    matched_any = True
        if matched_any:
            resolved_redirects += 1

    collector.form_lookup_from_inflections = inflection_lookup_count
    collector.form_lookup_from_redirects = len(form_lookup_pairs) - inflection_lookup_count
    collector.deferred_form_of_total = len(deferred_form_of)
    collector.deferred_form_of_resolved = resolved_redirects

    # Bulk-insert reverse lookup rows
    cur.executemany(
        "INSERT INTO form_lookup (surface_lower, lemma_id) VALUES (?, ?)",
        sorted(form_lookup_pairs),
    )

    # Insert minimal self-describing `labels` rows
    fallback_labels: List[Tuple[str, str]] = []
    label_rows = build_pack_labels(
        lang_code, used_label_keys, fallback_out=fallback_labels
    )
    cur.executemany(
        "INSERT INTO labels (scope, key, sort_order, label, native_cue) VALUES (?, ?, ?, ?, ?)",
        label_rows,
    )

    # Create read-optimized indexes
    cur.executescript(
        """
        CREATE INDEX idx_lemmas_word_lower ON lemmas(word_lower);
        CREATE INDEX idx_lemmas_zipf ON lemmas(zipf DESC);
        CREATE INDEX idx_form_lookup_surface ON form_lookup(surface_lower);
        """
    )

    built_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    meta_rows = [
        ("schema_version", str(SCHEMA_VERSION)),
        ("lang_code", lang_code),
        ("lang_name", cfg["name"]),
        ("native_name", cfg["native_name"]),
        ("gloss_lang", "en"),
        ("pack_version", pack_version),
        ("built_at", built_at),
        ("lemma_count", str(lemma_count)),
        ("form_lookup_count", str(len(form_lookup_pairs))),
        ("label_count", str(len(label_rows))),
        ("license", "CC-BY-SA-4.0"),
    ]
    cur.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", meta_rows)
    conn.commit()

    # Optimize for compact read-only distribution
    conn.execute("ANALYZE;")
    conn.execute("PRAGMA journal_mode = DELETE;")
    conn.execute("VACUUM;")
    conn.close()

    uncompressed_bytes = sqlite_path.stat().st_size
    archive_path = compress_sqlite(sqlite_path, archive_format)
    compressed_bytes = archive_path.stat().st_size
    archive_sha256 = sha256_file(archive_path)

    if not keep_sqlite:
        sqlite_path.unlink()

    attr_filename = f"ATTRIBUTION_{lang_code}.md"
    write_attribution_file(
        dest=output_dir / attr_filename,
        lang_code=lang_code,
        lang_name=cfg["name"],
        pack_version=pack_version,
        tatoeba_contributors=tatoeba_contributors,
        tatoeba_sentence_count=len(tatoeba_used_ids),
    )

    pack_info: Dict[str, Any] = {
        "lang": lang_code,
        "name": cfg["name"],
        "nativeName": cfg["native_name"],
        "glossLang": "en",
        "version": pack_version,
        "builtAt": built_at,
        "filename": archive_path.name,
        "format": archive_format,
        "compressedBytes": compressed_bytes,
        "uncompressedBytes": uncompressed_bytes,
        "sha256": archive_sha256,
        "lemmaCount": lemma_count,
        "formLookupCount": len(form_lookup_pairs),
        "labelCount": len(label_rows),
        "tatoebaSentences": len(tatoeba_used_ids),
        "attributionFile": attr_filename,
        "license": "CC-BY-SA-4.0",
    }
    if base_url:
        pack_info["url"] = f"{base_url.rstrip('/')}/{archive_path.name}"

    if stats_out is not None:
        named_contributor_count = sum(
            1 for u in tatoeba_contributors if u and u != r"\N"
        )
        stats_out.update(
            collector.to_dict(
                pack_info=pack_info,
                output_dir=output_dir,
                label_rows=label_rows,
                fallback_labels=fallback_labels,
                tatoeba_contributor_count=named_contributor_count,
            )
        )

    print(
        f"[{lang_code}] Built {archive_path.name}: "
        f"{lemma_count:,} lemmas, {len(form_lookup_pairs):,} lookup forms, {len(label_rows)} labels | "
        f"{uncompressed_bytes / 1e6:.2f} MB -> {compressed_bytes / 1e6:.2f} MB ({archive_format})"
        + (f" (filtered {skipped_low_zipf:,} below zipf {min_zipf})" if skipped_low_zipf else "")
    )
    return pack_info


def update_manifest(output_dir: Path, built_packs: Dict[str, Dict[str, Any]]) -> Path:
    manifest_path = output_dir / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {"schemaVersion": SCHEMA_VERSION, "packs": {}}

    manifest["schemaVersion"] = SCHEMA_VERSION
    manifest["updatedAt"] = (
        dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    )
    manifest.setdefault("packs", {}).update(built_packs)

    tmp = manifest_path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    tmp.rename(manifest_path)
    return manifest_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build compact, self-describing SQLite lexical databases from Kaikki/Wiktionary, Tatoeba, and wordfreq."
    )
    parser.add_argument(
        "--lang",
        nargs="+",
        choices=sorted(LANGUAGES.keys()),
        help="Language codes to build (e.g., --lang de en es pt).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Build all configured languages.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("data_cache"),
        help="Directory for caching downloaded source dumps (default: data_cache).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory for generated packs, manifest, and attributions (default: output).",
    )
    parser.add_argument(
        "--version",
        default=dt.datetime.now(dt.timezone.utc).strftime("%Y.%m"),
        help="Pack version string stored in SQLite meta & manifest (default: YYYY.MM).",
    )
    parser.add_argument(
        "--format",
        choices=("gz", "zip"),
        default="gz",
        help="Archive format for the SQLite database (default: gz).",
    )
    parser.add_argument(
        "--keep-sqlite",
        action="store_true",
        help="Keep the uncompressed .sqlite file alongside the compressed archive.",
    )
    parser.add_argument(
        "--min-zipf",
        type=float,
        default=0.0,
        help="Optional minimum summed-lemma Zipf score to include (default: 0.0 = all).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional limit on raw Kaikki JSONL lines processed per language (for fast smoke tests).",
    )
    parser.add_argument(
        "--no-tatoeba",
        action="store_true",
        help="Skip Tatoeba example sentence enrichment.",
    )
    parser.add_argument(
        "--base-url",
        default=None,
        help="Optional base URL prefix for pack download links in manifest.json.",
    )
    parser.add_argument(
        "--reports-dir",
        type=Path,
        default=Path("reports"),
        help="Directory for generated Markdown build & quality reports (default: reports).",
    )
    parser.add_argument(
        "--report-file",
        type=Path,
        default=None,
        help="Optional explicit Markdown report path (overrides --reports-dir naming).",
    )
    parser.add_argument(
        "--no-report",
        action="store_true",
        help="Skip generating the Markdown statistics report.",
    )
    args = parser.parse_args()
    if not args.all and not args.lang:
        parser.error("Specify --lang <codes...> or --all.")
    return args


def main() -> None:
    args = parse_args()
    langs = sorted(LANGUAGES.keys()) if args.all else args.lang
    built: Dict[str, Dict[str, Any]] = {}
    built_stats: Dict[str, Dict[str, Any]] = {}
    for lc in langs:
        lang_stats: Dict[str, Any] = {}
        built[lc] = build_language_pack(
            lang_code=lc,
            cache_dir=args.cache_dir,
            output_dir=args.output_dir,
            pack_version=args.version,
            archive_format=args.format,
            keep_sqlite=args.keep_sqlite,
            min_zipf=args.min_zipf,
            limit=args.limit,
            use_tatoeba=not args.no_tatoeba,
            base_url=args.base_url,
            stats_out=lang_stats,
        )
        built_stats[lc] = lang_stats
    manifest_path = update_manifest(args.output_dir, built)
    print(f"\nUpdated manifest: {manifest_path}")
    if not args.no_report:
        repo_root = Path(__file__).resolve().parent
        report_path = write_build_report(
            built_stats=built_stats,
            pack_version=args.version,
            output_dir=args.output_dir,
            reports_dir=args.reports_dir,
            repo_root=repo_root,
            report_file=args.report_file,
            limit=args.limit,
        )
        print(f"Generated report: {report_path}")


if __name__ == "__main__":
    main()
