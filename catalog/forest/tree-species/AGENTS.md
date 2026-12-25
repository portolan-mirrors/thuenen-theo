# tree-species: agent guide

The dominant tree species group of German forests for two periods. Two
items, `tree-species-2017-2018` and `tree-species-2022-2023`, asset `data`:
10 m class codes in EPSG:3035, 87,000 rows by 66,000 columns, nodata 255,
declared `uint16` by ThEO.

- **Classes.** 11 groups: 2 birch, 3 beech, 4 Douglas fir, 5 oak, 6 alder,
  8 spruce, 9 pine, 10 larch, 14 fir, 16 other deciduous trees with high life
  expectancy, 17 other deciduous trees with low life expectancy. The codes
  are not consecutive. Each item's `classification:classes` gives ThEO's
  pixel count per class.
- **Grid offset.** The origin is (4016026.25, 3554919.5), 0.11 m off the
  other 10 m ThEO maps: resample before stacking with them.
- Only the stocked forest area is mapped; the two periods are harmonized
  with a Hidden Markov Model (ThEO's description).

Species change between the periods at one point:

```python
import rasterio

pt = [(4180000, 2850000)]
for period in ("2017_2018", "2022_2023"):
    href = f"https://eodata.thuenen.de/cog/tree_species/dominant_tree_species_{period}.tif"
    with rasterio.open(href) as ds:
        print(period, next(ds.sample(pt))[0])
```
