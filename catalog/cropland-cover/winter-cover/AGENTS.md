# winter-cover: agent guide

The dominant cover of cropland in each winter (October to January). One
item per year, `winter-cover-<year>`, asset `data`: a 10 m uint8 COG of four
classes, nodata 255.

| Value | Class |
|---|---|
| 1 | Winter crop |
| 2 | Residue cover |
| 3 | Bare soil |
| 4 | Green cover |

- **Which winter.** The item year is the autumn the winter starts in:
  `winter-cover-2025` is the winter 2025/26. ThEO's items span 1 January to
  31 December of that year, so a date filter on `datetime` will not find the
  January part.
- ThEO's `classification:classes` here carries no pixel counts, unlike the
  crop type maps.

Class shares for one winter from the 160 m internal overview:

```python
import numpy as np, rasterio

href = "https://eodata.thuenen.de/cog/winter_cover/cc_metrics_2025_winter_cover.tif"
with rasterio.open(href, overview_level=3) as ds:
    a = ds.read(1)
v, n = np.unique(a[a != 255], return_counts=True)
print(dict(zip(v.tolist(), (n / n.sum()).round(3).tolist())))
```
