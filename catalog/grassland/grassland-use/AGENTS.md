# grassland-use: agent guide

Annual grassland mowing maps since 2017. One item per year, asset `data`:
a 10 m int16 COG with seven bands, nodata -9999 on every band.

| Band | Name | Meaning |
|---|---|---|
| 1 | `mowing_count` | number of detected mowing events |
| 2 to 7 | `mowing_doy_1` to `mowing_doy_6` | day of year of the first to sixth event |

- **Counts above six.** `mowing_count` reaches 7 in a few pixels (measured
  on the 2025 overview grid: 254 of 15.3 million cells), but only six date
  bands exist, so the seventh date is not stored.
- **Extent.** Every pixel that was permanent grassland, cultivated grassland
  or fallow land in any year 2017 to 2023 of the crop type maps. That
  overstates any one year's grassland; mask with that year's
  `crop-type-map-v302` item first (ThEO's description).
- The default style colours `mowing_count`; a second style,
  `first-mowing`, colours `mowing_doy_1`, with 0 as "no mowing event". Both
  overviews are drawn by mode resampling. In the 2025 map at 10 m, 0 in
  `mowing_doy_1` occurs exactly where `mowing_count` is 0, and the first
  dates start at day 102 (measured on a 10 km window near (4505000,
  3105000)).

Mowing count and first-cut date at one point, by range read:

```python
import rasterio

href = "https://eodata.thuenen.de/cog/grassland-use/GLU_GER_2025_SUM_DOY_v2_COG.tif"
with rasterio.open(href) as ds:
    count, first = next(ds.sample([(4508225, 3108715)], indexes=[1, 2]))
print(count, first)
```

This prints `2 182`: two mowing events in 2025, the first on day 182
(1 July). Outside grassland both bands are -9999.
