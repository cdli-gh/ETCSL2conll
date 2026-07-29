"""
Sentence segmentation of the ETCSL translations, mapped back onto
transliteration lines.

A translation paragraph spans a line range but usually contains several
English sentences. Two rule systems cooperate:

* a prose sentence splitter over the English (terminal .!? with closing
  quotes/brackets, abbreviation and "(?)" protection, sentences start on a
  capital, digit, opening quote or ellipsis);
* an aligner that places the sentence boundaries between transliteration
  lines: proportional position by English word count, snapped to the nearest
  verb-final line (Sumerian is verb-final; ETCSL tags the finite verb ``V``),
  since a clause ends where its verb is.

Lines are atomic: a boundary never falls inside a line, and sentences that the
aligner cannot give a line of their own are merged with the next one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .etcsl import Composite, Line
from .translations import Paragraph, Translation

ABBREVS = {"cf", "e.g", "i.e", "etc", "l", "ll", "no", "nos", "pl", "col",
           "fig", "vol", "ms", "mss", "gen", "sg"}

# terminal punctuation + optional closing quotes/brackets + space,
# followed by something that can open a sentence
_END_RE = re.compile(r"([.!?]+)([\"'”’)\]]*)\s+(?=[\"'“‘(\[]?[A-Z0-9…])")
_MASK = {"(?)": "\x01", "(!)": "\x02"}
_WORD_BEFORE_RE = re.compile(r"([A-Za-z.]+)$")


def split_sentences(text: str) -> list[str]:
    """Rule-based sentence split of ETCSL translation prose."""
    masked = text
    for k, v in _MASK.items():
        masked = masked.replace(k, v)

    out, start = [], 0
    for m in _END_RE.finditer(masked):
        before = masked[start:m.end(1) + len(m.group(2))]
        w = _WORD_BEFORE_RE.search(masked[:m.start(1)])
        word = (w.group(1).rstrip(".").lower() if w else "")
        # protect abbreviations and single-letter initials
        if word in ABBREVS or (len(word) == 1 and word.isalpha() and "." in m.group(1)):
            continue
        out.append(before)
        start = m.end()
    out.append(masked[start:])

    result = []
    for s in out:
        for k, v in _MASK.items():
            s = s.replace(v, k)
        s = s.strip()
        if s:
            result.append(s)
    return result


@dataclass
class Segment:
    """One sentence (or merged run of sentences) with its line span."""

    sid: str              # "t111.p3" or "t111.p3.s2"
    par: Paragraph
    text: str
    lines: list[Line]

    @property
    def n(self) -> str:
        if len(self.lines) == 1:
            return self.lines[0].n
        return f"{self.lines[0].n}-{self.lines[-1].n}"

    @property
    def start_label(self) -> str:
        return self.lines[0].n


def _verb_final(line: Line) -> bool:
    return bool(line.words) and line.words[-1].pos == "V"


def _boundaries(lines: list[Line], sents: list[str]) -> list[int | None]:
    """Last-line index for each sentence but the final one; None merges it
    into the following sentence."""
    n = len(lines)
    weights = [max(1, len(s.split())) for s in sents]
    total = sum(weights)
    bounds: list[int | None] = []
    prev, cum = -1, 0
    for w in weights[:-1]:
        cum += w
        target = round(cum / total * n) - 1
        lo, hi = prev + 1, n - 2
        if lo > hi:
            bounds.append(None)
            continue
        best = None
        for c in range(max(lo, target - 2), min(hi, target + 2) + 1):
            score = -abs(c - target) + (1.5 if _verb_final(lines[c]) else 0.0)
            if best is None or score > best[0]:
                best = (score, c)
        b = best[1] if best else min(max(target, lo), hi)
        bounds.append(b)
        prev = b
    return bounds


def _slice(comp: Composite, par: Paragraph, nxt: Paragraph | None) -> list[Line]:
    idx = {l.n: i for i, l in enumerate(comp.lines)}
    by_id = {l.id: i for i, l in enumerate(comp.lines)}
    start = idx.get(par.start, by_id.get(par.corresp))
    if start is None:
        return []
    end = idx.get(par.end)
    if end is None:
        # range end not in the transliteration: run to the line before the
        # next paragraph, or to the end of the text
        nstart = idx.get(nxt.start) if nxt else None
        end = nstart - 1 if nstart is not None and nstart > start else len(comp.lines) - 1
    if end < start:
        end = start
    return comp.lines[start:end + 1]


def segment_composite(comp: Composite, translation: Translation) -> list[Segment]:
    segments: list[Segment] = []
    pars = translation.paragraphs
    for i, par in enumerate(pars):
        lines = _slice(comp, par, pars[i + 1] if i + 1 < len(pars) else None)
        if not lines:
            continue
        sents = split_sentences(par.text)
        if len(sents) <= 1 or len(lines) == 1:
            segments.append(Segment(sid=par.id, par=par, text=par.text, lines=lines))
            continue
        bounds = _boundaries(lines, sents)
        start, texts, k = 0, [], 0
        for j, s in enumerate(sents):
            texts.append(s)
            b = bounds[j] if j < len(bounds) else len(lines) - 1
            if b is None:
                continue
            k += 1
            segments.append(Segment(
                sid=f"{par.id}.s{k}", par=par,
                text=" ".join(texts), lines=lines[start:b + 1],
            ))
            start, texts = b + 1, []
    return segments


def unplaced(translation: Translation, segments: list[Segment]) -> list[Paragraph]:
    placed = {s.par.id for s in segments}
    return [p for p in translation.paragraphs if p.id not in placed]
