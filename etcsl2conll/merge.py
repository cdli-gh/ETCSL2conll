"""
Reconciliation via CoNLL-Merge (acoli-repo/conll-merge).

ETCSL and CDLI are independent editions of the same composition, so their
transliterations differ: different sign readings, different restorations of
broken passages, different line counts. A positional zip would silently
misalign. CoNLLAlign runs a diff over one column and merges on that basis; its
``-lev`` flag exists for exactly this case -- per its own synopsis, it should
"only be used when aligning text that is not identical, but rather, similar,
e.g., different editions of the same text".

FILE1 is the CDLI side, so CDLI's tokenisation and IDs are authoritative (that
is CoNLLAlign's default) and ETCSL contributes the annotation columns.

Alignment runs on FORM (column index 1), not ID: the two editions number their
lines differently, so IDs are not comparable.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

REPO = "https://github.com/acoli-repo/conll-merge.git"
MAIN_CLASS = "org.acoli.conll.merge.CoNLLAlign"
FORM_COL = 1  # ID=0, FORM=1


class MergeError(RuntimeError):
    pass


@dataclass
class ConllMerge:
    """Locates, builds and runs CoNLLAlign."""

    home: Path                      # checkout of conll-merge
    java: str = "java"
    javac: str = "javac"

    @property
    def build_dir(self) -> Path:
        return self.home / "build"

    @property
    def classpath(self) -> str:
        jars = [str(p) for p in (self.home / "lib").glob("*.jar")]
        return ":".join([str(self.build_dir), *jars])

    def available(self) -> bool:
        return (self.build_dir / "org" / "acoli" / "conll" / "merge" / "CoNLLAlign.class").exists()

    def ensure(self, clone: bool = True) -> "ConllMerge":
        """Clone (optional) and compile. Idempotent."""
        if self.available():
            return self
        if not self.home.exists():
            if not clone:
                raise MergeError(f"conll-merge not found at {self.home}")
            if not shutil.which("git"):
                raise MergeError("git is required to fetch conll-merge")
            self.home.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["git", "clone", "--depth", "1", REPO, str(self.home)],
                check=True, capture_output=True,
            )
        if not shutil.which(self.javac):
            raise MergeError(
                "javac not found; conll-merge is a Java tool. Install a JDK, "
                "or pass --no-merge to stop before reconciliation."
            )
        sources = [str(p) for p in self.home.rglob("*.java")]
        if not sources:
            raise MergeError(f"no Java sources under {self.home}")
        self.build_dir.mkdir(parents=True, exist_ok=True)
        jars = ":".join(str(p) for p in (self.home / "lib").glob("*.jar"))
        proc = subprocess.run(
            [self.javac, "-nowarn", "-cp", jars, "-d", str(self.build_dir), *sources],
            capture_output=True, text=True,
        )
        if proc.returncode != 0 or not self.available():
            raise MergeError(f"javac failed:\n{proc.stderr[:2000]}")
        return self

    def align(
        self,
        base: Path,
        annotation: Path,
        out: Path,
        lev: bool = True,
        force: bool = False,
        drop: list[str] | None = None,
    ) -> Path:
        """Merge `annotation` (FILE2) into `base` (FILE1) on the FORM column."""
        if not self.available():
            self.ensure()
        argv = [
            self.java, "-cp", self.classpath, MAIN_CLASS,
            str(base), str(annotation), str(FORM_COL), str(FORM_COL),
            "-silent",
        ]
        if lev:
            argv.append("-lev")     # mutually exclusive with -split
        if force:
            argv.append("-f")
        if drop:
            argv += ["-drop", *drop]
        proc = subprocess.run(argv, capture_output=True, text=True)
        if proc.returncode != 0:
            raise MergeError(f"CoNLLAlign failed ({proc.returncode}):\n{proc.stderr[:2000]}")
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(proc.stdout, encoding="utf-8")
        return out
