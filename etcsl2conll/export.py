"""
Final, directly importable CDLI-CoNLL.

Collapses a CoNLLAlign merged file (CDLI's 7 columns + ETCSL's 6) back to the
standard 7-column CDLI-CoNLL, named and headed by the composite's P-number:

    #new_text=P469670
    # ID  FORM  SEGM  XPOSTAG  HEAD  DEPREL  MISC
    a.1.1  u4  ud[day(light)]  N  _  _  ETCSLLine=c1814.1.1

ID and FORM are CDLI's own (verified against CDLI ATF by the merge); SEGM,
XPOSTAG and MISC carry the ETCSL annotation. ``*RETOK*`` rows are ETCSL tokens
with no CDLI counterpart, so they cannot be imported and are dropped (counted).
``# sent_id`` blocks pass through; strip_comments=True removes them.
"""

from __future__ import annotations

import re
from pathlib import Path

from .conll import Document, Token

CDLI_ID, CDLI_FORM = 0, 1
E_SEGM, E_XPOS, E_MISC = 8, 9, 12


def merged_to_cdli_conll(
    merged: Path, p_number: str, out_dir: Path, strip_comments: bool = False
) -> tuple[Path, int]:
    """Write <out_dir>/<p_number>.conll; returns (path, dropped RETOK count)."""
    doc = Document(text_id=p_number)
    dropped = 0
    pending: list[str] = []
    for raw in Path(merged).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if not strip_comments and line.lstrip("# ").startswith("sent_"):
                pending.append(line.split("\t")[0].strip())
            continue
        cells = raw.split("\t")
        if len(cells) <= E_MISC or "*RETOK*" in cells[CDLI_FORM]:
            dropped += 1
            continue
        if pending:
            doc.breaks[len(doc.tokens)] = pending
            pending = []
        # CoNLLAlign writes "?" into cells it could not fill; normalise to _
        def cell(i: int) -> str:
            v = cells[i].strip()
            return "_" if v in ("", "?") else v

        doc.tokens.append(
            Token(
                id=cells[CDLI_ID],
                form=cells[CDLI_FORM],
                segm=cell(E_SEGM),
                xpostag=cell(E_XPOS),
                misc=cell(E_MISC),
            )
        )
    return doc.write(Path(out_dir) / f"{p_number}.conll"), dropped


GUDEA_REF_RE = re.compile(r"^([AB])(\d+)\.(\d+)$")


def gudea_refs(path: Path) -> dict[str, str]:
    """ETCSL line id -> cylinder reference (c217.815 -> 'B1.1'), from the TEI
    per-line notes of c.2.1.7."""
    raw = Path(path).read_text(encoding="cp1252", errors="replace")
    return dict(re.findall(
        r'<note id="[^"]+" lang="eng" target="(c217\.[0-9A-Za-z]+)">([AB]\d+\.\d+)</note>',
        raw))


def split_gudea(comp, refs: dict[str, str], segments=None):
    """Split ETCSL c.2.1.7 into Cylinder A and B: (name, lines, ref_of_line_id).

    ETCSL numbers the two Gudea cylinders continuously (1..1363) while CDLI
    holds them as separate artifacts. Lines missing a note continue the
    previous reference. Returns [("A", lines), ("B", lines)] plus the completed
    per-line reference map.
    """
    out = {"A": [], "B": []}
    full: dict[str, str] = {}
    cyl, col, ln = "A", 1, 0
    for line in comp.lines:
        m = GUDEA_REF_RE.match(refs.get(line.id, ""))
        if m:
            cyl, col, ln = m.group(1), int(m.group(2)), int(m.group(3))
        else:
            ln += 1
        full[line.id] = f"{cyl}{col}.{ln}"
        out[cyl].append(line)
    return [("A", out["A"]), ("B", out["B"])], full


def gudea_atf(name: str, lines, full_refs: dict[str, str], title: str,
              segments=None) -> str:
    """Cylinder ATF: @column divisions, column-internal line numbers,
    #tr.en from the sentence segments that start inside this cylinder."""
    tr_at = {}
    for s in segments or []:
        if len(s.lines) == 1 and s.lines[0].id in {l.id for l in lines}:
            tr_at[s.lines[0].id] = s
    out = [f"&P?????? = {title}", "#atf: lang sux", "@object cylinder", "@surface a"]
    col = None
    for line in lines:
        ref = full_refs[line.id]
        c, n = ref[1:].split(".")
        if c != col:
            col = c
            out.append(f"@column {col}")
        text = " ".join(w.atf_form for w in line.words)
        if text:
            out.append(f"{n}. {text}")
        seg = tr_at.get(line.id)
        if seg is not None:
            out.append(f"#tr.en: {seg.text}")
    return "\n".join(out) + "\n"


def gudea_conll(name: str, lines, full_refs: dict[str, str], comp,
                segments=None) -> Document:
    """Cylinder CDLI-CoNLL; IDs are a.column.line.word within the cylinder."""
    doc = Document(text_id=f"{comp.etcsl_id}.cyl{name}")
    doc.comments.append(f"# etcsl_id={comp.etcsl_id} cylinder {name}")
    doc.comments.append("# P-number assigned by CDLI at import")
    ids = {l.id for l in lines}
    starts = {s.lines[0].id: s for s in segments or [] if s.lines[0].id in ids}
    for line in lines:
        seg = starts.get(line.id)
        if seg is not None:
            doc.breaks[len(doc.tokens)] = [f"# sent_id={seg.sid}",
                                           f"# sent_lines={seg.n}"]
        col, ln = full_refs[line.id][1:].split(".")
        for i, w in enumerate(line.words, start=1):
            misc = [f"ETCSLLine={line.id}", f"CylRef={full_refs[line.id]}"]
            if w.det:
                misc.append(f"Det={w.det}")
            doc.tokens.append(Token(id=f"a.{col}.{ln}.{i}", form=w.form,
                                    segm=w.segm, xpostag=w.xpostag,
                                    misc="|".join(misc)))
    return doc
