# Decisions

Why the mirror is shaped as it is. Dated 2026-12-25 unless noted.

## No official Portolan catalog exists

Before building, the registry, Source Cooperative and `eodata.thuenen.de`
were checked for a Thünen-published Portolan or static STAC catalog. There
is none: `https://eodata.thuenen.de/catalog.json` answers 404, and ThEO
publishes only its STAC API, which is this mirror's upstream.

## All twelve collections

portolan-data#191 lists ten collections. ThEO's API lists twelve: it also
has `tree-species` and `winter-cover`, both `CC-BY-4.0` like the rest, and
the sync's change detection is per collection anyway. Leaving two out would
make "a mirror of ThEO" untrue for no saving, so all twelve are mirrored.

## Link in place, never copy

ThEO's COG server sends `Access-Control-Allow-Origin: *` and answers
`Range` requests with 206, on a `GET` and on an `OPTIONS` preflight
(probed 2026-12-25 on `/cog/soil_clay/clay.tif` and a Fractional Cover
scene). So browsers and GDAL read ThEO directly, and a copy (about 90 GB of
national maps plus 1.47 TB of scenes) would buy nothing but cost.

ThEO's PNG thumbnails (`/thumbnails/...`) answer 206 with no CORS header, so
a browser cannot draw them. They are dropped; every collection ships a
framed thumbnail of its own.

## Checksums from full reads

ThEO's ETags are nginx's `"mtime-size"` form, not content hashes. The 106
national files were each read once with parallel ranged GETs to compute
SHA-256 (`tools/checksums.py`). The sync re-hashes a file only when its
HEAD shows a new size, ETag or Last-Modified. The Fractional Cover scenes
(394,271 files, 1.47 TB) carry ThEO's `file:size` and no checksum.

## Single-file collections

`grassland-age` and `soil-reflectance-composite` are one COG each. That COG
is a collection-level asset, with no item, so the browser and agents find
the data at the collection and there is no one-row `items.parquet`. The
three soil property maps have two COGs each (prediction and uncertainty);
Portolan wants several rasters on an item (rashid PTL-COL-004), so they
keep ThEO's single item and an `items.parquet` of one row.

## Fractional Cover as a year-partitioned scene index

394,271 scenes are too many for one STAC JSON item each, and they are
single dates on a fixed tile grid, best queried as a table. Each year is a
hive partition `index/year=YYYY/items.parquet` holding ThEO's items as
stac-geoparquet, unchanged except for the thumbnail asset (no CORS),
`proj:epsg` rewritten as `proj:code`, and the band `raster:scale` (0.01)
that ThEO states in its collection `item_assets` but omits from items. A STAC item per year carries the
partition as its `index` asset with `table:columns`. This follows the
earth-index and satellogic-earthview mirrors. A daily incremental sync
keeps it current.

## The `latest` collection kept apart from `v302`

`crop-type-map-latest` links the same files as `crop-type-map-v302` for
every finalized year. Both are kept because ThEO keeps both and their
contracts differ: v302 is final and citable, latest includes a preliminary
map that changes in place. The guides say which to cite.

## Overviews and renders

Every map gets a z10 Web Mercator RGBA overview COG (about 150 m) and a
MapLibre style over it, in ThEO's `color_hint` class colours where ThEO
gives them and in a ramp with breaks measured from the data otherwise.
Each data asset also has a `render` with explicit colormap stops, so the
data browser draws the full-resolution COG when zoomed in. The Fractional
Cover overview is one July to August 2025 mosaic of the newest valid
observation per pixel, labelled as a picture, not data.

## FTW overlap

Fields of The World's harmonized field data includes `de_thuenen`: field
polygons derived from Thünen's earlier 2017 to 2021 crop type maps
(Blickensdörfer et al. 2022, Zenodo 10619783). That is a different product
(vector fields, older model), so it is linked as `related` rather than
treated as a duplicate.

## Daily sync

Fractional Cover gained 363 updated items on the day of the harvest. A
daily run costs 13 requests when nothing changed, so daily is cheap enough
and keeps the scene index within a day of ThEO.

## Legend breaks

The soil legends use breaks chosen from distributions measured on the z10
overview grids (average-resampled, so extremes are damped), 2026-12-25:

| Map | p25 | median | p75 | p99 | min | max | Breaks |
|---|---|---|---|---|---|---|---|
| SOC stock, Mg/ha | 48 | 58 | 72 | 145 | 11 | 226 | 35, 40, 50, 60, 75, 100, 130 |
| SOC content, g/kg | 11 | 15 | 19 | 43 | 1 | 116 | 8, 10, 12, 15, 20, 25, 35 |
| Clay, mass % | 7 | 15 | 23 | 51 | -13 | 68 | 5, 10, 15, 20, 25, 30, 40 |

SOC stock uses a light-to-dark brown ramp and SOC content a yellow-green-blue
ramp, so the two related maps do not look alike side by side.

The first-mowing style (grassland-use band 2) uses month and mid-month
breaks, days 121, 135, 152, 166, 182, 213 and 244, over the 2025
distribution measured on the mode-resampled z10 grid: p5 128, p25 138,
median 164, p75 182, p95 263, with 21 % of grassland cells at 0 (no event).
It is mode-resampled because an average of dates is not a date.

Uncertainty values are mostly 1 to 6 in all three, so their breaks start
at 2. The render extension needs `colormap` as an object, so each soil
render is a value table over 1,024 integers (0 to 1,023; clay -200 to
823). Grassland age is more than half 0 ("before 1990") and draws that
class in grey-brown; the years 1990 to 2023 use viridis. The reflectance
composite is stretched 0 to 2,500 on bands 3, 2, 1 (red p98 on the grid:
2,044), Fractional Cover 0 to 100 percent on soil, pv, npv.
