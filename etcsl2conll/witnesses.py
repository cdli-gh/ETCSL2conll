"""
Link ETCSL witnesses to the composite they attest.

CDLI hangs the ETCSL link on the exemplars (4,493 of them) but leaves many with
no composite: 239 say the placeholder "needed", 81 are empty. The exemplar's
ETCSL key already names the composition, and UCSL states which Q that is, so the
link can be reconstructed:

    witness external_resources_key = "1.4.1"   (ETCSL number, possibly zero-mangled)
        -> UCSL: c.1.4.1 is Q000343
        -> add Q000343 to the witness's `composites`

Only the `composites` field is written, and the Q is **appended** -- a witness can
attest several compositions (218 already list more than one), so replacing would
destroy existing links.

Keys that resolve to no single composition are refused, not guessed. The bulk of
those are ETCSL's "*.99" catch-alls (7.99 x178 etc.): section numbers ETCSL never
published, which CDLI itself flags as `composites = "needed"`, designation "CDLI
Literary needed, ex. nn ?".
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path

ETCSL_TRANSLIT = "ETCSL transliterations"
COMPOSITE_MARKER = "composite text"
Q_RE = re.compile(r"^Q\d{6}[a-z]?$")
# ETCSL's "unidentified" catch-all: section.99, e.g. 7.99, 6.2.99, 2.4.2.99.
CATCHALL_RE = re.compile(r"(^|\.)99$")


def load_ucsl_map(tsv: Path) -> dict[str, list[str]]:
    """ETCSL number -> [Q...] from UCSL's catalogue (527 rows, incl. unpublished).

    A list because in principle a number could map to several Q; in practice the
    527 are 1:1, and any many-to-one is treated as unresolvable by the caller.
    """
    num2q: dict[str, list[str]] = defaultdict(list)
    with open(tsv, encoding="utf-8", errors="replace") as fh:
        for row in csv.reader(fh, delimiter="\t"):
            if len(row) >= 5 and Q_RE.match(row[0]):
                m = re.match(r"^([\d][\d.]*[a-z]?)\b", row[4].strip())
                if m:
                    num2q[m.group(1)].append(row[0])
    return dict(num2q)


class ETCSLResolver:
    """ETCSL key (as CDLI stores it) -> the one Q it names, or None.

    Handles CDLI's zero-deletion: its key is the ETCSL number with every "0"
    removed (4.80.02 -> 4.8.2), so the reverse is tried when the key is not
    already a real number -- but only when exactly one number collapses to it.
    """

    def __init__(self, num2q: dict[str, list[str]]):
        self.num2q = num2q
        self.by_lossy: dict[str, set[str]] = defaultdict(set)
        for n in num2q:
            self.by_lossy[n.replace("0", "")].add(n)

    def resolve(self, key: str) -> tuple[str | None, str]:
        key = key.strip()
        if CATCHALL_RE.search(key):
            return None, "catch-all (unidentified)"
        qs = self.num2q.get(key)
        if qs:
            return (qs[0], "exact") if len(qs) == 1 else (None, "ambiguous")
        cands = self.by_lossy.get(key, set())
        if len(cands) == 1:
            qs = self.num2q[next(iter(cands))]
            return (qs[0], "lossy") if len(qs) == 1 else (None, "ambiguous")
        return None, ("ambiguous" if cands else "unknown ETCSL number")


def is_witness(row: dict) -> bool:
    return (row.get("artifact_comments") or "").strip().lower() != COMPOSITE_MARKER


def append_composite(existing: str, q: str) -> str:
    qs = [x.strip() for x in (existing or "").split(";")
          if x.strip() and x.strip() != "needed"]
    if q not in qs:
        qs.append(q)
    return "; ".join(qs)


def witness_links(catalogue: Path, resolver: ETCSLResolver) -> tuple[list[dict], list[dict]]:
    """(update rows, unresolved rows) for ETCSL witnesses lacking a composite.

    Update rows carry only artifact_id + composites, ready to upload.
    """
    updates: list[dict] = []
    unresolved: list[dict] = []
    with open(catalogue, encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.DictReader(fh):
            names = [x.strip() for x in (row.get("external_resources") or "").split(";")]
            keys = [x.strip() for x in (row.get("external_resources_key") or "").split(";")]
            if ETCSL_TRANSLIT not in names or len(names) != len(keys):
                continue
            if not is_witness(row):
                continue
            have = [x.strip() for x in (row.get("composites") or "").split(";")
                    if x.strip().startswith("Q")]
            if have:
                continue                                 # already linked to a composite

            key = keys[names.index(ETCSL_TRANSLIT)]
            q, how = resolver.resolve(key)
            aid = (row.get("artifact_id") or "").strip()
            desig = (row.get("designation") or "").strip()
            if not q:
                unresolved.append({
                    "artifact_id": aid, "etcsl_key": key,
                    "designation": desig, "reason": how,
                })
                continue
            updates.append({
                "artifact_id": aid,
                "composites": append_composite(row.get("composites") or "", q),
                "_etcsl_key": key,
                "_composite": q,
                "_match": how,
                "_designation": desig,
            })
    return updates, unresolved
