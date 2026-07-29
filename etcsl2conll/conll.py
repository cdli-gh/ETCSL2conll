"""
CDLI-CoNLL reading and writing.

Format confirmed against cdli-gh/atf2conll-convertor (which emits it) and
cdli-gh/mtaac_gold_corpus (hand-annotated gold files), e.g.:

    #new_text=P100723
    # ID	FORM	SEGM	XPOSTAG	HEAD	DEPREL	MISC
    o.1.1	1(disz)	1(disz)[one]	NU	_	_	_
    o.1.2	udu-nita2	udunita[ram][-o]	N.ABS	_	_	_

CDLI-CoNLL is not an official standard; it is CDLI's in-house data-entry format
that is later converted to CoNLL-U.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

COLUMNS = ["ID", "FORM", "SEGM", "XPOSTAG", "HEAD", "DEPREL", "MISC"]
HEADER = "# " + "\t".join(COLUMNS)
EMPTY = "_"


@dataclass
class Token:
    id: str
    form: str
    segm: str = EMPTY
    xpostag: str = EMPTY
    head: str = EMPTY
    deprel: str = EMPTY
    misc: str = EMPTY

    def to_row(self) -> str:
        cells = [self.id, self.form, self.segm, self.xpostag, self.head, self.deprel, self.misc]
        return "\t".join(c if c not in ("", None) else EMPTY for c in cells)

    @classmethod
    def from_row(cls, row: str) -> "Token":
        cells = row.rstrip("\n").split("\t")
        cells += [EMPTY] * (len(COLUMNS) - len(cells))
        return cls(*cells[: len(COLUMNS)])


@dataclass
class Document:
    """One CDLI-CoNLL text."""

    text_id: str
    tokens: list[Token] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)
    # comment lines emitted before the token at this index (sentence breaks)
    breaks: dict[int, list[str]] = field(default_factory=dict)

    def to_text(self) -> str:
        out = [f"#new_text={self.text_id}"]
        out.extend(c if c.startswith("#") else f"# {c}" for c in self.comments)
        out.append(HEADER)
        for i, t in enumerate(self.tokens):
            for c in self.breaks.get(i, []):
                out.append(c if c.startswith("#") else f"# {c}")
            out.append(t.to_row())
        return "\n".join(out) + "\n"

    def write(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_text(), encoding="utf-8")
        return path

    def check_unique_ids(self) -> list[str]:
        seen, dupes = set(), []
        for t in self.tokens:
            if t.id in seen:
                dupes.append(t.id)
            seen.add(t.id)
        return dupes


def read(path: Path) -> Document:
    text_id = Path(path).stem
    doc = Document(text_id=text_id)
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("#new_text="):
            doc.text_id = line.split("=", 1)[1].strip()
        elif line.startswith("#"):
            if not line.lstrip("# ").startswith("ID\t"):
                doc.comments.append(line)
        elif line.strip():
            doc.tokens.append(Token.from_row(line))
    return doc
