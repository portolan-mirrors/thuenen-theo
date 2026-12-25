#!/usr/bin/env python3
"""Warp the newest item of each national collection to a Web Mercator grid.

    .venv/bin/python tools/warp_values.py [collection ...]

Writes ``derived/<id>/values-<asset>.tif``: the upstream values (class codes,
years, contents) on the zoom-10 Web Mercator grid (152.87 m at the equator,
about 94 m over Germany), read from the upstream COG's own internal
overviews. Classes are resampled by mode, continuous values by average.
``tools/overviews.py`` paints these into the RGBA overview COGs, and
``tools/legend_stats.py`` measures them to place the colour breaks.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import COLLECTIONS, DERIVED, SCENE_COLLECTION  # noqa: E402
from renders import RENDER_SPECS, source_item  # noqa: E402

Z10 = 156543.03392804097 / 2 ** 10  # metres per pixel at zoom 10
# Germany's bbox from ThEO's collections, snapped outward to the z10 grid in
# tools/renders.py's mercator_window.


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
    env = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "5",
           "GDAL_HTTP_RETRY_DELAY": "5", "VSI_CACHE": "TRUE", "VSI_CACHE_SIZE": "500000000",
           "PATH": "/usr/bin:/bin"}
    subprocess.run(cmd, check=True, env=env)
    tmp.replace(out)


def main() -> int:
    targets = sys.argv[1:] or [c for c in COLLECTIONS if c != SCENE_COLLECTION]
    for cid in targets:
        item = source_item(cid)
        for spec in RENDER_SPECS[cid]:
            asset = item["assets"][spec["asset"]]
            bands = spec.get("bidx") or [spec.get("band", 1)]
            for b in bands:
                out = DERIVED / cid / f"values-{spec['asset']}-b{b}.tif"
                if out.exists():
                    continue
                nodata = asset["bands"][b - 1]["nodata"]
                resampling = "mode" if spec["kind"] in ("classes", "discrete") else "average"
                print(f"{cid}: {spec['asset']} band {b} ({resampling})", file=sys.stderr)
                warp(asset["href"], out, b, resampling, nodata)
    return 0


if __name__ == "__main__":
    sys.exit(main())
