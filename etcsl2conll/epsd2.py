"""
Link CDLI's literary composites to ePSD2's literary corpus.

ePSD2 publishes each composition under its Q-number, so the link is exact and
cannot drift: the key is the composite's own `composite_no`, the same value CDLI
already stores. (Contrast the ETCSL resource, whose key is a text number that was
mangled by zero-deletion -- see crosswalk.lossy_key.)

**Only Q-numbers ePSD2 actually publishes are linked.** The membership list is
ORACC's own JSON dump of the project, not an assumption that every literary Q is
there. A Q's page has three observable states:

    543 kB   in the catalogue, with an edition        (390 Q)
     15 kB   in the catalogue, no text yet            (232 Q)
    1.5 kB   not in the project at all  <- never linked

Both of the first two are real project pages, so both are linkable; `has_text`
records which is which so a reviewer can restrict to the 390 if preferred.

The resource itself must exist in CDLI before these rows can be uploaded:

    External Resource  electronic Pennsylvania Sumerian Dictionary, Literary Corpus
    Abbrev             ePSD2, Literary
    Project Url        http://oracc.museum.upenn.edu/epsd2/literary
    Base Url           https://oracc.museum.upenn.edu/epsd2/literary/
    Base Uri           (empty)

Abbrev and base_url follow ePSD2 (CDLI id 247), its parent, rather than the wider
ORACC family -- the same way RIBo's sub-corpora follow RIBo.
"""

from __future__ import annotations

import csv
import shutil
import subprocess
import json
import re
import urllib.request
import zipfile
from pathlib import Path

# The abbrev, which is what the catalogue CSV's external_resources column holds.
RESOURCE = "ePSD2, Literary"
DUMP_URL = "http://oracc.museum.upenn.edu/json/epsd2-literary.zip"
CATALOGUE = "epsd2/literary/catalogue.json"

Q_RE = re.compile(r"^Q\d{6}[a-z]?$")


def fetch_membership(cache: Path, url: str = DUMP_URL) -> tuple[set[str], set[str]]:
    """(Q's catalogued in epsd2/literary, Q's that also have an edition).

    Straight from ORACC's project dump, so the link is asserted only where ePSD2
    says the text is.
    """
    cache = Path(cache)
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(url, timeout=180) as r:
                cache.write_bytes(r.read())
        except urllib.error.URLError:
            # ORACC redirects to https and this Python may have no CA bundle
            # (Homebrew installs none by default). curl uses the system trust
            # store, so fall back to it rather than disabling verification.
            if not shutil.which("curl"):
                raise
            subprocess.run(
                ["curl", "-sSL", "--max-time", "180", url, "-o", str(cache)],
                check=True,
            )
    with zipfile.ZipFile(cache) as z:
        members = json.loads(z.read(CATALOGUE))
        members = members.get("members", members)
        with_text = {
            n.split("/")[-1].removesuffix(".json")
            for n in z.namelist() if "/corpusjson/" in n
        }
    qs = {k for k in members if Q_RE.match(k)}
    return qs, qs & with_text


def append_resource(names: str, keys: str, resource: str, key: str) -> tuple[str, str]:
    """Append one resource/key pair, keeping the parallel lists aligned.

    Existing links are preserved verbatim: these are `;`-joined parallel lists and
    an update that dropped or reordered them would silently destroy the other
    projects' links.
    """
    ns = [x.strip() for x in (names or "").split(";") if x.strip()]
    ks = [x.strip() for x in (keys or "").split(";")]
    ks = ks[: len(ns)] + [""] * (len(ns) - len(ks))     # tolerate ragged input
    ns.append(resource)
    ks.append(key)
    return "; ".join(ns), "; ".join(ks)


COMPOSITE_MARKER = "composite text"

# ETCSL's two resources, keyed by the same ETCSL text id.
ETCSL_TRANSLIT = "ETCSL transliterations"
ETCSL_TRANSLAT = "ETCSL translations"


def etcsl_slots(names: list[str]) -> list[int]:
    return [i for i, n in enumerate(names) if n in (ETCSL_TRANSLIT, ETCSL_TRANSLAT)]


def add_etcsl(
    names: str,
    keys: str,
    etcsl_id: str,
    has_translation: bool,
) -> tuple[str, str, str]:
    """Ensure the record carries the ETCSL link, with the true id.

    Two jobs, because CDLI's composites are wrong in two different ways:

    * **missing** -- CDLI hangs the ETCSL link on the *exemplars*, so the
      composition itself usually has none (288 of the 445 literary composites are
      ETCSL texts with no ETCSL link). Append it.
    * **mis-keyed** -- where the link does exist, its key had every "0" deleted
      (`4.80.02` -> `4.8.2`), which resolves to an empty ETCSL page. Correct it.

    The translations link is only added when ETCSL actually has a translation:
    394 texts are transliterated but only 381 translated.

    Returns (names, keys, what_changed).
    """
    ns = [x.strip() for x in (names or "").split(";") if x.strip()]
    ks = [x.strip() for x in (keys or "").split(";")]
    ks = ks[: len(ns)] + [""] * (len(ns) - len(ks))

    slots = etcsl_slots(ns)
    if slots:
        before = [ks[i] for i in slots]
        for i in slots:
            ks[i] = etcsl_id
        changed = "etcsl_key_fixed" if before != [ks[i] for i in slots] else ""
    else:
        ns.append(ETCSL_TRANSLIT)
        ks.append(etcsl_id)
        if has_translation:
            ns.append(ETCSL_TRANSLAT)
            ks.append(etcsl_id)
        changed = "etcsl_link_added"
    return "; ".join(ns), "; ".join(ks), changed


def is_composite(row: dict) -> bool:
    """Is this row actually a composite, or just an artifact carrying a Q?

    `composite_no` alone is not enough: CDLI has exemplars with a composite_no
    set (P280313 and P603201 are both designated "CDLI Literary 000334, ex. NNN"
    yet carry Q000334, which the real composite P469516 also has). Linking those
    would put a composition-level link on a tablet. Real composites say so in
    artifact_comments -- 445 of the 447 Q-carrying rows agree across designation,
    artifact_comments and artifact_type_comments; the 2 that disagree are the
    mis-catalogued exemplars.
    """
    return (row.get("artifact_comments") or "").strip().lower() == COMPOSITE_MARKER


def literary_links(
    catalogue: Path,
    published: set[str],
    with_text: set[str],
    q_to_etcsl: dict[str, str] | None = None,
    translated: set[str] | None = None,
    resource: str = RESOURCE,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """(update rows, skipped rows) for the composites ePSD2 publishes.

    One row per composite carrying every external-resource change it needs: the
    ePSD2 link, plus the ETCSL link where that is missing or mis-keyed. They are
    in one file on purpose -- `external_resources` is a single parallel-list
    field, so two uploads writing it would each undo the other's work.
    """
    q_to_etcsl = q_to_etcsl or {}
    translated = translated or set()
    out: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    with open(catalogue, encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.DictReader(fh):
            q = (row.get("composite_no") or "").strip()
            if q not in published:
                continue
            if not is_composite(row):
                skipped.append({
                    "artifact_id": (row.get("artifact_id") or "").strip(),
                    "composite_no": q,
                    "designation": (row.get("designation") or "").strip(),
                    "problem": "carries a composite_no but is not a composite "
                               "(no 'composite text' in artifact_comments)",
                })
                continue

            names = row.get("external_resources") or ""
            keys = row.get("external_resources_key") or ""
            changes: list[str] = []

            etcsl_id = q_to_etcsl.get(q)
            if etcsl_id:
                names, keys, ch = add_etcsl(names, keys, etcsl_id, etcsl_id in translated)
                if ch:
                    changes.append(ch)

            if resource not in [x.strip() for x in names.split(";")]:
                names, keys = append_resource(names, keys, resource, q)
                changes.append("epsd2_added")

            if not changes:
                continue                                 # nothing to do; idempotent
            out.append({
                "artifact_id": (row.get("artifact_id") or "").strip(),
                "external_resources": names,
                "external_resources_key": keys,
                "_designation": (row.get("designation") or "").strip(),
                "_composite_no": q,
                "_etcsl_id": etcsl_id or "",
                "_has_text": "yes" if q in with_text else "catalogue only",
                "_changed": ",".join(changes),
            })
    return out, skipped


def shared_qs(rows: list[dict[str, str]]) -> dict[str, list[tuple[str, str]]]:
    """Q-numbers claimed by more than one composite -- a CDLI data question.

    e.g. Q000404 is on both "CDLI Literary 000404 (Shulgi L)" and
    "CDLI Literary 000405 (Shulgi M)", whose designation says 405.
    """
    by_q: dict[str, list[tuple[str, str]]] = {}
    for r in rows:
        by_q.setdefault(r["_composite_no"], []).append((r["artifact_id"], r["_designation"]))
    return {q: v for q, v in by_q.items() if len(v) > 1}
