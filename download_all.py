#!/usr/bin/env python3
"""
Download the ENTIRE CDLI catalogue and ALL ATF. No search, no API-side filters.

    python3 download_all.py [--out data]

Two complete files come out, to be filtered locally afterwards:

    data/cdli_cat.csv    every artifact, all 58 columns (incl. external_resources,
                         external_resources_key, composites, composite_no)
    data/cdli_all.atf    every inscription, as ATF

Both resume if interrupted; re-running after a completed download is a no-op
unless --force is passed.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from etcsl2conll.download import BulkDownloader


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("data"))
    ap.add_argument("--base", default="https://cdli.earth")
    ap.add_argument("--delay", type=float, default=0.0)
    ap.add_argument("--force", action="store_true", help="ignore existing files")
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    dl = BulkDownloader(base=args.base, delay=args.delay)

    jobs = [
        ("artifacts", "csv", args.out / "cdli_cat.csv"),
        ("inscriptions", "atf", args.out / "cdli_all.atf"),
    ]

    start = time.time()
    for entity, fmt, path in jobs:
        if path.exists() and not path.with_suffix(path.suffix + ".state.json").exists():
            if not args.force:
                print(f"{entity}: already complete ({path}), skipping", flush=True)
                continue
            path.unlink()

        t0 = time.time()
        last_report = [0.0]

        def report(p, _t0=t0, _last=last_report):
            now = time.time()
            if now - _last[0] < 5 and p.page != p.last:
                return
            _last[0] = now
            rate = p.page / max(now - _t0, 1e-9)
            eta = (p.last - p.page) / rate if p.last and rate else 0
            print(f"  {p.line()}  {rate:5.1f} pg/s  eta {eta/60:5.1f} min", flush=True)

        print(f"=== {entity} -> {path}", flush=True)
        prog = dl.fetch(entity, fmt, path, limit=100, on_progress=report)
        print(
            f"  DONE {entity}: {prog.records} records, "
            f"{prog.bytes/1e6:.1f} MB, {(time.time()-t0)/60:.1f} min",
            flush=True,
        )

    print(f"all downloads finished in {(time.time()-start)/60:.1f} min", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
