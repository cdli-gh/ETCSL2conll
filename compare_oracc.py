#!/usr/bin/env python3
"""
Compare our ETCSL-derived lemmatisation against a hand-lemmatised ORACC project.

    python3 compare_oracc.py --oracc path/to/oracc-project/00atf

Aligns on composite line numbers (ORACC's `>> A 12` and the CDLI composite's own
line numbering, which our merged files inherit), then compares the bag of lemmas
per line. See etcsl2conll/oracc.py for why bag-of-lemmas and not word-by-word.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from etcsl2conll.oracc import (  # noqa: E402
    ORACC_NULL, compare_line, load_project, oracc_pos_to_xpostag, strip_index,
)

SEGM_RE = re.compile(r"^([^\[\]]+)\[")


def dehyphen(lemma: str) -> str:
    """hi-iz -> hiiz. ORACC citation forms are unhyphenated, ETCSL's are not."""
    return lemma.replace("-", "")


def our_lines_from_merged(path: Path):
    """(line -> lemmas, line -> xpostags, line -> emesal-flags) from a merged file.

    Merged layout is CDLI's 7 columns then ETCSL's 6 (its FORM dropped), so
    index 8 is the ETCSL SEGM, 9 the XPOSTAG and 12 the MISC. IDs are CDLI's,
    shaped surface.line.word -- the line is the composite line ORACC references.

    The Emesal flag comes from MISC (`Emesal=`), and matters for the comparison:
    ETCSL normalises Emesal words to their main-dialect lemma and records the
    Emesal form in that attribute, whereas ORACC lemmatises under the Emesal
    headword itself. Those tokens therefore *cannot* agree by construction.
    """
    lemmas: dict[str, list[str]] = defaultdict(list)
    tags: dict[str, list[str]] = defaultdict(list)
    emesal: dict[str, list] = defaultdict(list)   # the Emesal FORMS on the line
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        cells = raw.split("\t")
        if len(cells) < 10 or "*RETOK*" in cells[1]:
            continue
        segm, tag = cells[8], cells[9]
        if segm in ("_", "?", ""):
            continue
        m = SEGM_RE.match(segm)
        lemma = m.group(1) if m else segm
        parts = cells[0].split(".")
        if len(parts) < 2:
            continue
        line = parts[-2].lstrip("0") or "0"
        lemmas[line].append(lemma)
        tags[line].append(tag)
        misc = cells[12] if len(cells) > 12 else ""
        for part in misc.split("|"):
            if part.startswith("Emesal="):
                emesal[line].append(part.split("=", 1)[1])
    return lemmas, tags, emesal


def key_of(lemma: str) -> str:
    """Comparison key: index-, hyphen- and case-insensitive."""
    return dehyphen(strip_index(lemma.lower()))


DIGITS_RE = re.compile(r"\d+")


def citation_key(lemma: str) -> str:
    """Approximate ORACC's citation phonology, to see past spelling policy.

    ORACC cites a word as it sounds, collapsing the syllabic spelling that ETCSL
    keeps verbatim:

        ETCSL ze2-eg3        -> ORACC zeg
        ETCSL ga-sza-an-an-na -> ORACC Gaszanana
        ETCSL me-e            -> ORACC me'e

    So: drop every sign index (not just trailing ones), hyphens and glottal
    marks, then collapse doubled letters across the old syllable boundaries.

    This is deliberately lossy and can over-merge, so it is only ever used to
    *explain* a mismatch, never to claim an exact agreement.
    """
    s = lemma.lower().replace("-", "").replace("'", "").replace("ʾ", "")
    s = DIGITS_RE.sub("", s)
    out: list[str] = []
    for ch in s:
        if not out or out[-1] != ch:
            out.append(ch)
    return "".join(out)


def classify(oracc_lemmas: list[str], ours: list[str], emesal_forms: list) -> Counter:
    """Why each ORACC lemma does or does not appear in ours, one line at a time.

    Buckets are tried in order and are mutually exclusive, so they sum to the
    number of ORACC lemmas on the line.

    The Emesal bucket is a *proven* match, not an assumption. ETCSL records the
    Emesal form in its own attribute (carried through to MISC), so the ORACC
    Emesal headword is matched against that form directly. An unmatched lemma on
    an Emesal line still counts as unexplained.
    """
    out = Counter()
    pool_exact = Counter(ours)
    pool_loose = Counter(strip_index(x) for x in ours)
    pool_dehyph = Counter(key_of(x) for x in ours)
    pool_emesal = Counter(key_of(x) for x in emesal_forms)
    # Citation-phonology pools: our main-dialect lemma, and the Emesal form
    # ETCSL recorded for the same word.
    pool_cite = Counter(citation_key(x) for x in ours)
    pool_cite_emesal = Counter(citation_key(x) for x in emesal_forms)
    for lemma in oracc_lemmas:
        if pool_exact[lemma] > 0:
            pool_exact[lemma] -= 1
            out["exact"] += 1
        elif pool_loose[strip_index(lemma)] > 0:
            pool_loose[strip_index(lemma)] -= 1
            out["index_only"] += 1
        elif pool_dehyph[key_of(lemma)] > 0:
            pool_dehyph[key_of(lemma)] -= 1
            out["hyphenation_only"] += 1
        elif pool_emesal[key_of(lemma)] > 0:
            pool_emesal[key_of(lemma)] -= 1
            out["emesal_convention"] += 1
        elif pool_cite_emesal[citation_key(lemma)] > 0:
            pool_cite_emesal[citation_key(lemma)] -= 1
            out["emesal_citation"] += 1
        elif pool_cite[citation_key(lemma)] > 0:
            pool_cite[citation_key(lemma)] -= 1
            out["citation_form"] += 1
        else:
            out["unexplained"] += 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--oracc", type=Path,
                    required=True,
                    help="00atf directory of a hand-lemmatised ORACC project checkout")
    ap.add_argument("--report", type=Path, default=Path("out/report.csv"))
    ap.add_argument("--merged", type=Path, default=Path("out/merged"))
    ap.add_argument("-o", "--out", type=Path, default=Path("out/oracc_comparison.csv"))
    ap.add_argument("--examples", type=int, default=12)
    args = ap.parse_args()

    oracc = load_project(args.oracc)
    if not oracc:
        print(f"no ORACC lines found under {args.oracc}", file=sys.stderr)
        return 1
    qs = {q for q, _ in oracc}
    print(f"ORACC: {len(oracc)} composite lines across {len(qs)} composites")

    # our merged files, keyed by the Q of the composite they merged against
    with open(args.report, encoding="utf-8", newline="") as fh:
        report = [r for r in csv.DictReader(fh) if r["status"] == "merged"]
    p2q = {}
    for q in qs:
        p2q[q] = None
    merged_by_q: dict[str, Path] = {}
    for r in report:
        for q in r["composite_no"].split(";") if r.get("composite_no") else []:
            if q in qs:
                merged_by_q[q] = Path(r["merged_conll"])
    # composite_no is not in the report; fall back to matching via crosswalk file
    if not merged_by_q:
        from etcsl2conll.crosswalk import Crosswalk
        xw = Crosswalk.load(Path("out/crosswalk.csv"))
        p_to_q = {}
        for entries in xw.by_key.values():
            for e in entries:
                for p, q in zip(e.composites, e.composite_nos):
                    p_to_q[p] = q
        for r in report:
            q = p_to_q.get(r["cdli_id"])
            if q in qs:
                merged_by_q[q] = Path(r["merged_conll"])

    print(f"ours:  {len(merged_by_q)} of those composites were merged by us\n")

    rows = []
    totals = Counter()
    pos_agree = Counter()
    examples: list[tuple[str, str, str, str]] = []

    for q, path in sorted(merged_by_q.items()):
        if not path.exists():
            continue
        our_lemmas, our_tags, our_emesal = our_lines_from_merged(path)
        lines = [(qq, ln) for (qq, ln) in oracc if qq == q]
        t = Counter()
        for (_q, ln) in sorted(lines, key=lambda k: (len(k[1]), k[1])):
            ow = oracc[(q, ln)]
            ours = our_lemmas.get(ln, [])
            if not ours:
                t["no_line"] += 1
                continue
            c = compare_line(ow, ours)
            t["oracc_lemmas"] += c.total
            t["matched"] += c.matched
            t["matched_loose"] += c.matched_loose
            t["lines"] += 1
            t.update(classify(c.oracc, ours, our_emesal.get(ln, [])))
            # POS agreement, positionally, only where counts line up
            otags = [w.xpostag for w in ow if w.lemma not in ORACC_NULL]
            if len(otags) == len(our_tags.get(ln, [])):
                for a, b in zip(otags, our_tags[ln]):
                    pos_agree["total"] += 1
                    pos_agree["same"] += 1 if a == b else 0
            if len(examples) < args.examples and c.matched_loose < c.total:
                missing = [l for l in c.oracc if strip_index(l) not in
                           {strip_index(x) for x in c.ours}]
                if missing:
                    examples.append((q, ln, ";".join(missing[:3]), ";".join(ours[:6])))
        totals.update(t)
        rows.append({
            "composite": q,
            "lines_compared": t["lines"],
            "exact": t["exact"],
            "index_only": t["index_only"],
            "hyphenation_only": t["hyphenation_only"],
            "emesal_convention": t["emesal_convention"],
            "emesal_citation": t["emesal_citation"],
            "citation_form": t["citation_form"],
            "unexplained": t["unexplained"],
            "lines_we_lack": t["no_line"],
            "oracc_lemmas": t["oracc_lemmas"],
            "exact_match": t["matched"],
            "loose_match": t["matched_loose"],
            "exact_pct": round(100 * t["matched"] / t["oracc_lemmas"], 1) if t["oracc_lemmas"] else 0,
            "loose_pct": round(100 * t["matched_loose"] / t["oracc_lemmas"], 1) if t["oracc_lemmas"] else 0,
            "merged_file": str(path),
        })

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["composite"])
        w.writeheader()
        w.writerows(rows)

    print(f"{'composite':10} {'lines':>6} {'lemmas':>7} {'exact%':>7} {'loose%':>7}")
    for r in sorted(rows, key=lambda r: -r["loose_pct"]):
        print(f"{r['composite']:10} {r['lines_compared']:>6} {r['oracc_lemmas']:>7} "
              f"{r['exact_pct']:>7} {r['loose_pct']:>7}")

    n = totals["oracc_lemmas"]
    print(f"\nOVERALL  {totals['lines']} lines, {n} ORACC lemmas")
    if n:
        print(f"  exact lemma agreement: {totals['matched']:5} ({100*totals['matched']/n:.1f}%)")
        print(f"  loose (index-insensitive): {totals['matched_loose']:5} ({100*totals['matched_loose']/n:.1f}%)")
    if pos_agree["total"]:
        print(f"  POS agreement (same-length lines): {pos_agree['same']}/{pos_agree['total']} "
              f"({100*pos_agree['same']/pos_agree['total']:.1f}%)")
    if n:
        print("\n  why ORACC lemmas differ from ours (mutually exclusive):")
        for k, label in (
            ("exact", "identical"),
            ("index_only", "same word, sign index differs (de6 / de)"),
            ("hyphenation_only", "same word, ORACC citation unhyphenated (hi-iz / hiz)"),
            ("emesal_convention", "ORACC Emesal headword = ETCSL recorded Emesal form"),
            ("emesal_citation", "same Emesal word, ORACC citation phonology (ze2-eg3 / zeg)"),
            ("citation_form", "same word, ORACC citation phonology (approximate)"),
            ("unexplained", "genuinely different analysis"),
        ):
            print(f"    {totals[k]:5} ({100*totals[k]/n:5.1f}%)  {label}")
    print(f"  lines ORACC has that we don't: {totals['no_line']}")
    print(f"\nreport: {args.out}")

    if examples:
        print("\nsample disagreements (ORACC lemma absent from ours):")
        for q, ln, missing, ours in examples:
            print(f"  {q} l.{ln:4} ORACC={missing:28} ours={ours}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
