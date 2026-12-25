# soil-soc-stock: agent guide

Soil organic carbon stock of cropland topsoils (0 to 30 cm), Mg/ha. One item,
`soil-soc-stock` (as in ThEO's STAC), with two COGs:

- `data`: int16, 10 m, EPSG:3035, 84,000 rows by 66,000 columns, nodata
  -32768, unscaled Mg/ha;
- `uncertainty`: the same grid, the 95 % prediction interval (±1.96 σ) of
  the cross-validated models, Mg/ha.

Values cover cropland only (bare-soil observations exist only there). On
the overview grid, half the cells lie between 48 and 72 Mg/ha; the top 1 %
exceed 145 Mg/ha, 62 % of them in the northern half of Germany. The composite this map
is predicted from underrepresents soils above 80 Mg/ha (ThEO's description),
so treat high values with care and read the uncertainty beside them.

Prediction and interval at one point:

```python
import rasterio

base = "https://eodata.thuenen.de/cog/soil_soc_stock/"
pt = [(4641700, 3188000)]
for name in ("soc_stock.tif", "soc_stock_uncertainty.tif"):
    with rasterio.open(base + name) as ds:
        print(name, next(ds.sample(pt))[0])
```

This prints 99 for `soc_stock.tif` and 8 for `soc_stock_uncertainty.tif`:
99 Mg/ha with a 95 % interval of ±8 Mg/ha.
