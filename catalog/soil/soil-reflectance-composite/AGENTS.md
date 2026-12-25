# soil-reflectance-composite: agent guide

The bare-soil reflectance composite of German cropland, Sentinel-2,
February to November 2015 to 2024. One file, so the COG is a collection
asset (`data`): int16, 10 bands, 10 m, EPSG:3035, 84,000 rows by 66,000
columns, nodata -32768, pixel-interleaved, 29.7 GB.

| Band | Name | Sentinel-2 band |
|---|---|---|
| 1 | `blue` | B02 |
| 2 | `green` | B03 |
| 3 | `red` | B04 |
| 4 to 6 | `rededge1` to `rededge3` | B05 to B07 |
| 7 | `broadnir` | B08 |
| 8 | `nir` | B8A |
| 9 | `swir1` | B11 |
| 10 | `swir2` | B12 |

- **Scale.** Reflectance = value x 0.0001 (`raster:scale`). Some cells lie
  far outside 0 to 1: on the overview grid, bands 1 to 3 reach -1,707 to
  -2,008 and 16,814 to 16,905 in raw values. Clip before computing indices.
- The default style is true colour, bands 3, 2, 1 stretched over 0 to 2,500.
- It is the input of the three soil maps and of Fractional Cover's
  soil-specific unmixing (ThEO's description).

Mean spectrum of a 1 km box, all ten bands in one read:

```python
import rasterio
from rasterio.windows import from_bounds

href = "https://eodata.thuenen.de/cog/soil_reflectance_composite/soil_reflectance_composite.tif"
with rasterio.open(href) as ds:
    a = ds.read(window=from_bounds(4290000, 3290000, 4291000, 3291000, ds.transform), masked=True)
print([round(float(b.mean()) * 1e-4, 3) for b in a])
```
