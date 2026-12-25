# hist-crop-type-map: agent guide

Historical annual crop type maps since 1990, 30 m, 14 harmonized classes
(model v101). One item per year, grouped in decade subcatalogs (`1990s/`,
`2000s/`, ...); `items.parquet` lists them all.

Each item has two assets:

- `crop_type`: uint16 class codes, nodata 0. Codes: 110 winter cereals, 120
  summer cereals, 130 maize, 200 grassland, 1401 potato, 1402 sugar beet,
  1501 rapeseed, 1502 sunflower, 1601 legumes, 1603 horticultural crops, 3003
  fallow land, 4001 vineyards, 4002 hops, 4003 plantation. Codes 200,
  1401, 1402, 1501, 1502, 1603, 3003 and 4001 to 4003 also occur in v302, but
  not always with the same meaning: 200 is all grassland here and permanent
  grassland in v302, 1501 is rapeseed here and winter rapeseed in v302, 1603
  is horticultural crops here and vegetables in v302. Codes 110, 120, 130
  and 1601 exist only here. Compare classes by title, not by code.
- `cso`: 12 uint8 bands, `cso_1` to `cso_12`, the clear-sky observation count
  per month (nodata 255). Roles `data` and `quality`: a low count means a
  less reliable class.

The grid is 30 m, 28,913 rows by 21,373 columns, origin
(4031326.363, 3551469.608) in EPSG:3035: not the 10 m v302 grid.

Years and files:

```sql
INSTALL httpfs; LOAD httpfs;
SELECT id, assets.crop_type.href AS crop_type, assets.cso.href AS cso
FROM read_parquet('https://data.source.coop/portolan-mirrors/thuenen-theo/crop-types/hist-crop-type-map/items.parquet')
ORDER BY id LIMIT 3;
```

ThEO reports 85 to 93 % overall accuracy for 2010 to 2022. Its training samples are
farmers' crop declarations of 2006 to 2022, applied to every mapped year since 1990.
