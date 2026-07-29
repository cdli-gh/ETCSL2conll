"""
End-to-end run: ETCSL XML -> CDLI-CoNLL -> checked against CDLI ATF -> merged.

Per composite:

1. parse the ETCSL TEI and emit CDLI-CoNLL (annotation side);
2. look the text up in CDLI via the external-resources crosswalk;
3. fetch the CDLI ATF and run it through atf2conll (base side);
4. reconcile the two with CoNLLAlign -lev.

Every stage is allowed to fail on its own: a text with no CDLI counterpart still
produces its ETCSL-side CoNLL, and the reason is recorded in the report rather
than raised. With ~394 texts and a partial crosswalk, a hard failure anywhere
would otherwise stop the whole run.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path

from . import conll
from .atfconv import ATF2Conll, ConverterError
from .cdli_api import CDLIClient
from . import crosswalk as crosswalk_mod
from .crosswalk import Crosswalk
from .etcsl import ETCSLParser, find_transliterations
from .merge import ConllMerge, MergeError
from .sentences import segment_composite


# Layout of a CoNLLAlign row: FILE1's 7 columns, then FILE2's minus its FORM
# (dropped by default -drop). So index 8 is the ETCSL SEGM.
BASE_COLS = 7
ETCSL_SEGM_COL = 8


@dataclass
class Result:
    etcsl_id: str
    title: str = ""
    lines: int = 0
    tokens: int = 0
    etcsl_conll: str = ""
    cdli_id: str = ""
    cdli_source: str = ""       # cache | local
    match: str = ""             # exact | lossy | ambiguous | none
    cdli_conll: str = ""
    cdli_tokens: int = 0
    merged_conll: str = ""
    merged_tokens: int = 0
    retok: int = 0              # ETCSL tokens with no CDLI counterpart
    annotated: int = 0          # CDLI tokens that received an ETCSL lemma
    annotated_pct: float = 0.0  # annotated / cdli_tokens
    status: str = ""            # merged | no-cdli-match | no-atf | merge-failed | etcsl-only
    note: str = ""


def merge_stats(path: Path) -> tuple[int, int, int]:
    """(rows, retok, annotated) for a merged file.

    `retok` counts *RETOK* nodes: ETCSL tokens CoNLLAlign could not place
    against the CDLI text. High counts are expected and meaningful when a full
    composite is aligned to a fragmentary exemplar -- they mark text the CDLI
    witness does not preserve, not a failure.
    """
    rows = retok = annotated = 0
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cells = line.split("\t")
        if len(cells) > 1 and "*RETOK*" in cells[1]:
            retok += 1
            continue
        rows += 1
        if len(cells) > ETCSL_SEGM_COL and cells[ETCSL_SEGM_COL] not in ("_", "?", ""):
            annotated += 1
    return rows, retok, annotated


@dataclass
class Pipeline:
    etcsl_dir: Path
    out_dir: Path
    crosswalk: Crosswalk
    client: CDLIClient
    converter: ATF2Conll | None = None
    merger: ConllMerge | None = None
    surface: str = "a"   # composite ATF is @surface a; IDs are surface.line.word
    # etcsl composite id -> translations.Translation; adds sentence breaks
    translations: dict | None = None
    results: list[Result] = field(default_factory=list)

    # -- paths ------------------------------------------------------------

    @staticmethod
    def _rel(path) -> str:
        """Repo-relative path for reports; never leak the machine layout."""
        try:
            return str(Path(path).resolve().relative_to(Path.cwd()))
        except ValueError:
            return str(path)

    @property
    def etcsl_out(self) -> Path:
        return self.out_dir / "etcsl"

    @property
    def cdli_out(self) -> Path:
        return self.out_dir / "cdli"

    @property
    def merged_out(self) -> Path:
        return self.out_dir / "merged"

    # -- run --------------------------------------------------------------

    def run(self, limit: int | None = None, only: list[str] | None = None) -> list[Result]:
        parser = ETCSLParser()
        files = find_transliterations(self.etcsl_dir)
        # Declare the full ETCSL id space (always all 394, regardless of --only)
        # so the lossy-key fallback knows which keys are ambiguous.
        self.crosswalk.set_ambiguity(p.stem for p in files)
        if only:
            wanted = {o if o.startswith("c.") else f"c.{o}" for o in only}
            files = [f for f in files if f.stem in wanted]
        if limit:
            files = files[:limit]

        for path in files:
            self.results.append(self._one(parser, path))
        return self.results

    def _one(self, parser: ETCSLParser, path: Path) -> Result:
        comp = parser.parse(path)
        res = Result(
            etcsl_id=comp.etcsl_id,
            title=comp.title,
            lines=len(comp.lines),
        )

        tr = (self.translations or {}).get(comp.etcsl_id)
        segments = segment_composite(comp, tr) if tr else None
        doc = comp.to_conll(surface=self.surface, segments=segments)
        res.tokens = len(doc.tokens)
        res.etcsl_conll = self._rel(doc.write(self.etcsl_out / f"{comp.etcsl_id}.conll"))
        res.status = "etcsl-only"

        # Composites only: an ETCSL text is a composite and has no witnesses, so
        # an individual exemplar is not a valid counterpart to align against.
        key, how = self.crosswalk.resolve_key(comp.etcsl_id)
        res.match = how
        if how == "ambiguous":
            res.status = "ambiguous-key"
            res.note = (
                f"CDLI's lossy key {crosswalk_mod.lossy_key(comp.etcsl_id)!r} is shared "
                "by several ETCSL texts; refusing to guess"
            )
            return res

        targets = self.crosswalk.targets(comp.etcsl_id)
        if not targets:
            exemplars = self.crosswalk.exemplars(comp.etcsl_id)
            if exemplars:
                res.status = "no-composite"
                res.note = f"{len(exemplars)} exemplar(s) but no CDLI composite; not merged"
            else:
                res.status = "no-cdli-match"
                res.note = "no ETCSL link in crosswalk"
            return res

        atf = None
        for cand in targets:
            atf = self.client.atf(cand)
            if atf is not None:
                res.cdli_id, res.cdli_source = cand, atf.source
                break
        if atf is None:
            res.status = "no-atf"
            res.cdli_id = targets[0]
            res.note = self.client.errors.get(targets[0], "no ATF for any candidate")[:120]
            return res

        if self.converter is None:
            res.status = "no-converter"
            return res
        try:
            produced = self.converter.convert_text(atf.text, self.cdli_out)
        except ConverterError as e:
            res.status = "convert-failed"
            res.note = str(e)[:120]
            return res
        if not produced:
            res.status = "convert-failed"
            res.note = "atf2conll produced no output"
            return res

        base = produced[0]
        res.cdli_conll = self._rel(base)
        res.cdli_tokens = len(conll.read(base).tokens)

        if self.merger is None:
            res.status = "no-merger"
            return res
        try:
            merged = self.merger.align(
                base=base,
                annotation=Path(res.etcsl_conll),
                out=self.merged_out / f"{comp.etcsl_id}__{res.cdli_id}.conll",
            )
        except MergeError as e:
            res.status = "merge-failed"
            res.note = str(e)[:160]
            return res

        res.merged_conll = self._rel(merged)
        rows, retok, annotated = merge_stats(merged)
        res.merged_tokens = rows
        res.retok = retok
        res.annotated = annotated
        res.annotated_pct = round(100 * annotated / rows, 1) if rows else 0.0
        res.status = "merged"
        return res

    # -- report -----------------------------------------------------------

    def write_report(self) -> tuple[Path, Path]:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        csv_path = self.out_dir / "report.csv"
        with open(csv_path, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(Result.__annotations__))
            w.writeheader()
            for r in self.results:
                w.writerow(asdict(r))
        json_path = self.out_dir / "report.json"
        json_path.write_text(
            json.dumps([asdict(r) for r in self.results], indent=1), encoding="utf-8"
        )
        return csv_path, json_path

    def summary(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.results:
            out[r.status] = out.get(r.status, 0) + 1
        return out
