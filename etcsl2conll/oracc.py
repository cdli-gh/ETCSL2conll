"""
Independent check against ORACC: compare our ETCSL-derived lemmatisation with a
hand-lemmatised ORACC project (e.g. obel, Old Babylonian Emesal Laments).

Why this is a real check and not a circular one: ORACC's lemmatisation is done by
hand, by different people, from the manuscripts -- not derived from ETCSL. Where
the two agree, our transfer is corroborated by an independent edition; where they
disagree, at least one is wrong, and the disagreements are worth reading.

How the alignment works. An ORACC witness carries

    #link: def A = epsd2/literary:Q000636 = Dumuzi - Inana E
    1. [... ba]-lam# hi-iz{sar} a ba-an-[de2]
    #lem: u; lam[to flourish]V/i; hiz[a vegetable, lettuce]N; a[water]N; de[to pour]V/t
    >> A 1

so ``>> A 1`` places that line at line 1 of composite Q000636 -- the same
numbering CDLI's own composite ATF uses (``>>Q000343 001``), and therefore the
line numbering our merged files inherit from the CDLI composite.

Comparison is per composite line, as a **bag of lemmas**, not word-by-word: an
ORACC witness is one manuscript and its line may legitimately have different
wording from the composite. Asking "does ORACC's lemma for this line appear
anywhere in our lemmas for the same line" is the question the data can answer.

Two normalisations are needed before anything can be compared:

* ORACC writes Unicode (``š``, ``ŋ``, ``de₂``); we write CDLI ASCII (``sz``,
  ``g``, ``de2``).
* citation forms differ by sign index (ORACC ``de`` vs ETCSL ``de6``), so a
  second, looser comparison strips trailing indices.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# ORACC Unicode -> CDLI ASCII. Sub-signs and the accented vowels ORACC uses.
UNICODE_TO_ASCII = {
    "š": "sz", "Š": "SZ",
    "ŋ": "g", "Ŋ": "G",
    "ḫ": "h", "Ḫ": "H",
    "ṣ": "s,", "Ṣ": "S,",
    "ṭ": "t,", "Ṭ": "T,",
    "ʾ": "'", "ʼ": "'", "’": "'",
    "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
    "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9",
    "ₓ": "x",
    "á": "a2", "à": "a3", "é": "e2", "è": "e3",
    "í": "i2", "ì": "i3", "ú": "u2", "ù": "u3",
}

LINK_RE = re.compile(r"^#link:\s*def\s+(\w+)\s*=\s*\S*?:?(Q\d+)")
LINE_RE = re.compile(r"^(\d+[a-z']*)\.\s+(.*)$")
LEM_RE = re.compile(r"^#lem:\s*(.*)$")
REF_RE = re.compile(r"^>>\s*(\w+)\s+(\S+)")
# de[to pour]V/t  ->  (de, to pour, V/t)
ENTRY_RE = re.compile(r"^([^\[\]]+)\[([^\]]*)\]([^;]*)$")

# Lemmas ORACC uses for material that is not a word.
ORACC_NULL = {"u", "n", "x", "_", ""}

INDEX_RE = re.compile(r"[0-9]+$")


def to_ascii(text: str) -> str:
    return "".join(UNICODE_TO_ASCII.get(ch, ch) for ch in text or "")


def strip_index(lemma: str) -> str:
    """de6 -> de, gesztug2 -> gesztug. For the looser comparison."""
    return INDEX_RE.sub("", lemma)


def oracc_pos_to_xpostag(pos: str) -> str:
    """ORACC POS -> the CDLI/ETCSL tagset we emit.

    ORACC subcategorises verbs (V/t, V/i); ETCSL does not, so both fold to V.
    Name classes (DN, SN, TN, PN...) already agree.
    """
    pos = (pos or "").strip()
    if not pos:
        return ""
    head = pos.split("/")[0].strip()
    return {"AJ": "AJ", "AV": "AV", "NU": "NU", "IP": "PD", "DP": "PD", "QP": "PD"}.get(head, head)


@dataclass
class OraccWord:
    lemma: str          # ASCII-normalised
    sense: str
    pos: str            # ORACC pos, verbatim
    raw: str

    @property
    def xpostag(self) -> str:
        return oracc_pos_to_xpostag(self.pos)


def parse_lem(lem: str) -> list[OraccWord]:
    """Parse a #lem: line into its ;-separated entries."""
    out: list[OraccWord] = []
    for chunk in lem.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = ENTRY_RE.match(chunk)
        if not m:
            # bare form, e.g. "u" (unlemmatised) or a stray token
            out.append(OraccWord(lemma=to_ascii(chunk), sense="", pos="", raw=chunk))
            continue
        out.append(
            OraccWord(
                lemma=to_ascii(m.group(1).strip()),
                sense=m.group(2).strip(),
                pos=m.group(3).strip(),
                raw=chunk,
            )
        )
    return out


@dataclass
class OraccText:
    pnum: str
    composites: dict[str, str] = field(default_factory=dict)   # label -> Q-number
    # (Q-number, composite line) -> words
    by_composite_line: dict[tuple[str, str], list[OraccWord]] = field(default_factory=dict)


def parse_atf(path: Path) -> OraccText:
    """Parse one ORACC ATF, keeping only lines placed on a composite."""
    text = OraccText(pnum=Path(path).stem)
    pending: list[OraccWord] | None = None
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        m = LINK_RE.match(line)
        if m:
            text.composites[m.group(1)] = m.group(2)
            continue
        if LINE_RE.match(line):
            pending = None            # new line; lemmas not seen yet
            continue
        m = LEM_RE.match(line)
        if m:
            pending = parse_lem(m.group(1))
            continue
        m = REF_RE.match(line)
        if m and pending is not None:
            q = text.composites.get(m.group(1))
            if q:
                # A composite line can be attested by several witnesses; keep the
                # richest (most lemmatised) rather than the last one seen.
                key = (q, m.group(2).lstrip("0") or "0")
                best = text.by_composite_line.get(key)
                if best is None or _lemmatised(pending) > _lemmatised(best):
                    text.by_composite_line[key] = pending
            pending = None
    return text


def _lemmatised(words: list[OraccWord]) -> int:
    return sum(1 for w in words if w.lemma not in ORACC_NULL)


def load_project(atf_dir: Path) -> dict[tuple[str, str], list[OraccWord]]:
    """All ORACC witnesses in a directory, merged by (Q-number, composite line)."""
    out: dict[tuple[str, str], list[OraccWord]] = {}
    for p in sorted(Path(atf_dir).glob("*.atf")):
        t = parse_atf(p)
        for key, words in t.by_composite_line.items():
            best = out.get(key)
            if best is None or _lemmatised(words) > _lemmatised(best):
                out[key] = words
    return out


@dataclass
class LineComparison:
    q: str
    line: str
    oracc: list[str]
    ours: list[str]
    matched: int = 0
    matched_loose: int = 0

    @property
    def total(self) -> int:
        return len(self.oracc)


def compare_line(oracc_words: list[OraccWord], our_lemmas: list[str]) -> LineComparison:
    """Bag-of-lemmas agreement for one composite line."""
    ol = [w.lemma for w in oracc_words if w.lemma not in ORACC_NULL]
    pool = Counter(our_lemmas)
    pool_loose = Counter(strip_index(x) for x in our_lemmas)
    c = LineComparison(q="", line="", oracc=ol, ours=list(our_lemmas))
    for lemma in ol:
        if pool[lemma] > 0:
            pool[lemma] -= 1
            c.matched += 1
        if pool_loose[strip_index(lemma)] > 0:
            pool_loose[strip_index(lemma)] -= 1
            c.matched_loose += 1
    return c
