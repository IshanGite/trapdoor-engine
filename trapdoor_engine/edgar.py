"""Find public filings that contain J.Crew's clause (t), then check each one at the source.

SEC full-text search covers filings from 2001 on. It ignores punctuation and says nothing about
strike-through text, so a search hit is only a candidate: `verify` downloads the document and looks for
the sentence itself, whether it is struck out, and whether the same document carries a known blocker.

    SEC_USER_AGENT="name email" python -m trapdoor_engine.edgar
"""

from __future__ import annotations

import concurrent.futures as cf
import csv
import hashlib
import html
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .contract import ROOT

SEARCH = "https://efts.sec.gov/LATEST/search-index?"
PHRASES = (
    '"financed with the proceeds received by such Restricted Subsidiary from an Investment in such Restricted Subsidiary"',
    '"to the extent such Investments are financed with the proceeds received by such Restricted Subsidiary"',
)
# The sentence as it must appear in the document. Wording varies slightly between law firms.
SENTENCE = re.compile(
    r"to the extent (?:that )?such Investments? (?:are|is) (?:made or )?financed with (?:the )?proceeds received by "
    r"such (?:Restricted )?Subsidiary", re.I)
OUT = ROOT / "results" / "clause_t_filings.csv"
CACHE = os.environ.get("TRAPDOOR_CACHE")      # optional folder for downloaded filings
_lock, _next = threading.Lock(), [0.0]


def get(url: str, tries: int = 5) -> bytes:
    """Polite download: at most 8 requests a second across all threads (the SEC allows 10)."""
    for t in range(tries):
        with _lock:
            wait = _next[0] - time.monotonic()
            _next[0] = max(_next[0], time.monotonic()) + 0.125
        if wait > 0:
            time.sleep(wait)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": os.environ["SEC_USER_AGENT"]})
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except Exception:  # noqa: BLE001 - retried, then raised
            if t == tries - 1:
                raise
            time.sleep(2 * (t + 1))
    raise AssertionError


def search(today: str) -> dict[str, dict]:
    """Every (accession, file) whose text matches one of the phrases."""
    hits: dict[str, dict] = {}
    for phrase in PHRASES:
        start = 0
        while True:
            q = {"q": phrase, "dateRange": "custom", "startdt": "2001-01-01", "enddt": today, "from": start}
            page = json.loads(get(SEARCH + urllib.parse.urlencode(q)))["hits"]
            for h in page["hits"]:
                hits[h["_id"]] = h["_source"]
            start += len(page["hits"])
            if not page["hits"] or start >= page["total"]["value"]:
                break
    return hits


def visible_text(raw: str) -> tuple[str, str]:
    """(text with struck-out passages removed, text with them kept)."""
    def flat(s: str) -> str:
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()
    raw = re.sub(r"<(script|style)\b.*?</\1>", " ", raw, flags=re.S | re.I)
    kept = re.sub(r"<(strike|s|del)\b[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    kept = re.sub(r"<(font|span)\b[^>]*line-through[^>]*>.*?</\1>", " ", kept, flags=re.S | re.I)
    return flat(kept), flat(raw)


IP = re.compile(r"material (?:intellectual property|ip\b)", re.I)


def has_blocker_wording(text: str) -> bool:
    """Material intellectual property and an Unrestricted Subsidiary mentioned in the same clause.

    A flag for a human to read, not a finding that the blocker works.
    """
    return any("unrestricted subsidiar" in clause_at(text, m.start(), m.end()).lower() for m in IP.finditer(text))


def clause_at(text: str, start: int, end: int, reach: int = 400) -> str:
    """The words around a match, cut at the nearest full stop or semicolon on each side."""
    before = re.split(r"[.;]", text[max(0, start - reach):start])[-1]
    after = re.split(r"[.;]", text[end:end + reach])[0]
    return (before + text[start:end] + after).strip()


def download(doc_id: str, src: dict) -> tuple[str, bytes]:
    acc, name = doc_id.split(":", 1)
    url = (f"https://www.sec.gov/Archives/edgar/data/{int(src['ciks'][0])}/{acc.replace('-', '')}/"
           f"{urllib.parse.quote(name)}")
    saved = Path(CACHE, hashlib.sha256(url.encode()).hexdigest()[:24]) if CACHE else None
    if saved and saved.exists():
        return url, saved.read_bytes()
    raw = get(url)
    if saved:
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_bytes(raw)
    return url, raw


def read(job: tuple[str, dict, str, bytes]) -> dict:
    """What one document says. Pure: no network."""
    _, src, url, raw = job
    kept, full = visible_text(raw.decode("utf-8", "replace"))
    live, any_ = SENTENCE.search(kept), SENTENCE.search(full)
    text, m = (kept, live) if live else (full, any_)
    return {
        "company": re.sub(r"\s+\(.*$", "", src["display_names"][0]), "cik": str(int(src["ciks"][0])),
        "filed": src["file_date"], "form": src["form"], "exhibit": src.get("file_type") or "",
        "status": "present" if live else "struck out" if any_ else "not found",
        "blocker_wording": int(has_blocker_wording(kept)),
        "sentence": clause_at(text, m.start(), m.end())[:700] if m else "",
        "sha256": hashlib.sha256(raw).hexdigest(), "url": url,
    }


def main() -> None:
    today = time.strftime("%Y-%m-%d")
    hits = search(today)
    jobs, failed = [], []
    with cf.ThreadPoolExecutor(8) as ex:
        waiting = {ex.submit(download, k, v): (k, v) for k, v in hits.items()}
        for j in cf.as_completed(waiting):
            k, v = waiting[j]
            try:
                jobs.append((k, v, *j.result()))
            except Exception as e:  # noqa: BLE001 - reported below
                failed.append((k, repr(e)))
    with cf.ProcessPoolExecutor() as ex:
        rows = list(ex.map(read, jobs, chunksize=4))
    rows.sort(key=lambda r: (r["filed"], r["company"], r["url"]))
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(hits)} search hits, {len(rows)} read, {len(failed)} failed")
    for k, e in failed[:10]:
        print("  failed:", k, e)


if __name__ == "__main__":
    main()
