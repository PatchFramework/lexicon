# Data Sources & Attribution

The lexical databases built by this project combine, clean, and restructure open linguistic data from the following upstream sources. Downstream users distributing or embedding the generated SQLite packs must retain appropriate attribution to these projects.

## 1. Wiktionary & Kaikki.org (`wiktextract`)
- **Upstream Source:** English Wiktionary dumps pre-parsed by [Kaikki.org](https://kaikki.org/dictionary/) using [`wiktextract`](https://github.com/tatuylonen/wiktextract) (created by Tatu Ylonen).
- **License:** [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) and GFDL.
- **Credit:** Wiktionary contributors (https://en.wiktionary.org) and Kaikki.org.

## 2. Tatoeba Example Sentences
- **Upstream Source:** Per-language `sentences_detailed` exports from the [Tatoeba Project](https://tatoeba.org/en/downloads).
- **License:** [Creative Commons Attribution 2.0 France (CC BY 2.0 FR)](https://creativecommons.org/licenses/by/2.0/fr/).
- **Credit:** Tatoeba and its sentence contributors. Every build automatically generates a per-language `ATTRIBUTION_<lang>.md` file listing the exact count and contributor usernames of all Tatoeba sentences included in that language pack.

## 3. `wordfreq` Corpus Frequency Data
- **Upstream Source:** [`wordfreq`](https://github.com/rspeer/wordfreq) by Robyn Speer (compiled from Wikipedia, OpenSubtitles, news, books, and web corpora across 40+ languages).
- **License:** Frequency data licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); software library under Apache 2.0.
- **Credit:** Robyn Speer, *wordfreq* (https://github.com/rspeer/wordfreq).
