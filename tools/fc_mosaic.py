#!/usr/bin/env python3
"""Build the Fractional Cover overview grids: a July-August 2025 mosaic.

    .venv/bin/python tools/fc_mosaic.py

For each 30 km FORCE tile, the scenes observed from START to END are read
newest first at their coarsest internal overview (375 x 375 pixels, 80 m),
and each pixel takes the newest valid observation (all three fractions not
255). The tiles are placed on one EPSG:3035 grid, which is then warped to the
zoom-10 Web Mercator grid of the other overviews by average resampling:
``derived/fractional-cover/values-data-b{1,2,3}.tif`` (npv, pv, soil).
tools/overviews.py paints them.
"""
from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DERIVED, SCENE_COLLECTION, UPSTREAM  # noqa: E402
from warp_values import Z10  # noqa: E402

START, END = "2025-07-01", "2025-08-31"
OV = 375  # coarsest overview of a 3000 x 3000 scene
RES = 30000 / OV  # 80 m
WORKERS = 6
ENV = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="5", GDAL_HTTP_RETRY_DELAY="5",
           CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif")


def scenes() -> dict[str, list[dict]]:
    by_tile: dict[str, list[dict]] = {}
    with (UPSTREAM / "items" / f"{SCENE_COLLECTION}.jsonl").open() as fh:
        for line in fh:
            it = json.loads(line)
            d = it["properties"]["datetime"][:10]
            if START <= d <= END:
                by_tile.setdefault(it["properties"]["force:tile"], []).append(it)
    for v in by_tile.values():
        v.sort(key=lambda i: i["properties"]["datetime"], reverse=True)
    return by_tile


def composite(items: list[dict]) -> tuple[list[float], np.ndarray, int]:
    out = np.full((3, OV, OV), 255, dtype=np.uint8)
    used = 0
    with rasterio.Env(**ENV):
        for it in items:
            with rasterio.open("/vsicurl/" + it["assets"]["data"]["href"]) as ds:
                a = ds.read(out_shape=(3, OV, OV), resampling=rasterio.enums.Resampling.nearest)
            gap = (out == 255).any(axis=0)
            good = (a != 255).all(axis=0)
            m = gap & good
            if m.any():
                out[:, m] = a[:, m]
                used += 1
            if not (out == 255).any(axis=0).any():
                break
    return items[0]["properties"]["proj:bbox"], out, used


def main() -> int:
    by_tile = scenes()
    print(f"{len(by_tile)} tiles, {sum(map(len, by_tile.values()))} scenes in {START}..{END}", file=sys.stderr)
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(composite, by_tile.values()))
    xmin = min(r[0][0] for r in results)
    ymax = max(r[0][3] for r in results)
    xmax = max(r[0][2] for r in results)
    ymin = min(r[0][1] for r in results)
    w, h = round((xmax - xmin) / RES), round((ymax - ymin) / RES)
    grid = np.full((3, h, w), 255, dtype=np.uint8)
    for bbox, arr, _ in results:
        c, r = round((bbox[0] - xmin) / RES), round((ymax - bbox[3]) / RES)
        sub = grid[:, r:r + OV, c:c + OV]
        m = arr != 255
        sub[m] = arr[m]
    out = DERIVED / SCENE_COLLECTION
    out.mkdir(parents=True, exist_ok=True)
    mosaic = out / "mosaic-3035.tif"
    with rasterio.open(mosaic, "w", driver="GTiff", width=w, height=h, count=3, dtype="uint8", nodata=255,
                       crs="EPSG:3035", transform=from_origin(xmin, ymax, RES, RES), compress="deflate",
                       tiled=True) as dst:
        dst.write(grid)
    for b in (1, 2, 3):
        subprocess.run([
            "gdalwarp", "-q", "-overwrite", "-t_srs", "EPSG:3857", "-tr", str(Z10), str(Z10), "-tap",
            "-te", "652000", "5960000", "1680000", "7390000", "-r", "average", "-b", str(b),
            "-srcnodata", "255", "-dstnodata", "255", "-co", "COMPRESS=DEFLATE", "-co", "TILED=YES",
            str(mosaic), str(out / f"values-data-b{b}.tif"),
        ], check=True)
    filled = (grid != 255).all(axis=0).mean()
    print(f"mosaic {w}x{h}, {filled:.1%} of the frame filled, "
          f"{sum(r[2] for r in results)} scenes used", file=sys.stderr)
    (out / "mosaic.json").write_text(json.dumps({"start": START, "end": END, "tiles": len(by_tile),
                                                 "scenes_used": sum(r[2] for r in results)}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
