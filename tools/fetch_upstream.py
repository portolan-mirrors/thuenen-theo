#!/usr/bin/env python3
"""Harvest ThEO's STAC API into the work directory.

    .venv/bin/python tools/fetch_upstream.py                 # every collection, in full
    .venv/bin/python tools/fetch_upstream.py --only grassland-use
    .venv/bin/python tools/fetch_upstream.py --since 2026-12-24T00:00:00Z --only fractional-cover

Writes ``upstream/collections.json`` (all collections the API lists, mirrored
or not) and ``upstream/items/<id>.jsonl`` (one item per line, sorted by id).
``--since`` fetches only the items whose ``updated`` is later than the given
time and merges them into the existing file by id: that is how the daily sync
picks up new Fractional Cover scenes without re-reading 400,000 items.

The API pages with a ``next`` link (``token=next:...``). Pages of 1,000 items
work; the server answers them in about a second.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import API, COLLECTIONS, UA, UPSTREAM  # noqa: E402

PAGE = 1000


def get(session: requests.Session, url: str, params: dict | None = None) -> dict:
    for attempt in range(6):
        try:
            r = session.get(url, params=params, timeout=180)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError):
            if attempt == 5:
                raise
            time.sleep(2 ** attempt * 5)
    raise AssertionError("unreachable")


def pages(session: requests.Session, url: str, params: dict | None):
    while url:
        data = get(session, url, params)
        yield data
        params = None  # the next link carries every parameter
        url = next((l["href"] for l in data.get("links", []) if l.get("rel") == "next"), None)
        if not data.get("features") and "features" in data:
            break


def fetch_collections(session: requests.Session) -> list[dict]:
    out = []
    for page in pages(session, f"{API}/collections", {"limit": 100}):
        out.extend(page["collections"])
        if not page["collections"]:
            break
    return sorted(out, key=lambda c: c["id"])


def fetch_items(session: requests.Session, cid: str, since: str | None) -> list[dict]:
    if since:
        url, params = f"{API}/search", {
            "collections": cid,
            "limit": PAGE,
            "filter": f"updated > TIMESTAMP('{since}')",
        }
    else:
        url, params = f"{API}/collections/{cid}/items", {"limit": PAGE}
    items: list[dict] = []
    for page in pages(session, url, params):
        items.extend(page["features"])
        if len(items) % 50000 < PAGE:
            print(f"  {cid}: {len(items)}", file=sys.stderr)
    return items


def fetch_full(session: requests.Session, cid: str) -> int:
    """Stream every item to disk page by page, then sort by id.

    The scene collection is about 400,000 items, too many to hold as dicts.
    Lines are sorted as (id, line) pairs read back from the spool.
    """
    path = UPSTREAM / "items" / f"{cid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    spool = path.with_suffix(".spool")
    n = 0
    with spool.open("w") as fh:
        for page in pages(session, f"{API}/collections/{cid}/items", {"limit": PAGE}):
            for item in page["features"]:
                fh.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
                n += 1
            if n % 50000 < PAGE:
                print(f"  {cid}: {n}", file=sys.stderr)
    with spool.open() as fh:
        keyed = sorted((json.loads(line)["id"], line) for line in fh)
    ids = [k for k, _ in keyed]
    if len(set(ids)) != len(ids):
        raise SystemExit(f"{cid}: the API returned duplicate item ids")
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w") as out:
        out.writelines(line for _, line in keyed)
    tmp.replace(path)
    spool.unlink()
    return n


def write_items(cid: str, items: list[dict]) -> Path:
    path = UPSTREAM / "items" / f"{cid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w") as fh:
        for item in sorted(items, key=lambda i: i["id"]):
            fh.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
    tmp.replace(path)
    return path


def merge(cid: str, new: list[dict]) -> int:
    path = UPSTREAM / "items" / f"{cid}.jsonl"
    current = {}
    if path.exists():
        with path.open() as fh:
            for line in fh:
                item = json.loads(line)
                current[item["id"]] = item
    changed = sum(1 for i in new if current.get(i["id"]) != i)
    current.update({i["id"]: i for i in new})
    write_items(cid, list(current.values()))
    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", nargs="*", help="collection ids (default: all mirrored)")
    ap.add_argument("--collections-only", action="store_true", help="refresh collections.json only")
    ap.add_argument("--since", help="fetch only items updated after this ISO time, and merge")
    args = ap.parse_args()

    session = requests.Session()
    session.headers["User-Agent"] = UA
    UPSTREAM.mkdir(parents=True, exist_ok=True)
    cols = fetch_collections(session)
    (UPSTREAM / "collections.json").write_text(json.dumps(cols, ensure_ascii=False, indent=1) + "\n")
    listed = {c["id"] for c in cols}
    missing = set(COLLECTIONS) - listed
    if missing:
        print(f"upstream no longer lists: {sorted(missing)}", file=sys.stderr)
        return 2
    if args.collections_only:
        return 0
    for cid in args.only or COLLECTIONS:
        if args.since:
            items = fetch_items(session, cid, args.since)
            print(f"{cid}: {len(items)} updated, {merge(cid, items)} changed", file=sys.stderr)
        else:
            n = fetch_full(session, cid)
            if not n:
                print(f"{cid}: the API returned no items", file=sys.stderr)
                return 2
            print(f"{cid}: {n} items", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
