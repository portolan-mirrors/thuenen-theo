# fractional-cover: agent guide

The Fractional Cover Time Series: for every clear Landsat or Sentinel-2
observation of German cropland since 2017, the shares of green vegetation
(`pv`), crop residues (`npv`) and bare soil (`soil`). ThEO publishes it as
single-date scenes on the 30 km FORCE grid since 2017, a few megabytes each.
The year index counts them, per year:

```sql
INSTALL httpfs; LOAD httpfs;
SELECT id, assets."index"."table:row_count" AS scenes, "thuenen:tiles" AS tiles,
       "thuenen:last_observation" AS last_observation
FROM read_parquet('https://data.source.coop/portolan-mirrors/thuenen-theo/cropland-cover/fractional-cover/items.parquet')
ORDER BY id;
```

One row per year from `fractional-cover-2017`; the last row's
`last_observation` is the newest scene the mirror holds.

## How this mirror indexes it

Too many scenes for one STAC item each. Instead:

- `index/year=YYYY/items.parquet`: one stac-geoparquet row per ThEO item
  observed in that year (hive partition; `year` is in the path only). Each
  row is ThEO's item minus its thumbnail, with `proj:epsg` rewritten to
  `proj:code` and the band scale filled in (below).
- one STAC item per year (`fractional-cover-YYYY`) whose `index` asset is
  that partition, with `table:columns` describing every column;
- `items.parquet`: one row per year item.

A scene COG has 3000 x 3000 pixels of 10 m in EPSG:3035 and three uint8
bands, `npv`, `pv`, `soil`, nodata 255. The values are percent:
`raster:scale` is 0.01 in ThEO's collection `item_assets` and in the GeoTIFF
header. ThEO's items omit it, so this mirror copies it into each row's
bands. ThEO's description says the fractions sum to
1; in the stored integers they sum to 98 or 99 (measured in a 1 km window
of `X0061_Y0044` on 2025-07-19). Each COG has internal overviews at 1/2,
1/4 and 1/8 (80 m). Scene files carry ThEO's `file:size` and no checksum:
this mirror does not download the archive to hash it.

The index is updated daily: the sync merges every item whose `updated`
moved since the last run. In the first harvest (2026-12-25) every item ThEO
had updated since 2026-12-24 was observed after 2026-11-01, so in practice
the updates are new scenes. The overview is a fixed July to August 2025 mosaic, newest valid
observation first, at 80 m; it is a picture, not data.

## Recipes

Scenes of one tile in a date window, from the year partition (DuckDB):

```sql
INSTALL httpfs; LOAD httpfs;
SELECT id, datetime, platform, assets.data.href AS href
FROM read_parquet('https://data.source.coop/portolan-mirrors/thuenen-theo/cropland-cover/fractional-cover/index/year=2025/items.parquet')
WHERE "force:tile" = 'X0061_Y0044'
  AND datetime BETWEEN '2025-07-01' AND '2025-07-31'
ORDER BY datetime;
```

Every year at once, by the hive key. DuckDB cannot expand a glob over
HTTPS, so this reads the bucket behind Source Cooperative
(`partition:glob`), which lists anonymously:

```sql
INSTALL httpfs; LOAD httpfs;
CREATE SECRET (TYPE s3, PROVIDER config, REGION 'us-west-2');
SELECT year, count(*) AS scenes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/thuenen-theo/cropland-cover/fractional-cover/index/year=*/items.parquet',
                  hive_partitioning = true)
GROUP BY year ORDER BY year;
```

It returns one row per year since 2017.

Tile `X0061_Y0044` covers EPSG:3035 x 4,286,026 to 4,316,026 and y
3,224,920 to 3,254,920, around Hannover. Read one scene's fractions in a
1 km window south of the city:

```python
import rasterio
from rasterio.windows import from_bounds

href = "https://eodata.thuenen.de/cog/fractional-cover/X0061_Y0044/20250719_sen2a_fractional_cover.tif"
with rasterio.open(href) as ds:
    npv, pv, soil = ds.read(window=from_bounds(4300000, 3240000, 4301000, 3241000, ds.transform), masked=True)
print(float(pv.mean()), float(soil.mean()))  # percent
```

## Quirks

- **Footprints are whole tiles.** `geometry` and `bbox` are the 30 km
  tile, not the cropland in it; filter by `force:tile` for one place.
- **Several scenes per date.** Two satellites can observe the same tile on
  one day (for example 2025-07-19, Sentinel-2A and 2B on `X0061_Y0044`);
  ids differ by sensor.
- **Landsat 7 and Sentinel-2C.** `platform` takes six values: sentinel-2a,
  sentinel-2b, sentinel-2c, landsat-7, landsat-8, landsat-9.
- **Mostly nodata.** Only cropland observed clear is valid: 12 % of the
  pixels of the sampled scene. Mask 255 before any mean.
