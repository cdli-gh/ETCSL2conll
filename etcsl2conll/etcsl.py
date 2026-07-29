"""
Parser for ETCSL composite transliterations (TEI-ish SGML/XML).

Each ``<w>`` in the lemmatised ETCSL carries the annotation we want:

    <w form="&d;en-ki" lemma="en-ki" pos="N" type="DN" label="Enki" det="&d;">

which becomes a CDLI-CoNLL row:

    1.2   {d}en-ki   en-ki[Enki]   DN   _   _   ETCSLLine=c111.1|...

Two conventions differ from CDLI and are normalised here (see data/entities.csv):
ETCSL writes s^ as ``&c;`` where CDLI writes ``sz``, and j~ as ``&g;`` where CDLI
writes ``g``.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .conll import Document, Token
from .morph import BoundMapper
from .lemmas import LemmaMapper
from .entities import EntityResolver
from .translit import Transliterator

# ETCSL overloads @type: it carries name classes (DN, SN, RN...) but also
# form notes (RR, emesal, personal, cardinal). Only name classes become XPOSTAG.
NAME_TYPE_RE = re.compile(r"^[A-Z]{2}$")

# Determinative-implied name classes: a word written with the divine
# determinative is a divine name even when ETCSL assigned no @type.
DET_NAME_CLASS = {"{d}": "DN"}

# ETCSL placeholders for illegible material. Two spellings reach us: the literal
# attribute form="X" lemma="X" (9033x) / "Xbr" (535x), and the resolved &X;
# entity, which entities.csv maps to lowercase "x". Both are matched
# case-insensitively -- neither is a real lemma, so SEGM stays empty and XPOSTAG
# becomes X rather than a spurious "x[x]".
BROKEN_LEMMAS = {"x", "xbr"}

# ETCSL labels that state ignorance rather than gloss; never guide words
NON_GLOSSES = {"meaning unknown", "unclear", "unknown"}

# &C; resolves to SZ; in a title-case name (SZulgi) the digraph must read Sz,
# while all-caps sign-name glosses (SZA.GAN) keep SZ.
SZ_TITLE_RE = re.compile(r"SZ(?=[a-z])")


def _fix_label(label: str) -> str:
    return SZ_TITLE_RE.sub("Sz", label)


def is_broken_token(value: str) -> bool:
    return value.strip().lower() in BROKEN_LEMMAS


@dataclass
class Word:
    form: str                 # CDLI-spelled (jectug2 -> gesztug2)
    lemma: str = ""           # CDLI-spelled
    pos: str = ""
    label: str = ""
    type: str = ""
    det: str = ""
    emesal: str = ""
    form_type: str = ""
    bound: str = ""
    etcsl_form: str = ""      # form as ETCSL spelled it, kept for traceability
    damaged: tuple = ()       # per hyphen-component damage flags (TEI <damage/>)

    @property
    def atf_form(self) -> str:
        """FORM with ATF damage notation: damaged components get #."""
        if not any(self.damaged):
            return self.form
        comps = self.form.split("-")
        flags = list(self.damaged) + [False] * (len(comps) - len(self.damaged))
        return "-".join(c + "#" if d and c else c for c, d in zip(comps, flags))

    @property
    def is_broken(self) -> bool:
        return is_broken_token(self.lemma)

    @property
    def xpostag(self) -> str:
        # damaged tokens follow the DB/MTAAC convention: XPOSTAG _, SEGM _[_]
        if self.is_broken:
            return "_"
        if self.type and NAME_TYPE_RE.match(self.type) and self.type.endswith("N"):
            return self.type
        det_cls = DET_NAME_CLASS.get(self.det) or (
            DET_NAME_CLASS.get("{d}") if self.form.startswith("{d}") else None)
        if det_cls:
            return det_cls
        return self.pos or "_"

    @property
    def segm(self) -> str:
        """CDLI-CoNLL SEGM, approximated as lemma[label] (gold: udunita[ram])."""
        if self.is_broken or not self.lemma:
            return "_[_]"
        if not self.label or "?" in self.label or \
                self.label.strip().lower() in NON_GLOSSES:
            return f"{self.lemma}[_]" if self.label else self.lemma
        return f"{self.lemma}[{self.label.replace(' ', '_')}]"


@dataclass
class Line:
    n: str
    id: str
    corresp: str = ""
    words: list[Word] = field(default_factory=list)


@dataclass
class Composite:
    """One ETCSL composite text, e.g. c.1.1.1."""

    etcsl_id: str          # "c.1.1.1" (file/TEI id)
    title: str = ""
    lines: list[Line] = field(default_factory=list)
    # <gap extent="3 lines missing"/> markers: {index into lines: extent};
    # the gap precedes lines[index] (or ends the text at len(lines))
    gaps: dict[int, str] = field(default_factory=dict)

    @property
    def etcsl_key(self) -> str:
        """The key CDLI stores in external_resources_key.

        CDLI's base_url ends in ``...&text=c.`` and the stored keys look like
        ``1.1.1``, so the leading ``c.`` is stripped.
        """
        return self.etcsl_id[2:] if self.etcsl_id.startswith("c.") else self.etcsl_id

    def to_conll(
        self, text_id: str | None = None, surface: str = "", segments=None
    ) -> Document:
        """`segments` (sentences.Segment list) adds sentence breaks: each
        segment's first line opens a `# sent_id` comment block."""
        doc = Document(text_id=text_id or self.etcsl_id)
        doc.comments.append(f"# etcsl_id={self.etcsl_id}")
        if self.title:
            doc.comments.append(f"# title={self.title}")
        starts = {s.lines[0].id: s for s in segments} if segments else {}
        mapper = BoundMapper()
        lemmas = LemmaMapper()
        for line in self.lines:
            seg = starts.get(line.id)
            if seg is not None:
                doc.breaks[len(doc.tokens)] = [
                    f"# sent_id={seg.sid}",
                    f"# sent_lines={seg.n}",
                ]
            for i, w in enumerate(line.words, start=1):
                parts = [p for p in (surface, line.n, str(i)) if p]
                misc = [f"ETCSLLine={line.id}"]
                if w.etcsl_form:
                    misc.append(f"ETCSLForm={w.etcsl_form}")
                if w.det:
                    misc.append(f"Det={w.det}")
                if w.emesal:
                    misc.append(f"Emesal={w.emesal}")
                xpostag = w.xpostag
                segm = w.segm
                hit = lemmas.lookup(w.lemma, w.label, w.xpostag) if not w.is_broken else None
                if hit is not None:
                    segm, epsd2 = hit
                    misc.append(f"ePSD2={epsd2}")
                if any(w.damaged):
                    misc.append("Damaged=" + ",".join(
                        c for c, d in zip(w.form.split("-"), w.damaged) if d))
                if w.bound:
                    # morphology stays in MISC until the full analysis layer
                    misc.append(f"Bound={w.bound}")
                    labels = mapper.labels(w.bound)
                    if labels:
                        misc.append(f"Morph={'.'.join(labels)}")
                if w.form_type:
                    misc.append(f"FormType={w.form_type}")
                if w.type and w.xpostag != w.type:
                    misc.append(f"ETCSLType={w.type}")
                doc.tokens.append(
                    Token(
                        id=".".join(parts),
                        form=w.form,
                        segm=segm,
                        xpostag=xpostag,
                        misc="|".join(misc) or "_",
                    )
                )
        return doc


def _clean_form(form: str) -> str:
    """Strip ETCSL editorial marks that CDLI-CoNLL FORM does not carry.

    The CDLI converter strips # [ ] < > ! ? _ from FORM; matching that keeps the
    two sides alignable on the FORM column.

    ETCSL's illegible-sign placeholder X is also lowercased to CDLI's `x`, per
    hyphen-separated component, so `X-bi` -> `x-bi`. Uppercase sign names that
    are genuine ATF (KA, AN, NE...) are left untouched.
    """
    for ch in "#[]<>!?_":
        form = form.replace(ch, "")
    form = "-".join("x" if is_broken_token(c) else c for c in form.split("-"))
    return form.strip()


class ETCSLParser:
    def __init__(
        self,
        resolver: EntityResolver | None = None,
        transliterator: Transliterator | None = None,
    ):
        self.resolver = resolver or EntityResolver()
        self.translit = transliterator or Transliterator()

    def parse(self, path: Path) -> Composite:
        # ETCSL ships "XML ASCII Windows pc format"; cp1252 is the safe read.
        raw = Path(path).read_text(encoding="cp1252", errors="replace")
        resolved = self.resolver.resolve(raw, xml_safe=True)
        root = ET.fromstring(resolved)

        etcsl_id = root.get("id") or Path(path).stem
        title_el = root.find(".//titleStmt/title")
        title = "".join(title_el.itertext()).strip() if title_el is not None else ""

        comp = Composite(etcsl_id=etcsl_id, title=title)
        body = root.find(".//text/body")
        if body is None:
            return comp

        damaged = [False]   # <damage/> spans cross word and line boundaries
        for l in body.iter("gap"):
            pass
        for node in body.iter():
            if node.tag == "gap" and node.get("extent"):
                comp.gaps[len(comp.lines)] = node.get("extent")
                continue
            if node.tag != "l":
                continue
            l = node
            line = Line(n=l.get("n") or "", id=l.get("id") or "", corresp=l.get("corresp") or "")
            for w in l.iter("w"):
                raw = _clean_form(w.get("form") or "".join(w.itertext()))
                if not raw:
                    continue
                dmg = _damage_flags(w, damaged)
                form = self.translit.normalize_form(self.translit.to_cdli(raw))
                line.words.append(
                    Word(
                        form=form,
                        etcsl_form=raw if raw != form else "",
                        lemma=self.translit.to_cdli((w.get("lemma") or "").strip()),
                        pos=(w.get("pos") or "").strip(),
                        label=_fix_label((w.get("label") or "").strip()),
                        type=(w.get("type") or "").strip(),
                        det=(w.get("det") or "").strip(),
                        emesal=self.translit.to_cdli((w.get("emesal") or "").strip()),
                        form_type=(w.get("form-type") or "").strip(),
                        bound=(w.get("bound") or "").strip(),
                        damaged=dmg,
                    )
                )
            if line.words:
                comp.lines.append(line)
        return comp


def _damage_flags(w, state: list) -> tuple:
    """Per-component damage flags for one <w>, walking its mixed content.

    <damage/>/<damageEnd/> toggle a span that can start and end mid-word and
    run across words and lines; `state` carries the flag between calls.
    """
    flags: list[bool] = []
    cur = state[0]
    seen_any = cur

    def eat(text: str, cur: bool) -> None:
        nonlocal flags
        for i, part in enumerate(text.split("-")):
            if i > 0 or not flags:
                flags.append(False)
            if part.strip() and cur:
                flags[-1] = True

    if w.text:
        eat(w.text, cur)
    for child in w:
        if child.tag == "damage":
            cur = True
            seen_any = True
        elif child.tag == "damageEnd":
            cur = False
        if child.tail:
            eat(child.tail, cur)
    state[0] = cur
    if not seen_any:
        return ()
    if cur and not flags:
        flags = [True]
    return tuple(flags)


def find_transliterations(root: Path) -> list[Path]:
    root = Path(root)
    if root.is_file():
        return [root]
    return sorted(p for p in root.glob("c.*.xml") if p.is_file())
