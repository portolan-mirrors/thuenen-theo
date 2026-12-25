# AGENTS.md: Thünen Earth Observation (ThEO) mirror

Guidance for agents and scripts reading this catalog. Every claim here is
quoted from ThEO's STAC API or measured from the files; each query below was
run against the published catalog before it was written down.

Root: `https://data.source.coop/portolan-mirrors/thuenen-theo/catalog.json`.
Upstream: ThEO's STAC API, `https://eodata.thuenen.de/stac/api/v1/`, run by
the Thünen Institute. Licence: CC BY 4.0 on every collection.

## What is where

| Group | Collections | Layout |
|---|---|---|
| `crop-types/` | `crop-type-map-v302`, `crop-type-map-latest`, `hist-crop-type-map` | one item per year; `hist-crop-type-map` in decade subcatalogs |
| `grassland/` | `grassland-use` (items per year), `grassland-age` (single file) | |
| `soil/` | `soil-soc-stock`, `soil-soc-content`, `soil-clay-content` (one item each: prediction and uncertainty), `soil-reflectance-composite` (single file) | a single-file collection carries its COG as a collection asset |
| `cropland-cover/` | `winter-cover` (items per year), `fractional-cover` (scene index) | |
| `forest/` | `tree-species` | one item per period |

Each group's AGENTS.md says which collection answers which question.

## The data stays on Thünen's server

Every `data` asset href is a COG on `https://eodata.thuenen.de/cog/...`. The
server answers cross-origin range requests (`Access-Control-Allow-Origin: *`,
status 206), so GDAL, rasterio and browsers read windows without downloading
the file. Each linked COG carries `file:size` and an SHA-256 `file:checksum`
this mirror computed by reading the file, except the Fractional Cover scenes,
which carry the size ThEO states (see that collection's guide).

All rasters are EPSG:3035 (ETRS89-extended / LAEA Europe, metres). Grids, from
each item's `proj:transform`:

- the 10 m crop type, grassland use, winter cover and soil maps share the
  origin (4016026.363, 3554919.608) and stack pixel for pixel; `proj:shape`
  says how many rows each has (90,000, or 84,000 for the soil maps);
- `grassland-age` is 30 m on that same origin;
- `hist-crop-type-map` is 30 m with its own origin, (4031326.363, 3551469.608);
- `tree-species` is 10 m with origin (4016026.25, 3554919.5): 0.11 m off the
  other 10 m grids, so resample before you stack it with them.

## Recipes

Find the files with DuckDB, straight from an item index over HTTPS:

```sql
INSTALL httpfs; LOAD httpfs;
SELECT id, datetime, assets.data.href AS href, assets.data."file:size" AS bytes
FROM read_parquet('https://data.source.coop/portolan-mirrors/thuenen-theo/crop-types/crop-type-map-v302/items.parquet')
ORDER BY datetime;
```

Read one window of a COG with a range read, here 1 km east of Braunschweig
from the 2025 crop type map. Coordinates are EPSG:3035 metres:

```python
import rasterio
from rasterio.windows import from_bounds

href = "https://eodata.thuenen.de/cog/crop_type_map_v302/CTM_GER_2025_rst_v302_COG.tif"
with rasterio.open(href) as ds:
    win = from_bounds(4365000, 3245000, 4366000, 3246000, ds.transform)
    codes = ds.read(1, window=win)
print(codes.shape)  # (100, 100): 10 m pixels; values are class codes
```

GDAL fetches 98 KB of the 750 MB file for this. Most of this window is 0
(nodata: outside the agricultural area); the commonest
classes in it are 1611 (peas) and 1101 (winter wheat).

Decode the codes with the item's `classification:classes` (value, name,
title, colour, and ThEO's pixel count per class for that year):

```python
import json, urllib.request

url = ("https://data.source.coop/portolan-mirrors/thuenen-theo/crop-types/"
       "crop-type-map-v302/crop-type-map-v302-2025/crop-type-map-v302-2025.json")
item = json.load(urllib.request.urlopen(url))
classes = {c["value"]: c["title"] for c in item["assets"]["data"]["classification:classes"]}
print(classes[1101])  # Winter wheat
```

Fractional Cover is indexed by year: query the scene index, then read the
COGs you need (see `cropland-cover/fractional-cover/AGENTS.md`).

## Quirks that give silently wrong answers

- Nodata differs by product: 0 for all crop type maps, 255 for winter
  cover, tree species, the historical `cso` counts and the Fractional Cover scenes, -32768 for the soil
  maps and grassland age, -9999 for grassland use. Each band states its own
  `nodata`; mask it before any statistic.
- `crop-type-map-latest` changes in place: its newest year is a preliminary
  map that ThEO revises. Cite `crop-type-map-v302` for finalized years. The
  finalized years of both link the same files.
- `grassland-age` uses 0 for "grassland already before 1990", not nodata.
- Scaled values: the soil reflectance composite is int16 reflectance times
  10,000 (`raster:scale` 0.0001); the Fractional Cover bands are percent
  (uint8, `raster:scale` 0.01). The other maps are unscaled.
- Overview assets (`overview-*.tif`) are colour pictures in EPSG:3857 for
  maps, not data. Use the `data` and `uncertainty` assets for numbers.
