# soil-soc-content: agent guide

Soil organic carbon content of cropland topsoils (0 to 30 cm), g/kg. One
item, `soil-soc-content`, with two COGs: `data` (int16, 10 m, nodata -32768)
and `uncertainty` (95 % prediction interval, g/kg). Same grid as the other
soil maps: 84,000 rows by 66,000 columns from origin
(4016026.363, 3554919.608) in EPSG:3035.

- On the overview grid, half the cells lie between 11 and 19 g/kg and the
  maximum is 116 g/kg.
- Content (g/kg) and stock (`soil-soc-stock`, Mg/ha) are separate model
  outputs, not one derived from the other; do not convert between them with
  an assumed bulk density.

Mean SOC content in a 10 km box, from the 160 m internal overview:

```python
import numpy as np, rasterio
from rasterio.windows import from_bounds

href = "https://eodata.thuenen.de/cog/soil_soc_content/soc_content.tif"
with rasterio.open(href, overview_level=3) as ds:
    a = ds.read(1, window=from_bounds(4285000, 3285000, 4295000, 3295000, ds.transform))
print(round(float(a[a != -32768].mean()), 1))
```
