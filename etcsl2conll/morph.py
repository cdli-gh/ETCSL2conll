"""
ETCSL `bound` morphology -> CDLI-CoNLL.

The lemmatised ETCSL deposit carries segmentational information on 207 texts:

    <w form="im-ed3" lemma="ed3" pos="V" bound="V.m:L">
    <w form="an-zag-ce3" lemma="an-zag" pos="N" bound="L,ece">

`L` marks the lexeme slot; the remaining dot/comma-separated codes are bound
morphemes. data/bound_map.csv maps each code to an MTAAC-style label; a fully
mapped chain is appended to XPOSTAG (`N` -> `N.TERM`), matching how the CDLI
gold corpus carries morphology. Chains with any unmapped code leave XPOSTAG
alone; the raw value is always preserved as `Bound=` in MISC either way.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

DATA = Path(__file__).parent / "data" / "bound_map.csv"

SEP_RE = re.compile(r"[,;:.]")
LEXEME_SLOTS = {"L", "V", ""}


def load_bound_map(path: Path | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    with open(path or DATA, encoding="utf-8") as fh:
        for row in csv.DictReader(r for r in fh if not r.startswith("#")):
            if row.get("code"):
                out[row["code"]] = row.get("label") or ""
    return out


class BoundMapper:
    def __init__(self, table: dict[str, str] | None = None):
        self.table = table if table is not None else load_bound_map()
        self.unknown: dict[str, int] = {}

    def labels(self, bound: str) -> list[str] | None:
        """MTAAC-style labels for a bound chain; None if any code is unmapped."""
        codes = [c for c in SEP_RE.split(bound.strip()) if c not in LEXEME_SLOTS]
        if not codes:
            return None
        out: list[str] = []
        for c in codes:
            label = self.table.get(c)
            if not label:
                self.unknown[c] = self.unknown.get(c, 0) + 1
                return None
            out.append(label)
        return out
