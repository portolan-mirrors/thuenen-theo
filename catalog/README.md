# Thünen Earth Observation (ThEO): a Portolan mirror

[Open in the data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/thuenen-theo/catalog.json) ·
[Source repository](https://github.com/portolan-mirrors/thuenen-theo) ·
[Report a problem](https://github.com/portolan-mirrors/thuenen-theo/issues) ·
[Agent guide](AGENTS.md)

The Thünen Institute publishes national Earth
observation products for German agriculture, soils and forests through its
[ThEO STAC API](https://eodata.thuenen.de/stac/api/v1/). This catalog mirrors
all twelve of its collections as a [Portolan](https://www.portolan-sdi.org/)
catalog, so they can be browsed, queried and found next to other open data.

| Group | Collections |
|---|---|
| [Crop types](crop-types/README.md) | finalized annual maps v302 since 2017, the latest timeline with the preliminary current season, historical annual maps since 1990 |
| [Grassland](grassland/README.md) | mowing events per year, grassland age |
| [Cropland soils](soil/README.md) | organic carbon stock and content, clay content (each with an uncertainty map), the bare-soil reflectance composite |
| [Cropland cover through the year](cropland-cover/README.md) | winter cover per winter, the Fractional Cover scene archive |
| [Forest](forest/README.md) | dominant tree species, 2017/2018 and 2022/2023 |

## How the mirror works

The COGs stay on Thünen's server (`eodata.thuenen.de`), which answers
cross-origin range requests, and every data asset links them in place. This
mirror adds:

- STAC 1.1 metadata built from ThEO's own, with ThEO's class tables,
  uncertainty bands and descriptions kept, and an SHA-256 checksum for each
  national map file;
- a stac-geoparquet item index per collection, and for Fractional Cover a
  scene index with one partition per year;
- a colour overview and a MapLibre style per map, in ThEO's class colours or
  a measured legend, and a render that the data browser applies to the
  full-resolution COGs;
- guides for people and for agents.

A scheduled job reads ThEO's API every day and republishes what changed. See
the source repository for how.

### What changes in ThEO's metadata

The item metadata is ThEO's, with these changes: `proj:epsg` becomes
`proj:code` (projection v2.0.0); each national map file gets an SHA-256
`file:checksum` that this mirror computed by reading it; Fractional Cover
scene rows get the band `raster:scale` (0.01) from ThEO's collection
`item_assets`; and ThEO's PNG thumbnails are dropped, because Thünen's
server sends them without a CORS header. A collection's `updated` is the
time this mirror last saw its upstream content change, and
`thuenen:source_updated` is the newest `updated` among ThEO's items.

### Styles and legends

Classified maps use ThEO's own `color_hint` colours. For continuous maps
(soils, mowing dates, reflectance) the breaks were placed on the value
distribution measured over the zoom-10 overview grid; each collection README
lists them, and
[docs/decisions.md](https://github.com/portolan-mirrors/thuenen-theo/blob/main/docs/decisions.md)
explains them.

## Before you use these maps

- The newest year in `crop-type-map-latest` can be preliminary. At the
  2026-12-25 harvest its 2026 item linked
  `CTM_GER_2026_rst_v302_2026_09_COG.tif`, where every finalized year links
  a `..._v302_COG.tif` file. Use `crop-type-map-v302` for finalized years.
- The soil maps cover cropland only. ThEO: "Predictions are only available
  where bare-soil observations exist, i.e. on cropland." Each soil
  prediction comes with its 95 % prediction interval as an `uncertainty`
  asset; read both.
- The historical crop type maps (1990 onward) use 14 broader classes and a
  different model (v101) from the v302 maps, so a class series that crosses
  2017 compares two products.
- Fractional Cover scenes are single dates, cloud-masked: in a sampled scene
  12 % of the pixels were valid. Composite several dates before mapping
  an area.
- Every accuracy figure in the collection READMEs is quoted from ThEO or the
  cited paper; this mirror did not validate the maps.

## Licence and attribution

ThEO's STAC states `CC-BY-4.0` for every collection
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Credit the
Thünen Institute, Thünen Earth Observation (ThEO), and cite the publication
or Zenodo record listed in each collection. Several extents use ATKIS
Basis-DLM (© GeoBasis-DE / BKG), as ThEO's descriptions note.

## Contact

This mirror is maintained by Portolan Mirrors,
[nissim@radiant.earth](mailto:nissim@radiant.earth). Questions about the data
itself go to ThEO, through the [ThEO portal](https://eodata.thuenen.de/).
