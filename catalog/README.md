# Thünen Earth Observation (ThEO): a Portolan mirror

[Open in the data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/thuenen-theo/catalog.json) ·
[Source repository](https://github.com/portolan-mirrors/thuenen-theo) ·
[Report a problem](https://github.com/portolan-mirrors/thuenen-theo/issues) ·
[Agent guide](AGENTS.md)

The [Thünen Institute](https://www.thuenen.de/) publishes national Earth
observation products for German agriculture, soils and forests through its
[ThEO STAC API](https://eodata.thuenen.de/stac/api/v1/). This catalog mirrors
all twelve of its collections as a [Portolan](https://www.portolan-sdi.org/)
catalog, so they can be browsed, queried and found next to other open data.

| Group | Collections |
|---|---|
| [Crop types](crop-types/README.md) | finalized annual maps v302 since 2017, the latest timeline with the preliminary current season, historical maps 1990 to 2023 |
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
