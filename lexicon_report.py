"""
Automated Markdown build & data-quality report generator for Open Lexicon Builder.

Collects per-language statistics during `build_lexicon.py` execution (mirroring and
extending the profiling metrics in `explore_lexicon_sources.ipynb`), persists a
machine-readable snapshot in `output/` so incremental per-language builds merge
cleanly for the same version, and writes a GitHub-Flavored Markdown report into
`reports/` with relative links to repository and generated files.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lexicon_config import CEFR_ORDER, CEFR_ZIPF_THRESHOLDS, SCHEMA_VERSION

# Ordered top-level fields tracked for coverage / missing-% / byte-share analysis
TOP_LEVEL_FIELD_ORDER: Tuple[str, ...] = (
    "word",
    "pos",
    "zipf",
    "scripts",
    "gender",
    "plural",
    "feminine",
    "masculine",
    "comparative",
    "superlative",
    "principal",
    "counter",
    "sense",
    "inflections",
    "synonyms",
    "antonyms",
    "related",
    "categories",
)

SENSE_SUBFIELD_ORDER: Tuple[str, ...] = (
    "glosses",
    "examples",
    "register",
    "region",
    "tags",
)

CEFR_THRESHOLD_LABELS: Dict[str, str] = {
    "A1": ">= 5.10",
    "A2": "4.50 - 5.09",
    "B1": "3.90 - 4.49",
    "B2": "3.30 - 3.89",
    "C1": "2.60 - 3.29",
    "C2": "0.01 - 2.59",
    "Unranked": "0.00 (absent)",
}


def _pct(part: int | float, whole: int | float) -> float:
    if whole <= 0:
        return 0.0
    return (part / whole) * 100.0


def _fmt_pct(part: int | float, whole: int | float) -> str:
    return f"{_pct(part, whole):.1f}%"


def _fmt_size(num_bytes: int | float) -> str:
    if num_bytes >= 100_000:
        return f"{num_bytes / 1e6:.2f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{int(num_bytes):,} B"


def _fmt_mb(num_bytes: int | float) -> str:
    return _fmt_size(num_bytes)


def _fmt_kb(num_bytes: int | float) -> str:
    return f"{num_bytes / 1024:.2f} KB"


def _fmt_reduction(after_bytes: int | float, before_bytes: int | float) -> str:
    if before_bytes <= 0:
        return "—"
    red = (1.0 - (after_bytes / before_bytes)) * 100.0
    if abs(red) < 0.05:
        return "0.0%"
    return f"-{red:.1f}%" if red > 0 else f"+{abs(red):.1f}%"


def _rel_path(from_dir: Path, target: Path) -> str:
    rel = os.path.relpath(target.resolve(), from_dir.resolve())
    return rel.replace(os.sep, "/")


def _md_link(from_dir: Path, target: Path, label: Optional[str] = None) -> str:
    text = label if label is not None else target.name
    return f"[{text}]({_rel_path(from_dir, target)})"


def _anchor_for_lang(lang_name: str, lang_code: str) -> str:
    slug = f"{lang_name} {lang_code}".lower()
    cleaned = "".join(ch if (ch.isalnum() or ch in (" ", "-")) else "" for ch in slug)
    return "-".join(cleaned.split())


def summarize_zipf_histogram(zipf_hist: Counter[float]) -> Dict[str, Any]:
    """Computes exact summary statistics for non-zero Zipf scores from a rounded Counter."""
    non_zero = sorted((score, cnt) for score, cnt in zipf_hist.items() if score > 0.0)
    unranked = int(zipf_hist.get(0.0, 0))
    ranked = sum(cnt for _, cnt in non_zero)
    if ranked == 0:
        return {
            "ranked_count": 0,
            "unranked_count": unranked,
            "min": None,
            "mean": None,
            "median": None,
            "p90": None,
            "max": None,
        }

    total_sum = sum(score * cnt for score, cnt in non_zero)

    def _quantile(q: float) -> float:
        target = q * ranked
        running = 0
        for score, cnt in non_zero:
            running += cnt
            if running >= target:
                return score
        return non_zero[-1][0]

    return {
        "ranked_count": ranked,
        "unranked_count": unranked,
        "min": round(non_zero[0][0], 2),
        "mean": round(total_sum / ranked, 2),
        "median": round(_quantile(0.50), 2),
        "p90": round(_quantile(0.90), 2),
        "max": round(non_zero[-1][0], 2),
    }


def _json_utf8_len(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


class LanguageStatsCollector:
    """Lightweight streaming accumulator for per-language build & quality statistics."""

    def __init__(
        self,
        lang_code: str,
        lang_name: str,
        native_name: str,
        pack_version: str,
        archive_format: str,
        keep_sqlite: bool,
        min_zipf: float,
        limit: Optional[int],
        use_tatoeba: bool,
        kaikki_path: Path,
        kaikki_url: str,
        tatoeba_path: Optional[Path] = None,
        tatoeba_url: Optional[str] = None,
    ) -> None:
        self.lang_code = lang_code
        self.lang_name = lang_name
        self.native_name = native_name
        self.pack_version = pack_version
        self.archive_format = archive_format
        self.keep_sqlite = keep_sqlite
        self.min_zipf = min_zipf
        self.limit = limit
        self.use_tatoeba = use_tatoeba
        self.kaikki_filename = kaikki_path.name
        self.kaikki_compressed_bytes = (
            kaikki_path.stat().st_size if kaikki_path.exists() else 0
        )
        self.kaikki_url = kaikki_url
        self.tatoeba_filename = tatoeba_path.name if tatoeba_path else None
        self.tatoeba_compressed_bytes = (
            tatoeba_path.stat().st_size
            if (tatoeba_path and tatoeba_path.exists())
            else 0
        )
        self.tatoeba_url = tatoeba_url
        self.tatoeba_raw_sentences = 0
        self.tatoeba_clean_sentences = 0
        self.tatoeba_unique_tokens = 0

        # Entry funnel counters
        self.raw_total_entries = 0
        self.skipped_empty_word = 0
        self.form_of_only_entries = 0
        self.skipped_no_sense = 0
        self.skipped_low_zipf = 0
        self.lemma_count = 0

        # Storage funnel byte counters
        self.raw_total_bytes = 0
        self.raw_lemma_bytes = 0
        self.flat_lemma_bytes = 0
        self.struct_lemma_bytes = 0

        # Field presence and size counters
        self.struct_key_present: Counter[str] = Counter()
        self.struct_key_bytes: Counter[str] = Counter()
        self.sense_key_present: Counter[str] = Counter()

        # POS breakdown & POS-conditional completeness
        self.pos_stats: Dict[str, Dict[str, int]] = {}
        self.pos_field_present: Dict[str, Counter[str]] = {
            "noun": Counter(),
            "verb": Counter(),
            "adj": Counter(),
        }

        # Sense selection diagnostics
        self.total_raw_senses = 0
        self.sense_primary_selected = 0
        self.sense_fallback_selected = 0

        # Inflection & form mapping diagnostics
        self.total_raw_forms = 0
        self.total_clean_forms = 0
        self.total_unmapped_forms = 0
        self.unmapped_tag_combos: Counter[Tuple[str, Tuple[str, ...]]] = Counter()

        # Frequency & CEFR + example coverage lift
        self.zipf_hist: Counter[float] = Counter()
        self.cefr_buckets: Dict[str, Dict[str, int]] = {
            lvl: {
                "lemmas": 0,
                "had_wikt_ex": 0,
                "has_tatoeba_ex": 0,
                "has_final_ex": 0,
            }
            for lvl in CEFR_ORDER
        }
        self.total_final_examples = 0
        self.lemmas_with_tatoeba_ex = 0
        self.lemmas_with_wikt_fallback_ex = 0
        self.lemmas_without_ex = 0

        # Reverse lookup & labels diagnostics (set during finalization)
        self.form_lookup_from_inflections = 0
        self.form_lookup_from_redirects = 0
        self.deferred_form_of_total = 0
        self.deferred_form_of_resolved = 0

    def set_tatoeba_index_stats(
        self, raw_sentences: int, clean_sentences: int, unique_tokens: int
    ) -> None:
        self.tatoeba_raw_sentences = raw_sentences
        self.tatoeba_clean_sentences = clean_sentences
        self.tatoeba_unique_tokens = unique_tokens

    def record_raw_entry(self, raw_bytes: int) -> None:
        self.raw_total_entries += 1
        self.raw_total_bytes += raw_bytes

    def record_lemma(
        self,
        raw_bytes: int,
        struct: Dict[str, Any],
        entry_json_bytes: int,
        clean_forms: List[Dict[str, Any]],
        zipf: float,
        cefr_bucket: str,
        raw_form_count: int,
        unmapped_forms: Sequence[Tuple[str, Tuple[str, ...]]],
        raw_sense_count: int,
        selected_sense_index: int,
        had_wikt_ex: bool,
        used_tatoeba_ex: bool,
    ) -> None:
        self.lemma_count += 1
        self.raw_lemma_bytes += raw_bytes
        self.struct_lemma_bytes += entry_json_bytes

        # Field coverage & byte share per top-level key
        infl_val_bytes = 0
        for k, v in struct.items():
            self.struct_key_present[k] += 1
            val_b = _json_utf8_len(v)
            self.struct_key_bytes[k] += val_b + len(k.encode("utf-8")) + 4
            if k == "inflections":
                infl_val_bytes = val_b

        # Compute exact flat-forms equivalent JSON size without re-serializing whole dict
        flat_b = entry_json_bytes
        has_infl = "inflections" in struct
        has_forms = bool(clean_forms)
        if has_infl:
            # Remove `"inflections":<val>` (and comma if not replaced)
            infl_pair_bytes = len('"inflections":') + infl_val_bytes
            if has_forms:
                forms_pair_bytes = len('"forms":') + _json_utf8_len(clean_forms)
                flat_b += forms_pair_bytes - infl_pair_bytes
            else:
                flat_b -= infl_pair_bytes + 1
        elif has_forms:
            flat_b += 1 + len('"forms":') + _json_utf8_len(clean_forms)
        self.flat_lemma_bytes += flat_b

        # Sense subfields & example provenance
        sense = struct.get("sense") or {}
        for sk in SENSE_SUBFIELD_ORDER:
            if sense.get(sk):
                self.sense_key_present[sk] += 1

        final_examples = sense.get("examples") or []
        has_final_ex = bool(final_examples)
        self.total_final_examples += len(final_examples)
        if used_tatoeba_ex:
            self.lemmas_with_tatoeba_ex += 1
        elif has_final_ex:
            self.lemmas_with_wikt_fallback_ex += 1
        else:
            self.lemmas_without_ex += 1

        # Sense selection diagnostics
        self.total_raw_senses += raw_sense_count
        if selected_sense_index == 0:
            self.sense_primary_selected += 1
        elif selected_sense_index > 0:
            self.sense_fallback_selected += 1

        # POS breakdown & POS-conditional field checks
        pos = struct.get("pos") or "unknown"
        pstat = self.pos_stats.get(pos)
        if pstat is None:
            pstat = {
                "count": 0,
                "zipf_ranked": 0,
                "has_examples": 0,
                "has_inflections": 0,
            }
            self.pos_stats[pos] = pstat
        pstat["count"] += 1
        if zipf > 0.0:
            pstat["zipf_ranked"] += 1
        if has_final_ex:
            pstat["has_examples"] += 1
        if has_infl:
            pstat["has_inflections"] += 1

        if pos in self.pos_field_present:
            pf = self.pos_field_present[pos]
            pf["_total"] += 1
            for key in (
                "gender",
                "plural",
                "feminine",
                "masculine",
                "principal",
                "comparative",
                "superlative",
                "inflections",
            ):
                if key in struct:
                    pf[key] += 1

        # Inflection form mapping diagnostics
        self.total_raw_forms += raw_form_count
        self.total_clean_forms += len(clean_forms)
        self.total_unmapped_forms += len(unmapped_forms)
        for _, tag_tuple in unmapped_forms:
            self.unmapped_tag_combos[(pos, tag_tuple)] += 1

        # Zipf & CEFR lift stats
        self.zipf_hist[round(zipf, 2) if zipf > 0.0 else 0.0] += 1
        cb = self.cefr_buckets[cefr_bucket]
        cb["lemmas"] += 1
        if had_wikt_ex:
            cb["had_wikt_ex"] += 1
        if used_tatoeba_ex:
            cb["has_tatoeba_ex"] += 1
        if has_final_ex:
            cb["has_final_ex"] += 1

    def to_dict(
        self,
        pack_info: Dict[str, Any],
        output_dir: Path,
        label_rows: Sequence[Tuple[str, str, int, str, Optional[str]]],
        fallback_labels: Sequence[Tuple[str, str]],
        tatoeba_contributor_count: int,
    ) -> Dict[str, Any]:
        labels_by_scope: Counter[str] = Counter(r[0] for r in label_rows)
        labels_payload = [
            {
                "scope": r[0],
                "key": r[1],
                "sort_order": r[2],
                "label": r[3],
                "native_cue": r[4],
            }
            for r in label_rows
        ]
        labels_bytes = _json_utf8_len(labels_payload)

        top_unmapped = [
            {"pos": pos, "tags": list(tags), "count": cnt}
            for (pos, tags), cnt in self.unmapped_tag_combos.most_common(10)
        ]

        return {
            "lang": self.lang_code,
            "name": self.lang_name,
            "nativeName": self.native_name,
            "glossLang": pack_info.get("glossLang", "en"),
            "version": self.pack_version,
            "builtAt": pack_info.get("builtAt"),
            "schemaVersion": SCHEMA_VERSION,
            "buildOptions": {
                "archiveFormat": self.archive_format,
                "keepSqlite": self.keep_sqlite,
                "minZipf": self.min_zipf,
                "limit": self.limit,
                "useTatoeba": self.use_tatoeba,
            },
            "sources": {
                "kaikkiFilename": self.kaikki_filename,
                "kaikkiCompressedBytes": self.kaikki_compressed_bytes,
                "kaikkiUrl": self.kaikki_url,
                "tatoebaFilename": self.tatoeba_filename,
                "tatoebaCompressedBytes": self.tatoeba_compressed_bytes,
                "tatoebaUrl": self.tatoeba_url,
                "tatoebaRawSentences": self.tatoeba_raw_sentences,
                "tatoebaCleanSentences": self.tatoeba_clean_sentences,
                "tatoebaUniqueTokens": self.tatoeba_unique_tokens,
            },
            "artifacts": {
                "outputDir": str(output_dir),
                "archiveFilename": pack_info["filename"],
                "sqliteFilename": (
                    f"lexicon_{self.lang_code}.sqlite" if self.keep_sqlite else None
                ),
                "attributionFilename": pack_info["attributionFile"],
                "format": pack_info["format"],
                "uncompressedBytes": pack_info["uncompressedBytes"],
                "compressedBytes": pack_info["compressedBytes"],
                "sha256": pack_info["sha256"],
                "url": pack_info.get("url"),
                "tatoebaUsedSentences": pack_info.get("tatoebaSentences", 0),
                "tatoebaContributorCount": tatoeba_contributor_count,
            },
            "counts": {
                "rawTotalEntries": self.raw_total_entries,
                "skippedEmptyWord": self.skipped_empty_word,
                "formOfOnlyEntries": self.form_of_only_entries,
                "skippedNoSense": self.skipped_no_sense,
                "skippedLowZipf": self.skipped_low_zipf,
                "lemmaCount": self.lemma_count,
                "formLookupCount": pack_info["formLookupCount"],
                "formLookupFromInflections": self.form_lookup_from_inflections,
                "formLookupFromRedirects": self.form_lookup_from_redirects,
                "deferredFormOfTotal": self.deferred_form_of_total,
                "deferredFormOfResolved": self.deferred_form_of_resolved,
            },
            "storageBytes": {
                "kaikkiCompressedBytes": self.kaikki_compressed_bytes,
                "rawTotalBytes": self.raw_total_bytes,
                "rawLemmaBytes": self.raw_lemma_bytes,
                "flatLemmaBytes": self.flat_lemma_bytes,
                "structLemmaBytes": self.struct_lemma_bytes,
                "uncompressedSqliteBytes": pack_info["uncompressedBytes"],
                "compressedArchiveBytes": pack_info["compressedBytes"],
            },
            "fields": {
                "topLevelPresent": dict(self.struct_key_present),
                "topLevelBytes": dict(self.struct_key_bytes),
                "sensePresent": dict(self.sense_key_present),
                "posConditional": {
                    pos: dict(counter)
                    for pos, counter in self.pos_field_present.items()
                },
            },
            "senses": {
                "totalRawSenses": self.total_raw_senses,
                "primarySelected": self.sense_primary_selected,
                "fallbackSelected": self.sense_fallback_selected,
            },
            "posBreakdown": self.pos_stats,
            "inflections": {
                "totalRawForms": self.total_raw_forms,
                "totalCleanForms": self.total_clean_forms,
                "totalUnmappedForms": self.total_unmapped_forms,
                "topUnmappedCombos": top_unmapped,
            },
            "zipf": summarize_zipf_histogram(self.zipf_hist),
            "cefrBuckets": self.cefr_buckets,
            "examples": {
                "totalFinalExamples": self.total_final_examples,
                "lemmasWithTatoeba": self.lemmas_with_tatoeba_ex,
                "lemmasWithWiktionaryFallback": self.lemmas_with_wikt_fallback_ex,
                "lemmasWithoutExamples": self.lemmas_without_ex,
            },
            "labels": {
                "count": len(label_rows),
                "bytes": labels_bytes,
                "byScope": dict(labels_by_scope),
                "fallbackLabels": [list(pair) for pair in sorted(fallback_labels)],
            },
        }


# ---------------------------------------------------------------------------
# Report persistence & Markdown rendering
# ---------------------------------------------------------------------------


def default_report_filename(pack_version: str, limit: Optional[int] = None) -> str:
    safe_ver = pack_version.replace("/", "_").replace(" ", "_")
    suffix = f"_limit{limit}" if limit is not None else ""
    return f"build_report_v{safe_ver}{suffix}.md"


def _stats_store_path(
    output_dir: Path, pack_version: str, limit: Optional[int] = None
) -> Path:
    safe_ver = pack_version.replace("/", "_").replace(" ", "_")
    suffix = f"_limit{limit}" if limit is not None else ""
    return output_dir / f".report_stats_v{safe_ver}{suffix}.json"


def _render_language_section(
    lang_stats: Dict[str, Any],
    report_dir: Path,
    repo_root: Path,
    output_dir: Path,
) -> List[str]:
    lc = lang_stats["lang"]
    name = lang_stats["name"]
    native = lang_stats["nativeName"]
    counts = lang_stats["counts"]
    storage = lang_stats["storageBytes"]
    artifacts = lang_stats["artifacts"]
    sources = lang_stats["sources"]
    fields = lang_stats["fields"]
    senses = lang_stats["senses"]
    infl = lang_stats["inflections"]
    zipf_stats = lang_stats["zipf"]
    cefr_buckets = lang_stats["cefrBuckets"]
    examples = lang_stats["examples"]
    labels = lang_stats["labels"]
    opts = lang_stats["buildOptions"]

    lemmas = counts["lemmaCount"]
    archive_path = output_dir / artifacts["archiveFilename"]
    attr_path = output_dir / artifacts["attributionFilename"]

    lines: List[str] = [
        f"## {name} ({lc})",
        "",
        f"**Native name:** {native} | **Pack version:** `{lang_stats['version']}` | "
        f"**Built:** `{lang_stats['builtAt']}` | **Gloss language:** `{lang_stats['glossLang']}`",
        "",
    ]

    # 1. Generated Artifacts & Source Inputs
    lines.extend(
        [
            "### Generated Files & Source Inputs",
            "",
            "| Item | File / Reference | Details |",
            "| :--- | :--- | :--- |",
            f"| Compressed Pack | {_md_link(report_dir, archive_path, artifacts['archiveFilename'])} | "
            f"{_fmt_mb(artifacts['uncompressedBytes'])} -> **{_fmt_mb(artifacts['compressedBytes'])}** "
            f"(`{artifacts['format']}`, {_fmt_reduction(artifacts['compressedBytes'], artifacts['uncompressedBytes'])}) |",
            f"| SHA-256 Checksum | `{artifacts['sha256']}` | Verified archive digest |",
            f"| Attribution File | {_md_link(report_dir, attr_path, artifacts['attributionFilename'])} | "
            f"{artifacts['tatoebaUsedSentences']:,} unique Tatoeba sentences, "
            f"{artifacts['tatoebaContributorCount']:,} named contributors |",
        ]
    )
    if artifacts.get("sqliteFilename"):
        sql_path = output_dir / artifacts["sqliteFilename"]
        lines.append(
            f"| Uncompressed SQLite | {_md_link(report_dir, sql_path, artifacts['sqliteFilename'])} | "
            f"{_fmt_mb(artifacts['uncompressedBytes'])} (`--keep-sqlite`) |"
        )
    if artifacts.get("url"):
        lines.append(
            f"| Release Download URL | [{artifacts['archiveFilename']}]({artifacts['url']}) | Configured via `--base-url` |"
        )
    lines.append(
        f"| Kaikki Source Dump | [`{sources['kaikkiFilename']}`]({sources['kaikkiUrl']}) | "
        f"{_fmt_mb(sources['kaikkiCompressedBytes'])} compressed on disk |"
    )
    if opts.get("useTatoeba") and sources.get("tatoebaFilename"):
        lines.append(
            f"| Tatoeba Source Dump | [`{sources['tatoebaFilename']}`]({sources['tatoebaUrl']}) | "
            f"{_fmt_mb(sources['tatoebaCompressedBytes'])} compressed; "
            f"{sources['tatoebaRawSentences']:,} raw -> {sources['tatoebaCleanSentences']:,} clean (4-14w, <=110c), "
            f"{sources['tatoebaUniqueTokens']:,} unique tokens |"
        )
    else:
        lines.append("| Tatoeba Source Dump | *Disabled (`--no-tatoeba`)* | Using sanitized Wiktionary examples only |")
    lines.append("")

    # 2. Entry Filtering & Data Reduction Funnel
    raw_total_e = counts["rawTotalEntries"]
    raw_total_b = storage["rawTotalBytes"]
    flat_b = storage["flatLemmaBytes"]
    struct_b = storage["structLemmaBytes"]
    sqlite_b = storage["uncompressedSqliteBytes"]
    comp_b = storage["compressedArchiveBytes"]

    avg_raw_senses = senses["totalRawSenses"] / lemmas if lemmas > 0 else 0.0
    redirect_res_pct = _fmt_pct(
        counts["deferredFormOfResolved"], counts["deferredFormOfTotal"]
    )

    lines.extend(
        [
            "### Entry Filtering & Data Reduction Funnel",
            "",
            "| Metric | Count | Share / Notes |",
            "| :--- | ---: | :--- |",
            f"| Raw Kaikki JSONL entries scanned | {raw_total_e:,} | "
            f"{'Sampled via `--limit ' + str(opts['limit']) + '`' if opts.get('limit') is not None else 'Full dump'} |",
            f"| Standalone `form_of` redirects excluded from `lemmas` | {counts['formOfOnlyEntries']:,} | "
            f"{_fmt_pct(counts['formOfOnlyEntries'], raw_total_e)} of raw entries "
            f"({counts['deferredFormOfResolved']:,}/{counts['deferredFormOfTotal']:,} = {redirect_res_pct} resolved into `form_lookup`) |",
            f"| Dropped (empty word / missing sense) | {counts['skippedEmptyWord'] + counts['skippedNoSense']:,} | "
            f"{counts['skippedEmptyWord']:,} empty word, {counts['skippedNoSense']:,} no valid gloss |",
        ]
    )
    if opts.get("minZipf", 0.0) > 0.0 or counts["skippedLowZipf"] > 0:
        lines.append(
            f"| Dropped below `--min-zipf {opts['minZipf']}` | {counts['skippedLowZipf']:,} | "
            f"{_fmt_pct(counts['skippedLowZipf'], raw_total_e)} of raw entries |"
        )
    lines.extend(
        [
            f"| **Final `lemmas` rows** | **{lemmas:,}** | {_fmt_pct(lemmas, raw_total_e)} of raw entries (avg {avg_raw_senses:.2f} raw senses -> 1 best sense) |",
            f"| **Reverse `form_lookup` rows** | **{counts['formLookupCount']:,}** | "
            f"{counts['formLookupFromInflections']:,} from lemma inflections + {counts['formLookupFromRedirects']:,} from `form_of` redirects |",
            f"| **Self-describing `labels` rows** | **{labels['count']:,}** | "
            f"{_fmt_kb(labels['bytes'])} "
            f"(`pos`: {labels['byScope'].get('pos', 0)}, `gender`: {labels['byScope'].get('gender', 0)}, "
            f"`group`: {labels['byScope'].get('group', 0)}, `slot`: {labels['byScope'].get('slot', 0)}"
            + (
                f", `script`: {labels['byScope']['script']}"
                if labels["byScope"].get("script")
                else ""
            )
            + ") |",
            "",
            "| Reduction Stage | Size | vs. Raw All JSON | Notes |",
            "| :--- | ---: | ---: | :--- |",
            f"| 0. Source Kaikki `.jsonl.gz` (on disk) | {_fmt_mb(storage['kaikkiCompressedBytes'])} | — | Upstream gzipped JSONL |",
            f"| 1. Raw All Entries (uncompressed JSONL) | {_fmt_mb(raw_total_b)} | baseline | All {raw_total_e:,} scanned lines |",
            f"| 2. Raw Kept Lemma Entries (uncompressed JSONL) | {_fmt_mb(storage['rawLemmaBytes'])} | {_fmt_reduction(storage['rawLemmaBytes'], raw_total_b)} | After removing `form_of` redirects & dropped rows |",
            f"| 3. Flat-Forms Sanitized JSON (estimated) | {_fmt_mb(flat_b)} | {_fmt_reduction(flat_b, raw_total_b)} | Cleaned schema with flat `forms[]` array |",
            f"| 4. Structured 2-Layer JSON (`entry_json`) | {_fmt_mb(struct_b)} | {_fmt_reduction(struct_b, raw_total_b)} | **{_fmt_reduction(struct_b, flat_b)}** vs. flat `forms[]` |",
            f"| 5. Uncompressed SQLite (`.sqlite`) | {_fmt_mb(sqlite_b)} | {_fmt_reduction(sqlite_b, raw_total_b)} | Includes B-tree indexes, `form_lookup`, `labels`, `meta` |",
            f"| 6. **Final Archive (`.sqlite.{artifacts['format']}`)** | **{_fmt_mb(comp_b)}** | **{_fmt_reduction(comp_b, raw_total_b)}** | **{_fmt_reduction(comp_b, sqlite_b)}** archive compression vs. `.sqlite` |",
            "",
        ]
    )

    # 3. Field Coverage, Missing Field Percentages & Storage Footprint
    top_present = fields["topLevelPresent"]
    top_bytes = fields["topLevelBytes"]
    sense_present = fields["sensePresent"]

    lines.extend(
        [
            "### Field Coverage, Missing Percentages & JSON Footprint",
            "",
            "Empty optional fields are intentionally omitted from `entry_json` to minimize database size.",
            "",
            "| Field | Present | Present % | Missing % | Uncompressed Size | Share of `entry_json` |",
            "| :--- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for key in TOP_LEVEL_FIELD_ORDER:
        cnt = int(top_present.get(key, 0))
        b = int(top_bytes.get(key, 0))
        pres_pct = _pct(cnt, lemmas)
        miss_pct = 100.0 - pres_pct if lemmas > 0 else 0.0
        lines.append(
            f"| `{key}` | {cnt:,} | {pres_pct:.1f}% | {miss_pct:.1f}% | "
            f"{_fmt_mb(b)} | {_fmt_pct(b, struct_b)} |"
        )
    for sk in SENSE_SUBFIELD_ORDER:
        cnt = int(sense_present.get(sk, 0))
        pres_pct = _pct(cnt, lemmas)
        miss_pct = 100.0 - pres_pct if lemmas > 0 else 0.0
        lines.append(
            f"| `sense.{sk}` | {cnt:,} | {pres_pct:.1f}% | {miss_pct:.1f}% | — | *(inside `sense`)* |"
        )
    lines.append("")

    # POS-conditional grammatical field completeness
    pos_cond = fields.get("posConditional") or {}
    cond_rows: List[str] = []
    pos_checks = [
        ("noun", "Nouns (`noun`)", ("gender", "plural", "feminine", "masculine", "inflections")),
        ("verb", "Verbs (`verb`)", ("principal", "inflections")),
        ("adj", "Adjectives (`adj`)", ("comparative", "superlative", "inflections")),
    ]
    for pos_key, pos_label, check_keys in pos_checks:
        pdict = pos_cond.get(pos_key) or {}
        total_pos = int(pdict.get("_total", 0))
        if total_pos <= 0:
            continue
        for ck in check_keys:
            cnt = int(pdict.get(ck, 0))
            pres = _pct(cnt, total_pos)
            miss = 100.0 - pres
            cond_rows.append(
                f"| {pos_label} | `{ck}` | {cnt:,} / {total_pos:,} | {pres:.1f}% | {miss:.1f}% |"
            )

    if cond_rows:
        lines.extend(
            [
                "#### POS-Conditional Grammatical Completeness",
                "",
                "Headline grammatical fields only apply to specific parts of speech; missing rates below are measured within the applicable POS:",
                "",
                "| POS Subset | Field | Present / Subset | Present % | Missing % |",
                "| :--- | :--- | ---: | ---: | ---: |",
                *cond_rows,
                "",
            ]
        )

    # 4. Part-of-Speech Distribution
    pos_breakdown = lang_stats.get("posBreakdown") or {}
    sorted_pos = sorted(
        pos_breakdown.items(), key=lambda kv: kv[1]["count"], reverse=True
    )
    if sorted_pos:
        lines.extend(
            [
                "### Part-of-Speech (POS) Distribution",
                "",
                "| POS | Lemmas | Share | Zipf Ranked % | With Inflections % | With Examples % |",
                "| :--- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for pos_key, pstat in sorted_pos[:15]:
            c = pstat["count"]
            lines.append(
                f"| `{pos_key}` | {c:,} | {_fmt_pct(c, lemmas)} | "
                f"{_fmt_pct(pstat['zipf_ranked'], c)} | "
                f"{_fmt_pct(pstat['has_inflections'], c)} | "
                f"{_fmt_pct(pstat['has_examples'], c)} |"
            )
        if len(sorted_pos) > 15:
            rest = sorted_pos[15:]
            rc = sum(p["count"] for _, p in rest)
            rz = sum(p["zipf_ranked"] for _, p in rest)
            ri = sum(p["has_inflections"] for _, p in rest)
            re_cnt = sum(p["has_examples"] for _, p in rest)
            lines.append(
                f"| *Other ({len(rest)} POS types)* | {rc:,} | {_fmt_pct(rc, lemmas)} | "
                f"{_fmt_pct(rz, rc)} | {_fmt_pct(ri, rc)} | {_fmt_pct(re_cnt, rc)} |"
            )
        lines.append("")

    # 5. Inflection Mapping & Sense Quality Diagnostics
    raw_forms = infl["totalRawForms"]
    clean_forms = infl["totalCleanForms"]
    unmapped_forms = infl["totalUnmappedForms"]
    mapped_forms = max(clean_forms - unmapped_forms, 0)
    primary_sel = senses["primarySelected"]
    fallback_sel = senses["fallbackSelected"]

    lines.extend(
        [
            "### Inflection Mapping & Sense Selection Quality",
            "",
            f"- **Form pruning (`filter_forms`):** {raw_forms:,} raw forms -> {clean_forms:,} canonical forms "
            f"({_fmt_reduction(clean_forms, raw_forms)} bloat removed; rules in {_md_link(report_dir, repo_root / 'lexicon_config.py')} & {_md_link(report_dir, repo_root / 'FORM_TAGS_REFERENCE.md')}).",
            f"- **Structured mapping coverage:** **{mapped_forms:,} / {clean_forms:,}** canonical forms mapped into "
            f"grouped `inflections` or headline keys (**{_fmt_pct(mapped_forms, clean_forms)}** mapped, "
            f"{_fmt_pct(unmapped_forms, clean_forms)} unmapped).",
            f"- **Sense selection:** Primary Wiktionary sense (`index 0`) kept for **{primary_sel:,}** lemmas "
            f"({_fmt_pct(primary_sel, lemmas)}); fallback sense promoted for **{fallback_sel:,}** lemmas "
            f"({_fmt_pct(fallback_sel, lemmas)}) after penalizing archaic/obsolete/meta/redirect primary senses.",
        ]
    )
    fallback_lbls = labels.get("fallbackLabels") or []
    if fallback_lbls:
        preview = ", ".join(f"`{s}:{k}`" for s, k in fallback_lbls[:15])
        extra = f" (+{len(fallback_lbls) - 15} more)" if len(fallback_lbls) > 15 else ""
        lines.append(
            f"- **Fallback labels (not in `LABEL_CATALOG`):** {len(fallback_lbls)} — {preview}{extra}"
        )
    else:
        lines.append(
            f"- **Label catalog coverage:** 100.0% of referenced keys found in `LABEL_CATALOG` "
            f"({_md_link(report_dir, repo_root / 'lexicon_config.py')})."
        )
    lines.append("")

    top_unmapped = infl.get("topUnmappedCombos") or []
    if top_unmapped:
        lines.extend(
            [
                "<details>",
                f"<summary>Top {len(top_unmapped)} Unmapped Form Tag Combinations ({unmapped_forms:,} total unmapped forms)</summary>",
                "",
                "| POS | Tags | Count | Share of Unmapped |",
                "| :--- | :--- | ---: | ---: |",
            ]
        )
        for item in top_unmapped:
            tag_str = ", ".join(f"`{t}`" for t in item["tags"]) if item["tags"] else "*(no tags)*"
            lines.append(
                f"| `{item['pos']}` | {tag_str} | {item['count']:,} | {_fmt_pct(item['count'], unmapped_forms)} |"
            )
        lines.extend(["", "</details>", ""])

    # 6. Frequency (Zipf / CEFR) Distribution & Example Coverage Lift
    ranked = zipf_stats["ranked_count"]
    unranked = zipf_stats["unranked_count"]
    with_ex_total = examples["lemmasWithTatoeba"] + examples["lemmasWithWiktionaryFallback"]
    avg_ex_all = examples["totalFinalExamples"] / lemmas if lemmas > 0 else 0.0
    avg_ex_cov = (
        examples["totalFinalExamples"] / with_ex_total if with_ex_total > 0 else 0.0
    )

    lines.extend(
        [
            "### Frequency (`wordfreq` Zipf / CEFR) & Example Coverage Lift",
            "",
        ]
    )
    if ranked > 0:
        lines.append(
            f"- **Zipf coverage:** **{ranked:,}** ranked lemmas (**{_fmt_pct(ranked, lemmas)}**), "
            f"**{unranked:,}** unranked ({_fmt_pct(unranked, lemmas)} missing in `wordfreq`). "
            f"Ranked distribution: min `{zipf_stats['min']:.2f}` | mean `{zipf_stats['mean']:.2f}` | "
            f"median `{zipf_stats['median']:.2f}` | p90 `{zipf_stats['p90']:.2f}` | max `{zipf_stats['max']:.2f}`."
        )
    else:
        lines.append(
            f"- **Zipf coverage:** 0 ranked lemmas (`{unranked:,}` unranked / 100.0% missing in `wordfreq`)."
        )
    lines.extend(
        [
            f"- **Example provenance:** **{with_ex_total:,}** lemmas with >=1 example (**{_fmt_pct(with_ex_total, lemmas)}**; "
            f"**{examples['lemmasWithoutExamples']:,}** / **{_fmt_pct(examples['lemmasWithoutExamples'], lemmas)}** missing examples) — "
            f"{examples['lemmasWithTatoeba']:,} from Tatoeba ({_fmt_pct(examples['lemmasWithTatoeba'], lemmas)}), "
            f"{examples['lemmasWithWiktionaryFallback']:,} Wiktionary fallback ({_fmt_pct(examples['lemmasWithWiktionaryFallback'], lemmas)}). "
            f"Total examples stored: {examples['totalFinalExamples']:,} (avg {avg_ex_all:.2f}/lemma, {avg_ex_cov:.2f}/covered lemma).",
            "",
            "| CEFR Band | Zipf Range | Lemmas | Share | Wiktionary Ex % | Tatoeba Hit % | Final Ex % | Missing Ex % |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for lvl in CEFR_ORDER:
        cb = cefr_buckets.get(lvl) or {
            "lemmas": 0,
            "had_wikt_ex": 0,
            "has_tatoeba_ex": 0,
            "has_final_ex": 0,
        }
        n = cb["lemmas"]
        wikt_pct = _pct(cb["had_wikt_ex"], n)
        tat_pct = _pct(cb["has_tatoeba_ex"], n)
        fin_pct = _pct(cb["has_final_ex"], n)
        miss_ex_pct = 100.0 - fin_pct if n > 0 else 0.0
        lines.append(
            f"| **{lvl}** | `{CEFR_THRESHOLD_LABELS[lvl]}` | {n:,} | {_fmt_pct(n, lemmas)} | "
            f"{wikt_pct:.1f}% | {tat_pct:.1f}% | **{fin_pct:.1f}%** | {miss_ex_pct:.1f}% |"
        )
    lines.append("")
    return lines


def render_markdown_report(
    report_data: Dict[str, Any],
    report_path: Path,
    repo_root: Path,
    output_dir: Path,
) -> str:
    report_dir = report_path.parent
    langs_map: Dict[str, Dict[str, Any]] = report_data.get("languages") or {}
    sorted_langs = [langs_map[k] for k in sorted(langs_map.keys())]

    pack_version = report_data.get("version", "unknown")
    updated_at = report_data.get("updatedAt", "")
    limit = report_data.get("limit")
    manifest_path = output_dir / "manifest.json"

    title_suffix = f" (Sample: limit={limit:,})" if limit is not None else ""
    lines: List[str] = [
        f"# Open Lexicon Build & Data Quality Report — v{pack_version}{title_suffix}",
        "",
        f"> Automatically generated by {_md_link(report_dir, repo_root / 'build_lexicon.py')} "
        f"(schema v{SCHEMA_VERSION}) on `{updated_at}`.",
        f"> Mirrors and extends the profiling metrics from {_md_link(report_dir, repo_root / 'explore_lexicon_sources.ipynb')}.",
        "",
    ]

    if limit is not None:
        lines.extend(
            [
                f"> **Note:** This report was generated from a capped test run (`--limit {limit:,}` raw Kaikki lines per language), not a full production build.",
                "",
            ]
        )

    # Table of Contents
    toc_links = [
        f"[{ls['name']} (`{ls['lang']}`)](#{_anchor_for_lang(ls['name'], ls['lang'])})"
        for ls in sorted_langs
    ]
    lines.extend(
        [
            "## Table of Contents",
            "",
            "- [Overview of Generated Files](#overview-of-generated-files)",
            "- [Cross-Language Data Quality & Reduction Summary](#cross-language-data-quality--reduction-summary)",
            "- [Key Missing-Field Overview](#key-missing-field-overview)",
            "- [Language Reports](#language-reports): " + " · ".join(toc_links),
            "- [Referenced Repository Files](#referenced-repository-files)",
            "",
        ]
    )

    # 1. Overview of Generated Files
    lines.extend(
        [
            "## Overview of Generated Files",
            "",
            f"All generated build artifacts live in `{_rel_path(report_dir, output_dir)}/` "
            f"(gitignored release assets; indexed by {_md_link(report_dir, manifest_path, 'manifest.json')}).",
            "",
            "| Language | Pack Archive | SQLite (Uncompressed) | Archive (Compressed) | Compression | Lemmas | Lookup Forms | Attribution | SHA-256 (prefix) |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- | :--- |",
        ]
    )

    total_sqlite_b = 0
    total_comp_b = 0
    total_lemmas = 0
    total_lookups = 0
    total_raw_b = 0
    total_struct_b = 0

    for ls in sorted_langs:
        art = ls["artifacts"]
        cnt = ls["counts"]
        st = ls["storageBytes"]
        total_sqlite_b += art["uncompressedBytes"]
        total_comp_b += art["compressedBytes"]
        total_lemmas += cnt["lemmaCount"]
        total_lookups += cnt["formLookupCount"]
        total_raw_b += st["rawTotalBytes"]
        total_struct_b += st["structLemmaBytes"]

        pack_path = output_dir / art["archiveFilename"]
        attr_path = output_dir / art["attributionFilename"]
        anchor = _anchor_for_lang(ls["name"], ls["lang"])
        lines.append(
            f"| [{ls['name']} (`{ls['lang']}`)](#{anchor}) | "
            f"{_md_link(report_dir, pack_path, art['archiveFilename'])} | "
            f"{_fmt_mb(art['uncompressedBytes'])} | "
            f"**{_fmt_mb(art['compressedBytes'])}** | "
            f"{_fmt_reduction(art['compressedBytes'], art['uncompressedBytes'])} | "
            f"{cnt['lemmaCount']:,} | "
            f"{cnt['formLookupCount']:,} | "
            f"{_md_link(report_dir, attr_path, art['attributionFilename'])} | "
            f"`{art['sha256'][:12]}` |"
        )

    if len(sorted_langs) > 1:
        lines.append(
            f"| **Total ({len(sorted_langs)} packs)** | — | "
            f"**{_fmt_mb(total_sqlite_b)}** | **{_fmt_mb(total_comp_b)}** | "
            f"**{_fmt_reduction(total_comp_b, total_sqlite_b)}** | "
            f"**{total_lemmas:,}** | **{total_lookups:,}** | — | — |"
        )
    lines.append("")

    # 2. Cross-Language Data Quality & Reduction Summary
    lines.extend(
        [
            "## Cross-Language Data Quality & Reduction Summary",
            "",
            "| Language | Raw Entries | `form_of` Redirects | Final Lemmas | Raw All JSON | Structured JSON | Final Archive | Total Reduction | Forms Mapped | Zipf Ranked | Example Coverage | Labels |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    total_raw_entries = 0
    total_form_of = 0
    total_clean_f = 0
    total_mapped_f = 0
    total_zipf_ranked = 0
    total_ex_cov = 0
    total_labels_cnt = 0
    total_labels_bytes = 0

    for ls in sorted_langs:
        cnt = ls["counts"]
        st = ls["storageBytes"]
        infl = ls["inflections"]
        zf = ls["zipf"]
        ex = ls["examples"]
        lbl = ls["labels"]
        lemmas = cnt["lemmaCount"]
        clean_f = infl["totalCleanForms"]
        mapped_f = max(clean_f - infl["totalUnmappedForms"], 0)
        ex_cov = ex["lemmasWithTatoeba"] + ex["lemmasWithWiktionaryFallback"]

        total_raw_entries += cnt["rawTotalEntries"]
        total_form_of += cnt["formOfOnlyEntries"]
        total_clean_f += clean_f
        total_mapped_f += mapped_f
        total_zipf_ranked += zf["ranked_count"]
        total_ex_cov += ex_cov
        total_labels_cnt += lbl["count"]
        total_labels_bytes += lbl["bytes"]

        anchor = _anchor_for_lang(ls["name"], ls["lang"])
        lines.append(
            f"| [{ls['name']} (`{ls['lang']}`)](#{anchor}) | "
            f"{cnt['rawTotalEntries']:,} | "
            f"{cnt['formOfOnlyEntries']:,} ({_fmt_pct(cnt['formOfOnlyEntries'], cnt['rawTotalEntries'])}) | "
            f"{lemmas:,} | "
            f"{_fmt_mb(st['rawTotalBytes'])} | "
            f"{_fmt_mb(st['structLemmaBytes'])} | "
            f"{_fmt_mb(st['compressedArchiveBytes'])} | "
            f"**{_fmt_reduction(st['compressedArchiveBytes'], st['rawTotalBytes'])}** | "
            f"{_fmt_pct(mapped_f, clean_f)} | "
            f"{_fmt_pct(zf['ranked_count'], lemmas)} | "
            f"{_fmt_pct(ex_cov, lemmas)} | "
            f"{lbl['count']} ({_fmt_kb(lbl['bytes'])}) |"
        )
    if len(sorted_langs) > 1:
        lines.append(
            f"| **Total** | **{total_raw_entries:,}** | "
            f"**{total_form_of:,} ({_fmt_pct(total_form_of, total_raw_entries)})** | "
            f"**{total_lemmas:,}** | "
            f"**{_fmt_mb(total_raw_b)}** | **{_fmt_mb(total_struct_b)}** | "
            f"**{_fmt_mb(total_comp_b)}** | **{_fmt_reduction(total_comp_b, total_raw_b)}** | "
            f"**{_fmt_pct(total_mapped_f, total_clean_f)}** | "
            f"**{_fmt_pct(total_zipf_ranked, total_lemmas)}** | "
            f"**{_fmt_pct(total_ex_cov, total_lemmas)}** | "
            f"**{total_labels_cnt} ({_fmt_kb(total_labels_bytes)})** |"
        )
    lines.append("")

    # 3. Cross-Language Key Missing-Field Overview
    lines.extend(
        [
            "## Key Missing-Field Overview",
            "",
            "Percentage of final `lemmas` missing key optional/enriched fields (lower is better for core fields; POS-specific fields like `gender` and `principal` are evaluated per POS inside each language section):",
            "",
            "| Language | Missing `zipf` | Missing `sense.examples` | Missing `inflections` | Missing `synonyms` | Missing `antonyms` | Missing `related` | Missing `categories` | Nouns Missing `gender` | Verbs Missing `principal` |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for ls in sorted_langs:
        lemmas = ls["counts"]["lemmaCount"]
        tp = ls["fields"]["topLevelPresent"]
        sp = ls["fields"]["sensePresent"]
        pc = ls["fields"].get("posConditional") or {}
        noun_tot = int((pc.get("noun") or {}).get("_total", 0))
        noun_gen = int((pc.get("noun") or {}).get("gender", 0))
        verb_tot = int((pc.get("verb") or {}).get("_total", 0))
        verb_pri = int((pc.get("verb") or {}).get("principal", 0))
        anchor = _anchor_for_lang(ls["name"], ls["lang"])

        def _miss(present_cnt: int, denom: int) -> str:
            if denom <= 0:
                return "—"
            return f"{100.0 - _pct(present_cnt, denom):.1f}%"

        lines.append(
            f"| [{ls['name']} (`{ls['lang']}`)](#{anchor}) | "
            f"{_miss(int(tp.get('zipf', 0)), lemmas)} | "
            f"{_miss(int(sp.get('examples', 0)), lemmas)} | "
            f"{_miss(int(tp.get('inflections', 0)), lemmas)} | "
            f"{_miss(int(tp.get('synonyms', 0)), lemmas)} | "
            f"{_miss(int(tp.get('antonyms', 0)), lemmas)} | "
            f"{_miss(int(tp.get('related', 0)), lemmas)} | "
            f"{_miss(int(tp.get('categories', 0)), lemmas)} | "
            f"{_miss(noun_gen, noun_tot)} | "
            f"{_miss(verb_pri, verb_tot)} |"
        )
    lines.append("")

    # 4. Per-Language Sections
    lines.extend(["---", "", "# Language Reports", ""])
    for idx, ls in enumerate(sorted_langs):
        if idx > 0:
            lines.extend(["---", ""])
        lines.extend(_render_language_section(ls, report_dir, repo_root, output_dir))

    # 5. Referenced Repository Files
    repo_files = [
        ("build_lexicon.py", "Main CLI pipeline that downloads, cleans, enriches, and builds SQLite lexicon packs."),
        ("lexicon_config.py", "Language URLs, tag filtering rules, CEFR Zipf thresholds, and `LABEL_CATALOG`."),
        ("lexicon_report.py", "Statistics accumulator and automated Markdown report generator."),
        ("explore_lexicon_sources.ipynb", "Interactive exploration notebook used to validate the schema and metrics."),
        ("FORM_TAGS_REFERENCE.md", "Complete taxonomy of upstream `wiktextract` form tags and filtering rules."),
        ("ATTRIBUTION.md", "Repository-level upstream dataset credits and licensing summary."),
        ("README.md", "Project overview, SQLite schema, CLI reference, and release workflow."),
        ("LICENSE-CODE", "MIT License for pipeline code and notebooks."),
        ("LICENSE-DATA", "CC BY-SA 4.0 License for generated lexical databases and derived datasets."),
    ]
    lines.extend(
        [
            "---",
            "",
            "## Referenced Repository Files",
            "",
            "| File | Purpose |",
            "| :--- | :--- |",
        ]
    )
    for fname, desc in repo_files:
        fpath = repo_root / fname
        if fpath.exists():
            lines.append(f"| {_md_link(report_dir, fpath, fname)} | {desc} |")
    lines.append("")

    return "\n".join(lines)


def write_build_report(
    built_stats: Dict[str, Dict[str, Any]],
    pack_version: str,
    output_dir: Path,
    reports_dir: Path,
    repo_root: Path,
    report_file: Optional[Path] = None,
    limit: Optional[int] = None,
) -> Path:
    """
    Merges newly built language stats into the version's stats store (inside
    `output_dir`) and writes the Markdown report into `reports_dir` (or
    `report_file` if explicitly provided).
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    target_report = (
        report_file
        if report_file is not None
        else reports_dir / default_report_filename(pack_version, limit=limit)
    )
    target_report.parent.mkdir(parents=True, exist_ok=True)

    store_path = _stats_store_path(output_dir, pack_version, limit=limit)
    if store_path.exists():
        try:
            report_data = json.loads(store_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            report_data = {}
    else:
        report_data = {}

    report_data["schemaVersion"] = SCHEMA_VERSION
    report_data["version"] = pack_version
    report_data["limit"] = limit
    report_data["updatedAt"] = (
        dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    )
    report_data.setdefault("languages", {}).update(built_stats)

    tmp_store = store_path.with_suffix(".json.tmp")
    tmp_store.write_text(
        json.dumps(report_data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    tmp_store.rename(store_path)

    markdown = render_markdown_report(
        report_data=report_data,
        report_path=target_report,
        repo_root=repo_root,
        output_dir=output_dir,
    )
    tmp_md = target_report.with_suffix(target_report.suffix + ".tmp")
    tmp_md.write_text(markdown, encoding="utf-8")
    tmp_md.rename(target_report)

    return target_report
