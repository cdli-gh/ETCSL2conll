# ETCSL2conll

Converts the **ETCSL** corpus (394 composite transliterations, 381 prose
translations) to **ATF** and **CDLI-CoNLL**, reconciled against CDLI's own ATF
with atf2conll + CoNLL-Merge. Translations are sentence-split, aligned to
transliteration lines, and injected as `#tr.en:` (ATF) and `# sent_id` blocks
(CoNLL). ETCSL's `bound` morphology becomes CDLI-CoNLL XPOSTAG suffixes.

**Start with `etcsl_pipeline.ipynb`**: it runs the whole pipeline, shows every
conversion rule with worked examples, and documents how to tweak them.

```
ETCSL TEI ──parse──> CDLI-CoNLL (lemma, POS, morph) ─┐
   │                                                 ├─ CoNLLAlign -lev ─> merged
   └─translations──> sentences ──> #tr.en            │
CDLI ATF dump ──atf2conll──> CDLI-CoNLL (forms) ─────┘
      ▲
      └── crosswalk: ETCSL id -> Q -> composite P (ORACC UCSL preferred)
```

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install 'git+https://github.com/cdli-gh/atf2conll-convertor.git' pandas nbclient

python3 download_ota.py                                  # refresh ETCSL (vendored in data/ota/)
python3 download_all.py                                  # refresh CDLI dumps (~30 min, resumable)
python3 -m etcsl2conll crosswalk -o out/crosswalk.csv
python3 -m etcsl2conll run --crosswalk out/crosswalk.csv -o out
python3 -m etcsl2conll records -o out/new_records        # proposals for missing CDLI records
python3 -m unittest discover -s tests                    # guard rail after any rule change
```

A JDK is needed only for the merge step (`--no-merge` skips it).

## Results (2026-07-29 dump)

```
crosswalk    4906 links / 394 ETCSL texts, all Q-numbers stated by ORACC UCSL
merged       312 texts    median 89.0% of CDLI tokens lemmatised (147 >= 90%)
translations 18,869 / 18,934 sentences placed in the ATF
morphology   1,131 / 1,132 bound chains mapped to XPOSTAG
```

Outputs: `out*/etcsl/` `cdli/` `merged/` (CoNLL), `atf/` (CDLI ATF + `#tr.en`),
`atf_etcsl/` (ETCSL-rendered ATF for comparison), `report.csv` per text.

Rules are CSV tables in `etcsl2conll/data/` (entities, transliteration, readings,
bound morphology, ePSD2 lemma map via `gw_synonyms.csv` + `lemma_map_overrides.csv`,
regenerated with `python3 derive_lemma_map.py`). The notebook's section 9 maps every
rule to its file.

## Credits

ETCSL: J. Black, G. Cunningham, J. Ebeling, E. Fluckiger-Hawker, E. Robson,
J. Taylor, G. Zólyomi (Oxford). `bound` morphology by J. Ebeling.

MTAAC (2017-2020): independent ETCSL CoNLL edition and comparison methodology by
Christian Chiarcos (ACoLi, Frankfurt), converter scripts bundled in
`third_party/mtaac-chiarcos-etcsl-scripts/`; reconciliation via ACoLi
[CoNLL-Merge](https://github.com/acoli-repo/conll-merge) (Chiarcos & Fäth);
bound-morphology processing É. Pagé-Perron. Thanks to the whole MTAAC team.

CDLI tooling: [atf2conll-convertor](https://github.com/cdli-gh/atf2conll-convertor),
[framework-api-client](https://github.com/cdli-gh/framework-api-client).
Q-number mapping: [ORACC UCSL](https://github.com/oracc/ucsl) (ePSD2).

## License

Code: [MIT](LICENSE). The vendored corpora keep their own terms: ETCSL is
(c) The ETCSL project, University of Oxford; CDLI data follows CDLI's data
licensing; the bundled MTAAC scripts carry their author's notice
(`third_party/mtaac-chiarcos-etcsl-scripts/`).
