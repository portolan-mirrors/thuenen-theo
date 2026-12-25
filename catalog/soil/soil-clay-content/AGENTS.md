# soil-clay-content: agent guide

Clay content of cropland topsoils (0 to 30 cm), mass %. One item,
`soil-clay-content`, with two COGs: `data` (int16, 10 m, nodata -32768) and
`uncertainty` (95 % prediction interval, mass %). Same grid as the other
soil maps.

- **Negative values exist.** The model predicts a few values below 0 (the
  overview grid's minimum is -13; 0.003 % of its cells are negative). Clip
  to 0 before computing texture classes.
- On the overview grid, half the cells lie between 7 and 23 mass %, the
  maximum is 68.

Clip and summarise a window:

```python
import numpy as np, rasterio
from rasterio.windows import from_bounds

href = "https://eodata.thuenen.de/cog/soil_clay/clay.tif"
with rasterio.open(href, overview_level=3) as ds:
    a = ds.read(1, window=from_bounds(4440000, 3100000, 4460000, 3120000, ds.transform))
v = np.clip(a[a != -32768], 0, None)
print(v.size, round(float(np.median(v)), 1))
```
