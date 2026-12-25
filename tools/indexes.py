"""The stac-geoparquet files: each collection's items.parquet and the scene index.

``write_items_parquet`` mirrors a collection's item JSON (PORTO-FMT-040..042).
``write_scene_partitions`` writes Fractional Cover's scenes as one Hive
partition per calendar year, ``index/year=<YYYY>/items.parquet``, one row per
ThEO item, and returns what the year items need to say about each partition.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urljoin

import pyarrow as pa
import pyarrow.parquet as pq
from stac_geoparquet.arrow import parse_stac_items_to_arrow, to_parquet

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import PUBLIC_BASE, UPSTREAM  # noqa: E402


def absolute_links(rel_path: str, item: dict) -> dict:
    """A row's links must resolve from anywhere, not from the item's folder."""
    base = f"{PUBLIC_BASE}/{rel_path}"
    out = copy.deepcopy(item)
    for l in out["links"]:
        if "://" not in l["href"]:
            l["href"] = urljoin(base, l["href"])
    for a in out["assets"].values():
        if "://" not in a["href"]:
            a["href"] = urljoin(base, a["href"])
    return out


def write_items_parquet(path: Path, built: list[tuple[str, dict]]) -> pq.ParquetFile:
    table = parse_stac_items_to_arrow([absolute_links(p, i) for p, i in built])
    path.parent.mkdir(parents=True, exist_ok=True)
    to_parquet(table, path)
    pf = pq.ParquetFile(path)
    if pf.metadata.num_rows != len(built):
        raise SystemExit(f"{path}: {pf.metadata.num_rows} rows for {len(built)} items")
    return pf


def scene_row(item: dict, band_template: list[dict] | None = None) -> dict:
    """ThEO's item as published, minus its thumbnail, projection keys in v2 form.

    ThEO's scene items omit the band scale that its collection's item_assets
    state (0.01); `band_template` (those item_assets bands) fills raster:scale
    and raster:offset into bands of the same name that lack them.
    """
    it = copy.deepcopy(item)
    it["assets"] = {k: v for k, v in it["assets"].items() if "thumbnail" not in v.get("roles", [])}
    if band_template and "data" in it["assets"]:
        tmpl = {b["name"]: b for b in band_template}
        for b in it["assets"]["data"].get("bands", []):
            for k in ("raster:scale", "raster:offset"):
                if k not in b and k in tmpl.get(b.get("name"), {}):
                    b[k] = tmpl[b["name"]][k]
    p = it["properties"]
    if "proj:epsg" in p:
        p["proj:code"] = f"EPSG:{p.pop('proj:epsg')}"
    t = p.get("proj:transform")
    if isinstance(t, list) and len(t) == 9:
        p["proj:transform"] = t[:6]
    exts = [e for e in it.get("stac_extensions", []) if "/projection/" not in e]
    it["stac_extensions"] = sorted(set(exts) | {"https://stac-extensions.github.io/projection/v2.0.0/schema.json"})
    return it


# Rows per Parquet row group in a scene partition: small enough that a query
# for one place skips most of a year (rashid PTL-DAT-006), large enough to
# keep the footer small.
SCENE_ROW_GROUP = 2000


def hilbert(x: int, y: int, order: int = 8) -> int:
    """Distance of grid cell (x, y) along a Hilbert curve of 2**order cells a side."""
    d, s = 0, 1 << (order - 1)
    while s:
        rx, ry = int(x & s > 0), int(y & s > 0)
        d += s * s * ((3 * rx) ^ ry)
        if ry == 0:
            if rx == 1:
                x, y = s - 1 - x, s - 1 - y
            x, y = y, x
        s >>= 1
    return d


def tile_key(tile: str) -> int:
    """Hilbert order of a FORCE tile id, `X0061_Y0044`."""
    xs, ys = tile.split("_")
    return hilbert(int(xs[1:]), int(ys[1:]))


def write_scene_partitions(cid: str, outdir: Path, band_template: list[dict] | None = None) -> list[dict]:
    by_year: dict[str, list[str]] = {}
    with (UPSTREAM / "items" / f"{cid}.jsonl").open() as fh:
        for line in fh:
            # datetime is a top-level property; the id is <tile>-<yyyymmdd>-<sensor>-...
            item = json.loads(line)
            by_year.setdefault(item["properties"]["datetime"][:4], []).append(line)
    years = []
    for year, lines in sorted(by_year.items()):
        items = [scene_row(json.loads(l), band_template) for l in lines]
        # Tile by tile along a Hilbert curve, then by date: neighbouring
        # tiles share row groups, and one tile's scenes are contiguous.
        items.sort(key=lambda i: (tile_key(i["properties"]["force:tile"]), i["properties"]["datetime"], i["id"]))
        out = outdir / f"year={year}" / "items.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        table = parse_stac_items_to_arrow(items).read_all()
        # to_parquet writes each record batch as one row group.
        to_parquet(pa.RecordBatchReader.from_batches(table.schema, table.to_batches(max_chunksize=SCENE_ROW_GROUP)), out)
        rows = pq.ParquetFile(out).metadata.num_rows
        if rows != len(items):
            raise SystemExit(f"{out}: {rows} rows for {len(items)} items")
        bb = [min(i["bbox"][0] for i in items), min(i["bbox"][1] for i in items),
              max(i["bbox"][2] for i in items), max(i["bbox"][3] for i in items)]
        years.append({
            "year": year, "rows": rows, "bbox": [round(v, 6) for v in bb],
            "tiles": len({i["properties"].get("force:tile") for i in items}),
            "first": min(i["properties"]["datetime"] for i in items),
            "last": max(i["properties"]["datetime"] for i in items),
            "max_updated": max(i["properties"].get("updated", "") for i in items),
            "bytes": sum(i["assets"]["data"].get("file:size", 0) for i in items),
            "digest": hashlib.sha256("".join(sorted(lines)).encode()).hexdigest(),
        })
        print(f"  {cid} {year}: {rows} scenes", file=sys.stderr)
    return years


SCENE_NOTES = {
    "type": "STAC object type, `Feature` in every row.",
    "stac_version": "STAC version of ThEO's item.",
    "stac_extensions": "Extension schemas of the item (projection given as v2.0.0, as this mirror rewrites `proj:epsg` to `proj:code`).",
    "id": "ThEO's item id, `<FORCE tile>-<yyyymmdd>-<sensor>-fractional-cover`, for example `X0061_Y0044-20250704-sen2b-fractional-cover`. Unique within the collection.",
    "geometry": "Footprint of the 30 km FORCE tile in longitude and latitude (OGC:CRS84), as ThEO wrote it.",
    "bbox": "Bounding box of `geometry` in degrees, the GeoParquet covering column.",
    "links": "ThEO's links: `self` (the item in ThEO's STAC API), `collection`, `parent`, `root` and `cite-as`.",
    "assets": "`data`: the scene's COG on eodata.thuenen.de (`href`), with its `bands` (npv, pv, soil; uint8, nodata 255, `raster:scale` 0.01, so values are percent) and `file:size`. ThEO's items omit the scale; this mirror copies it from ThEO's collection `item_assets`. ThEO's PNG thumbnail is left out: it sends no CORS header.",
    "collection": "`fractional-cover`.",
    "datetime": "Date of the satellite observation (UTC midnight).",
    "created": "When ThEO created the item.",
    "updated": "When ThEO last updated the item. The daily sync reads items whose `updated` is newer than the last run.",
    "gsd": "Ground sample distance in metres, 10.",
    "platform": "Satellite: `sentinel-2a`, `sentinel-2b`, `sentinel-2c`, `landsat-7`, `landsat-8` or `landsat-9`.",
    "instruments": "Sensor list, for example `[\"msi\"]`.",
    "constellation": "`sentinel-2` or `landsat`.",
    "force:tile": "FORCE grid tile, `X<col>_Y<row>`, 30 km by 30 km in EPSG:3035. Join key between scenes of one place.",
    "proj:code": "`EPSG:3035`, ETRS89-extended / LAEA Europe.",
    "proj:bbox": "Tile bounds in EPSG:3035 metres.",
    "proj:shape": "Raster size, `[3000, 3000]`.",
    "proj:transform": "Affine transform in EPSG:3035 (first six coefficients).",
    "proj:geometry": "Tile footprint in EPSG:3035.",
    "sci:doi": "DOI of the method paper (Lobert et al., 2025).",
    "sci:publications": "The publications ThEO lists for the product.",
}


def scene_columns(part: Path) -> list[dict]:
    schema = pq.ParquetFile(part).schema_arrow
    out = []
    for f in schema:
        out.append({"name": f.name, "type": str(f.type).split("<")[0],
                    "description": SCENE_NOTES.get(f.name, f"ThEO's `{f.name}` property, copied unchanged.")})
    return out
