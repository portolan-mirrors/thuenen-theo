#!/usr/bin/env python3
"""Render each collection's 3:2 thumbnail from its default overview.

    .venv/bin/python tools/thumbnails.py [collection ...]

The frame (centre longitude, centre latitude, width in degrees) is chosen per
collection in FRAMES to show a region where the map has something to say,
and named in docs.THUMB_TITLES. The image is 1024 x 683 px in Web Mercator:
Esri's World Light Gray canvas, then the collection's default RGBA overview
with nearest-neighbour resampling. A render with less coloured area than the
collection's floor fails, and the previous thumbnail is kept. Look at every
image before committing it.
"""
from __future__ import annotations

import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import COLLECTIONS, DERIVED, DOCS, GROUP_OF  # noqa: E402
from renders import RENDER_SPECS  # noqa: E402

W, H = 1024, 683
R = 6378137.0
BASEMAP = """<GDAL_WMS><Service name="TMS"><ServerUrl>https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/${z}/${y}/${x}</ServerUrl></Service>
<DataWindow><UpperLeftX>-20037508.34</UpperLeftX><UpperLeftY>20037508.34</UpperLeftY><LowerRightX>20037508.34</LowerRightX><LowerRightY>-20037508.34</LowerRightY><TileLevel>15</TileLevel><TileCountX>1</TileCountX><TileCountY>1</TileCountY><YOrigin>top</YOrigin></DataWindow>
<Projection>EPSG:3857</Projection><BlockSizeX>256</BlockSizeX><BlockSizeY>256</BlockSizeY><BandsCount>3</BandsCount><UserAgent>portolan-mirrors-thuenen-theo</UserAgent></GDAL_WMS>"""

# (centre lon, centre lat, width in degrees, minimum coloured share)
FRAMES = {
    "crop-type-map-v302": (11.3, 52.0, 2.2, 0.4),
    "crop-type-map-latest": (11.3, 52.0, 2.2, 0.4),
    "hist-crop-type-map": (11.3, 52.0, 2.2, 0.4),
    "grassland-use": (7.9, 53.2, 2.2, 0.2),
    "grassland-age": (7.9, 53.2, 2.2, 0.2),
    "soil-soc-stock": (8.2, 52.7, 2.6, 0.3),
    "soil-soc-content": (8.2, 52.7, 2.6, 0.3),
    "soil-clay-content": (11.8, 51.2, 2.6, 0.3),
    "soil-reflectance-composite": (11.8, 51.2, 2.6, 0.3),
    "winter-cover": (11.6, 52.0, 2.2, 0.3),
    "fractional-cover": (11.6, 52.0, 2.2, 0.3),
    "tree-species": (8.2, 48.2, 1.6, 0.3),
}


def merc(lon: float, lat: float) -> tuple[float, float]:
    return R * math.radians(lon), R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def bounds(lon: float, lat: float, width: float) -> list[float]:
    cx, cy = merc(lon, lat)
    half_w = R * math.radians(width) / 2
    half_h = half_w * H / W
    return [cx - half_w, cy - half_h, cx + half_w, cy + half_h]


def warp(path: str, b: list[float], alg: str, out: Path) -> np.ndarray:
    subprocess.run(["gdalwarp", "-q", "-overwrite", "-t_srs", "EPSG:3857",
                    "-te", *map(str, b), "-ts", str(W), str(H), "-r", alg,
                    path, str(out)], check=True)
    with rasterio.open(out) as ds:
        return ds.read()


def render(cid: str) -> float:
    lon, lat, width, floor = FRAMES[cid]
    overview = DERIVED / cid / f"overview-{RENDER_SPECS[cid][0]['name']}.tif"
    out = DOCS / GROUP_OF[cid] / cid / "thumbnail.png"
    b = bounds(lon, lat, width)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        (tmp / "basemap.xml").write_text(BASEMAP)
        base = warp(str(tmp / "basemap.xml"), b, "bilinear", tmp / "b.tif").transpose(1, 2, 0).astype(np.float32)
        rgba = warp(str(overview), b, "near", tmp / "o.tif").transpose(1, 2, 0).astype(np.float32)
    alpha = rgba[..., 3:4] / 255
    img = base[..., :3] * (1 - alpha) + rgba[..., :3] * alpha
    cover = float((alpha[..., 0] > 0).mean())
    if cover < floor:
        raise SystemExit(f"{cid}: only {cover:.0%} of the frame is coloured (floor {floor:.0%}); "
                         "keeping the previous thumbnail")
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img.astype(np.uint8)).save(out, optimize=True)
    print(f"{cid}: {cover:.0%} coloured, {out.stat().st_size / 1e3:.0f} kB", file=sys.stderr)
    return cover


def main() -> int:
    for cid in sys.argv[1:] or COLLECTIONS:
        render(cid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
