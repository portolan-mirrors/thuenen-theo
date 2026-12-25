#!/usr/bin/env python3
"""Paint each collection's zoom-10 value grid into an RGBA overview COG.

    .venv/bin/python tools/overviews.py [collection ...]

Reads ``derived/<id>/values-*.tif`` (tools/warp_values.py, or
tools/fc_mosaic.py for Fractional Cover) and writes
``derived/<id>/overview-<render>.tif``: 8-bit RGBA, Web Mercator,
GoogleMapsCompatible tiling at zoom 10, alpha 0 outside the data, with the
colours of tools/renders.py. Its pixels are colours, not values.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


import rasterio

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import COLLECTIONS, DERIVED, SCENE_COLLECTION, load_collections  # noqa: E402
from renders import RENDER_SPECS, paint, source_item, spec_digest  # noqa: E402


def values_path(cid: str, asset: str, band: int) -> Path:
    return DERIVED / cid / f"values-{asset}-b{band}.tif"


def build(cid: str, spec: dict, item: dict) -> Path:
    asset = item["assets"][spec["asset"]]
    bands = spec.get("bidx") or [spec.get("band", 1)]
    arrays = []
    for b in bands:
        with rasterio.open(values_path(cid, spec["asset"], b)) as ds:
            arrays.append(ds.read(1))
            profile = ds.profile
            nodata = ds.nodata
    rgba = paint(spec, asset, arrays, nodata)
    if not (rgba[3] > 0).any():
        raise SystemExit(f"{cid}/{spec['name']}: the overview is empty")
    out = DERIVED / cid / f"overview-{spec['name']}.tif"
    raw = out.with_suffix(".raw.tif")
    profile.update(count=4, dtype="uint8", nodata=None, compress="deflate", photometric="RGB")
    with rasterio.open(raw, "w", **profile) as dst:
        dst.write(rgba)
        dst.colorinterp = [rasterio.enums.ColorInterp.red, rasterio.enums.ColorInterp.green,
                           rasterio.enums.ColorInterp.blue, rasterio.enums.ColorInterp.alpha]
    resampling = "AVERAGE" if spec["kind"] == "rgb" else "NEAREST"
    subprocess.run([
        "gdal_translate", "-q", "-of", "COG",
        "-co", "TILING_SCHEME=GoogleMapsCompatible", "-co", "ZOOM_LEVEL=10",
        "-co", "COMPRESS=DEFLATE", "-co", "PREDICTOR=2",
        "-co", "RESAMPLING=NEAREST", "-co", f"OVERVIEW_RESAMPLING={resampling}",
        "-co", "STATISTICS=YES", "-co", "ADD_ALPHA=NO", "-colorinterp", "red,green,blue,alpha",
        str(raw), str(out),
    ], check=True)
    raw.unlink()
    out.with_suffix(".spec").write_text(spec_digest(spec) + "\n")
    with rasterio.open(out) as ds:
        alpha = ds.read(4, out_shape=(ds.height // 8, ds.width // 8))
    print(f"{cid}/{spec['name']}: {out.stat().st_size / 1e6:.1f} MB, "
          f"{(alpha > 0).mean():.1%} of the frame drawn", file=sys.stderr)
    return out


def main() -> int:
    for cid in sys.argv[1:] or COLLECTIONS:
        if cid == SCENE_COLLECTION:
            # The mosaic has no single source item; band metadata comes from item_assets.
            item = {"id": "mosaic", "assets": {"data": load_collections()[cid]["item_assets"]["data"]}}
        else:
            item = source_item(cid)
        for spec in RENDER_SPECS[cid]:
            build(cid, spec, item)
    return 0


if __name__ == "__main__":
    sys.exit(main())
