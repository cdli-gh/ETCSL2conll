#!/usr/bin/env python3
"""
Derive data/lemma_map.csv: ETCSL (lemma, gloss, pos) -> ePSD2 headword.

    python3 derive_lemma_map.py [--epsd2 data/epsd2-literary.zip]

Matches every ETCSL lemma against the ePSD2/literary glossaries (sux, names,
Emesal; CC0). Keys are folded (diacritics, hyphens, indices) and tried both raw
and through the reading table, since ePSD2 keeps ETCSL-style long readings.
Every key tier contributes candidates (exact, reading-mapped, degeminated,
prefix and vowel-prefixed cf: Inanak/inana, kag/ka, utud/tud); the winner
scores on guide-word overlap (data/gw_synonyms.csv widens it), POS class,
key tier and corpus frequency. A hit that agrees on neither guide word nor
POS class is discarded rather than guessed. data/lemma_map_overrides.csv
rows are applied last, verbatim.

Output SEGM follows the MTAAC gold corpus (cdli-gh/mtaac_gold_corpus, the 300
hand-annotated texts): citation forms are index-free, dehyphenated, long-value
CDLI ASCII (szag[heart], udunita[ram]); names are capitalised with guide word 1
(Aradmu[1]). That is the ePSD2 cf ASCII-folded. The exact ePSD2 headword is
kept alongside as the stored equivalence; unmatched types go to
data/lemma_map_unmatched.csv.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from etcsl2conll.etcsl import ETCSLParser, find_transliterations
from etcsl2conll.translit import Transliterator, load_readings

HERE = Path(__file__).resolve().parent
NAME_POS = {"DN", "GN", "SN", "TN", "RN", "PN", "WN", "MN", "AN", "CN", "EN",
            "FN", "LN", "ON", "QN"}
# ePSD2/literary's glossary has no entries for closed-class items (pronouns
# etc.); a bare citation-form hit there is spurious unless the gloss agrees.
CLOSED_POS = {"PD", "C", "I", "DET", "QP", "XP"}
FOLD = str.maketrans({"š": "sz", "Š": "Sz", "ŋ": "g", "Ŋ": "G", "ʾ": "",
                      "ĝ": "g", "Ĝ": "G", "̌": "",
                      "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
                      "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9"})
STOP = {"", "to", "be", "a", "an", "the", "of", "or"}
DATA = HERE / "etcsl2conll" / "data"


def pos_class(pos: str) -> str:
    """ETCSL V/AJ and ePSD2 V/t, V/i, AJ share one verbal class; N, NU stand alone."""
    p = (pos or "").split("/")[0]
    return "V" if p in ("V", "AJ") else p


def load_pairs(path: Path) -> list[tuple[str, str]]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as fh:
        return [(r[0], r[1]) for r in csv.reader(l for l in fh if not l.startswith("#"))
                if len(r) >= 2 and r[0] and r[0] != "etcsl_gw"]


def fold(s: str) -> str:
    return s.translate(FOLD).lower()


def squash(s: str) -> str:
    return re.sub(r"\d+", "", s.replace("-", "").replace("'", "").replace("y", ""))


VOWELS = "aeiu"


def degeminate(s: str) -> str:
    """Collapse doubled vowels: syllabic spellings share sounds across
    hyphen joins (har-ra-an = harran, not harraan)."""
    out = []
    for ch in s:
        if out and ch == out[-1] and ch in VOWELS:
            continue
        out.append(ch)
    return "".join(out)


def keys(lemma: str, readings: dict[str, str]) -> list[str]:
    raw = squash(fold(lemma))
    comps = [readings.get(c, c) for c in fold(lemma).split("-")]
    mapped = squash("".join(comps))
    out = [raw]
    for k in (mapped, degeminate(raw), degeminate(mapped)):
        if k not in out:
            out.append(k)
    return out


SYNONYMS: dict[str, set[str]] = defaultdict(set)


def gw_tokens(s: str, expand: bool = False) -> set[str]:
    toks = set(re.split(r"[^a-z1-9]+", s.lower())) - STOP
    if expand:
        for t in list(toks):
            toks |= SYNONYMS.get(t, set())
    return toks


def ascii_cf(cf: str) -> str:
    return cf.translate(FOLD)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epsd2", type=Path, default=HERE / "data" / "epsd2-literary.zip")
    ap.add_argument("--etcsl", type=Path,
                    default=HERE / "data" / "ota" / "extracted" / "etcsl" / "transliterations")
    args = ap.parse_args()

    for a, b in load_pairs(DATA / "gw_synonyms.csv"):
        for x in gw_tokens(a):
            SYNONYMS[x] |= gw_tokens(b)
    overrides: dict[tuple[str, str, str], tuple[str, str]] = {}
    ov_path = DATA / "lemma_map_overrides.csv"
    if ov_path.exists():
        with open(ov_path, encoding="utf-8") as fh:
            for r in csv.DictReader(l for l in fh if not l.startswith("#")):
                if r.get("etcsl_lemma"):
                    overrides[(r["etcsl_lemma"], r["etcsl_gloss"], r["pos"])] = (r["segm"], r["epsd2"])
    readings = load_readings()
    tl = Transliterator()
    z = zipfile.ZipFile(args.epsd2)
    by_key: dict[str, list[dict]] = defaultdict(list)
    for member, kind in (("gloss-sux.json", "sux"), ("gloss-qpn.json", "qpn"),
                         ("gloss-sux-x-emesal.json", "emesal")):
        for e in json.loads(z.read(f"epsd2/literary/{member}"))["entries"]:
            e["_kind"] = kind
            by_key[squash(fold(e.get("cf", "")))].append(e)

    inv: Counter = Counter()
    parser = ETCSLParser()
    for p in find_transliterations(args.etcsl):
        for line in parser.parse(p).lines:
            for w in line.words:
                if w.lemma and not w.is_broken and w.lemma != w.lemma.upper():
                    inv[(w.lemma, w.label, w.xpostag)] += 1

    rows, unmatched = [], []
    for (lemma, label, pos), n in inv.most_common():
        if (lemma, label, pos) in overrides:
            segm, epsd2 = overrides[(lemma, label, pos)]
            rows.append({"etcsl_lemma": lemma, "etcsl_gloss": label, "pos": pos,
                         "count": n, "segm": segm, "epsd2": epsd2, "confidence": "override"})
            continue
        # every tier contributes, tagged with its rank; identity still outranks
        # a looser key when guide word and POS say the same thing
        tiered: dict[int, list[dict]] = {}
        for rank, k in enumerate(keys(lemma, readings)):
            if by_key.get(k):
                tiered.setdefault(rank, []).extend(by_key[k])
        k = keys(lemma, readings)[0]
        if len(k) >= 2:
            slack = 2 if len(k) >= 3 else 1
            for ck, es in by_key.items():
                if ck.startswith(k) and 0 < len(ck) - len(k) <= slack:
                    tiered.setdefault(4, []).extend(es)
                elif ck.endswith(k) and len(ck) == len(k) + 1 and ck[0] in VOWELS:
                    tiered.setdefault(5, []).extend(es)
        cands: list[tuple[int, dict]] = [(r, e) for r, es in tiered.items() for e in es]
        if pos in NAME_POS:
            cands = [c for c in cands if c[1]["_kind"] == "qpn"] or cands
        else:
            cands = [c for c in cands if c[1]["_kind"] != "qpn"] or cands
        if not cands:
            unmatched.append((lemma, label, pos, n))
            continue

        def score(c: tuple[int, dict]) -> float:
            rank, e = c
            s = 3.0 * len(gw_tokens(label, True) & gw_tokens(e.get("gw", "")))
            if e.get("pos") == pos:
                s += 2
            elif pos_class(e.get("pos", "")) == pos_class(pos):
                s += 1.5
            s -= 0.6 * rank
            s += min(int(e.get("icount", 0) or 0), 5000) / 5000
            return s

        rank, best = max(cands, key=score)
        gw = best.get("gw", "")
        ov = bool(gw_tokens(label, True) & gw_tokens(gw))
        same_class = pos_class(best.get("pos", "")) == pos_class(pos) or pos in NAME_POS
        if (pos in CLOSED_POS and not ov) or (not ov and not same_class):
            unmatched.append((lemma, label, pos, n))
            continue
        conf = ("gw+pos" if ov and best.get("pos") == pos
                else "gw" if ov else "pos" if best.get("pos") == pos else "cf-only")
        # no question marks in annotations: ePSD2's hedge (what?) is dropped, its
        # cvve/cvne compound-verb placeholders become _ (epsd2 column keeps both)
        clean = gw.replace("?", "").strip()
        segm_gw = "1" if pos in NAME_POS else (
            "_" if not clean or gw in ("cvve", "cvne") else clean.replace(" ", "_"))
        cf = ascii_cf(best["cf"]).replace("-", "").replace("'", "")
        if pos != "NU":
            cf = re.sub(r"\d+", "", cf)
        segm = f"{cf}[{segm_gw}]"
        rows.append({"etcsl_lemma": lemma, "etcsl_gloss": label, "pos": pos,
                     "count": n, "segm": segm,
                     "epsd2": f"{best['cf']}[{gw}]{best.get('pos', '')}",
                     "confidence": conf})

    out = HERE / "etcsl2conll" / "data" / "lemma_map.csv"
    with open(out, "w", encoding="utf-8", newline="") as fh:
        fh.write("# ETCSL lemma -> ePSD2 headword; derived by derive_lemma_map.py\n"
                 "# from the CC0 ePSD2/literary glossaries. segm is the CDLI-ASCII\n"
                 "# SEGM to emit (names take gw 1); epsd2 is the exact headword.\n"
                 "# Edit freely, or put durable hand fixes in lemma_map_overrides.csv\n"
                 "# (survives re-derivation); cf-only rows deserve review first.\n")
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    un = HERE / "etcsl2conll" / "data" / "lemma_map_unmatched.csv"
    with open(un, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["etcsl_lemma", "etcsl_gloss", "pos", "count"])
        w.writerows(unmatched)

    mt = sum(r["count"] for r in rows)
    ut = sum(u[3] for u in unmatched)
    print(f"{len(rows)} mapped types -> {out.name}, {len(unmatched)} unmatched -> {un.name}")
    print(f"token coverage {100 * mt / (mt + ut):.1f}%")
    print("confidence:", dict(Counter(r["confidence"] for r in rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
