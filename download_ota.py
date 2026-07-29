#!/usr/bin/env python3
"""
Download the ETCSL corpus deposit from the Oxford Text Archive.

    python3 download_ota.py [--out data/ota] [--force]

Keeps the original allzip as deposited (ota_20.500.12024_2518_allzip.zip) and
extracts it, with the inner etcsl.zip, to <out>/extracted/, giving:

    <out>/extracted/etcsl/transliterations/c.*.xml   394 composite texts
    <out>/extracted/etcsl/translations/t.*.xml       381 prose translations

Re-running is a no-op unless --force is passed.
"""

from __future__ import annotations

import argparse
import urllib.request
import zipfile
from pathlib import Path

HANDLE = "20.500.12024/2518"
URL = f"https://ota.bodleian.ox.ac.uk/repository/xmlui/handle/{HANDLE}/allzip"


def fetch(out: Path, force: bool = False) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    zip_path = out / f"ota_{HANDLE.replace('/', '_')}_allzip.zip"
    if zip_path.exists() and not force:
        print(f"already downloaded: {zip_path}")
    else:
        print(f"downloading {URL}")
        with urllib.request.urlopen(URL) as resp, open(zip_path, "wb") as fh:
            while chunk := resp.read(1 << 16):
                fh.write(chunk)
        print(f"saved {zip_path} ({zip_path.stat().st_size / 1e6:.1f} MB)")

    extracted = out / "extracted"
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(extracted)
    inner = extracted / "etcsl.zip"
    if inner.exists():
        with zipfile.ZipFile(inner) as z:
            z.extractall(extracted)
        inner.unlink()

    n = len(list((extracted / "etcsl" / "transliterations").glob("c.*.xml")))
    print(f"extracted to {extracted} ({n} transliterations)")
    return extracted


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "data" / "ota")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    fetch(args.out, force=args.force)
