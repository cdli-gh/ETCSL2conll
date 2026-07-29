"""
ETCSL SGML entity resolution.

The ETCSL corpus files are SGML-flavoured: they use ~80 named entities that no
XML parser knows about (``&d;``, ``&jic;``, ``&c;`` ...). Feeding them to
ElementTree raises "undefined entity" before any content is seen, so entities
are resolved textually *before* the XML is parsed.

The mapping lives in ``data/entities.csv`` so new entities can be added without
touching code (same convention as the fishcount lexicon tables).
"""

from __future__ import annotations

import csv
import html
import re
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).parent / "data" / "entities.csv"

# Entities XML defines itself; these must survive into the parser untouched.
XML_BUILTIN = {"amp", "lt", "gt", "quot", "apos"}

ENTITY_RE = re.compile(r"&([A-Za-z][A-Za-z0-9._-]*);")


@dataclass(frozen=True)
class Entity:
    entity: str
    atf: str
    kind: str
    note: str = ""


def load_entities(path: Path | None = None) -> dict[str, Entity]:
    rows = {}
    with open(path or DATA, encoding="utf-8") as fh:
        for row in csv.DictReader(r for r in fh if not r.startswith("#")):
            if not row.get("entity"):
                continue
            rows[row["entity"]] = Entity(
                entity=row["entity"],
                atf=row.get("atf") or "",
                kind=row.get("kind") or "letter",
                note=row.get("note") or "",
            )
    return rows


class EntityResolver:
    """Resolves ``&xxx;`` to ATF text, tracking anything it does not know."""

    def __init__(self, table: dict[str, Entity] | None = None):
        self.table = table if table is not None else load_entities()
        self.unknown: dict[str, int] = {}

    def resolve(self, text: str, xml_safe: bool = False) -> str:
        """Replace entities in `text`.

        xml_safe=True is used on whole XML documents: builtin entities are left
        alone and any literal ``&`` produced by a mapping is escaped, so the
        result is still well-formed XML.
        """

        def sub(m: re.Match) -> str:
            name = m.group(1)
            if name in XML_BUILTIN:
                return m.group(0)
            ent = self.table.get(name)
            if ent is not None:
                return ent.atf.replace("&", "&amp;") if xml_safe else ent.atf
            # Latin-1 entities (&oacute;, &uuml;) appear in headers/bibliography
            # only. html.unescape resolves the whole HTML5 set.
            unescaped = html.unescape(m.group(0))
            if unescaped != m.group(0):
                return unescaped.replace("&", "&amp;") if xml_safe else unescaped
            self.unknown[name] = self.unknown.get(name, 0) + 1
            # Leave unknown entities visible but XML-safe rather than guessing.
            return "&amp;" + name + ";" if xml_safe else m.group(0)

        return ENTITY_RE.sub(sub, text)

    def markers(self) -> set[str]:
        return {e.entity for e in self.table.values() if e.kind == "marker"}
