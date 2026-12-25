#!/usr/bin/env python3
"""Warp the newest item of each national collection to a Web Mercator grid.

    .venv/bin/python tools/warp_values.py [collection ...]

Writes ``derived/<id>/values-<asset>-b<band>.tif``: the upstream values
(class codes, years, contents) on the zoom-10 Web Mercator grid (152.87 m at
the equator, about 94 m over Germany), read from the upstream COG's own
internal overviews. Classes are resampled by mode, continuous values by
average. ``tools/overviews.py`` paints these into the RGBA overview COGs;
the legend breaks were chosen from their distributions (docs/decisions.md,
"Legend breaks").

Each grid has a ``.source.json`` sidecar naming the item, href, size and
SHA-256 it was warped from (tools/checksums.json). A grid is reused only
while its sidecar matches the collection's current newest item, so a new
year or a COG replaced in place is warped again.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import CHECKSUMS, COLLECTIONS, DERIVED, SCENE_COLLECTION  # noqa: E402
from renders import RENDER_SPECS, resampling_of, source_item  # noqa: E402

Z10 = 156543.03392804097 / 2 ** 10  # metres per pixel at zoom 10
# The frame, -te below: Germany's bbox from ThEO's collections in EPSG:3857
# metres, rounded outward; -tap snaps it to the z10 pixel grid.


def warp(href: str, out: Path, band: int, resampling: str, nodata: float) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.tif")
    cmd = [
        "gdalwarp", "-q", "-overwrite",
        "-t_srs", "EPSG:3857", "-tr", str(Z10), str(Z10), "-tap",
        "-te", "652000", "5960000", "1680000", "7390000",
        "-r", resampling, "-b", str(band),
        "-srcnodata", str(nodata), "-dstnodata", str(nodata),
        "-wo", "NUM_THREADS=8", "-multi",
        "-co", "COMPRESS=DEFLATE", "-co", "TILED=YES",
        f"/vsicurl/{href}", str(tmp),
    ]
    env = {**os.environ, "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "5",
           "GDAL_HTTP_RETRY_DELAY": "5", "VSI_CACHE": "TRUE", "VSI_CACHE_SIZE": "500000000"}
    subprocess.run(cmd, check=True, env=env)
    tmp.replace(out)


def source_identity(item: dict, href: str, checks: dict, resampling: str | None = None) -> dict:
    """What a grid was warped from: item, href, the file's size and hash, and
    the resampling (a changed method needs a new grid)."""
    meta = checks.get(href) or {}
    out = {"item": item["id"], "href": href, "size": meta.get("size"), "sha256": meta.get("sha256")}
    if resampling:
        out["resampling"] = resampling
    return out


def is_current(out: Path, ident: dict) -> bool:
    side = out.with_suffix(".source.json")
    return out.exists() and side.exists() and json.loads(side.read_text()) == ident


def main() -> int:
    targets = sys.argv[1:] or [c for c in COLLECTIONS if c != SCENE_COLLECTION]
    if SCENE_COLLECTION in targets:
        raise SystemExit(f"{SCENE_COLLECTION}: its grids are a mosaic; run tools/fc_mosaic.py")
    checks = json.loads(CHECKSUMS.read_text()) if CHECKSUMS.exists() else {}
    for cid in targets:
        item = source_item(cid)
        for spec in RENDER_SPECS[cid]:
            asset = item["assets"][spec["asset"]]
            bands = spec.get("bidx") or [spec.get("band", 1)]
            for b in bands:
                out = DERIVED / cid / f"values-{spec['asset']}-b{b}.tif"
                ident = source_identity(item, asset["href"], checks, spec.get("resampling"))
                if is_current(out, ident):
                    continue
                nodata = asset["bands"][b - 1]["nodata"]
                resampling = resampling_of(spec)
                print(f"{cid}: {spec['asset']} band {b} ({resampling})", file=sys.stderr)
                warp(asset["href"], out, b, resampling, nodata)
                out.with_suffix(".source.json").write_text(json.dumps(ident, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
