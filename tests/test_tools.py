#!/usr/bin/env python3
"""Offline checks of the tools' decisions, with stubbed I/O.

    python3 tests/test_tools.py

- checksums.sha256_of reassembles ranged reads in order, for sizes around
  a chunk multiple and with ranges that finish out of order;
- fetch_upstream.merge replaces, adds and keeps items by id, sorted;
- renders: for every intervals spec, the overview painter and the STAC
  render's value table give the same colour on each side of every break,
  and nodata stays transparent;
- publish.stages uploads _sync/ last;
- sync.overview_source changes when a rendered COG's checksum changes at
  the same href, and not when another year's item changes;
- check_ahead refuses when the bucket's `updated` is newer than git's and
  passes when they are level.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import random
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import numpy as np  # noqa: E402

import check_ahead  # noqa: E402
import docs  # noqa: E402
import warp_values  # noqa: E402
import checksums  # noqa: E402
import fetch_upstream  # noqa: E402
import publish  # noqa: E402
import renders  # noqa: E402
import sync  # noqa: E402

errors: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        errors.append(msg)


def test_sha256_of() -> None:
    checksums.CHUNK = 7
    rng = random.Random(1)
    lock = threading.Lock()
    for size in (1, 6, 7, 8, 20, 21, 22, 100):
        blob = bytes(rng.randrange(256) for _ in range(size))

        def fake(session, href, start, end, blob=blob):
            with lock:
                delay = rng.random() / 200
            time.sleep(delay)  # finish out of order
            return blob[start:end + 1]

        real = checksums.fetch_range
        checksums.fetch_range = fake
        try:
            with ThreadPoolExecutor(4) as pool:
                got = checksums.sha256_of(pool, None, "x", size)
        finally:
            checksums.fetch_range = real
        check(got == hashlib.sha256(blob).hexdigest(), f"sha256_of wrong for size {size}")


def test_merge() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        fetch_upstream.UPSTREAM = Path(tmp)
        (Path(tmp) / "items").mkdir()
        old = [{"id": "b", "v": 1}, {"id": "a", "v": 1}, {"id": "c", "v": 1}]
        (Path(tmp) / "items" / "x.jsonl").write_text("".join(json.dumps(i) + "\n" for i in old))
        changed = fetch_upstream.merge("x", [{"id": "b", "v": 2}, {"id": "d", "v": 1}, {"id": "c", "v": 1}])
        rows = [json.loads(line) for line in (Path(tmp) / "items" / "x.jsonl").open()]
        check(changed == 2, f"merge counted {changed} changes, expected 2")
        check([r["id"] for r in rows] == ["a", "b", "c", "d"], f"merge order {[r['id'] for r in rows]}")
        check({r["id"]: r["v"] for r in rows} == {"a": 1, "b": 2, "c": 1, "d": 1}, "merge kept the wrong values")


def test_render_agreement() -> None:
    for cid, specs in renders.RENDER_SPECS.items():
        for spec in specs:
            if spec["kind"] != "intervals":
                continue
            asset = {"bands": [{"nodata": -32768}] * 7}
            cmap = renders.stac_render(spec, asset)["colormap"]
            probes = sorted({v for b in spec["breaks"] for v in (b - 1, b, b + 1)})
            values = np.array([probes + [-32768]], dtype=np.int16)
            rgba = renders.paint(spec, asset, [values], -32768)
            for k, v in enumerate(probes):
                painted = [int(c) for c in rgba[:, 0, k]]
                check(cmap.get(str(v)) == painted,
                      f"{cid}/{spec['name']}: value {v} painted {painted}, render says {cmap.get(str(v))}")
            check(int(rgba[3, 0, -1]) == 0, f"{cid}/{spec['name']}: nodata is not transparent")
            check(str(-32768) not in cmap, f"{cid}/{spec['name']}: nodata has a colour in the render")
            check(len(cmap) <= 1024, f"{cid}/{spec['name']}: {len(cmap)} colormap entries, over the cap")


def test_stages() -> None:
    keys = ["_sync/items/a.jsonl.gz", "_sync/state.json", "a/b.tif", "a/b/b.json", "a/collection.json",
            "catalog.json"]
    ups = [publish.Upload(Path("/x") / Path(k).name, f"p/{k}", "") for k in keys]
    order = [[u.key for u in s] for s in publish.stages(ups, "p/")]
    check(order[-1] == ["p/_sync/items/a.jsonl.gz", "p/_sync/state.json"], f"_sync is not last: {order}")
    check(order[-2] == ["p/catalog.json"], f"the root is not last before _sync: {order}")


def test_overview_source() -> None:
    newest = {"id": "x-2025", "assets": {"data": {"href": "h25", "classification:classes": [1]}}}

    sync.RENDER_SPECS = {"x": [{"asset": "data"}]}
    sync.source_item = lambda cid: newest
    with tempfile.TemporaryDirectory() as tmp:
        sync.CHECKSUMS = Path(tmp) / "c.json"
        sync.CHECKSUMS.write_text(json.dumps({"h25": {"size": 1, "sha256": "aa"}, "h24": {"size": 1, "sha256": "bb"}}))
        before = sync.overview_source("x")
        sync.CHECKSUMS.write_text(json.dumps({"h25": {"size": 1, "sha256": "aa"}, "h24": {"size": 2, "sha256": "cc"}}))
        check(sync.overview_source("x") == before, "an older year's file change triggered a redraw")
        sync.CHECKSUMS.write_text(json.dumps({"h25": {"size": 1, "sha256": "dd"}, "h24": {"size": 2, "sha256": "cc"}}))
        check(sync.overview_source("x") != before, "a COG replaced at the same href did not trigger a redraw")



def test_check_ahead() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        check_ahead.STATE = Path(tmp) / "state.json"
        real = check_ahead.urllib.request.urlopen
        for published, local, want in (
            ({"a": {"updated": "2026-12-26T00:00:00Z"}}, {"a": {"updated": "2026-12-25T00:00:00Z"}}, 1),
            ({"a": {"updated": "2026-12-25T00:00:00Z"}}, {"a": {"updated": "2026-12-25T00:00:00Z"}}, 0),
            ({"a": {"updated": "2026-12-25T00:00:00Z"}}, {}, 1),
        ):
            check_ahead.STATE.write_text(json.dumps(local))
            check_ahead.urllib.request.urlopen = lambda req, timeout=None, p=published: io.BytesIO(
                json.dumps(p).encode())
            devnull = open(os.devnull, "w")
            out, err = sys.stdout, sys.stderr
            sys.stdout = sys.stderr = devnull
            try:
                got = check_ahead.main()
            finally:
                sys.stdout, sys.stderr = out, err
                devnull.close()
            check(got == want, f"check_ahead returned {got} for bucket {published} and git {local}")
        check_ahead.urllib.request.urlopen = real


def test_grid_reuse() -> None:
    item = {"id": "x-2025"}
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "values-data-b1.tif"
        ident = warp_values.source_identity(item, "h", {"h": {"size": 1, "sha256": "aa"}})
        check(not warp_values.is_current(out, ident), "a missing grid counted as current")
        out.write_bytes(b"x")
        out.with_suffix(".source.json").write_text(json.dumps(ident, sort_keys=True))
        check(warp_values.is_current(out, ident), "a grid with a matching sidecar was not reused")
        moved = warp_values.source_identity(item, "h", {"h": {"size": 1, "sha256": "bb"}})
        check(not warp_values.is_current(out, moved), "a grid was reused after its COG changed")
        newer = warp_values.source_identity({"id": "x-2026"}, "h", {"h": {"size": 1, "sha256": "aa"}})
        check(not warp_values.is_current(out, newer), "a grid was reused for a newer item")


def test_spec_digest() -> None:
    spec = renders.RENDER_SPECS["soil-soc-stock"][0]
    d = renders.spec_digest(spec)
    check(d == renders.spec_digest(dict(spec)), "the render digest is not stable")
    for change in ({"breaks": spec["breaks"][:-1]}, {"ramp": "purples"}, {"band": 2}, {"resampling": "mode"}):
        check(renders.spec_digest({**spec, **change}) != d, f"the render digest ignores {list(change)}")


def test_pull_redraw() -> None:
    """pull() redraws an overview whose render digest is stale or missing:
    the mosaic tool for Fractional Cover, warp_values.py for a national map;
    a matching digest downloads, and nothing is redrawn."""
    import gzip

    def published(cid: str, stale: bool) -> dict:
        if cid == "tree-species":
            return {"assets": {}}
        assets = {}
        for spec in renders.RENDER_SPECS[cid]:
            assets[f"overview-{spec['name']}"] = {
                "file:checksum": "1220" + "0" * 64,
                "thuenen:render_digest": "old" if stale else renders.spec_digest(spec)}
        return {"assets": assets}

    stale = {"fractional-cover", "soil-soc-stock"}

    class Resp:
        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            pass

        def json(self):
            return self.body

    class Session:
        def get(self, url, timeout=None):
            cid = url.rstrip("/").split("/")[-2]
            return Resp(published(cid, cid in stale))

    def fake_download(_s, url, dst):
        dst.parent.mkdir(parents=True, exist_ok=True)
        if url.endswith(".jsonl.gz"):
            with gzip.open(dst, "wb") as fh:
                fh.write(b"")
        else:
            dst.write_bytes(b"x")
        downloaded.append(url)
        return True

    calls, downloaded = [], []
    saved = (sync.download, sync.run, sync.DERIVED, sync.UPSTREAM)
    with tempfile.TemporaryDirectory() as tmp:
        try:
            sync.download, sync.run = fake_download, lambda *a: calls.append(a)
            sync.DERIVED, sync.UPSTREAM = Path(tmp) / "derived", Path(tmp) / "upstream"
            sync.pull(Session())
        finally:
            sync.download, sync.run, sync.DERIVED, sync.UPSTREAM = saved
    check(("tools/fc_mosaic.py",) in calls, f"a stale Fractional Cover overview did not rebuild the mosaic: {calls}")
    check(("tools/warp_values.py", "fractional-cover") not in calls, "warp_values.py was run on the scene collection")
    check(("tools/warp_values.py", "soil-soc-stock") in calls, f"a stale national overview was not re-warped: {calls}")
    check(("tools/warp_values.py", "tree-species") in calls, f"an overview the bucket lacks was not drawn: {calls}")
    check(("tools/overviews.py", "grassland-use") not in calls, "an overview with a current digest was redrawn")
    check(not any("soil-soc-stock/overview-" in u for u in downloaded), "a stale overview was downloaded")
    check(any("grassland-use/overview-" in u for u in downloaded), "a current overview was not downloaded")


def test_thumb_period() -> None:
    def it(iid, href="a_v302_COG.tif"):
        return {"id": iid, "assets": {"data": {"href": href}}}
    cases = [("winter-cover", it("winter-cover-2025"), "2025/26"),
             ("winter-cover", it("winter-cover-2099"), "2099/00"),
             ("tree-species", it("tree-species-2022-2023"), "2022/2023"),
             ("crop-type-map-latest", it("crop-type-map-latest-2026", "CTM_2026_v302_2026_09_COG.tif"),
              "2026 (preliminary)"),
             ("crop-type-map-latest", it("crop-type-map-latest-2026"), "2026"),
             ("grassland-use", it("grassland-use-2025"), "2025")]
    for cid, item, want in cases:
        got = docs.thumb_period(cid, item)
        check(got == want, f"thumb_period({cid}, {item['id']}) = {got!r}, expected {want!r}")


def main() -> int:
    for t in (test_pull_redraw, test_spec_digest, test_grid_reuse, test_thumb_period, test_sha256_of, test_merge, test_render_agreement, test_stages, test_overview_source,
              test_check_ahead):
        t()
    for e in errors:
        print("error ", e)
    if errors:
        return 1
    print("OK: checksums, merge, renders, publish order, redraw and publish guard behave")
    return 0


if __name__ == "__main__":
    sys.exit(main())
