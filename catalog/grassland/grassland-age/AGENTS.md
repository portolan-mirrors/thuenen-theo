# grassland-age: agent guide

One map, so the COG is a collection asset (`data`), with no item: a 30 m
int16 COG in EPSG:3035, 30,000 rows by 22,000 columns, nodata -32768.

- **Values are years.** Each pixel holds the year of the last land-use change
  on grassland, 1990 to 2023. Grassland age in year Y is Y minus the value.
- **0 is a value, not nodata.** It means grassland already before 1990.
  Measured on the overview grid, 62 % of the grassland cells are 0.
- **Extent.** All areas used as permanent or temporary grassland in 2017 to
  2023 according to the crop type maps, so temporary grassland in crop
  rotations shows very recent years (ThEO's description).

Share of grassland changed since 2015, from the COG's internal overview
(about 1 km pixels), without reading the full file:

```python
import numpy as np, rasterio

href = "https://eodata.thuenen.de/cog/grassland_age/grassland_age.tif"
with rasterio.open(href, overview_level=4) as ds:
    a = ds.read(1)
v = a[a != -32768]
print(round(float((v >= 2015).mean()), 3))
```
