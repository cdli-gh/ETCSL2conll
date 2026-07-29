"""
Local resolution of CDLI texts from the full downloaded dump.

Everything is filtered locally: the entire catalogue and every inscription are
pulled once by ``download_all.py`` (see download.py for how and why), and nothing
here queries the API. No search endpoint, no per-artifact requests, no
server-side filters -- those are all either broken (``/artifacts/<id>`` -> 500),
capped (search stops at 10,000 records) or simply unnecessary once the dump is on
disk.

Two facts about CDLI ids that this module encodes:

* **Composites are catalogued as Q but stored as P.** The ATF for Q000343 is
  headed ``&P468903 = ... (Inanna's Descent) composite``. So the ATF index is
  keyed by P-number and Q-numbers are resolved to P via the catalogue
  (``Crosswalk.q2p``) before anything is looked up here.
* A CDLI numeric artifact id maps to its P-number by zero-padding to 6 digits.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

ATF_HEAD_RE = re.compile(r"^&([PQ]\d+)\s*=\s*(.*)$")


def pnum_of(rec: dict) -> str:
    """P-number of an API/catalogue record (its numeric artifact id)."""
    i = rec.get("id") or rec.get("artifact_id")
    try:
        return f"P{int(i):06d}"
    except (TypeError, ValueError):
        return ""


def composite_no_of(rec: dict) -> str:
    """The Q-number a record *is*, if it is itself a composite."""
    for c in rec.get("composites") or []:
        comp = c.get("composite") or {}
        if comp.get("id") == rec.get("id"):
            return c.get("composite_no") or ""
    return ""


def atf_of(rec: dict) -> str:
    return ((rec.get("inscription") or {}).get("atf")) or ""


def composite_targets(rec: dict) -> list[tuple[str, str]]:
    """(P-number, Q-label) of the composites an exemplar belongs to.

    The Q-number is only a label; ``composite.id`` is the artifact that actually
    has ATF, so that is what gets fetched.
    """
    out: list[tuple[str, str]] = []
    for c in rec.get("composites") or []:
        comp = c.get("composite") or {}
        cid = comp.get("id")
        if cid is None or cid == rec.get("id"):
            continue
        out.append((f"P{int(cid):06d}", c.get("composite_no") or comp.get("composite_no") or ""))
    return out


@dataclass
class ATFText:
    id: str
    designation: str
    text: str
    source: str        # "cache" | "local"


class LocalATFIndex:
    """Byte-offset index over one or more ATF dumps, keyed by P-number.

    Offsets rather than a dict of strings: the full dump is ~100 MB and only a
    few hundred composites are ever read from it.
    """

    def __init__(self, paths: list[Path]):
        self.paths = [Path(p) for p in paths if Path(p).exists()]
        self._index: dict[str, tuple[Path, int, int]] = {}
        self._built = False

    def build(self) -> "LocalATFIndex":
        for path in self.paths:
            starts: list[tuple[str, int]] = []
            with open(path, "rb") as fh:
                offset = 0
                for raw in fh:
                    if raw.startswith(b"&"):
                        m = ATF_HEAD_RE.match(raw.decode("utf-8", "replace").strip())
                        if m:
                            starts.append((m.group(1), offset))
                    offset += len(raw)
                end_of_file = offset
            for i, (tid, start) in enumerate(starts):
                stop = starts[i + 1][1] if i + 1 < len(starts) else end_of_file
                self._index.setdefault(tid, (path, start, stop))   # first dump wins
        self._built = True
        return self

    def get(self, text_id: str) -> ATFText | None:
        if not self._built:
            self.build()
        hit = self._index.get(text_id.upper())
        if not hit:
            return None
        path, start, stop = hit
        with open(path, "rb") as fh:
            fh.seek(start)
            blob = fh.read(stop - start).decode("utf-8", "replace")
        first = blob.splitlines()[0] if blob else ""
        m = ATF_HEAD_RE.match(first.strip())
        return ATFText(
            id=text_id.upper(),
            designation=(m.group(2).strip() if m else ""),
            text=blob,
            source="local",
        )

    def __contains__(self, text_id: str) -> bool:
        if not self._built:
            self.build()
        return text_id.upper() in self._index

    def __len__(self) -> int:
        if not self._built:
            self.build()
        return len(self._index)


class CDLIClient:
    """Resolves a text id to ATF from the cache, then the local dump."""

    def __init__(self, cache_dir: Path, local_exports: list[Path] | None = None):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.local = LocalATFIndex(local_exports or [])
        self.errors: dict[str, str] = {}

    def cache_atf(self, text_id: str, atf_text: str) -> Path:
        path = self.cache_dir / f"{text_id.upper()}.atf"
        path.write_text(atf_text, encoding="utf-8")
        return path

    def atf(self, text_id: str) -> ATFText | None:
        text_id = text_id.upper()

        cached = self.cache_dir / f"{text_id}.atf"
        if cached.exists():
            return ATFText(text_id, "", cached.read_text(encoding="utf-8"), "cache")

        hit = self.local.get(text_id)
        if hit is None:
            self.errors.setdefault(text_id, "not in the local ATF dump")
        return hit
