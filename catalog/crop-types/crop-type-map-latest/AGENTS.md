# crop-type-map-latest: agent guide

ThEO's continuously updated crop type timeline: the finalized v302 years
plus a preliminary map of the current season. One item per year
(`crop-type-map-latest-<year>`), asset `data`, the same 10 m uint16 class
codes, grid and 25 classes as `crop-type-map-v302`, nodata 0.

- **Same files.** For every finalized year the `data` href, size and
  checksum equal those of the v302 item of that year. Only the newest year
  differs: its file name carries the processing state, for example
  `CTM_GER_2026_rst_v302_2026_09_COG.tif` (September 2026).
- **Not reproducible.** ThEO revises the preliminary map as observations
  arrive and replaces the file. The daily sync of this mirror picks up the
  new href and recomputes its checksum. Record the href you used.

Which file is preliminary, from the item index:

```sql
INSTALL httpfs; LOAD httpfs;
SELECT id, assets.data.href AS href,
       NOT regexp_matches(assets.data.href, '_v302_COG\.tif$') AS preliminary
FROM read_parquet('https://data.source.coop/portolan-mirrors/thuenen-theo/crop-types/crop-type-map-latest/items.parquet')
ORDER BY id DESC LIMIT 1;
```

It returns the newest year and whether its map is preliminary. At the
2026-12-25 harvest that was `crop-type-map-latest-2026`, preliminary; a
year that ThEO has finalized links the v302 file and gives `false`.
