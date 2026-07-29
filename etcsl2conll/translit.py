"""
ETCSL ASCII -> CDLI ATF transliteration mapping (see data/translit.csv).

Runs after entity resolution, on individual forms/lemmas rather than on the
whole document, so that ATF text already produced by entity replacement (which
is CDLI-spelled and c/j-free) is not touched.
"""

from __future__ import annotations

import csv
from pathlib import Path

DATA = Path(__file__).parent / "data" / "translit.csv"
READINGS = Path(__file__).parent / "data" / "readings.csv"


def load_readings(path: Path | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    with open(path or READINGS, encoding="utf-8") as fh:
        for row in csv.DictReader(r for r in fh if not r.startswith("#")):
            if row.get("etcsl"):
                out[row["etcsl"]] = row.get("cdli") or ""
    return out


def load_map(path: Path | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    with open(path or DATA, encoding="utf-8") as fh:
        for row in csv.DictReader(r for r in fh if not r.startswith("#")):
            if row.get("etcsl"):
                out[row["etcsl"]] = row.get("cdli") or ""
    return out


class Transliterator:
    def __init__(self, mapping: dict[str, str] | None = None,
                 readings: dict[str, str] | None = None):
        self.map = mapping if mapping is not None else load_map()
        self.readings = readings if readings is not None else load_readings()

    def normalize_form(self, text: str) -> str:
        """FORM-level reading normalisation (kug -> ku3), per component.

        Applied after `to_cdli`, to surface forms only: SEGM lemmas keep ETCSL
        citation readings. The table is corpus-derived; see data/readings.csv.
        """
        if not text:
            return text
        return "-".join(self.readings.get(c, c) for c in text.split("-"))

    def to_cdli(self, text: str) -> str:
        """Transcode a form/lemma, leaving {determinatives} alone.

        Determinatives were emitted by entity resolution already in CDLI
        spelling ({gesz}, {muszen}), so they are passed through verbatim.
        """
        if not text:
            return text
        out: list[str] = []
        buf: list[str] = []
        depth = 0
        for ch in text:
            if ch == "{":
                out.append(self._sub("".join(buf)))
                buf = []
                depth += 1
                out.append(ch)
            elif ch == "}":
                depth -= 1
                out.append("".join(buf))
                buf = []
                out.append(ch)
            elif depth > 0:
                out.append(ch)
            else:
                buf.append(ch)
        out.append(self._sub("".join(buf)))
        return "".join(out)

    def _sub(self, chunk: str) -> str:
        return "".join(self.map.get(ch, ch) for ch in chunk)
