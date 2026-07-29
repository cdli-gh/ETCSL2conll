"""
ETCSL lemma -> ePSD2 headword application.

data/lemma_map.csv (derived by derive_lemma_map.py from the CC0 ePSD2/literary
glossaries) maps each ETCSL (lemma, gloss, pos) to the ePSD2 headword. Mapped
tokens get an ORACC-convention SEGM in CDLI ASCII: names as ``Enlil[1]``,
common words as ``kag[mouth]``. The exact ePSD2 headword goes to MISC as
``ePSD2=``; unmapped tokens keep the ETCSL-style SEGM.
"""

from __future__ import annotations

import csv
from pathlib import Path

DATA = Path(__file__).parent / "data" / "lemma_map.csv"


def load_lemma_map(path: Path | None = None) -> dict[tuple[str, str, str], tuple[str, str]]:
    out: dict[tuple[str, str, str], tuple[str, str]] = {}
    with open(path or DATA, encoding="utf-8") as fh:
        for row in csv.DictReader(r for r in fh if not r.startswith("#")):
            if row.get("etcsl_lemma"):
                out[(row["etcsl_lemma"], row["etcsl_gloss"], row["pos"])] = (
                    row["segm"], row["epsd2"])
    return out


class LemmaMapper:
    def __init__(self, table=None):
        self.table = table if table is not None else load_lemma_map()

    def lookup(self, lemma: str, label: str, pos: str) -> tuple[str, str] | None:
        return self.table.get((lemma, label, pos))
