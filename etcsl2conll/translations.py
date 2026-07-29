"""
Parser for ETCSL prose translations (t.*.xml) and their two uses downstream:

* ``#tr.en:`` lines injected into ATF (composite ATF from CDLI or rendered
  from ETCSL);
* sentence segmentation of the ETCSL-side CDLI-CoNLL, since the translation
  paragraphs (``n="1-4"``) are the only sentence-like units ETCSL has.

Translations are prose per paragraph, each spanning a *range* of
transliteration lines:

    <p id="t111.p1" n="1-4" corresp="c111.1">Pure are the cities ...</p>

so a translation attaches to the first line of its range, with the range noted
when it covers more than one line. 381 of the 394 transliterated texts have a
translation.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .entities import EntityResolver

# In prose, the illegible-material entity renders as an ellipsis (as on the
# ETCSL website), not as the ATF letter `x` used in transliteration forms.
ELLIPSIS = "…"

# Elements whose text is editorial apparatus, not translation prose.
SKIP_TAGS = {"note", "addSpan", "anchor", "linkGrp", "link"}

ATF_LINE_RE = re.compile(r"^(\S+)\.\s")


@dataclass
class Paragraph:
    id: str
    n: str = ""           # line range as ETCSL states it: "1", "1-4", "49A-49P"
    corresp: str = ""     # id of the first transliteration line, e.g. "c111.1"
    text: str = ""

    @property
    def start(self) -> str:
        return self.n.split("-", 1)[0].strip()

    @property
    def end(self) -> str:
        return self.n.split("-", 1)[-1].strip()

    @property
    def is_range(self) -> bool:
        return self.start != self.end


@dataclass
class Translation:
    etcsl_id: str                       # "t.1.1.1"
    title: str = ""
    paragraphs: list[Paragraph] = field(default_factory=list)

    @property
    def composite_id(self) -> str:
        """The matching transliteration id: t.1.1.1 -> c.1.1.1."""
        return "c" + self.etcsl_id[1:] if self.etcsl_id.startswith("t") else self.etcsl_id

    def by_start(self) -> dict[str, Paragraph]:
        out: dict[str, Paragraph] = {}
        for p in self.paragraphs:
            if p.start and p.start not in out:
                out[p.start] = p
        return out


def _render(el: ET.Element) -> str:
    """Prose text of an element, skipping apparatus and flattening markup."""
    parts: list[str] = []

    def walk(e: ET.Element) -> None:
        if e.tag in SKIP_TAGS:
            if e.tail:
                parts.append(e.tail)
            return
        if e.tag == "gap":
            parts.append(f"({e.get('extent') or 'gap'})")
        if e.text:
            parts.append(e.text)
        for child in e:
            walk(child)
        if e.tail:
            parts.append(e.tail)

    if el.text:
        parts.append(el.text)
    for child in el:
        walk(child)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


class TranslationParser:
    def __init__(self, resolver: EntityResolver | None = None):
        self.resolver = resolver or EntityResolver()

    def parse(self, path: Path) -> Translation:
        raw = Path(path).read_text(encoding="cp1252", errors="replace")
        raw = raw.replace("&X;", ELLIPSIS)
        resolved = self.resolver.resolve(raw, xml_safe=True)
        root = ET.fromstring(resolved)

        etcsl_id = root.get("id") or Path(path).stem
        title_el = root.find(".//titleStmt/title")
        title = "".join(title_el.itertext()).strip() if title_el is not None else ""

        tr = Translation(etcsl_id=etcsl_id, title=title)
        body = root.find(".//text/body")
        if body is None:
            return tr
        for p in body.iter("p"):
            text = _render(p)
            if not text:
                continue
            tr.paragraphs.append(
                Paragraph(
                    id=p.get("id") or "",
                    n=(p.get("n") or "").strip(),
                    corresp=(p.get("corresp") or "").strip(),
                    text=text,
                )
            )
        return tr


def find_translations(root: Path) -> list[Path]:
    root = Path(root)
    if root.is_file():
        return [root]
    return sorted(p for p in root.glob("t.*.xml") if p.is_file())


def tr_line(par: Paragraph) -> str:
    """The ATF translation line for a paragraph."""
    if par.is_range:
        return f"#tr.en: ({par.n}) {par.text}"
    return f"#tr.en: {par.text}"


def inject_atf(atf_text: str, translation: Translation) -> tuple[str, list[Paragraph]]:
    """Insert ``#tr.en:`` after the first line of each paragraph's range.

    Matches on the ATF line label (``49A. ...``) against the paragraph's start
    line number. Returns the new ATF and the paragraphs whose start line was
    not found in the ATF. Paragraph-level fallback; prefer
    ``inject_atf_segments`` with sentence segmentation.
    """
    by_start = translation.by_start()
    used: set[str] = set()
    out: list[str] = []
    for line in atf_text.splitlines():
        out.append(line)
        m = ATF_LINE_RE.match(line.strip())
        if not m:
            continue
        par = by_start.get(m.group(1))
        if par is not None and par.start not in used:
            used.add(par.start)
            out.append(tr_line(par))
    unmatched = [p for p in translation.paragraphs if p.start and p.start not in used]
    return "\n".join(out) + "\n", unmatched


ETCSL_LINE_RE = re.compile(r"ETCSLLine=([^|\s]+)")


def merged_line_map(path) -> dict[str, str]:
    """ETCSL line id -> CDLI ATF line label, read off a merged CoNLL file.

    Each merged row pairs a CDLI token id (``a.12.3``: surface.line.word) with
    the ETCSL MISC carrying ``ETCSLLine=c111.12``, so the file *is* the line
    correspondence, including where the two editions number lines differently.
    """
    out: dict[str, str] = {}
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        cells = raw.split("\t")
        if len(cells) <= 12 or "*RETOK*" in cells[1]:
            continue
        m = ETCSL_LINE_RE.search(cells[12])
        parts = cells[0].split(".")
        if m and len(parts) >= 2:
            out.setdefault(m.group(1), parts[-2])
    return out


def inject_atf_segments(
    atf_text: str, segments: list, line_map: dict[str, str] | None = None
) -> tuple[str, list]:
    """Insert one ``#tr.en:`` per sentence segment after its first line.

    Matches each segment's start line label against the ATF; `line_map`
    (ETCSL line id -> ATF label, see `merged_line_map`) re-anchors segments
    whose ETCSL numbering does not appear in the ATF. Returns the new ATF and
    the segments left unplaced.
    """
    # a translation that cannot be attributed to a single line is not
    # placed at all (no range notation)
    single = [s for s in segments if len(s.lines) == 1]
    by_start: dict[str, object] = {}
    for s in single:
        key = (line_map or {}).get(s.lines[0].id) or s.start_label
        s._key = key
        by_start.setdefault(key, s)
    used: set[str] = set()
    out: list[str] = []
    pending: str | None = None
    for line in atf_text.splitlines():
        # a >>Q witness-link line belongs directly after its text line;
        # the translation goes after the links
        if pending is not None and not line.strip().startswith(">>"):
            out.append(pending)
            pending = None
        out.append(line)
        m = ATF_LINE_RE.match(line.strip())
        if not m:
            continue
        seg = by_start.get(m.group(1))
        if seg is not None and seg._key not in used:
            used.add(seg._key)
            pending = f"#tr.en: {seg.text}"
    if pending is not None:
        out.append(pending)
    unmatched = [s for s in single if s._key not in used]
    return "\n".join(out) + "\n", unmatched
