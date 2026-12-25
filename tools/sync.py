#!/usr/bin/env python3
"""Bring the mirror up to date with ThEO's STAC API, cheaply.

    .venv/bin/python tools/sync.py --pull-only   # fetch the published state, change nothing
    .venv/bin/python tools/sync.py               # probe, refresh what changed, rebuild
    .venv/bin/python tools/sync.py --force       # refresh every collection

Steps:

1. **Pull.** Download the published harvest (``_sync/collections.json`` and
   ``_sync/items/*.jsonl.gz``) and the published overview COGs into the work
   directory, over public HTTPS. A fresh runner then holds what the last
   publish was built from. An overview that the bucket lacks, or whose
   published ``thuenen:render_digest`` differs from its spec in
   tools/renders.py, is redrawn instead (tools/fc_mosaic.py for Fractional
   Cover, tools/warp_values.py otherwise).
2. **Probe.** One request lists ThEO's collections; per mirrored collection
   one search request returns its most recently updated item. A collection
   is due when its JSON changed or that ``updated`` time is newer than the
   newest one in the harvest. Most days only Fractional Cover is due.
3. **Refresh.** A due national collection is fetched in full (at most 34
   items). Fractional Cover is fetched incrementally: only items whose
   ``updated`` is later than the harvest's newest, minus one day of overlap,
   merged by id; with ``--full-scenes`` (weekly in sync.yml) in full, which
   also drops scenes ThEO removed. tools/checksums.py then sends one HEAD per linked COG and
   hashes only files whose size, ETag or Last-Modified moved.
4. **Overviews.** When what a national overview is drawn from changed (a
   new year, a renamed file, a COG replaced in place at the same href, or
   new class colours; see overview_source), its overview grid, overview COG
   and thumbnail are rebuilt. The Fractional Cover overview is a fixed
   July-August 2025 mosaic: new scenes do not rebuild it, only a changed
   render spec (step 1).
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
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (  # noqa: E402
    API, CHECKSUMS, COLLECTIONS, DERIVED, GROUP_OF, PUBLIC_BASE, ROOT, SCENE_COLLECTION, UA, UPSTREAM,
    load_collections,
)
from renders import RENDER_SPECS, source_item, spec_digest  # noqa: E402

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
    redraw: set[str] = set()
    if not download(s, f"{PUBLIC_BASE}/_sync/collections.json", UPSTREAM / "collections.json"):
        raise SystemExit("no published state at _sync/: run a full harvest (tools/fetch_upstream.py)")
    for cid in COLLECTIONS:
        gz = UPSTREAM / "items" / f"{cid}.jsonl.gz"
        if not download(s, f"{PUBLIC_BASE}/_sync/items/{cid}.jsonl.gz", gz):
            raise SystemExit(f"_sync/items/{cid}.jsonl.gz is missing from the bucket")
        with gzip.open(gz, "rb") as src, (UPSTREAM / "items" / f"{cid}.jsonl").open("wb") as dst:
            shutil.copyfileobj(src, dst)
        gz.unlink()
        # The overviews must match the harvest just pulled: keep a local file
        # only when its bytes equal the published asset's file:checksum. An
        # overview the published collection lacks, or one painted from an
        # older render spec (thuenen:render_digest), is redrawn instead, so
        # a render change in tools/renders.py reaches the bucket on merge.
        coll = s.get(f"{PUBLIC_BASE}/{GROUP_OF[cid]}/{cid}/collection.json", timeout=120)
        coll.raise_for_status()
        published = coll.json()["assets"]
        for spec in RENDER_SPECS[cid]:
            name = f"overview-{spec['name']}.tif"
            dst = DERIVED / cid / name
            asset = published.get(f"overview-{spec['name']}")
            digest = spec_digest(spec)
            if asset is None or asset.get("thuenen:render_digest") != digest:
                local = dst.with_suffix(".spec")
                if dst.exists() and local.exists() and local.read_text().strip() == digest:
                    continue
                redraw.add(cid)
                continue
            if dst.exists() and asset.get("file:checksum") == "1220" + sha256_file(dst):
                continue
            if not download(s, f"{PUBLIC_BASE}/{GROUP_OF[cid]}/{cid}/{name}", dst):
                raise SystemExit(f"{cid}: published {name} is missing")
            dst.with_suffix(".spec").write_text(digest + "\n")
    for cid in sorted(redraw):
        print(f"{cid}: a render spec changed since the last publish; redrawing its overviews", file=sys.stderr)
        if cid == SCENE_COLLECTION:
            run("tools/fc_mosaic.py")
        else:
            run("tools/warp_values.py", cid)
        run("tools/overviews.py", cid)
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


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def overview_source(cid: str) -> list:
    """Everything an overview is drawn from: the newest item's id, and for
    each rendered asset its href, size, SHA-256 (tools/checksums.json) and
    class table. A new year, a renamed file, a COG replaced in place or new
    class colours all change it."""
    checks = json.loads(CHECKSUMS.read_text()) if CHECKSUMS.exists() else {}
    it = source_item(cid)
    out = [it["id"]]
    for key in sorted({spec["asset"] for spec in RENDER_SPECS[cid]}):
        a = it["assets"][key]
        meta = checks.get(a["href"], {})
        out.append([key, a["href"], meta.get("size"), meta.get("sha256"),
                    a.get("classification:classes"), a.get("bands")])
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pull-only", action="store_true")
    ap.add_argument("--force", action="store_true", help="refresh every collection")
    ap.add_argument("--no-pull", action="store_true", help="use the local work directory as it is")
    ap.add_argument("--full-scenes", action="store_true",
                    help="fetch Fractional Cover in full, which drops scenes ThEO removed")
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
        elif cid == SCENE_COLLECTION and args.full_scenes:
            reason = "weekly full fetch"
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

    # Every national collection, not only the due ones: checksums.py
    # re-checks every COG, and a file replaced in place, or a redraw a failed
    # commit lost, must still lead to a redraw.
    all_national = [c for c in COLLECTIONS if c != SCENE_COLLECTION]
    before = {cid: overview_source(cid) for cid in all_national}
    national = [c for c in due if c != SCENE_COLLECTION]
    if national:
        run("tools/fetch_upstream.py", "--only", *national)
    if SCENE_COLLECTION in due:
        if args.force or args.full_scenes:
            # In full: the API reports no item count, so a scene ThEO removes
            # is only noticed by fetching everything (weekly in sync.yml).
            run("tools/fetch_upstream.py", "--only", SCENE_COLLECTION)
        else:
            since = datetime.fromisoformat(harvest_newest(SCENE_COLLECTION).replace("Z", "+00:00")) - OVERLAP
            run("tools/fetch_upstream.py", "--only", SCENE_COLLECTION,
                "--since", since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    else:
        run("tools/fetch_upstream.py", "--collections-only")
    run("tools/checksums.py")

    for cid in all_national:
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
