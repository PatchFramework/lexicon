# Open Lexicon

Compact, self-describing, read-only SQLite lexical databases built from open
linguistic datasets (**Wiktionary / Kaikki.org**, **Tatoeba**, and
**`wordfreq`**).

Raw Wiktionary/Kaikki dumps are multi-gigabyte JSONL files packed with wiki
templates, pronunciation URLs, maintenance categories, and duplicated redirect
pages. This project transforms them into lean, indexed, single-file `.sqlite.gz`
databases (**~6–10 MB compressed** for German, Spanish, and Portuguese; **~65
MB** for full 960k-lemma English) ready for offline querying in desktop, server,
mobile, or NLP pipelines.

---

## Key Features

- **Massive Size Reduction (~96–99% smaller):** A ~1 GB German or Spanish Kaikki
  JSONL dump shrinks to **~8–10 MB `.sqlite.gz`** while preserving definitions,
  canonical inflections, examples, relations, categories, and frequency scores.
- **Structured 2-Layer Grammatical Schema:** Promotes headline attributes
  (`gender`, `plural`, `comparative`, `superlative`, `principal`, and optional
  multi-script `scripts`) to top-level keys and groups inflections
  hierarchically by tense/mood/case
  (`inflections: { group -> { slot -> surface } }`) instead of repeating flat
  tag arrays. Single-script languages omit `scripts` completely.
- **Self-Describing Metadata (`labels` table):** Every SQLite database ships a
  tiny (~2–5 KB) `labels` table containing source-language display labels,
  native grammatical cues (e.g., `der`/`die`/`das`, `ich`/`du`, `yo`/`tú`,
  `eu`/`tu`), and sort order for every grammatical key referenced in that pack.
  Consumers can render any language pack generically without hardcoding
  language-specific rules.
- **Fast Reverse Inflection Lookup (`form_lookup` table):** Maps inflected
  surface forms (e.g., `gingen` → `gehen`, `hablábamos` → `hablar`, `Häuser` →
  `Haus`) back to their parent lemma IDs via a B-tree index.
- **Probability-Summed Corpus Frequencies (`wordfreq`):** Computes exact total
  lexeme Zipf scores ($\log_{10}(\sum p_i \times 10^9)$) across the lemma and
  its canonical inflected forms rather than distorting the logarithmic scale
  with a naive average.
- **Natural Example Enrichment (Tatoeba):** Replaces noisy or missing Wiktionary
  examples with up to **3** concise Tatoeba sentences (prioritizing at least 1
  base-form sentence and up to 2 distinct inflected-form sentences, ranked by
  readability), while automatically generating per-language contributor
  attribution files.

---

## Supported Languages

Out-of-the-box configurations in [`lexicon_config.py`](./lexicon_config.py) (all
using the English Wiktionary edition for uniform English glosses):

| Code | Language   | Native Name | Approximate Lemmas | Raw Kaikki `.jsonl.gz` | Notes |
| :--- | :--------- | :---------- | -----------------: | ---------------------: | :---- |
| `bg` | Bulgarian  | Български   |            ~23,000 |                 ~21 MB | `scripts` (`stressed`, `latn`), definite/count noun forms, aorist & imperfect verbs, `aspect` pairs |
| `cs` | Czech      | Čeština     |            ~49,000 |                 ~24 MB | 7-case noun declensions, verb conjugations & `aspect` pairs, nominative adjective agreement |
| `da` | Danish     | Dansk       |            ~27,000 |                 ~12 MB | Common/neuter gender, def/indef & genitive declensions, active/passive verbs |
| `de` | German     | Deutsch     |           ~103,000 |                 ~99 MB | Gender, noun cases, verb conjugations |
| `en` | English    | English     |           ~961,000 |                ~534 MB | Full English lexicon |
| `es` | Spanish    | Español     |           ~124,000 |                ~103 MB | Gender, full Romance verb & adj inflections |
| `et` | Estonian   | Eesti       |             ~8,600 |                  ~6 MB | 14-case noun declensions, synthetic verb paradigms (`ma`/`da`-infinitives), core adj stems |
| `fi` | Finnish    | Suomi       |           ~181,000 |                ~273 MB | 11 core noun cases (possessive grids pruned), verb paradigms + passive, core adj stems |
| `fr` | French     | Français    |           ~103,000 |                 ~59 MB | Gender, verb conjugations, adj agreement, IPA-form filtering |
| `hr` | Croatian   | Hrvatski    |            ~32,000 |                 ~34 MB | Latin-script Croatian subset, pitch-accent normalization, 7-case nouns, `aspect` pairs |
| `hu` | Hungarian  | Magyar      |            ~42,000 |                 ~55 MB | 18-case noun declensions (possessive grids pruned), normalized indefinite/definite verbs |
| `it` | Italian    | Italiano    |           ~139,000 |                 ~77 MB | Gender, editorial stress-accent normalization, `compound_of` pruning |
| `ja` | Japanese   | 日本語      |           ~112,000 |                 ~49 MB | `scripts` (`kana`, `latn`), modern verb/adj conjugations, MeCab tokenization |
| `ko` | Korean     | 한국어      |            ~43,000 |                 ~22 MB | `scripts` (`latn`, `hanja`), speech-level conjugations, MeCab-ko tokenization |
| `lt` | Lithuanian | Lietuvių    |             ~9,700 |                  ~9 MB | Pitch-accent normalization, 7-case nouns, normalized 5-tense/mood verbs, adj agreement |
| `lv` | Latvian    | Latviešu    |            ~17,000 |                 ~17 MB | 7-case nouns, verb conjugations + debitive, participle & definite/indefinite adj agreement |
| `nl` | Dutch      | Nederlands  |            ~74,000 |                 ~31 MB | Gender, verb conjugations (`ik`/`jij`/`hij`/`wij`), `-e` adjective inflection |
| `pl` | Polish     | Polski      |           ~114,000 |                 ~89 MB | 7-case noun declensions, synthetic past/present/future verbs & `aspect` pairs, virile agreement |
| `pt` | Portuguese | Português   |            ~88,000 |                 ~60 MB | Gender, personal infinitive & Romance inflections |
| `ro` | Romanian   | Română      |           ~108,000 |                 ~40 MB | 3-gender nouns (def/indef & gen-dat), Romance verb conjugations, adj agreement |
| `ru` | Russian    | Русский     |            ~63,000 |                 ~91 MB | `scripts` (`stressed`, `latn`), 6-case nouns, verb conjugations & `aspect` pairs, pre-1918 pruning |
| `sk` | Slovak     | Slovenčina  |            ~12,000 |                  ~6 MB | Normalized `sk-ndecl` & `sk-conj` paradigms, `aspect` pairs, nominative adjective agreement |
| `sl` | Slovenian  | Slovenščina |             ~6,100 |                  ~3 MB | Singular/dual/plural nouns & verbs, supine, tonal-diacritic normalization, `aspect` pairs |
| `sv` | Swedish    | Svenska     |            ~63,000 |                 ~34 MB | Common/neuter gender, def/indef declensions, supine & active/passive verbs |
| `tr` | Turkish    | Türkçe      |            ~29,000 |                 ~38 MB | 6-case noun declensions (possessive bloat pruned), 9-tense normalized verb paradigms |
| `uk` | Ukrainian  | Українська  |            ~32,000 |                 ~36 MB | `scripts` (`stressed`, `latn`), 7-case nouns, synthetic future & `aspect` pairs |
| `zh` | Chinese    | 中文        |           ~162,000 |                ~156 MB | `scripts` (`pinyin`, `hans`, `hant`), jieba tokenization |

Adding another language requires only adding its Kaikki + Tatoeba URLs to
`LANGUAGES` and its source-language grammatical display names to `LABEL_CATALOG`
in [`lexicon_config.py`](./lexicon_config.py).

---

## Data Sources

1. **Wiktionary via [Kaikki.org](https://kaikki.org/dictionary/)
   (`wiktextract`):** Pre-parsed English-edition Wiktionary JSONL dumps (CC
   BY-SA 4.0).
2. **[Tatoeba Project](https://tatoeba.org/en/downloads):** Per-language
   `sentences_detailed.tsv.bz2` exports (CC BY 2.0 FR).
3. **[`wordfreq`](https://github.com/rspeer/wordfreq):** Multilingual word
   frequency distributions supporting 40+ languages including CJK via
   `wordfreq[cjk]` (CC BY-SA 4.0 data / Apache 2.0 code).

See [ATTRIBUTION.md](./ATTRIBUTION.md) for full upstream credits.

---

## Transformation Pipeline

Running `build_lexicon.py` applies the following deterministic pipeline to each
language:

1. **Deduplicate `form_of` Redirects:** Standalone Kaikki entries whose senses
   are all `form_of` redirects are excluded from `lemmas` and resolved into the
   lightweight `form_lookup(surface_lower, lemma_id)` reverse index.
2. **Strip Non-Essential Fields:** Drops `lang`, `lang_code` (stored once in
   `meta`), `sounds`, `translations`, `etymology_*`, `head_templates`,
   `inflection_templates`, `descendants`, `links`, `raw_tags`, and wiki
   identifiers.
3. **Prune & Structure `forms`:**
   - Removes internal parser/template/error tags (`dummy-*`, `error-*`,
     `table-tags`, `inflection-template`, `class`, `auxiliary`, CJK lookup
     codes), compound/clitic bloat (`multiword-construction`,
     `includes-article`, `combined-form`),
     non-canonical/archaic/dialectal/diminutive variants, and verbose adjective
     case-declension grids. See
     [FORM_TAGS_REFERENCE.md](./FORM_TAGS_REFERENCE.md) for the complete
     1,350-tag taxonomy.
   - Deduplicates strict-subset summary rows for identical surface strings.
   - Promotes `plural`, `feminine`/`masculine` noun counterparts, `comparative`,
     `superlative`, and verb `principal` parts to top-level keys, and groups
     remaining canonical inflections into
     `inflections: { group_key -> { slot_key -> surface_form } }`.
4. **Collapse `senses[]` to a Single Best `sense`:** Scores candidate senses
   starting from Wiktionary's primary ordering (`index 0`) while penalizing
   `form_of`/`alt_of` stubs, `archaic`/`obsolete`/`historical`/`dated`/`rare`
   senses, `slang`/`dialectal`/`vulgar` tags, and meta-wrapper glosses. Extracts
   `gender` to the root and separates `register` and `region` tags from
   `sense.tags`.
5. **Flatten Relations & Categories:**
   - Extracts flat `List[str]` for `synonyms` (max 5) and `antonyms` (max 5),
     dropping `_dis1` and wrapper objects.
   - Merges `hyponyms` + `related` + `derived` into a single `related`
     `List[str]` (ranked by `wordfreq` Zipf, capped at 5).
   - Filters `categories` to clean single-word category names (stripping
     Wikimedia maintenance entries such as `"Pages with 3 entries"` and
     `"incorrect language header"`).
   - Omits any empty optional key completely to minimize storage.
6. **Compute Total Lexeme Zipf Score:** Sums linear probabilities
   (`wordfreq.word_frequency`) across `{lemma} ∪ {canonical inflected forms}`
   and converts back via $\log_{10}(P \times 10^9)$. Reference frequency bands
   are documented in [`lexicon_config.py`](./lexicon_config.py) (`A1 >= 5.1`,
   `A2 >= 4.5`, `B1 >= 3.9`, `B2 >= 3.3`, `C1 >= 2.6`, `C2 > 0.0`).
7. **Replace Examples with Tatoeba Sentences:** Indexes clean Tatoeba sentences
   (4–14 words, ≤110 chars, ranked by average word Zipf readability). When
   matches exist, replaces original Wiktionary examples with up to 3 plain
   sentences (**≥1 base form + up to 2 distinct inflected forms**), storing
   uniform `List[str]` in `sense.examples` and recording contributor usernames
   for `ATTRIBUTION_<lang>.md`.
8. **Build & Optimize SQLite:** Writes `meta`, `labels`, `lemmas`, and
   `form_lookup`, creates B-tree indexes, runs `ANALYZE` and `VACUUM`,
   compresses with gzip level 9 (`.sqlite.gz`), computes SHA-256 checksums, and
   updates `manifest.json`.
9. **Generate Build & Data-Quality Report (`reports/`):** Automatically writes a
   versioned Markdown report (`reports/build_report_v<version>.md`) containing
   an overview of all generated files, cross-language data reduction funnels,
   field coverage & missing-field percentages, POS-conditional grammatical
   completeness, inflection mapping diagnostics, Zipf/CEFR distributions, and
   Tatoeba example coverage lift — with a dedicated section per language and
   relative links to referenced repository and output files.

---

## SQLite Database Schema

```sql
-- Pack-level metadata (schema_version, lang_code, gloss_lang, pack_version, built_at, license, counts)
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Self-describing display labels in the pack's own language (only referenced keys are stored)
CREATE TABLE labels (
    scope      TEXT NOT NULL,     -- 'gender' | 'pos' | 'group' | 'slot' | 'script'
    key        TEXT NOT NULL,     -- e.g. 'n', 'pres_ind', '1s', 'gen', 'kana', 'hans'
    sort_order INTEGER NOT NULL,  -- canonical display order
    label      TEXT NOT NULL,     -- e.g. 'Neutrum', 'Präsens', 'Genitiv', 'かな', '简体'
    native_cue TEXT,              -- e.g. 'das', 'ich', 'yo', 'eu' (nullable)
    PRIMARY KEY (scope, key)
);

-- One row per canonical lemma + part of speech
CREATE TABLE lemmas (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    word       TEXT NOT NULL,
    word_lower TEXT NOT NULL,
    pos        TEXT NOT NULL,
    gender     TEXT,
    zipf       REAL NOT NULL DEFAULT 0.0,
    entry_json TEXT NOT NULL
);

-- Reverse lookup from any inflected surface form to its parent lemma ID
CREATE TABLE form_lookup (
    surface_lower TEXT NOT NULL,
    lemma_id      INTEGER NOT NULL
);
```

### Example Entry JSON (`lemmas.entry_json`)

```json
{
  "word": "gehen",
  "pos": "verb",
  "zipf": 6.31,
  "principal": ["geht", "ging", "gegangen"],
  "sense": {
    "glosses": ["to go, to walk"],
    "tags": ["intransitive"],
    "examples": [
      "Ich muss jetzt nach Hause gehen.",
      "Er geht jeden Tag zur Arbeit.",
      "Gestern gingen wir ins Kino."
    ]
  },
  "inflections": {
    "non_finite": {
      "inf": "gehen",
      "part_pres": "gehend",
      "part_past": "gegangen"
    },
    "pres_ind": {
      "1s": "gehe",
      "2s": "gehst",
      "3s": "geht",
      "1p": "gehen",
      "2p": "geht",
      "3p": "gehen"
    },
    "past_ind": {
      "1s": "ging",
      "2s": "gingst",
      "3s": "ging",
      "1p": "gingen",
      "2p": "gingt",
      "3p": "gingen"
    }
  },
  "synonyms": ["fahren", "abfahren", "funktionieren", "aufgehen"],
  "antonyms": ["kommen", "rennen"],
  "related": ["fahren", "vorgehen", "gehts", "ausgehen", "umgehen"],
  "categories": ["Gaits"]
}
```

### Example SQL Queries

```sql
-- 1. Direct lemma lookup (ordered by highest frequency first)
SELECT id, word, pos, gender, zipf, entry_json
FROM lemmas
WHERE word_lower = lower('gehen')
ORDER BY zipf DESC;

-- 2. Reverse lookup for an inflected surface form (e.g., 'gingen' -> 'gehen')
SELECT DISTINCT l.id, l.word, l.pos, l.zipf, l.entry_json
FROM form_lookup f
JOIN lemmas l ON l.id = f.lemma_id
WHERE f.surface_lower = lower('gingen')
ORDER BY l.zipf DESC;

-- 3. Top 500 most frequent lemmas
SELECT word, pos, gender, zipf
FROM lemmas
ORDER BY zipf DESC
LIMIT 500;

-- 4. Load self-describing display labels for the pack
SELECT scope, key, sort_order, label, native_cue
FROM labels
ORDER BY scope, sort_order;
```

---

## Replicating & Building Locally

### Prerequisites

- Python **3.10+** (tested on Python 3.12)
- ~2 GB free disk space for cached Kaikki/Tatoeba source downloads (for all 4
  languages)

### Installation

```bash
git clone <your-repo-url>
cd lexicon
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Build Lexicon Packs

```bash
# Build German only (downloads source dumps automatically into data_cache/)
python build_lexicon.py --lang de

# Build all configured languages (de, en, es, pt) with a release version and base URL
python build_lexicon.py --all \
  --version 2026.12 \
  --base-url https://github.com/<owner>/lexicon/releases/download/v2026.12

# Fast smoke test on the first 10,000 raw lines (keeps uncompressed .sqlite for inspection)
python build_lexicon.py --lang de --limit 10000 --keep-sqlite
```

### Generated Output Files

- **`output/`** _(gitignored — publish as release assets)_:
  - `lexicon_<lang>.sqlite.gz` (or `.sqlite.zip` with `--format zip`)
  - `ATTRIBUTION_<lang>.md` (exact source & Tatoeba contributor credits)
  - `manifest.json` (index of all built packs with `sha256`, `compressedBytes`,
    `uncompressedBytes`, `lemmaCount`, and optional `url`)
- **`reports/`** _(tracked in git — commit and push with each release)_:
  - `build_report_v<version>.md` (automated Markdown report with generated file
    overview, storage reduction funnel, missing-field percentages, POS & CEFR
    distributions, inflection mapping diagnostics, and per-language sections;
    incremental per-language builds for the same `--version` merge
    automatically)

### CLI Options

| Flag                   | Default      | Description                                                                 |
| :--------------------- | :----------- | :-------------------------------------------------------------------------- |
| `--lang <code>...`     | —            | One or more language codes to build (`bg`, `cs`, `da`, `de`, `en`, `es`, `et`, `fi`, `fr`, `hr`, `hu`, `it`, `ja`, `ko`, `lt`, `lv`, `nl`, `pl`, `pt`, `ro`, `ru`, `sk`, `sl`, `sv`, `tr`, `uk`, `zh`). |
| `--all`                | `false`      | Build all languages configured in `lexicon_config.py`.                      |
| `--cache-dir <path>`   | `data_cache` | Directory for cached Kaikki/Tatoeba downloads.                              |
| `--output-dir <path>`  | `output`     | Output directory for archives, attributions, and `manifest.json`.           |
| `--reports-dir <path>` | `reports`    | Output directory for generated Markdown build & quality reports.            |
| `--report-file <path>` | `None`       | Optional explicit Markdown report path (overrides `--reports-dir` naming).  |
| `--no-report`          | `false`      | Skip generating the Markdown statistics report.                             |
| `--version <str>`      | `YYYY.MM`    | Version string recorded in `meta`, `manifest.json`, and report filename.    |
| `--format gz\|zip`     | `gz`         | Archive format for the output SQLite database.                              |
| `--keep-sqlite`        | `false`      | Retain the uncompressed `.sqlite` file alongside the archive.               |
| `--min-zipf <float>`   | `0.0`        | Minimum summed-lemma Zipf score required to include an entry.               |
| `--limit <int>`        | `None`       | Cap raw Kaikki JSONL lines processed per language (for testing).            |
| `--no-tatoeba`         | `false`      | Skip Tatoeba download/indexing and keep sanitized Wiktionary examples only. |
| `--base-url <url>`     | `None`       | Base URL prefix used to populate `url` in `manifest.json`.                  |

### Interactive Data Exploration

To inspect field distributions, missing-value rates, Zipf frequency curves, and
Tatoeba coverage lift across languages:

```bash
jupyter lab explore_lexicon_sources.ipynb
```

---

## Publishing Releases

packs, `manifest.json`, and `ATTRIBUTION_<lang>.md` files are excluded from git
history via `.gitignore` and should be published as versioned release artifacts
(e.g., via GitHub Releases). Build reports in `reports/` are intentionally
tracked in git so data-quality statistics are versioned and pushed alongside the
repository:

```bash
gh release create v2026.12 \
  output/lexicon_*.sqlite.gz \
  output/manifest.json \
  output/ATTRIBUTION_*.md \
  --title "Lexicon Packs v2026.12"
```

---

## Licensing

- **Transformation code & notebooks:** [MIT License](./LICENSE-CODE)
- **Generated lexical databases & derived datasets:**
  [CC BY-SA 4.0](./LICENSE-DATA)

See [LICENSE](./LICENSE) and [ATTRIBUTION.md](./ATTRIBUTION.md) for full
details.
