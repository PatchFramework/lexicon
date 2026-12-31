# Wiktextract / Kaikki.org Form & Sense Tags Reference (All Languages)

This reference documents **every canonical tag** defined by upstream [`tatuylonen/wiktextract`](https://github.com/tatuylonen/wiktextract/blob/master/src/wiktextract/tags.py) (the parser behind Kaikki.org Wiktionary dumps). Because `wiktextract` does not publish a separate human-readable guide, `src/wiktextract/tags.py` is the canonical source of truth across all 1,300+ languages.

### How `wiktextract` Organizes Tags
1. **`valid_tags` (1,350 tags across 32 active categories):** Normalized grammatical, morphological, register, script, and structural tags — listed in full below.
2. **`uppercase_tags` (2,143 proper-noun tags):** Geographic, regional, dialect, and language-variety labels such as `Brazil`, `Portugal`, `Austria`, `Switzerland`, `Bavaria`, `US`, `UK`, `Mexico`, `Rioplatense`, `Cantonese`, `Mandarin`, etc. (These appear primarily on `sense.tags` or dialectal `forms[].tags`.)
3. **`raw_tags`:** Unmapped strings extracted verbatim from Wiktionary templates/table headers that did not match `valid_tags` or `uppercase_tags` (dropped in our pipeline).

---

## 1. Category Overview & Recommended Policy for Compact Lexicon Packs

| Category | Priority | Tags | Meaning | Recommended Policy | Notes |
| :--- | ---: | ---: | :--- | :--- | :--- |
| [`referent`](#cat-referent) | 500 | 6 | Obviative / proximate / same-subject / different-subject discourse-reference markers. | **SELECTIVE** | Mostly indigenous/switch-reference languages; rarely appears in European/CJK languages. |
| [`degree`](#cat-degree) | 400 | 6 | Adjective/adverb degree of comparison (positive, comparative, superlative, equal, inferior, superior). | **KEEP** | Essential for adjectives/adverbs (gut → besser → am besten; good → better → best). |
| [`gender`](#cat-gender) | 390 | 10 | Grammatical gender (masculine, feminine, neuter, common-gender, gender-neutral). | **KEEP** | Essential for German (der/die/das), Spanish/Portuguese/French nouns & adjectives. |
| [`person`](#cat-person) | 380 | 13 | Grammatical person (1st, 2nd, 3rd person, impersonal, inclusive/exclusive). | **KEEP** | Required to identify verb conjugation slots (ich/du/er, yo/tú/él, eu/tu/ele). |
| [`object`](#cat-object) | 375 | 27 | Object-agreement verb conjugations (marking the person/number/gender of the grammatical object). | **SELECTIVE** | Needed for Hungarian, Swahili, Basque, Georgian; rarely appears in DE/EN/ES/PT. |
| [`case`](#cat-case) | 370 | 114 | Grammatical case (nominative, accusative, dative, genitive, vocative, instrumental, locative, partitive, etc.). | **KEEP** | Essential for German (4 cases), Russian/Polish/Latin/Finnish/Turkish declensions. |
| [`number`](#cat-number) | 360 | 15 | Grammatical number (singular, plural, dual, paucal, collective, trial). | **KEEP** | Essential for noun plurals and verb/adjective agreement (dual for Arabic/Slavic). |
| [`possession`](#cat-possession) | 350 | 12 | Possessive morphology (possessed, possessive, construct state, 1st/2nd/3rd-person possessive). | **KEEP** | Used in Arabic, Hebrew, Hungarian, Turkish, and Semitic/Uralic languages. |
| [`voice`](#cat-voice) | 200 | 6 | Grammatical voice (active, passive, middle, mediopassive, affective). | **KEEP** | Useful for distinguishing active vs. passive/middle forms. |
| [`tense`](#cat-tense) | 190 | 40 | Grammatical tense of verbs (present, past, future, preterite, imperfect, pluperfect, aorist, etc.). | **KEEP** | Core verb conjugation info across all languages. |
| [`aspect`](#cat-aspect) | 180 | 18 | Verbal aspect (perfective, imperfective, progressive, habitual, inchoative, etc.). | **KEEP** | Important for Slavic (Russian/Polish), Greek, Arabic, and Romance/English progressive forms. |
| [`mood`](#cat-mood) | 170 | 78 | Grammatical mood (indicative, subjunctive, imperative, conditional, optative, potential, jussive, etc.). | **KEEP** | Essential for German Konjunktiv, Spanish/Portuguese subjunctive, imperatives, and conditionals. |
| [`non-finite`](#cat-non-finite) | 160 | 37 | Non-finite verb forms (infinitive, participle, gerund, supine, converb, verbal-noun, etc.). | **KEEP** | Core non-finite verb forms (infinitive, present/past participle, gerund). |
| [`polarity`](#cat-polarity) | 150 | 2 | Negative / connegative inflectional verb forms. | **KEEP** | Important for Japanese, Finnish, Turkish, and languages with morphological negation. |
| [`pos`](#cat-pos) | 50 | 14 | Part-of-speech qualifiers attached as tags inside forms or senses (noun, verb, adjective, proper-noun, etc.). | **KEEP** | Helps disambiguate nominalized or adjectival verb forms. |
| [`category`](#cat-category) | 40 | 9 | Noun/adjective grammatical subcategories (countable, uncountable, animate, inanimate, comparable, virile). | **KEEP (sense)** | Helpful on `sense.tags` (e.g., English countable vs. uncountable, Slavic animate/virile). |
| [`transitivity`](#cat-transitivity) | 35 | 4 | Verb argument structure (transitive, intransitive, ditransitive, ambitransitive). | **KEEP (sense)** | Great on `sense.tags`; usually not needed as a filter on `forms`. |
| [`register`](#cat-register) | 30 | 21 | Formality, politeness, and usage register (formal, informal, colloquial, slang, vulgar, polite, honorific, vos-form, etc.). | **MIXED** | Keep `formal`/`informal`/`polite`/`honorific`/`vos-form` where pedagogically useful; drop `slang`/`vulgar`/`humorous`/`colloquial` noise from `forms`. |
| [`dialect`](#cat-dialect) | 25 | 4 | Temporal / standardness status (`archaic`, `dated`, `nonstandard`, `obsolete`). | **DROP (forms) / PENALIZE (sense)** | Noise for modern language usage (e.g., English `runnest`, German obsolete spellings). |
| [`class`](#cat-class) | 20 | 95 | Inflection/declension paradigm class labels (`strong`, `weak`, `mixed`, `class-1`, `first-declension`, `regular`, `irregular`, etc.). | **DROP (forms)** | Describes the paradigm rule rather than a surface word slot; causes German adjective grid explosion (`weak`/`mixed`). |
| [`gradation`](#cat-gradation) | 15 | 1 | Consonant gradation marker (`no-gradation`). | **SELECTIVE** | Specific to Uralic languages (Finnish, Estonian, Sámi). |
| [`trigger`](#cat-trigger) | 15 | 16 | Austronesian focus/trigger voice markers (actor-trigger, object-trigger, locative-trigger, etc.). | **SELECTIVE** | Specific to Tagalog/Filipino and other Austronesian languages. |
| [`derivation`](#cat-derivation) | 13 | 6 | Cross-POS derivational relation tags (`noun-from-verb`, `adjective-from-verb`, etc.). | **SELECTIVE** | Metadata describing how a word was derived; rarely needed on compact inflection tables. |
| [`mod`](#cat-mod) | 10 | 5 | Abbreviation / contraction markers (`abbreviation`, `acronym`, `contraction`, `unabbreviated`). | **SELECTIVE** | Useful on senses; optional on forms. |
| [`phonetic`](#cat-phonetic) | 10 | 4 | Phonological / pronunciation-conditioned variants (`rhotic`, `non-rhotic`, `strong-pron`, `weak-pron`). | **DROP** | Pronunciation-only metadata (omitted when audio/pronunciation fields are dropped). |
| [`with`](#cat-with) | 10 | 131 | Prepositional and case-governance markers (`with-dative`, `with-accusative`, `with-genitive`, `with-infinitive`, etc.). | **KEEP (sense) / DROP (forms)** | Great on `sense.tags` (e.g., German verbs taking dative/genitive); rarely needed inside `forms[]`. |
| [`detail`](#cat-detail) | 5 | 42 | Wiktionary structural/table markers, romanization systems, and CJK dictionary lookup codes (`table-tags`, `inflection-template`, `class`, `auxiliary`, `cangjie-input`, `four-corner`, `IPA`, `Rōmaji`, `Jyutping`, etc.). | **DROP (meta/codes)** | Drop `table-tags`, `inflection-template`, `class`, `auxiliary`, `Wiktionary-specific`, `cangjie-input`, `four-corner`, `radical*`. Keep `romanization`/`Rōmaji` only if supporting CJK readings. |
| [`script`](#cat-script) | 5 | 86 | Writing system / script identifiers (`Hiragana`, `Katakana`, `Kanji`, `Simplified-Chinese`, `Traditional-Chinese`, `Cyrillic`, `Arabic`, `Latin`, etc.). | **SELECTIVE** | Essential for Japanese/Chinese/Serbian/Arabic packs; unused for pure Latin-script packs. |
| [`misc`](#cat-misc) | 1 | 505 | Large catch-all bucket of 505 miscellaneous morphological, orthographic, syntactic, and Wiktionary-specific tags (`multiword-construction`, `diminutive`, `alternative`, `predicative`, `definite`, `indefinite`, `canonical`, `reflexive`, `separable`, `inseparable`, etc.). | **SELECTIVE** | Review carefully! Drop `multiword-construction`, `diminutive`, `alternative`, `predicative`, `pronunciation-spelling`, `rare`, `historical`, `dialectal`, `regional`. Keep `definite`/`indefinite` (when needed for Scandinavian/Germanic nouns) or `reflexive`. |
| [`error`](#cat-error) | 0 | 7 | Wiktextract parser/Lua failure flags (`error-unrecognized-form`, `error-lua-exec`, `error-lua-timeout`, etc.). | **ALWAYS DROP** | Always filter out any tag starting with `error-`. |
| [`dummy`](#cat-dummy) | -2 | 14 | Internal wiktextract HTML table-parsing directives (`dummy-skip-this`, `dummy-reset-headers`, etc.). | **ALWAYS DROP** | Internal parser artifacts — always filter out any tag starting with `dummy-`. |
| [`dummy2`](#cat-dummy2) | -3 | 2 | Secondary internal table-cell removal directives (`dummy-ignored-text-cell`, `dummy-remove-this-cell`). | **ALWAYS DROP** | Internal parser artifacts — always filter out any tag starting with `dummy-`. |

---

## 2. High-Impact Tags to Know (Especially for DE, EN, ES, PT)

| Tag | Category | What It Means |
| :--- | :--- | :--- |
| `table-tags` | `detail` | Synthetic header row marking the start of a Wiktionary inflection table (not a real word form). |
| `inflection-template` | `detail` | Name of the MediaWiki template (e.g. `de-conj`, `es-conj`) used to build the table (not a word). |
| `class` | `detail` | Inflection paradigm label (e.g. `strong`, `weak`, `7 strong`) injected as a synthetic form row. |
| `auxiliary` | `detail` | Auxiliary verb used for compound tenses (e.g. German `sein`/`haben`). |
| `multiword-construction` | `misc` | Analytic multi-word tense/mood phrase (e.g. German `ich werde gegangen sein`, Spanish `había hablado`). Huge bloat in verb tables! |
| `includes-article` | `misc` | Inflected form combined with an article (e.g. German `ein schneller`, `der schnelle`). Causes ~96 extra rows per German adjective. |
| `without-article` | `misc` | German strong adjective declension used without a preceding article. |
| `predicative` | `case` | Adjective form used after a copula verb (`das Haus ist schnell`) — repeats the uninflected base form 4× across genders/numbers. |
| `attributive` | `case` | Adjective form used directly before a noun (`das schnelle Haus`). |
| `diminutive` | `misc` | Diminutive noun form (e.g. German `Häuschen`, `Häusl`, `Häusli`, Spanish `casita`). Often 10–20 dialectal variants per German noun. |
| `canonical` | `misc` | Canonical display form with diacritics/stress/vowel marks (e.g. Russian stress accents, Arabic tashkīl, Latin macrons). |
| `form-of` | `misc` | Indicates a sense/entry is an inflected form pointing to another lemma. |
| `alternative` | `misc` | Alternative spelling or variant form. |
| `pronunciation-spelling` | `misc` | Eye-dialect / phonetic respelling (e.g. English `gooid`, `gonna`). |
| `vos-form` | `register` | Latin American Spanish second-person singular *voseo* conjugation (`vos hablás`). |
| `subjunctive-i` | `mood` | German Konjunktiv I (indirect speech, e.g. `er gehe`). |
| `subjunctive-ii` | `mood` | German Konjunktiv II (hypothetical/polite, e.g. `er ginge`). |
| `preterite` | `tense` | Simple past tense (especially Spanish *pretérito indefinido* / Portuguese *pretérito perfeito*). |
| `imperfect` | `tense` | Past imperfect tense (Spanish `hablaba`, Portuguese `falava`). |
| `pluperfect` | `tense` | Past perfect tense (Portuguese synthetic `falara`). |
| `gerund` | `non-finite` | Verbal adverb / `-ing` / `-ndo` form (Spanish `hablando`, Portuguese `falando`). |
| `participle` | `non-finite` | Present or past participle (German `gehend`/`gegangen`, English `running`/`run`, Spanish `hablado`). |
| `infinitive` | `non-finite` | Base dictionary verb form (`gehen`, `run`, `hablar`, `falar`). |
| `personal` | `misc` | Portuguese *infinitivo pessoal* (personal infinitive: `eu falar`, `nós falarmos`). |
| `virile` | `category` | Slavic (Polish) masculine-personal plural gender category. |
| `nonvirile` | `category` | Slavic (Polish) non-masculine-personal plural gender category. |
| `connegative` | `polarity` | Verb stem used specifically after a negation verb (e.g. Finnish). |
| `Wiktionary-specific` | `detail` | Internal Wiktionary convention marker. |
| `cangjie-input` | `detail` | Chinese Cangjie keyboard input code (not a spoken form). |
| `four-corner` | `detail` | Chinese Four-Corner dictionary lookup code (not a spoken form). |

---

## 3. Universal Noise Filter Pattern (Safe Across All Languages)

```python
# Always drop any form containing:
#   1. Any tag starting with 'dummy-' or 'error-'  (internal wiktextract parser flags)
#   2. Wiktionary meta/table rows: table-tags, inflection-template, class, auxiliary,
#      Wiktionary-specific, conjugation-type, declension-pattern-of, accent-paradigm,
#      cangjie-input, four-corner, radical, radical+strokes
#   3. Analytic/article/grid bloat: multiword-construction, includes-article, predicative
#   4. Non-canonical / obsolete / dialectal noise: archaic, obsolete, dated, rare, historical,
#      dialectal, regional, nonstandard, humorous, colloquial, pronunciation-spelling,
#      alternative, Internet, slang, vulgar, diminutive
```

---

## 4. Complete Tag Catalog by Category (All 1,350 Official `valid_tags`)

<a id="cat-referent"></a>
### `referent` (6 tags) — Policy: **SELECTIVE**

*Obviative / proximate / same-subject / different-subject discourse-reference markers.*
  
**Usage note:** Mostly indigenous/switch-reference languages; rarely appears in European/CJK languages.

`definite`, `distal`, `indefinite`, `medial`, `obviative`, `proximal`

<a id="cat-degree"></a>
### `degree` (6 tags) — Policy: **KEEP**

*Adjective/adverb degree of comparison (positive, comparative, superlative, equal, inferior, superior).*
  
**Usage note:** Essential for adjectives/adverbs (gut → besser → am besten; good → better → best).

`comparative`, `equal`, `inferior`, `positive`, `superior`, `superlative`

<a id="cat-gender"></a>
### `gender` (10 tags) — Policy: **KEEP**

*Grammatical gender (masculine, feminine, neuter, common-gender, gender-neutral).*
  
**Usage note:** Essential for German (der/die/das), Spanish/Portuguese/French nouns & adjectives.

`by-personal-gender`, `common-gender`, `feminine`, `feminine-plural`, `feminine-usually`, `gender-neutral`, `masculine`, `masculine-plural`, `masculine-usually`, `neuter`

<a id="cat-person"></a>
### `person` (13 tags) — Policy: **KEEP**

*Grammatical person (1st, 2nd, 3rd person, impersonal, inclusive/exclusive).*
  
**Usage note:** Required to identify verb conjugation slots (ich/du/er, yo/tú/él, eu/tu/ele).

`autonomous`, `exclusive`, `first-person`, `fourth-person`, `impersonal`, `inclusive`, `indefinite-person`, `object-exclusive`, `relative`, `second-person`, `second-person-semantically`, `spatial-person`, `third-person`

<a id="cat-object"></a>
### `object` (27 tags) — Policy: **SELECTIVE**

*Object-agreement verb conjugations (marking the person/number/gender of the grammatical object).*
  
**Usage note:** Needed for Hungarian, Swahili, Basque, Georgian; rarely appears in DE/EN/ES/PT.

`object-class-1`, `object-class-10`, `object-class-11`, `object-class-12`, `object-class-13`, `object-class-14`, `object-class-15`, `object-class-16`, `object-class-17`, `object-class-18`, `object-class-2`, `object-class-3`, `object-class-4`, `object-class-5`, `object-class-6`, `object-class-7`, `object-class-8`, `object-class-9`, `object-definite`, `object-feminine`, `object-first-person`, `object-indefinite`, `object-masculine`, `object-plural`, `object-second-person`, `object-singular`, `object-third-person`

<a id="cat-case"></a>
### `case` (114 tags) — Policy: **KEEP**

*Grammatical case (nominative, accusative, dative, genitive, vocative, instrumental, locative, partitive, etc.).*
  
**Usage note:** Essential for German (4 cases), Russian/Polish/Latin/Finnish/Turkish declensions.

`abessive`, `ablative`, `ablative-i`, `ablative-ii`, `ablative-iii`, `ablative-iv`, `ablative-v`, `absolute`, `absolutive`, `accusative`, `accusative-i`, `accusative-ii`, `addirective`, `additive-i`, `additive-ii`, `adelative`, `adessive`, `agentive`, `allative`, `allative-i`, `allative-ii`, `allative-iii`, `allative-iv`, `allative-v`, `andative`, `approximative`, `approximative-i`, `approximative-ii`, `associative`, `attributive`, `benefactive`, `caritive`, `comitative`, `comparative-case`, `dative`, `delative`, `destinative`, `direct-object`, `directional`, `directive`, `egressive`, `elative`, `equative`, `essive`, `essive-formal`, `essive-instructive`, `essive-modal`, `exessive`, `genitive`, `genitive-i`, `genitive-ii`, `h-case`, `illative`, `indirect-object`, `inelative`, `inessive`, `instructive`, `instrumental`, `inversion`, `invertive`, `k-case`, `l-case`, `lative`, `locative`, `locative-i`, `locative-ii`, `locative-iii`, `locative-iv`, `locative-qualitative`, `locative-v`, `multiplicative`, `nominative`, `objective`, `oblique`, `oblique-i`, `oblique-ii`, `partitive`, `perlative`, `postdirective`, `postelative`, `postessive`, `predicative`, `prolative`, `prolative-i`, `prolative-ii`, `prosecutive`, `proximative`, `representative`, `separative`, `similitude`, `situative`, `sociative`, `sociative-i`, `sociative-ii`, `subdirective`, `subelative`, `subessive`, `subjective`, `sublative`, `substantive-case`, `superdirective`, `superelative`, `superessive`, `t-case`, `terminative-i`, `terminative-ii`, `terminative-iii`, `translative`, `translative-i`, `translative-ii`, `translative-iii`, `translative-iv`, `translative-v`, `vocative`

<a id="cat-number"></a>
### `number` (15 tags) — Policy: **KEEP**

*Grammatical number (singular, plural, dual, paucal, collective, trial).*
  
**Usage note:** Essential for noun plurals and verb/adjective agreement (dual for Arabic/Slavic).

`collective`, `different-sort`, `distributive`, `dual`, `duoplural`, `object-dual`, `paucal`, `plural`, `plural-possessive`, `same-sort`, `singular`, `singular-possessive`, `superplural`, `tri-plural`, `trial`

<a id="cat-possession"></a>
### `possession` (12 tags) — Policy: **KEEP**

*Possessive morphology (possessed, possessive, construct state, 1st/2nd/3rd-person possessive).*
  
**Usage note:** Used in Arabic, Hebrew, Hungarian, Turkish, and Semitic/Uralic languages.

`alienable`, `inalienable`, `possessed-common`, `possessed-feminine`, `possessed-many`, `possessed-masculine`, `possessed-neuter`, `possessed-single`, `possessed-two`, `possessive`, `possessive-substantive`, `unpossessed-form`

<a id="cat-voice"></a>
### `voice` (6 tags) — Policy: **KEEP**

*Grammatical voice (active, passive, middle, mediopassive, affective).*
  
**Usage note:** Useful for distinguishing active vs. passive/middle forms.

`active`, `affective`, `mediopassive`, `middle`, `middle-voice`, `passive`

<a id="cat-tense"></a>
### `tense` (40 tags) — Policy: **KEEP**

*Grammatical tense of verbs (present, past, future, preterite, imperfect, pluperfect, aorist, etc.).*
  
**Usage note:** Core verb conjugation info across all languages.

`already-form`, `anterior`, `aorist`, `aorist-ii`, `confirmative`, `dependent`, `distant-imperfect-er`, `distant-imperfect-stab`, `distant-past`, `future`, `future-i`, `future-ii`, `future-near`, `future-perfect`, `future-remote`, `historic`, `immediate-future`, `imperfect`, `near-imperfect`, `non-past`, `not-yet-form`, `past`, `past-future`, `past-i`, `past-ii`, `past-recent`, `past-remote`, `perfect`, `perfect-i`, `perfect-ii`, `pluperfect`, `pluperfect-i`, `pluperfect-ii`, `present`, `preterite`, `preterite-i`, `preterite-ii`, `preterite-perfect`, `preterite-present`, `transitional-past`

<a id="cat-aspect"></a>
### `aspect` (18 tags) — Policy: **KEEP**

*Verbal aspect (perfective, imperfective, progressive, habitual, inchoative, etc.).*
  
**Usage note:** Important for Slavic (Russian/Polish), Greek, Arabic, and Romance/English progressive forms.

`actor-secondary`, `causative`, `completive`, `consecutive`, `continuative`, `direct`, `durative`, `effective`, `habitual`, `imperfective`, `inchoative`, `indirect`, `ingressive`, `non-aspectual`, `perfective`, `preparative`, `progressive`, `terminative`

<a id="cat-mood"></a>
### `mood` (78 tags) — Policy: **KEEP**

*Grammatical mood (indicative, subjunctive, imperative, conditional, optative, potential, jussive, etc.).*
  
**Usage note:** Essential for German Konjunktiv, Spanish/Portuguese subjunctive, imperatives, and conditionals.

`admirative`, `applicative`, `assertive`, `circumstantial`, `coactive`, `cohortative`, `cohortative-i`, `cohortative-ii`, `concessive`, `conclusive`, `conditional`, `conditional-i`, `conditional-ii`, `conjectural`, `conjunctive`, `conjunctive-1`, `conjunctive-2`, `conjunctive-i`, `conjunctive-ii`, `consequential`, `consultative`, `contemplative`, `contingent`, `contrastive`, `conversive`, `counterfactual`, `desiderative`, `dubitative`, `evidential`, `expectative`, `experiential`, `factive`, `focalising`, `general-mood`, `gnomic`, `goal`, `hortative`, `hypothetical`, `if-not-form`, `if-when-form`, `imperative`, `indicative`, `indicative-i`, `indicative-ii`, `inferential`, `inferred`, `injunctive`, `intentive`, `interrogative`, `involuntary`, `irrealis`, `jussive`, `limitative`, `motive-form`, `necessitative`, `obligative`, `potential`, `potential-i`, `potential-ii`, `precursive`, `premeditated`, `presumptive`, `privative`, `prohibitive`, `purposive`, `quotative`, `realis`, `reason`, `renarrative`, `reported`, `sigmatic`, `subjunctive`, `subjunctive-i`, `subjunctive-ii`, `suihortative`, `unwitnessed`, `volitional`, `volitive`

<a id="cat-non-finite"></a>
### `non-finite` (37 tags) — Policy: **KEEP**

*Non-finite verb forms (infinitive, participle, gerund, supine, converb, verbal-noun, etc.).*
  
**Usage note:** Core non-finite verb forms (infinitive, present/past participle, gerund).

`gerund`, `gerund-i`, `gerund-ii`, `gerund-iii`, `gerund-iv`, `gerund-temporal`, `h-converb`, `half-participle`, `i-form`, `infinitive`, `infinitive-aorist`, `infinitive-da`, `infinitive-i`, `infinitive-i-long`, `infinitive-ii`, `infinitive-iii`, `infinitive-iv`, `infinitive-ma`, `infinitive-mda`, `infinitive-v`, `infinitive-zu`, `innuh-converb`, `innuk-converb`, `k-converb`, `l-participle`, `middle-infinitive`, `n-focus`, `participle`, `participle-1`, `participle-2`, `participle-3`, `participle-4`, `s-derivative`, `supine`, `transgressive`, `tu-derivative`, `v-focus`

<a id="cat-polarity"></a>
### `polarity` (2 tags) — Policy: **KEEP**

*Negative / connegative inflectional verb forms.*
  
**Usage note:** Important for Japanese, Finnish, Turkish, and languages with morphological negation.

`connegative`, `negative`

<a id="cat-pos"></a>
### `pos` (14 tags) — Policy: **KEEP**

*Part-of-speech qualifiers attached as tags inside forms or senses (noun, verb, adjective, proper-noun, etc.).*
  
**Usage note:** Helps disambiguate nominalized or adjectival verb forms.

`adjective`, `adverb`, `affix`, `character`, `infix`, `nominal`, `noun`, `numeral`, `particle`, `prefix`, `pronoun`, `proper-noun`, `suffix`, `verb`

<a id="cat-category"></a>
### `category` (9 tags) — Policy: **KEEP (sense)**

*Noun/adjective grammatical subcategories (countable, uncountable, animate, inanimate, comparable, virile).*
  
**Usage note:** Helpful on `sense.tags` (e.g., English countable vs. uncountable, Slavic animate/virile).

`animate`, `comparable`, `countable`, `inanimate`, `nonvirile`, `not-comparable`, `person`, `uncountable`, `virile`

<a id="cat-transitivity"></a>
### `transitivity` (4 tags) — Policy: **KEEP (sense)**

*Verb argument structure (transitive, intransitive, ditransitive, ambitransitive).*
  
**Usage note:** Great on `sense.tags`; usually not needed as a filter on `forms`.

`ambitransitive`, `ditransitive`, `intransitive`, `transitive`

<a id="cat-register"></a>
### `register` (21 tags) — Policy: **MIXED**

*Formality, politeness, and usage register (formal, informal, colloquial, slang, vulgar, polite, honorific, vos-form, etc.).*
  
**Usage note:** Keep `formal`/`informal`/`polite`/`honorific`/`vos-form` where pedagogically useful; drop `slang`/`vulgar`/`humorous`/`colloquial` noise from `forms`.

`colloquial`, `deferential`, `derogatory`, `familiar`, `formal`, `honorific`, `humble`, `humorous`, `impolite`, `informal`, `intimate`, `jargon`, `krama`, `krama-ngoko`, `majestic`, `offensive`, `polite`, `slang`, `vernacular`, `vos-form`, `vulgar`

<a id="cat-dialect"></a>
### `dialect` (4 tags) — Policy: **DROP (forms) / PENALIZE (sense)**

*Temporal / standardness status (`archaic`, `dated`, `nonstandard`, `obsolete`).*
  
**Usage note:** Noise for modern language usage (e.g., English `runnest`, German obsolete spellings).

`archaic`, `dated`, `nonstandard`, `obsolete`

<a id="cat-class"></a>
### `class` (95 tags) — Policy: **DROP (forms)**

*Inflection/declension paradigm class labels (`strong`, `weak`, `mixed`, `class-1`, `first-declension`, `regular`, `irregular`, etc.).*
  
**Usage note:** Describes the paradigm rule rather than a surface word slot; causes German adjective grid explosion (`weak`/`mixed`).

`-al-conjugation`, `-el-conjugation`, `-i`, `-il-conjugation`, `-ka`, `-ko`, `-ku`, `-n`, `-na`, `-nari`, `-ri`, `-se`, `-shiku`, `-tari`, `-ul-conjugation`, `adjective-declension`, `ar-infl-a`, `ar-infl-ah`, `ar-infl-an-alef`, `ar-infl-an-maksura`, `ar-infl-awna`, `ar-infl-in`, `broken-form`, `class-1`, `class-10`, `class-10a`, `class-11`, `class-12`, `class-13`, `class-14`, `class-15`, `class-16`, `class-17`, `class-18`, `class-1a`, `class-2`, `class-2a`, `class-3`, `class-4`, `class-5`, `class-6`, `class-7`, `class-8`, `class-9`, `class-9a`, `class-A`, `class-B`, `class-C`, `class-a-i`, `class-i`, `class-ii`, `class-iii`, `class-iv`, `class-ix`, `class-n`, `class-v`, `class-vi`, `class-vii`, `class-viii`, `class-x`, `class-xi`, `class-xii`, `class-xiii`, `conjugation-1`, `conjugation-2`, `conjugation-3`, `conjugation-4`, `conjugation-5`, `conjugation-6`, `conjugation-7`, `declension-1`, `declension-2`, `declension-3`, `declension-4`, `declension-5`, `declension-6`, `diptote`, `godan`, `hidden-n`, `ichidan`, `indeclinable`, `kuru`, `nidan`, `sound-form`, `sound-plural`, `suru`, `triptote`, `type-a`, `type-b`, `type-p`, `type-u`, `type-ua`, `type-up`, `u-type`, `yodan`

<a id="cat-gradation"></a>
### `gradation` (1 tags) — Policy: **SELECTIVE**

*Consonant gradation marker (`no-gradation`).*
  
**Usage note:** Specific to Uralic languages (Finnish, Estonian, Sámi).

`no-gradation`

<a id="cat-trigger"></a>
### `trigger` (16 tags) — Policy: **SELECTIVE**

*Austronesian focus/trigger voice markers (actor-trigger, object-trigger, locative-trigger, etc.).*
  
**Usage note:** Specific to Tagalog/Filipino and other Austronesian languages.

`trigger-actor`, `trigger-benefactive`, `trigger-causative`, `trigger-instrument`, `trigger-locative`, `trigger-measurement`, `trigger-object`, `trigger-referential`, `triggers-eclipsis`, `triggers-h-prothesis`, `triggers-lenition`, `triggers-mutation-aspirate`, `triggers-mutation-mixed`, `triggers-mutation-nasal`, `triggers-mutation-soft`, `triggers-no-mutation`

<a id="cat-derivation"></a>
### `derivation` (6 tags) — Policy: **SELECTIVE**

*Cross-POS derivational relation tags (`noun-from-verb`, `adjective-from-verb`, etc.).*
  
**Usage note:** Metadata describing how a word was derived; rarely needed on compact inflection tables.

`adjective-from-verb`, `noun-from-adj`, `noun-from-noun`, `noun-from-verb`, `verb-from-noun`, `verb-from-verb`

<a id="cat-mod"></a>
### `mod` (5 tags) — Policy: **SELECTIVE**

*Abbreviation / contraction markers (`abbreviation`, `acronym`, `contraction`, `unabbreviated`).*
  
**Usage note:** Useful on senses; optional on forms.

`abbreviation`, `acronym`, `contraction`, `unabbreviated`, `unabbreviation`

<a id="cat-phonetic"></a>
### `phonetic` (4 tags) — Policy: **DROP**

*Phonological / pronunciation-conditioned variants (`rhotic`, `non-rhotic`, `strong-pron`, `weak-pron`).*
  
**Usage note:** Pronunciation-only metadata (omitted when audio/pronunciation fields are dropped).

`non-rhotic`, `rhotic`, `strong-pron`, `weak-pron`

<a id="cat-with"></a>
### `with` (131 tags) — Policy: **DROP (forms)**

*Prepositional/case governance and article-attachment markers (`includes-article`, `without-article`, `with-dative`, `with-accusative`, etc.).*
  
**Usage note:** In `forms[]`, `includes-article` / `without-article` explode German adjective tables (96+ redundant rows per adj). Case-governance tags (`with-dative`) can be useful on `sense.tags`.

`with-a`, `with-ablative`, `with-absolute`, `with-absolutive`, `with-accusative`, `with-action-noun-in-elative`, `with-adessive`, `with-adjective`, `with-adverb`, `with-allative`, `with-an`, `with-article`, `with-avec`, `with-ce`, `with-che`, `with-comparative`, `with-con`, `with-conditional`, `with-conjunction`, `with-da`, `with-dative`, `with-de`, `with-definite-article`, `with-determiner`, `with-di`, `with-down`, `with-dummy-subject`, `with-ela`, `with-elas`, `with-elative`, `with-ele`, `with-eles`, `with-ella`, `with-ellas`, `with-ellos`, `with-en`, `with-ergative`, `with-essive`, `with-eu`, `with-for`, `with-future`, `with-gendered-noun`, `with-genitive`, `with-gij`, `with-head`, `with-hiri`, `with-hura`, `with-illative`, `with-imperfect`, `with-in`, `with-indicative`, `with-indirect-object`, `with-indirect-relative`, `with-inessive`, `with-infinitive`, `with-infinitive-i`, `with-infinitive-iii`, `with-infinitive-iii-abessive`, `with-infinitive-iii-elative`, `with-infinitive-iii-illative`, `with-instrumental`, `with-it-dialectally`, `with-järgi`, `with-kV`, `with-kala`, `with-lai`, `with-locative`, `with-meel`, `with-negation`, `with-negative-adj`, `with-nominative`, `with-nos`, `with-nosotras`, `with-nosotros`, `with-noun`, `with-noun-phrase`, `with-number`, `with-numeral`, `with-objective`, `with-odd-syllable-stems`, `with-of`, `with-olemassa`, `with-on`, `with-optative`, `with-others`, `with-partitive`, `with-passive-past-participle-partitive`, `with-passive-past-participle-translative`, `with-passive-present-participle`, `with-past`, `with-past-participle`, `with-past-participle-partitive`, `with-past-participle-translative`, `with-per`, `with-personal-pronoun`, `with-por`, `with-positive-imperative`, `with-possessive-suffix`, `with-postposition`, `with-pour`, `with-prepositional`, `with-present`, `with-pronoun`, `with-savrtsobi`, `with-su`, `with-subjunctive`, `with-subordinate-clause`, `with-sur`, `with-there`, `with-third-person`, `with-third-person-singular`, `with-to`, `with-translative`, `with-tu`, `with-tú`, `with-up`, `with-usted`, `with-ustedes`, `with-você`, `with-vocês`, `with-von`, `with-vos`, `with-voseo`, `with-vosotras`, `with-vosotros`, `with-välja`, `with-vós`, `with-yo`, `with-zuek`, `with-à`, `with-él`

<a id="cat-detail"></a>
### `detail` (42 tags) — Policy: **DROP (meta/codes)**

*Wiktionary structural/table markers, romanization systems, and CJK dictionary lookup codes (`table-tags`, `inflection-template`, `class`, `auxiliary`, `cangjie-input`, `four-corner`, `IPA`, `Rōmaji`, `Jyutping`, etc.).*
  
**Usage note:** Drop `table-tags`, `inflection-template`, `class`, `auxiliary`, `Wiktionary-specific`, `cangjie-input`, `four-corner`, `radical*`. Keep `romanization`/`Rōmaji` only if supporting CJK readings.

`Foochow-Romanized`, `Guangdong-Romanization`, `Hagfa-Pinyim`, `Hakka-Romanization-System`, `Hán-Nôm`, `IPA`, `Jyutping`, `Kienning-Colloquial-Romanized`, `Latinxua-Sin-Wenz`, `McCune-Reischauer`, `Phak-fa-su`, `Rōmaji`, `Sinological-IPA`, `Tai-lo`, `Tongyong-Pinyin`, `Wiktionary-specific`, `X-system`, `Yale`, `accent-paradigm`, `article`, `auxiliary`, `cangjie-input`, `class`, `classifier`, `composition`, `conjugation-type`, `conjugative-of`, `correlative-of`, `counter`, `declension-pattern-of`, `determinative-of`, `focus`, `four-corner`, `inflection-template`, `kyūjitai`, `plural-of`, `pre-1989-IPA`, `radical`, `radical+strokes`, `reflexive-of`, `romanization`, `table-tags`

<a id="cat-script"></a>
### `script` (86 tags) — Policy: **SELECTIVE**

*Writing system / script identifiers (`Hiragana`, `Katakana`, `Kanji`, `Simplified-Chinese`, `Traditional-Chinese`, `Cyrillic`, `Arabic`, `Latin`, etc.).*
  
**Usage note:** Essential for Japanese/Chinese/Serbian/Arabic packs; unused for pure Latin-script packs.

`Adlam`, `Amharic`, `Arabic`, `Arabic-Indic`, `Armenian`, `Assamese`, `Balinese`, `Baybayin`, `Bengali`, `Bopomofo`, `Brahmi`, `Burmese`, `CJK`, `Central-Plains-Mandarin`, `Chakma`, `Cham`, `Chinese`, `Cyrillic`, `Devanagari`, `Déné-syllabary`, `Egyptian`, `Ethiopic`, `Glagolitic`, `Gothic`, `Greek`, `Guangzhou-Cantonese`, `Gujarati`, `Gurmukhi`, `Gwoyeu-Romatsyh`, `Hanifi-Rohingya`, `Hebrew`, `Hindi`, `Japanese`, `Javanese`, `Jawi`, `Jiaoliao-Mandarin`, `Jurchen`, `Kannada`, `Kayah-Li`, `Khmer`, `Khudawadi`, `Lanna`, `Lanyin-Mandarin`, `Lao`, `Latin`, `Lepcha`, `Limbu`, `Meitei`, `Mongolian`, `Myanmar`, `N'Ko`, `Newa`, `Northeastern-Mandarin`, `Odia`, `Ol-Chiki`, `Old-Persian`, `Oriya`, `Osmanya`, `POJ`, `Persian`, `Phofsit-Daibuun`, `Roman`, `Rumi`, `Saurashtra`, `Second-Round-Simplified-Chinese`, `Shahmukhi`, `Sharada`, `Simplified-Chinese`, `Sinhalese`, `Syriac`, `Tai-Tham`, `Takri`, `Tamil`, `Telugu`, `Thai`, `Tibetan`, `Tirhuta`, `Traditional-Chinese`, `Warang-Citi`, `Written-vernacular-Chinese`, `hangeul`, `hanja`, `hiragana`, `katakana`, `subscript`, `superscript`

<a id="cat-misc"></a>
### `misc` (505 tags) — Policy: **SELECTIVE**

*Large catch-all bucket of 505 miscellaneous morphological, orthographic, syntactic, and Wiktionary-specific tags (`multiword-construction`, `diminutive`, `alternative`, `predicative`, `definite`, `indefinite`, `canonical`, `reflexive`, `separable`, `inseparable`, etc.).*
  
**Usage note:** Review carefully! Drop `multiword-construction`, `diminutive`, `alternative`, `predicative`, `pronunciation-spelling`, `rare`, `historical`, `dialectal`, `regional`. Keep `definite`/`indefinite` (when needed for Scandinavian/Germanic nouns) or `reflexive`.

`Jinmeiyō`, `abstract`, `abstract-noun`, `accent/glottal`, `actor-focus`, `actor-i`, `actor-ii`, `actor-iii`, `actor-indirect`, `actor-iv`, `additive`, `addressee-feminine`, `addressee-masculine`, `addressee-plural`, `addressee-singular`, `adjectival`, `adnominal`, `adverbial`, `adverbial-manner`, `affirmative`, `after-consonant`, `after-consonant-except-l`, `after-l-consonant`, `after-preposition`, `after-th`, `after-vowel`, `agent`, `agent-like`, `alphabetic-tones`, `also`, `alt-of`, `alternative`, `analytic`, `anaphoric`, `anaphorically`, `animal-not-person`, `apocopic`, `ateji`, `augmentative`, `augmented`, `baby-talk`, `back-vowel-harmony`, `base-form`, `basic-form`, `be-prefix`, `before-back-vowel`, `before-consonant`, `before-front-vowel`, `before-lenited-fh`, `before-noun`, `before-past`, `before-s`, `before-vowel`, `broadly`, `būdinys`, `calque`, `canonical`, `capitalized`, `cardinal`, `catenative`, `causal-final`, `childish`, `circumposition`, `clipping`, `clitic`, `collocation`, `combined-form`, `comeronym`, `common`, `comparative-only`, `compound`, `compound-of`, `concrete`, `conjugative`, `conjunct`, `conjunct-incorporating`, `conjunct-non-incorporating`, `conjunction`, `connective`, `construct`, `construction-hif'il`, `construction-hitpa'el`, `construction-hitpu'al`, `construction-huf'al`, `construction-nif'al`, `construction-pa'al`, `construction-pa'el`, `construction-peal`, `construction-pi'el`, `construction-pu'al`, `contemporary`, `contracted`, `contracted-dem-form`, `converb`, `converb-i`, `converb-ii`, `coordinating`, `copulative`, `cot-caught-merger`, `count-form`, `debitive`, `declinable`, `defective`, `definition`, `definitive`, `deictically`, `deliberate`, `demonstrative`, `demonym`, `deponent`, `derived`, `determinate`, `determiner`, `deuterotonic`, `diacritic`, `dialectal`, `digit`, `diminutive`, `disapproving`, `discourse`, `disjunctive`, `eclipsis`, `ellipsis`, `emphatic`, `empty-gloss`, `enclitic`, `endearing`, `epic`, `epicene`, `ergative`, `especially`, `ethnic`, `eumhun`, `euphemistic`, `exaggerated`, `excessive`, `expletive`, `expressively`, `extended`, `extinct`, `ezafe`, `factitive`, `figuratively`, `finite-form`, `for-position`, `form-i`, `form-ii`, `form-iii`, `form-iiiq`, `form-iiq`, `form-iq`, `form-iv`, `form-ivq`, `form-ix`, `form-of`, `form-v`, `form-vi`, `form-vii`, `form-viii`, `form-x`, `form-xi`, `form-xii`, `form-xiii`, `free-state`, `frequentative`, `from-position`, `front-vowel`, `front-vowel-harmony`, `full-form`, `fusioning`, `general`, `grade-1-kanji`, `grade-2-kanji`, `grade-3-kanji`, `grade-4-kanji`, `grade-5-kanji`, `grade-6-kanji`, `han-viet-reading`, `hard`, `hellenism`, `historical`, `human-person`, `hypercorrect`, `hypernym`, `hyponym`, `ideophonic`, `idiomatic`, `imitating`, `imperative-only`, `imperfect-se`, `in-certain-phrases`, `in-compounds`, `in-conditional`, `in-indicative`, `in-plural`, `in-position`, `in-relation-to-position`, `in-variation`, `includes-article`, `including`, `independent`, `indeterminate`, `inflected`, `inflected-like`, `initialism`, `intensifier`, `interfix-j`, `interjection`, `internet-slang`, `invariable`, `ionic`, `ironic`, `irregular`, `irregular-pronunciation`, `italics`, `iterative`, `iō-variant`, `kanji`, `lenition`, `letter`, `letter-name`, `like-position`, `literally`, `literary`, `long-construct`, `long-form`, `lowercase`, `main-clause`, `mainly`, `material`, `matronymic`, `meliorative`, `metaphoric`, `metonymically`, `metrically`, `mi-form`, `mildly`, `misconstruction`, `misspelling`, `mixed`, `mixedcase`, `mnemonic`, `modal`, `modern`, `modified`, `monopersonal`, `morpheme`, `morse-code`, `multiword-construction`, `mutated`, `mutation`, `mutation-aspirate`, `mutation-hard`, `mutation-mixed`, `mutation-nasal`, `mutation-radical`, `mutation-soft`, `n-affirmative`, `name`, `narrowly`, `natural`, `near-position`, `negated-with`, `neologism`, `next`, `no-absolute`, `no-auxiliary`, `no-comparative`, `no-construct-forms`, `no-definite`, `no-diminutive`, `no-feminine`, `no-first-person-singular-past-historic`, `no-first-person-singular-present`, `no-first-person-singular-preterite`, `no-genitive`, `no-gloss`, `no-imperfective`, `no-infinitive`, `no-nominative`, `no-nominative-plural`, `no-past`, `no-past-participle`, `no-perfect`, `no-plural`, `no-possessor`, `no-predicative-form`, `no-present-participle`, `no-second-person-singular-imperative`, `no-short-form`, `no-singulative`, `no-superlative`, `no-supine`, `no-third-person-singular-past-historic`, `no-third-person-singular-present`, `nom-reading`, `nomic`, `nominal-state`, `nomino-accusative`, `non-durative`, `non-human`, `non-numeral`, `non-prospective`, `non-scientific`, `non-subject`, `nonce-word`, `nondeferential`, `not-clause-initial`, `not-mutable`, `not-translated`, `numeral-tones`, `object-concord`, `of-position`, `often`, `on-position`, `one-termination`, `onomatopoeic`, `oppositive`, `optative`, `ordinal`, `parasynonym`, `parenthetic`, `passive-mostly`, `patient`, `patient-like`, `patronymic`, `pausal`, `pejorative`, `personal`, `phoneme`, `phonetic`, `phrasal`, `phrase`, `physical`, `pin-pen-merger`, `place`, `plural-normally`, `plural-of-variety`, `plural-only`, `poetic`, `polytonic`, `possessed-form`, `possibly`, `postpositional`, `praenominal`, `prepositional`, `present-rare`, `pretonic`, `previous`, `proclitic`, `pronominal`, `pronominal-state`, `pronoun-included`, `pronunciation-spelling`, `proscribed`, `prospective`, `prothesis`, `prothesis-h`, `prothesis-t`, `prototonic`, `proximal-to-speaker`, `proximal-to-topic`, `qamrin-unassimilation`, `quadral`, `quantified`, `quantitative`, `rare`, `recently`, `reciprocal`, `reconstruction`, `reduced`, `reduplication`, `reflexive`, `regional`, `relational`, `repeated`, `replacive`, `resultative`, `retronym`, `revised`, `revised-jeon`, `rhetoric`, `root`, `rounded-harmony`, `sarcastic`, `secular`, `self-depreciating`, `semelfactive`, `sentence-case`, `sentence-final`, `separable`, `sequence`, `sequential`, `series-i-verb-argument`, `series-ii-verb-argument`, `shinjitai`, `short-form`, `si-perfective`, `simplified`, `simultaneous`, `since-position`, `singular-normally`, `singular-only`, `singulative`, `slur`, `soft`, `sometimes`, `special`, `specific`, `specifically`, `standalone`, `standard`, `stative`, `stem`, `stem-primary`, `stem-secondary`, `stress-pattern-1`, `stress-pattern-2`, `stress-pattern-3`, `stress-pattern-3a`, `stress-pattern-3b`, `stress-pattern-4`, `stressed`, `stressed-preposition`, `strict-sense`, `strokes`, `strong`, `subordinate-clause`, `subordinating`, `substantive`, `subsuntive`, `suppletive`, `surname`, `syllable-final`, `syllable-initial`, `symbol`, `syncope`, `synecdoche`, `synonym`, `synonym-of`, `taboo`, `tafa-form`, `temporal`, `term-of-address`, `thematic`, `three-termination`, `together-with-position`, `tone-1`, `tone-2`, `toneless-final-syllable-variant`, `topicalized`, `toponymic`, `towards-position`, `traditional`, `transcription`, `transitive-with-of`, `translation-hub`, `translingual`, `transliteration`, `truncative`, `two-termination`, `unaugmented`, `uncommon`, `unemphatic`, `uninflected`, `universal`, `unknown`, `unmodified`, `unmutated`, `unrounded-harmony`, `unspecified`, `unstressed`, `unstressed-before-j`, `up-to-position`, `uppercase`, `used-in-the-form`, `usually`, `usually-without-article`, `utterance-medial`, `v-affirmative`, `v1`, `v2`, `v3`, `variant`, `vav-consecutive`, `verb-completement`, `verb-form-da`, `verb-form-des`, `verb-form-i`, `verb-form-ii`, `verb-object`, `vigesimal`, `visual-rendering`, `voa-form`, `wago-kanji`, `weak`, `with-modifier`, `without-article`, `without-determiner`, `without-modifier`, `without-noun`, `without-numeral`, `xemxin-assimilation`, `æ-tensing`, `има`

<a id="cat-error"></a>
### `error` (7 tags) — Policy: **ALWAYS DROP**

*Wiktextract parser/Lua failure flags (`error-unrecognized-form`, `error-lua-exec`, `error-lua-timeout`, etc.).*
  
**Usage note:** Always filter out any tag starting with `error-`.

`error-exponential-tagsets`, `error-fixme`, `error-lua-exec`, `error-lua-timeout`, `error-misspelling`, `error-unknown-tag`, `error-unrecognized-form`

<a id="cat-dummy"></a>
### `dummy` (14 tags) — Policy: **ALWAYS DROP**

*Internal wiktextract HTML table-parsing directives (`dummy-skip-this`, `dummy-reset-headers`, etc.).*
  
**Usage note:** Internal parser artifacts — always filter out any tag starting with `dummy-`.

`dummy-column`, `dummy-ignore-skipped`, `dummy-load-stored-hdrspans`, `dummy-mood`, `dummy-object-concord`, `dummy-reset-headers`, `dummy-reset-section-header`, `dummy-reset-stored-hdrspans`, `dummy-section-header`, `dummy-skip-this`, `dummy-store-hdrspan`, `dummy-tense`, `dummy-use-as-coltags`, `dummy-use-as-rowtags`

<a id="cat-dummy2"></a>
### `dummy2` (2 tags) — Policy: **ALWAYS DROP**

*Secondary internal table-cell removal directives (`dummy-ignored-text-cell`, `dummy-remove-this-cell`).*
  
**Usage note:** Internal parser artifacts — always filter out any tag starting with `dummy-`.

`dummy-ignored-text-cell`, `dummy-remove-this-cell`

---

## 5. Sample of `uppercase_tags` (2,143 Regional / Dialect / Language-Variety Tags)

These proper-noun tags distinguish regional usage (e.g. Brazilian vs. European Portuguese, Austrian vs. German, Latin American vs. Spain Spanish, US vs. UK English). Below is a small sample of the full 2,143-item list in [`tags.py`](https://github.com/tatuylonen/wiktextract/blob/master/src/wiktextract/tags.py#L658):

`US`, `UK`, `Australia`, `Canada`, `Ireland`, `Germany`, `Austria`, `Switzerland`, `Bavaria`, `Spain`, `Mexico`, `Argentina`, `Rioplatense`, `Colombia`, `Chile`, `Castilian`, `Brazil`, `Portugal`, `Angola`, `Mozambique`, `France`, `Quebec`, `Belgium`, `Mandarin`, `Cantonese`, `Taiwan`, `Beijing`, `Tokyo`, `Kansai`, *... (2,114 more in upstream `tags.py`)*
