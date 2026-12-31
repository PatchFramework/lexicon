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
    if (
        LANGUAGES.get(lang_code, {}).get("use_wordfreq_tokenize")
        and lang_code in AVAILABLE_WORDFREQ_LANGS
    ):
        return wf_tokenize(text, lang_code)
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
    has_wf = lang_code in AVAILABLE_WORDFREQ_LANGS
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
                    avg_zipf = sum(zipf_frequency(t, lang_code) for t in tokens) / len(
                        tokens
                    )
                else:
                    avg_zipf = 0.0
                clean_sents.append((sid, text, user, avg_zipf))

    clean_sents.sort(key=lambda x: x[3], reverse=True)

    token_to_sents: Dict[str, List[int]] = defaultdict(list)
    for idx, (_, text, _, _) in enumerate(clean_sents):
        for tok in set(t.lower() for t in tokenize_sentence(text, lang_code)):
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
    base = word.strip().lower()
    if not base or " " in base or not token_to_sents:
        return [], []

    has_wf = lang_code in AVAILABLE_WORDFREQ_LANGS
    inflected_forms: List[str] = []
    seen_forms = {base}
    for f_obj in clean_forms:
        f_str = f_obj["form"].strip().lower()
        if f_str and f_str not in seen_forms and " " not in f_str:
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
        inflected_forms.sort(key=lambda w: zipf_frequency(w, lang_code), reverse=True)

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
    if tset & EXCLUDED_FORM_TAGS:
        return True
    return any(t.startswith(EXCLUDED_FORM_PREFIXES) for t in tset)


def filter_forms(
    raw_forms: Iterable[Dict[str, Any]],
    pos: str,
    lang_code: str = "",
) -> List[Dict[str, Any]]:
    if lang_code == "tr" and pos == "verb":
        return extract_tr_verb_forms(raw_forms)

    cfg = LANGUAGES.get(lang_code, {})
    skip_templates: Set[str] = set(cfg.get("skip_inflection_templates") or ())
    strip_it_accents = bool(cfg.get("strip_editorial_accents"))

    candidates: List[Tuple[str, List[str], frozenset]] = []
    seen: Set[Tuple[str, frozenset]] = set()
    ja_seen_conj_tsets: Set[frozenset] = set()
    ko_seen_conj_tsets: Set[frozenset] = set()
    ko_conj_blocks = 0
    current_template: Optional[str] = None

    for f_obj in raw_forms or []:
        tags = [t for t in (f_obj.get("tags") or []) if t]
        tset = frozenset(tags)
        form_str = (f_obj.get("form") or "").strip()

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
        if not tags:
            continue
        if _is_excluded_form_tags(tset, lang_code=lang_code, pos=pos) or "canonical" in tset:
            continue
        if not form_str or form_str.lower() in PLACEHOLDER_FORMS:
            continue
        if _is_ipa_string(form_str):
            continue

        if lang_code == "ja":
            if "romanization" in tset or "shinjitai" in tset or (tset & JA_EXCLUDED_STEM_TAGS):
                continue
            if tset in (
                frozenset({"hypothetical"}),
                frozenset({"hypothetical", "stem"}),
                frozenset({"continuative", "stem"}),
                frozenset({"imperative", "stem"}),
            ):
                continue
            src = f_obj.get("source")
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

        if pos == "adj":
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

        if strip_it_accents:
            form_str = strip_italian_editorial_accents(form_str)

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
    num = "s" if "singular" in tset else ("p" if "plural" in tset else None)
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

        # Japanese & Korean noun counters / Korean hanja script counterpart
        if lang_code in ("ja", "ko") and "counter" in tset:
            if "counter" not in headline:
                headline["counter"] = form
            continue
        if lang_code == "ko" and "hanja" in tset:
            if form != word and "hanja" not in form_scripts:
                form_scripts["hanja"] = form
            continue

        if "comparative" in tset:
            if "comparative" not in headline:
                headline["comparative"] = form
            continue
        if "superlative" in tset:
            if "superlative" not in headline:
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
            pslot = _extract_person_slot(tset)
            if pslot is None and lang_code == "nl" and "plural" in tset:
                pslot = "pl"

            if "infinitive" in tset:
                if pslot:
                    _put("inf_pers", pslot, form)
                else:
                    _put("non_finite", "inf", form)
                continue
            if "noun-from-verb" in tset and lang_code == "tr":
                _put("non_finite", "vn", form)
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
            if "conditional" in tset and pslot:
                _put("cond", pslot, form)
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
            if "future" in tset and pslot:
                _put("fut_ind", pslot, form)
                continue
            if "past" in tset:
                _put("past_ind", pslot or "base", form)
                continue
            if "present" in tset and pslot:
                _put("pres_ind", pslot, form)
                continue
            _record_unmapped(form, tags)
            continue

        if pos in ("noun", "name", "pron"):
            case_key = (
                "nom"
                if "nominative" in tset
                else "gen"
                if "genitive" in tset
                else "dat"
                if "dative" in tset
                else "acc"
                if "accusative" in tset
                else "loc"
                if "locative" in tset
                else "abl"
                if "ablative" in tset
                else None
            )
            if case_key:
                num_grp = "pl" if "plural" in tset else "sg"
                _put(num_grp, case_key, form)
                if num_grp == "pl" and case_key == "nom" and "plural" not in headline:
                    headline["plural"] = form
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
    items: Iterable[Any], exclude_lower: Optional[str] = None
) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for item in items or []:
        w = item.get("word", "") if isinstance(item, dict) else str(item)
        w = w.strip()
        if not w or w.startswith(("For pronunciation", "Alternative spelling", "[", "【")):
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
    if lang_code not in AVAILABLE_WORDFREQ_LANGS:
        return 0.0
    if not LANGUAGES.get(lang_code, {}).get("sum_form_zipf", True):
        z = zipf_frequency(word, lang_code)
        return round(z, 2) if z > 0 else 0.0
    surface_forms = {word.lower()}
    for f_obj in clean_forms:
        f_str = f_obj.get("form", "").strip()
        if f_str and " " not in f_str:
            surface_forms.add(f_str.lower())
    total_prob = sum(word_frequency(f, lang_code) for f in surface_forms)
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
    has_wf = lang_code in AVAILABLE_WORDFREQ_LANGS

    cfg = LANGUAGES.get(lang_code, {})
    raw_forms = entry.get("forms") or []
    clean_forms = filter_forms(raw_forms, pos=pos, lang_code=lang_code)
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
    for sk, sval in (headline.get("scripts") or {}).items():
        if sk not in scripts:
            scripts[sk] = sval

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

    if diagnostics_out is not None:
        diagnostics_out["raw_form_count"] = len(raw_forms)
        diagnostics_out["unmapped_forms"] = unmapped_forms or []
        diagnostics_out["raw_sense_count"] = len(raw_senses)
        diagnostics_out["selected_sense_index"] = (
            sense_meta.get("selected_index", -1) if sense_meta else -1
        )
        diagnostics_out["had_wikt_ex"] = had_wikt_ex
        diagnostics_out["used_tatoeba_ex"] = bool(tat_sents)

    antonyms = _extract_word_list(raw_antonyms, exclude_lower=word_lower)[:MAX_ANTONYMS]
    synonyms = _extract_word_list(raw_synonyms, exclude_lower=word_lower)[:MAX_SYNONYMS]
    related = _extract_word_list(raw_related, exclude_lower=word_lower)
    if has_wf and len(related) > MAX_RELATED_WORDS:
        related.sort(key=lambda w: zipf_frequency(w, lang_code), reverse=True)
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

    for entry, raw_bytes in tqdm(
        iter_kaikki_jsonl_with_sizes(kaikki_path, limit=limit),
        desc=f"Building lexicon_{lang_code}",
    ):
        collector.record_raw_entry(raw_bytes)
        word = (entry.get("word") or "").strip()
        if not word:
            collector.skipped_empty_word += 1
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
            surf = f_obj["form"].strip().lower()
            if surf and surf != word_lower:
                form_lookup_pairs.add((surf, lemma_id))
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
        for sk, sval in (struct.get("scripts") or {}).items():
            surf = sval.strip().lower()
            if not surf or surf == word_lower or sk == "pinyin":
                continue
            if sk == "latn" and len(surf) < 2:
                continue
            form_lookup_pairs.add((surf, lemma_id))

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
        for target_lower in targets:
            for lid in word_lower_to_ids.get(target_lower, ()):
                if surf_lower != target_lower:
                    form_lookup_pairs.add((surf_lower, lid))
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
