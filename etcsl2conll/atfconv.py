"""
Wrapper around cdli-gh/atf2conll-convertor (the ATF -> CDLI-CoNLL converter).

The converter is a click CLI. It is used as-is rather than reimplemented, so the
CDLI side of the comparison is tokenised by CDLI's own tool.

Two behaviours have to be accommodated:

* it writes to an ``output/`` directory beside its input, one ``<id>.conll`` per
  ``&P...``/``&Q...`` header in the file, so it is given a temp dir;
* it prints the full 7-column header but emits only ID and FORM, leaving rows
  ragged. CoNLLAlign reads a fixed column count, so rows are padded to 7 here.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import conll

PACKAGE = "git+https://github.com/cdli-gh/atf2conll-convertor.git"


class ConverterError(RuntimeError):
    pass


def find_converter(venv: Path | None = None) -> str | None:
    """Path to the atf2conll executable, preferring the project venv."""
    if venv:
        cand = Path(venv) / "bin" / "atf2conll"
        if cand.exists():
            return str(cand)
    return shutil.which("atf2conll")


@dataclass
class ATF2Conll:
    executable: str

    @classmethod
    def locate(cls, venv: Path | None = None) -> "ATF2Conll":
        exe = find_converter(venv)
        if not exe:
            raise ConverterError(
                "atf2conll not found. Install it with:\n"
                f"    python3 -m venv .venv && .venv/bin/pip install '{PACKAGE}'"
            )
        return cls(executable=exe)

    def convert_text(self, atf_text: str, out_dir: Path) -> list[Path]:
        """Convert one ATF blob; returns the .conll files produced."""
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.atf"
            src.write_text(atf_text, encoding="utf-8")
            proc = subprocess.run(
                [self.executable, "-i", str(src)],
                capture_output=True, text=True,
            )
            produced = sorted((Path(tmp) / "output").glob("*.conll"))
            if proc.returncode != 0 and not produced:
                raise ConverterError(f"atf2conll failed:\n{proc.stdout}\n{proc.stderr}")
            out: list[Path] = []
            for p in produced:
                # Re-emit through our writer so every row has all 7 columns.
                doc = conll.read(p)
                out.append(doc.write(out_dir / p.name))
        return out
