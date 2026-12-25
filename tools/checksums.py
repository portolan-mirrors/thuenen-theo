#!/usr/bin/env python3
"""Record size, ETag, Last-Modified and SHA-256 of every national-map COG.

Thünen's server (nginx) sends a weak `"<mtime>-<size>"` ETag, not an MD5, so
there is no digest to copy. This script reads each linked COG once over HTTPS,
hashes it, and stores the result in ``tools/checksums.json``, keyed by href.

A later run hashes a file again only when its HEAD answer (size, ETag,
Last-Modified) differs from the stored one, so a sync costs one HEAD per file.

The Fractional Cover scenes (about 400,000 tiles) are not hashed: the catalog
indexes them in GeoParquet with the size Thünen's STAC states. See
docs/decisions.md.

    .venv/bin/python tools/checksums.py            # hash what is new or changed
    .venv/bin/python tools/checksums.py --check    # HEAD only; exit 1 on drift
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import CHECKSUMS, UA, national_hrefs  # noqa: E402

# Thünen's nginx caps each connection at about 370 KB/s (measured
# 2026-12-25), so one stream would take 22 hours for the 29.7 GB soil
# reflectance composite. Each file is read as CHUNK-sized byte ranges over
# WORKERS connections and hashed in order. WORKERS is the total for the run:
# files are hashed one after another.
WORKERS = 12
CHUNK = 32 << 20


def head(session: requests.Session, href: str) -> dict:
    for attempt in range(5):
        try:
            r = session.head(href, timeout=60, allow_redirects=True)
            r.raise_for_status()
            return {
                "size": int(r.headers["Content-Length"]),
                "etag": r.headers.get("ETag"),
                "last_modified": r.headers.get("Last-Modified"),
            }
        except (requests.RequestException, KeyError):
            if attempt == 4:
                raise
            time.sleep(2 ** attempt * 5)
    raise AssertionError("unreachable")


def fetch_range(session: requests.Session, href: str, start: int, end: int) -> bytes:
    for attempt in range(6):
        try:
            r = session.get(href, headers={"Range": f"bytes={start}-{end}"}, timeout=300)
            if r.status_code != 206:
                raise IOError(f"{href}: range request answered {r.status_code}")
            body = r.content
            if len(body) != end - start + 1:
                raise IOError(f"{href}: short range {start}-{end}")
            return body
        except (requests.RequestException, IOError):
            if attempt == 5:
                raise
            time.sleep(2 ** attempt * 5)
    raise AssertionError("unreachable")


def sha256_of(pool: ThreadPoolExecutor, session: requests.Session, href: str, size: int) -> str:
    """Hash a file from ranged reads, in order, holding at most 2 x WORKERS chunks."""
    h = hashlib.sha256()
    ranges = [(s, min(s + CHUNK, size) - 1) for s in range(0, size, CHUNK)]
    pending = []
    nxt = 0
    while nxt < len(ranges) or pending:
        while nxt < len(ranges) and len(pending) < 2 * WORKERS:
            pending.append(pool.submit(fetch_range, session, href, *ranges[nxt]))
            nxt += 1
        h.update(pending.pop(0).result())
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="HEAD only; report drift, hash nothing")
    args = ap.parse_args()

    state = json.loads(CHECKSUMS.read_text()) if CHECKSUMS.exists() else {}
    hrefs = national_hrefs()
    session = requests.Session()
    session.headers["User-Agent"] = UA
    adapter = requests.adapters.HTTPAdapter(pool_connections=WORKERS, pool_maxsize=WORKERS)
    session.mount("https://", adapter)

    heads = {}
    with ThreadPoolExecutor(WORKERS) as pool:
        futs = {pool.submit(head, session, h): h for h in hrefs}
        for f in as_completed(futs):
            heads[futs[f]] = f.result()

    todo = [h for h in hrefs if {k: state.get(h, {}).get(k) for k in ("size", "etag", "last_modified")} != heads[h]
            or not state.get(h, {}).get("sha256")]
    print(f"{len(hrefs)} files, {len(todo)} new or changed", file=sys.stderr)
    if args.check:
        for h in todo:
            print(h)
        return 1 if todo else 0

    # Smallest first, so most files are recorded early in a long run.
    todo.sort(key=lambda h: heads[h]["size"])
    with ThreadPoolExecutor(WORKERS) as pool:
        for done, h in enumerate(todo, 1):
            t0 = time.time()
            meta = dict(heads[h])
            meta["sha256"] = sha256_of(pool, session, h, meta["size"])
            state[h] = meta
            CHECKSUMS.write_text(json.dumps(dict(sorted(state.items())), indent=1) + "\n")
            rate = meta["size"] / max(time.time() - t0, 1e-3) / 1e6
            print(f"[{done}/{len(todo)}] {h} ({meta['size'] / 1e9:.2f} GB, {rate:.1f} MB/s)", file=sys.stderr)
    # Drop entries for files the catalog no longer links.
    stale = set(state) - set(hrefs)
    for h in stale:
        del state[h]
    CHECKSUMS.write_text(json.dumps(dict(sorted(state.items())), indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
