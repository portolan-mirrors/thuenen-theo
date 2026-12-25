#!/usr/bin/env python3
"""Bring the mirror up to date with ThEO's STAC API, cheaply.

    .venv/bin/python tools/sync.py --pull-only   # fetch the published state, change nothing
    .venv/bin/python tools/sync.py               # probe, refresh what changed, rebuild
    .venv/bin/python tools/sync.py --force       # refresh every collection

Steps:

1. **Pull.** Download the published harvest (``_sync/collections.json`` and
   ``_sync/items/*.jsonl.gz``) and the published overview COGs into the work
   directory, over public HTTPS. A fresh runner then holds what the last
   publish was built from.
2. **Probe.** One request lists ThEO's collections; per mirrored collection
   one search request returns its most recently updated item. A collection
   is due when its JSON changed or that ``updated`` time is newer than the
   newest one in the harvest. Most days only Fractional Cover is due.
3. **Refresh.** A due national collection is fetched in full (at most 34
   items). Fractional Cover is fetched incrementally: only items whose
   ``updated`` is later than the harvest's newest, minus one day of overlap,
   merged by id. tools/checksums.py then sends one HEAD per linked COG and
   hashes only files whose size, ETag or Last-Modified moved.
4. **Overviews.** When the newest item of a national collection changed (a
   new year, or a revised preliminary map), its overview grid, overview COG
   and thumbnail are rebuilt. The Fractional Cover overview is a fixed
   July-August 2025 mosaic and is not rebuilt by the sync.
5. **Build.** tools/build.py regenerates build/catalog/. Unchanged
   collections keep their ``updated`` (tools/state.json).

The workflow then runs the gates, publishes with tools/publish.py (which
uploads only changed files) and commits tools/state.json,
tools/checksums.json and any new thumbnail. Exit status 0 with
``changed=false`` on stdout's last line means there is nothing to publish.

A collection that ThEO adds is reported and not mirrored: a new dataset
needs a review first (automated-catalog-updates skill). A mirrored
collection that ThEO removes stops the run.
"""
from __future__ import annotations

import argparse
import gzip
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (  # noqa: E402
    API, COLLECTIONS, DERIVED, GROUP_OF, PUBLIC_BASE, ROOT, SCENE_COLLECTION, UA, UPSTREAM,
    load_collections,
)
from renders import RENDER_SPECS, source_item  # noqa: E402

PY = sys.executable
OVERLAP = timedelta(days=1)


def session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = UA
    return s


def download(s: requests.Session, url: str, dst: Path) -> bool:
    r = s.get(url, stream=True, timeout=300)
    if r.status_code == 404:
        return False
    r.raise_for_status()
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    with tmp.open("wb") as fh:
        for chunk in r.iter_content(1 << 20):
            fh.write(chunk)
    tmp.replace(dst)
    return True


def pull(s: requests.Session) -> None:
    if not download(s, f"{PUBLIC_BASE}/_sync/collections.json", UPSTREAM / "collections.json"):
        raise SystemExit("no published state at _sync/: run a full harvest (tools/fetch_upstream.py)")
    for cid in COLLECTIONS:
        gz = UPSTREAM / "items" / f"{cid}.jsonl.gz"
        if not download(s, f"{PUBLIC_BASE}/_sync/items/{cid}.jsonl.gz", gz):
            raise SystemExit(f"_sync/items/{cid}.jsonl.gz is missing from the bucket")
        with gzip.open(gz, "rb") as src, (UPSTREAM / "items" / f"{cid}.jsonl").open("wb") as dst:
            shutil.copyfileobj(src, dst)
        gz.unlink()
        for spec in RENDER_SPECS[cid]:
            name = f"overview-{spec['name']}.tif"
            dst = DERIVED / cid / name
            if not dst.exists():
                if not download(s, f"{PUBLIC_BASE}/{GROUP_OF[cid]}/{cid}/{name}", dst):
                    raise SystemExit(f"{cid}: published {name} is missing")
    print("pulled the published state", file=sys.stderr)


def newest_updated(s: requests.Session, cid: str) -> str:
    r = s.get(f"{API}/search", params={"collections": cid, "limit": 1, "sortby": "-properties.updated"},
              timeout=120)
    r.raise_for_status()
    feats = r.json()["features"]
    return feats[0]["properties"]["updated"] if feats else ""


def harvest_newest(cid: str) -> str:
    newest = ""
    with (UPSTREAM / "items" / f"{cid}.jsonl").open() as fh:
        for line in fh:
            u = json.loads(line)["properties"].get("updated", "")
            newest = max(newest, u)
    return newest


def run(*args: str) -> None:
    print("+", " ".join(args), file=sys.stderr)
    subprocess.run([PY, *args], check=True, cwd=ROOT)


def overview_source(cid: str) -> tuple:
    it = source_item(cid)
    return it["id"], sorted(a["href"] for a in it["assets"].values())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pull-only", action="store_true")
    ap.add_argument("--force", action="store_true", help="refresh every collection")
    ap.add_argument("--no-pull", action="store_true", help="use the local work directory as it is")
    args = ap.parse_args()

    s = session()
    if not args.no_pull:
        pull(s)
    if args.pull_only:
        return 0

    old_cols = load_collections()
    r = s.get(f"{API}/collections", params={"limit": 100}, timeout=120)
    r.raise_for_status()
    listed = {c["id"]: c for c in r.json()["collections"]}
    nxt = [l["href"] for l in r.json().get("links", []) if l.get("rel") == "next"]
    while nxt:
        page = s.get(nxt[0], timeout=120).json()
        listed.update({c["id"]: c for c in page["collections"]})
        nxt = [l["href"] for l in page.get("links", []) if l.get("rel") == "next"]
    gone = set(COLLECTIONS) - set(listed)
    if gone:
        raise SystemExit(f"ThEO no longer lists {sorted(gone)}: decide by hand what the mirror keeps")
    for new in sorted(set(listed) - set(COLLECTIONS)):
        print(f"notice: ThEO lists a collection this mirror does not: {new} (review before adding)")

    due = []
    for cid in COLLECTIONS:
        reason = None
        if args.force:
            reason = "forced"
        elif listed[cid] != old_cols.get(cid):
            reason = "collection JSON changed"
        else:
            up, have = newest_updated(s, cid), harvest_newest(cid)
            if up > have:
                reason = f"newest item updated {up} > {have}"
        if reason:
            due.append(cid)
            print(f"due: {cid}: {reason}", file=sys.stderr)
    if not due:
        print("changed=false")
        return 0

    before = {cid: overview_source(cid) for cid in due if cid != SCENE_COLLECTION}
    national = [c for c in due if c != SCENE_COLLECTION]
    if national:
        run("tools/fetch_upstream.py", "--only", *national)
    if SCENE_COLLECTION in due:
        if args.force:
            run("tools/fetch_upstream.py", "--only", SCENE_COLLECTION)
        else:
            since = datetime.fromisoformat(harvest_newest(SCENE_COLLECTION).replace("Z", "+00:00")) - OVERLAP
            run("tools/fetch_upstream.py", "--only", SCENE_COLLECTION,
                "--since", since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    else:
        run("tools/fetch_upstream.py", "--collections-only")
    run("tools/checksums.py")

    for cid in national:
        if overview_source(cid) != before[cid] or args.force:
            print(f"{cid}: newest item changed; rebuilding its overview", file=sys.stderr)
            for f in (DERIVED / cid).glob("values-*.tif"):
                f.unlink()
            run("tools/warp_values.py", cid)
            run("tools/overviews.py", cid)
            run("tools/thumbnails.py", cid)
    run("tools/build.py")
    print("changed=true")
    return 0


if __name__ == "__main__":
    sys.exit(main())
