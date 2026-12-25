# crop-type-map-v302: agent guide

Finalized annual crop type maps of Germany since 2017, model v302. One
item per year (`crop-type-map-v302-<year>`), one asset `data`: a 10 m uint16
COG of class codes in EPSG:3035, 90,000 rows by 66,000 columns, nodata 0.

- **Classes.** 25 codes in `classification:classes` on each item's `data`
  asset, with ThEO's colour (`color_hint`) and that year's pixel `count` and
  `percentage`. The codes are four-digit groups: 1101 to 1103 winter
  cereals, 1201 and 1202 spring cereals, 1300 maize, 14xx root crops, 15xx
  oilseeds, 16xx grassland, vegetables and legumes, 3001 to 3011 woody
  features, fallow and other areas, 4001 to 4003 permanent crops; 200 is
  permanent grassland.
- **Area.** One pixel is 100 m², so ThEO's `count` divided by 100 is hectares.
- **Stable.** ThEO does not modify a finalized year. For the newest season,
  use `crop-type-map-latest`, which links these same files for every finalized year.

Area per class for 2025 from ThEO's own counts, no raster read needed:

```python
import json, urllib.request

base = "https://data.source.coop/portolan-mirrors/thuenen-theo/crop-types/crop-type-map-v302"
item = json.load(urllib.request.urlopen(f"{base}/crop-type-map-v302-2025/crop-type-map-v302-2025.json"))
for c in sorted(item["assets"]["data"]["classification:classes"], key=lambda c: -c["count"])[:3]:
    print(c["title"], round(c["count"] / 100), "ha")
```

The first line printed is `Permanent grassland 5322603 ha`. The accuracy
figures by class are in ThEO's description and the Zenodo reports linked as
`cite-as`.
