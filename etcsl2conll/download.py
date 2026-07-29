"""
Bulk download of the whole CDLI catalogue and all ATF, via the framework API.

This mirrors what cdli-gh/framework-api-client does, and it is the only CDLI
interface that actually works for bulk:

* **Content negotiation, not query params.** The entity *collection* endpoints
  (``/artifacts``, ``/inscriptions``) serve whatever the ``Accept`` header asks
  for: ``text/csv``, ``application/x-ndjson``, ``text/x-c-atf``. The per-artifact
  routes (``/artifacts/<id>``) are 500 and the ``?format=json`` search endpoint
  caps out at 10,000 records -- neither can dump the corpus. These can.
* **Link-header cursor pagination.** Each response carries
  ``Link: <...>; rel="next"`` (and ``rel="last"``). Following the cursor has no
  10k ceiling, so the full ~421k artifacts are reachable.

Format choice matters: ``/artifacts`` as ndjson embeds each inscription and runs
~11 kB/record (~4.6 GB for the corpus); as CSV it is ~465 B/record (~200 MB) and
still carries the columns that matter here (``external_resources``,
``external_resources_key``, ``composites``, ``composite_no``). So the catalogue
is pulled as CSV and the ATF separately from ``/inscriptions``.

Downloads stream to disk page-by-page and resume, because the run is thousands of
requests long and should survive an interruption.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

BASE = "https://cdli.earth"
USER_AGENT = "etcsl2conll/0.1 (CDLI reconciliation; contact: epageperron@gmail.com)"

ACCEPT = {
    "csv": "text/csv",
    "tsv": "text/tab-separated-values",
    "ndjson": "application/x-ndjson",
    "atf": "text/x-c-atf",
    "ntriples": "application/n-triples",
}

LINK_RE = re.compile(r'<([^>]+)>;\s*rel="?([a-z]+)"?', re.I)


def parse_links(headers) -> dict[str, str]:
    """Collect rel->url from Link headers.

    CDLI sends each relation as its own ``Link:`` header rather than one
    comma-joined value, so `.get("Link")` returns only the first (rel="first")
    and rel="next" is silently lost. Every Link header must be read.
    """
    if headers is None:
        return {}
    if isinstance(headers, str):
        raw = [headers]
    elif hasattr(headers, "get_all"):
        raw = headers.get_all("Link") or []
    else:
        raw = list(headers)
    out: dict[str, str] = {}
    for value in raw:
        for url, rel in LINK_RE.findall(value or ""):
            out.setdefault(rel.lower(), url)
    return out


@dataclass
class Progress:
    entity: str
    page: int = 0
    last: int = 0
    records: int = 0
    bytes: int = 0

    def line(self) -> str:
        of = f"/{self.last}" if self.last else ""
        mb = self.bytes / 1e6
        return f"{self.entity:12} page {self.page}{of}  {self.records:>7} rec  {mb:8.1f} MB"


class BulkDownloader:
    def __init__(self, base: str = BASE, delay: float = 0.0, retries: int = 3):
        self.base = base.rstrip("/")
        self.delay = delay
        self.retries = retries

    def _get(self, url: str, accept: str) -> tuple[str, dict[str, str]]:
        req = urllib.request.Request(
            url, headers={"Accept": accept, "User-Agent": USER_AGENT}
        )
        last_err: Exception | None = None
        for attempt in range(self.retries):
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    body = resp.read().decode("utf-8", "replace")
                    return body, parse_links(resp.headers)
            except urllib.error.HTTPError as e:
                # 504s are transient under load; the official client retries too.
                if e.code in (502, 503, 504) and attempt < self.retries - 1:
                    time.sleep(0.5 * (attempt + 1))
                    last_err = e
                    continue
                raise
            except (urllib.error.URLError, OSError, TimeoutError) as e:
                # resets and timeouts can also hit mid-read of the body
                if attempt < self.retries - 1:
                    time.sleep(0.5 * (attempt + 1))
                    last_err = e
                    continue
                raise
        raise RuntimeError(f"giving up on {url}: {last_err}")

    def fetch(
        self,
        entity: str,
        fmt: str,
        out_path: Path,
        limit: int = 100,
        max_pages: int | None = None,
        on_progress=None,
    ) -> Progress:
        """Stream one entity collection to `out_path`, following rel=next."""
        accept = ACCEPT[fmt]
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        state_path = out_path.with_suffix(out_path.suffix + ".state.json")
        url = f"{self.base}/{entity}?limit={limit}"
        mode = "w"
        prog = Progress(entity=entity)

        # Resume: pick up at the saved cursor rather than re-downloading.
        if state_path.exists() and out_path.exists():
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if state.get("next"):
                url = state["next"]
                mode = "a"
                prog = Progress(**state["progress"])

        header_written = mode == "a"
        with open(out_path, mode, encoding="utf-8") as fh:
            while url:
                body, links = self._get(url, accept)
                prog.page += 1
                prog.bytes += len(body)

                if fmt in ("csv", "tsv"):
                    # Every page repeats the header; keep only the first one.
                    if header_written:
                        body = body[body.find("\n") + 1:]
                    else:
                        prog.records -= 1   # this page's header is not a record
                    header_written = True
                    prog.records += max(body.count("\n"), 0)
                elif fmt == "ndjson":
                    prog.records += body.count("\n")
                else:
                    prog.records += body.count("\n&")

                fh.write(body)
                fh.flush()

                if "last" in links and not prog.last:
                    m = re.search(r"[?&]page=(\d+)", links["last"])
                    if m:
                        prog.last = int(m.group(1))

                url = links.get("next", "")
                state_path.write_text(
                    json.dumps({"next": url, "progress": prog.__dict__}), encoding="utf-8"
                )
                if on_progress:
                    on_progress(prog)
                if max_pages and prog.page >= max_pages:
                    break
                if self.delay:
                    time.sleep(self.delay)

        if not url:
            state_path.unlink(missing_ok=True)   # completed cleanly
        return prog
