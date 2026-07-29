"""
Proposed CDLI records for ETCSL compositions that CDLI has no entry for.

Three distinct gaps, deliberately kept apart because they need different things:

* **no-cdli-match / no-composite** -> a new *composite* catalogue record plus its
  ATF. Either CDLI has no link to the text at all, or it has the manuscripts
  (exemplars) but never created the composite artifact that the composition
  itself would be.
* **no-atf** -> the composite record already exists and has a Q-number; only the
  ATF is missing. Proposing a second catalogue record for it would duplicate.
* **ambiguous-key** -> CDLI's key is lossy (see `crosswalk.lossy_key`) and points
  at several ETCSL texts at once. These need a human decision, not a record:
  the text may well already be in CDLI under a mangled key.

Every field is either derived from ETCSL or **inherited from CDLI's own exemplars
of the same composition** -- never guessed from a house default. That distinction
matters: CDLI's 78 existing ETCSL composites are all sections 1-5 and all
"Literary"/Old Babylonian, but the compositions still missing are mostly section 6
(proverbs) and section 0 (catalogues), which those defaults describe wrongly.
CDLI's own witnesses to ETCSL 6.1.1, for instance, are catalogued
"Wisdom or proverb" (66/86), not "Literary".

So period/genre/provenience are decided by a modal vote over the exemplars CDLI
already has. When a composition has no exemplars there is no evidence, and the
fields are left blank for a cataloguer rather than filled in with a plausible
guess.

**Nothing here invents an identifier.** artifact_id, composite_no and designation
are left empty: CDLI assigns them on ingest, and designation embeds the Q-number.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .etcsl import Composite

LANGUAGE = "Sumerian"          # ETCSL is a Sumerian corpus by definition

# The series word in a CDLI composite designation ("CDLI Literary 000343 (...)
# composite"). It is a small fixed vocabulary -- Seals 6829, Literary 405,
# Lexical 45, School Texts 1 -- and is NOT the `genres` field: proverb exemplars
# are designated "CDLI Literary NNNNNN, ex. NN" (432/449) while their genre is
# "Wisdom or proverb". Every ETCSL composite CDLI holds uses Literary.
SERIES = "Literary"
COMPOSITE_COMMENT = "composite text"
PUBLICATION_KEY = "BlackETCSL"
PUBLICATION_TYPE = "history"
RESOURCES = "ETCSL transliterations; ETCSL translations"

# CDLI mints P-numbers on ingest; nothing here invents one.
ASSIGNED_BY_CDLI = ("artifact_id",)

# Q ids are ORACC's, never CDLI's. composite_no and designation are adopted
# from ORACC UCSL (one Q-numbered composite per ETCSL text); without a UCSL Q
# they stay blank for ORACC to assign.
ADOPTED_FROM_UCSL = ("composite_no", "designation")

# Inherited from the composition's own exemplars, by modal vote.
#
# Provenience is deliberately NOT among them: a composite is a composition, not
# an object, so it has no findspot. CDLI's own ETCSL composites bear this out --
# 51 of 78 leave it blank -- and the values that do appear just restate where a
# witness was dug up, which is the exemplar's business.
#
# Period is inherited when the witnesses agree, and simply left blank when they
# do not (or when there are none). A blank period is a normal, acceptable state
# for a composite, so it is not raised as something to fix.
INHERITED = ("period", "genres")

# When the genre vote is empty or tied, fall back to the parent genre rather than
# leave it blank. Verified against CDLI's /genres vocabulary: "Literary" is a root
# and every genre these compositions attract hangs off it --
#   Wisdom or proverb -> Literary
#   Literary letter and letter-prayer -> Literary
#   Narrative or mythological composition -> Literary
# so the fallback is a true generalisation: less specific, never wrong. (It is
# also why the designation series word is Literary; see SERIES.)
GENRE_FALLBACK = "Literary"

# A composition has exactly one genre; CDLI's composites are single-genre
# 4990:1. Its *exemplars* are not (504 carry several), because one tablet can
# hold proverbs and maths at once. So the vote counts individual genres rather
# than whole strings -- inheriting the string verbatim yields nonsense like
# "Lexical; Literary; Wisdom or proverb" on a proverb collection.
MULTIVALUED = ("genres",)
VALUE_SEP = ";"

TITLE_SUFFIX_RE = re.compile(r"\s*--\s*a composite transliteration\s*$", re.I)


def short_title(title: str) -> str:
    """ETCSL title minus its boilerplate suffix."""
    return TITLE_SUFFIX_RE.sub("", title or "").strip()


def padded_key(etcsl_id: str) -> str:
    """ETCSL number as CDLI writes it in genres_comment: 1.4.1 -> 1.04.01.

    Every segment after the section is zero-padded to two digits, keeping any
    trailing letter (1.8.1.3a -> 1.08.01.03a). Matches CDLI's existing rows.
    """
    key = etcsl_id[2:] if etcsl_id.startswith("c.") else etcsl_id
    segs = key.split(".")
    out = [segs[0]]
    for s in segs[1:]:
        m = re.match(r"^(\d+)([a-z]*)$", s)
        out.append(f"{int(m.group(1)):02d}{m.group(2)}" if m else s)
    return ".".join(out)


def find_q_conflicts(catalogue: Path, proposed_qs: set) -> dict[str, list[tuple[str, str, str]]]:
    """Proposed Qs whose base already exists in CDLI under a suffixed variant.

    ETCSL and CDLI do not always agree on what counts as one composition. ETCSL
    edits Gudea's cylinders as a single text (UCSL: Q000377), whereas CDLI has
    already split it into Q000377a (Cyl A) and Q000377b (Cyl B). Proposing a bare
    Q000377 would duplicate records CDLI already holds.

    An exact Q collision would be caught by the "already in CDLI" test; this
    catches the near-miss that test cannot see. Returns
    {proposed_q: [(existing_q, P-number, designation), ...]}.
    """
    bases = {q[:7]: q for q in proposed_qs if len(q) >= 7}
    out: dict[str, list[tuple[str, str, str]]] = {}
    with open(catalogue, encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.DictReader(fh):
            q = (row.get("composite_no") or "").strip()
            m = re.match(r"^(Q\d{6})[A-Za-z]+$", q)
            if not m or m.group(1) not in bases:
                continue
            out.setdefault(bases[m.group(1)], []).append(
                (q,
                 "P" + (row.get("artifact_id") or "").strip().zfill(6),
                 (row.get("designation") or "").strip())
            )
    return out


def inherit_from_exemplars(
    catalogue: Path,
    exemplars_by_key: dict[str, list[str]],
) -> dict[str, dict[str, str]]:
    """Modal period/genres/provenience of each composition's CDLI exemplars.

    One pass over the catalogue. The modal value is used rather than the first,
    so a single oddly-catalogued witness cannot decide the composite. Values seen
    on fewer than half the exemplars are still returned (they are the best
    evidence available) but the caller can see the vote via `_votes`.

    `genres` is multi-valued on exemplars and single-valued on compositions, so
    its votes are counted per genre and only the winner is kept: a tablet
    catalogued "Mathematical; Wisdom or proverb" is one vote for each, and the
    proverb collection ends up simply "Wisdom or proverb".
    """
    wanted: dict[str, list[str]] = {}
    for key, ps in exemplars_by_key.items():
        for p in ps:
            wanted.setdefault(p, []).append(key)

    votes: dict[str, dict[str, Counter]] = {
        k: {f: Counter() for f in INHERITED} for k in exemplars_by_key
    }
    with open(catalogue, encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.DictReader(fh):
            p = "P" + (row.get("artifact_id") or "").strip().zfill(6)
            for key in wanted.get(p, ()):
                for f in INHERITED:
                    raw = (row.get(f) or "").strip()
                    if not raw:
                        continue
                    values = (
                        [v.strip() for v in raw.split(VALUE_SEP) if v.strip()]
                        if f in MULTIVALUED else [raw]
                    )
                    for v in values:
                        votes[key][f][v] += 1

    out: dict[str, dict[str, str]] = {}
    for key, fields in votes.items():
        out[key] = {}
        notes = []
        for f, counter in fields.items():
            if not counter:
                out[key][f] = ""
                continue
            ranked = counter.most_common()
            # A tie is not evidence. One exemplar catalogued
            # "Literary; Wisdom or proverb" votes once for each, and picking the
            # winner by dict order would decide a proverb collection's genre by
            # accident. Leave it for a cataloguer instead.
            if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
                out[key][f] = ""
                notes.append(f"{f} tied: " + " = ".join(v for v, _ in ranked if _ == ranked[0][1]))
                continue
            out[key][f] = ranked[0][0]
        out[key]["_votes"] = "; ".join(
            [f"{f}={fields[f].most_common(1)[0][1]}/{sum(fields[f].values())}"
             for f in INHERITED if fields[f]] + notes
        )
    return out


@dataclass
class Proposal:
    etcsl_id: str
    title: str
    reason: str                 # why CDLI needs this
    needs: str                  # "catalogue+atf" | "atf"
    lines: int = 0
    tokens: int = 0
    exemplars: list[str] = None
    cdli_id: str = ""           # existing composite, for the atf-only case
    composite_no: str = ""
    atf_path: str = ""
    # Inherited from this composition's own exemplars; blank when it has none.
    inherited: dict = field(default_factory=dict)
    # Existing CDLI records that may already cover this composition.
    conflicts: list = field(default_factory=list)

    @property
    def genres(self) -> str:
        """The voted genre, or the parent genre when there is no clear winner."""
        return self.inherited.get("genres") or GENRE_FALLBACK

    @property
    def genre_is_fallback(self) -> bool:
        return not self.inherited.get("genres")

    def catalogue_row(self, columns: list[str]) -> dict[str, str]:
        """A row in CDLI's own catalogue schema, assigned fields left blank."""
        key = self.etcsl_id[2:] if self.etcsl_id.startswith("c.") else self.etcsl_id
        title = short_title(self.title)
        row = {c: "" for c in columns}
        row.update({
            "languages": LANGUAGE,
            "artifact_comments": COMPOSITE_COMMENT,
            "artifact_type_comments": COMPOSITE_COMMENT,
            "external_resources": RESOURCES,
            "external_resources_key": f"{key}; {key}",
            "genres_comment": f"ETCSL {padded_key(self.etcsl_id)} {title} (composite)",
            "publications_key": PUBLICATION_KEY,
            "publications_type": PUBLICATION_TYPE,
            # The ETCSL code alone. The title belongs in `designation`; repeating
            # it here is what let the two drift apart on existing records.
            "publications_exact_ref": key,
        })
        # Evidence-based fields; period stays absent when there is no evidence,
        # genre falls back to the parent (see GENRE_FALLBACK).
        for f in INHERITED:
            if f in row and self.inherited.get(f):
                row[f] = self.inherited[f]
        if "genres" in row:
            row["genres"] = self.genres

        # Adopt ORACC's Q (CDLI never assigns Q ids). The designation then
        # follows CDLI's own pattern mechanically:
        #   CDLI Literary 000343 (Inanna's Descent) composite
        q = (self.composite_no or "").split(";")[0].strip()
        if q and "composite_no" in row:
            row["composite_no"] = q
            if "designation" in row:
                row["designation"] = f"CDLI {SERIES} {q[1:7]} ({title}) composite"
        for flag in (
            "is_provenience_uncertain", "is_period_uncertain",
            "is_artifact_type_uncertain", "is_school_text",
            "genres_uncertain", "languages_uncertain",
            "retired", "has_fragments", "is_artifact_fake",
        ):
            if flag in row:
                row[flag] = "0"
        # Existing witnesses give the cataloguer context for the composite.
        if self.exemplars and "composites" in row:
            row["composites"] = ""
        return row


def composite_atf(comp: Composite, designation: str | None = None,
                  p_number: str | None = None) -> str:
    """Render an ETCSL composite as CDLI composite ATF.

    Mirrors the shape CDLI uses for its own composites:

        &P468903 = CDLI Literary 000343 (Inanna's Descent) composite
        #atf: lang sux
        @object composite text
        @surface a
        1. an gal-ta ki gal-sze3 gesztu2-ga-ni na-an-gub

    The header id is left as a placeholder: CDLI mints P-numbers, and inventing
    one would produce ATF that looks authoritative and is not. Forms are already
    CDLI-spelled by the parser (see translit.py).
    """
    title = short_title(comp.title)
    head = designation or f"ETCSL {padded_key(comp.etcsl_id)} ({title}) composite"
    out = [
        f"&{p_number or 'P??????'} = {head}",
        "#atf: lang sux",
        f"#link: def A = ETCSL {padded_key(comp.etcsl_id)} = {title}",
        "@object composite text",
        "@surface a",
    ]
    for i, line in enumerate(comp.lines):
        if i in comp.gaps:
            out.append(f"$ {comp.gaps[i]}")
        text = " ".join(w.atf_form for w in line.words)
        if text:
            out.append(f"{line.n}. {text}")
    if len(comp.lines) in comp.gaps:
        out.append(f"$ {comp.gaps[len(comp.lines)]}")
    return "\n".join(out) + "\n"


def catalogue_columns(path: Path) -> list[str]:
    with open(path, encoding="utf-8", errors="replace", newline="") as fh:
        return next(csv.reader(fh))


def write_review_sheet(proposals: list["Proposal"], out_dir: Path) -> Path:
    """A compact sheet for a human reviewer.

    One row per proposed composite, showing what is proposed, the evidence behind
    each inherited field, and anything still open (`TO_DECIDE`) -- a possible
    duplicate, or a field with no evidence / a tied vote.
    """
    out_dir = Path(out_dir)
    rows = []
    for p in sorted((x for x in proposals
                     if x.needs == "catalogue+atf" and not x.conflicts),
                    key=lambda x: x.etcsl_id):
        todo = "genre defaulted to parent (Literary)" if p.genre_is_fallback else ""
        rows.append({
            "etcsl_id": p.etcsl_id,
            "composite_no": p.composite_no.split(";")[0],
            "designation": p.catalogue_row(["designation"]).get("designation", ""),
            "period": p.inherited.get("period", ""),
            "genres": p.genres,
            "lines": p.lines,
            "n_exemplars": len(p.exemplars or []),
            "evidence": p.inherited.get("_votes", ""),
            "TO_DECIDE": todo,
            "atf": Path(p.atf_path).name if p.atf_path else "",
        })
    path = out_dir / "review_for_steve.csv"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["etcsl_id"])
        w.writeheader()
        w.writerows(rows)
    return path


def write_proposals(
    proposals: list[Proposal],
    columns: list[str],
    out_dir: Path,
) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    # A composition CDLI already covers under a suffixed Q is NOT proposed:
    # CDLI's own division of the text stands (Gudea's cylinders are Q000377a/b
    # there, one composition in ETCSL). Keep it in the manifest, out of the CSV.
    new_records = [
        p for p in proposals if p.needs == "catalogue+atf" and not p.conflicts
    ]
    cat_path = out_dir / "catalogue_proposed.csv"
    with open(cat_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns)
        w.writeheader()
        for p in new_records:
            w.writerow(p.catalogue_row(columns))
    written["catalogue"] = cat_path

    man_path = out_dir / "manifest.csv"
    with open(man_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "etcsl_id", "etcsl_padded", "title", "needs", "reason",
            "period", "genres", "inherited_from", "genre_fallback",
            "conflict", "lines", "tokens", "existing_composite", "composite_no",
            "exemplars", "atf_file",
        ])
        for p in proposals:
            w.writerow([
                p.etcsl_id, padded_key(p.etcsl_id), short_title(p.title), p.needs, p.reason,
                p.inherited.get("period", ""), p.genres,
                p.inherited.get("_votes", ""),
                "yes" if p.genre_is_fallback else "",
                "; ".join(f"{q} = {pn}" for q, pn, _ in p.conflicts),
                p.lines, p.tokens, p.cdli_id, p.composite_no,
                ";".join(p.exemplars or []), p.atf_path,
            ])
    written["manifest"] = man_path
    if new_records:
        written["review"] = write_review_sheet(proposals, out_dir)
    return written
