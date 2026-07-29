# ETCSL ↔ CDLI: proposed records and fixes

Two separate asks, from the full CDLI dump (421,541 artifacts / 150,945
inscriptions, via the framework API), the 394 ETCSL composites, and ePSD's
**UCSL**, which states the ETCSL→Q mapping for all 394 (`#etcsl: text-id=` in
`etcsl/00atf/Q*.atf`).

| file | what it is |
|---|---|
| `review_for_steve.csv` | **A. start here** — 46 compositions with no CDLI composite record, one row each |
| `catalogue_proposed.csv` | those 46 in CDLI's own 58-column catalogue schema |
| `atf/c.*.atf` | composite ATF (83 files: these 46 + the 36 below + Gudea) |
| `manifest.csv` | full detail incl. exemplar lists and vote counts |
| `exact_ref_fixes.csv` | **B. upload-ready** — 235 *existing* composites: bibliography + external-resource update |
| `exact_ref_fixes_review.csv` | before/after for those 235 |
| `etcsl_ids_not_in_corpus.csv` | 14 composites citing an ETCSL id that does not exist — needs a human |

---

# A. 46 new composite records

**40 of the 46 are clean.** The other 6 carry one note: their genre was
generalised to the parent (below). Nothing is blocked.

## Identifiers

**No X-numbers.** In ORACC, X-numbers are P-space ids for *physical artifacts*
with no usable CDLI P-number — e.g. obel's `&X000110 = VS 02, 40`, because CDLI
joined two tablets under one P. These are **composites**, which live in the
Q-space, so an X-number would be the wrong kind of id. CDLI's catalogue contains
no X ids at all (0 of 421,541).

* `composite_no` — **adopted from UCSL**, not minted (`Q000319` etc.). All are
  unused in CDLI (verified: 0 collisions), so adopting ePSD's Q keeps CDLI and
  ePSD aligned instead of creating a competing id.
* `designation` — follows CDLI's own pattern from that Q:
  `CDLI Literary 000795 (Proverbs: collection 1) composite`. The series word is
  always **Literary** here and is *independent* of `genres`, so a proverb
  collection is `CDLI Literary ...` with genre `Wisdom or proverb`.
* `artifact_id` — **left blank**; the P-number is CDLI's to mint.

## Fields

**No provenience.** A composite is a composition, not an object, so it has no
findspot. (CDLI's own ETCSL composites agree: 51 of 78 leave it blank.)

**Exactly one genre.** CDLI's composites are single-genre 4990:1, while their
exemplars are not — one tablet can hold proverbs *and* maths. So the vote counts
individual genres, not whole strings: a witness catalogued
`Mathematical; Wisdom or proverb` votes once for each, and the proverb collection
comes out simply `Wisdom or proverb`.

**Genre and period are inherited from the exemplars CDLI already holds** for that
same composition, by modal vote, with the vote shown in `evidence`
(e.g. `genres=10/15`). Not defaulted: CDLI's existing ETCSL composites are all
sections 1–5 and all *Literary*, but most of these are section 6 (proverbs) and
section 0 (catalogues). A house default would have called all 25 proverb
collections *Literary*; their own witnesses say **Wisdom or proverb**.

**Where the genre vote is empty or tied, it falls back to `Literary`** — the
parent genre. Verified against CDLI's `/genres` vocabulary: `Literary` is a root
and `Wisdom or proverb`, `Literary letter and letter-prayer` etc. all hang off it,
so the fallback generalises rather than guesses. 6 rows use it, noted in
`TO_DECIDE`.

**Period has no such generalisation**, so where the witnesses disagree or there
are none, it is simply **left blank** — a normal state for a composite. 5 rows
are blank; `c.4.26.1` is blank because its witnesses split **Old Babylonian vs
Neo-Assyrian** 1–1. The `evidence` column still records the vote.

| genre | n |
|---|---:|
| Wisdom or proverb | 25 |
| Literary | 20 |
| Literary letter and letter-prayer | 1 |

## Deliberately excluded

**`c.2.1.7` — The building of Ningirsu's temple (Gudea cylinders).** UCSL calls it
**Q000377**; CDLI already has **Q000377a** (Cyl A, P431881) and **Q000377b**
(Cyl B, P431882). ETCSL edits the cylinders as one composition, CDLI splits them
— **CDLI's division stands**, so no record is proposed. Its ATF is still in
`atf/c.2.1.7.atf` if useful.

## Also available, not in this CSV

**36 further compositions already have a CDLI composite record but no
inscription.** They need ATF only, not a catalogue row. Their ATF is in `atf/`
(e.g. Enki and Ninhursaga, whose composite P469514 is catalogued but has no text).

---

# B. `exact_ref_fixes.csv` — 235 existing composites

Each row is the original record **stripped to the bibliography block** —
`artifact_id` (to match the record) plus `publications_key` / `_type` /
`_exact_ref` / `_comment` — **plus the external-resource fields**, so the ETCSL
citation and the ETCSL link are fixed in one upload:

| field | change | rows |
|---|---|---:|
| `publications_exact_ref` | BlackETCSL slot → bare ETCSL code | 233 |
| `external_resources_key` | ETCSL slots → true ETCSL id, fixing the link | 25 |

Every column is a real CDLI field — nothing extra that would break the import.
Before/after is in `exact_ref_fixes_review.csv`.

**The code alone, no title.** The title is already in `designation`; carrying it
in the ref is what let the two drift apart. So `2.4.2.4 Shulgi D` → `2.4.2.04`,
and `1.8.1.1 Gilgamesh and Aga` → `1.8.1.1`.

All these fields are parallel `;`-lists, so **only the ETCSL slots move**: every
other publication's ref and every other resource's key stay positionally intact
(verified: 0 rows where anything else changed). After the fix, 235/235 refs and
keys are ids that actually resolve — today only **122 of 271** BlackETCSL refs
carry a real ETCSL id.

Some are outright citation errors rather than formatting: `1.4.7 Dumuzid's dream`
is really `1.4.3`, and `1.8.1.3a` is `1.8.1.3` in the 2006 revised corpus the live
site serves.

## Two things B does NOT cover

**1. The exemplar links (the bulk).** The same zero-deletion affects
`external_resources_key` everywhere, not just on composites:

| ETCSL transliteration links in CDLI | total | key does not resolve |
|---|---:|---:|
| on composite records | 78 | 39 |
| on exemplar records | 4,493 | **1,785** |

This upload fixes the composites. The 1,785 exemplar links are the same cause and
the same fix, and can be generated the same way if wanted.

Why it looks fine when sampled: the key only diverges when the ETCSL id contains
a zero (126 of the 394 texts). The other 268 have no zero to delete and work
perfectly — and a broken one returns **HTTP 200 with a 2.5 KB empty shell**, not
a 404, so it renders as a page.

**2. 14 composites cite an ETCSL id that does not exist** —
`etcsl_ids_not_in_corpus.csv`. e.g. Q000754 (Edubba A) cites `5.1.1`, but the 2006
revised corpus has no `c.5.1.1` (only `c.5.1.3`), UCSL maps no Q to it, and the
live cgi serves an empty page. Others cite `5.4.1`, `4.9.1`, `2.99.a`,
`Qneeded_7`. These look like an older ETCSL numbering; there is no basis to guess
the right id, so they are listed rather than fixed.

---

## Caveats

* The ATF is **ETCSL's text in CDLI spelling** (`c`→`sz`, `j`→`g`), with ETCSL's
  line numbers — not an independent edition. UCSL has its own revised ORACC
  edition of the same texts, which may be preferable for ePSD purposes.
* ATF headers read `&P?????? = ...` — the P is CDLI's to mint.
* Translations are not included: ETCSL links translations at paragraph level, so
  there is no reliable per-line `#tr.en:` mapping.
