# Thünen Earth Observation (ThEO): a Portolan mirror

A [Portolan](https://www.portolan-sdi.org/) catalog of all twelve
collections in the Thünen Institute's
[ThEO STAC API](https://eodata.thuenen.de/stac/api/v1/): crop types since
1990, grassland mowing and age, cropland soils, winter cover, the Fractional
Cover time series and dominant tree species of Germany. CC BY 4.0, from
ThEO's STAC.

- Catalog: <https://data.source.coop/portolan-mirrors/thuenen-theo/catalog.json>
- Browse: <https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/thuenen-theo/catalog.json>
- Source Cooperative: <https://source.coop/portolan-mirrors/thuenen-theo>
- Tracking issue: portolan-sdi/portolan-data#191
- Contact: nissim@radiant.earth

## What is mirrored

| Group | Collection | Items at the 2026-12-25 harvest | Layout |
|---|---|---|---|
| crop-types | `crop-type-map-v302` | 9 (2017 to 2025) | item per year |
| crop-types | `crop-type-map-latest` | 10 (2017 to 2026, 2026 preliminary) | item per year |
| crop-types | `hist-crop-type-map` | 34 (1990 to 2023) | item per year, decade subcatalogs |
| grassland | `grassland-use` | 9 (2017 to 2025) | item per year |
| grassland | `grassland-age` | 1 file | collection-level assets |
| soil | `soil-soc-stock`, `soil-soc-content`, `soil-clay-content` | 1 each: prediction plus uncertainty | one item |
| soil | `soil-reflectance-composite` | 1 file (10 bands, 29.7 GB) | collection-level assets |
| cropland-cover | `winter-cover` | 9 (winters 2017/18 to 2025/26) | item per year |
| cropland-cover | `fractional-cover` | 394,271 scenes on 478 tiles | year index items over hive-partitioned stac-geoparquet |
| forest | `tree-species` | 2 (2017/18, 2022/23) | item per period |

The issue asked for ten collections; ThEO also lists `tree-species` and
`winter-cover`, with the same licence, so all twelve are mirrored
([docs/decisions.md](docs/decisions.md)).

**Linked in place.** No data file is copied. Every `data` asset links the
COG on `eodata.thuenen.de`, which answers cross-origin range requests
(`Access-Control-Allow-Origin: *`, 206 on `Range`), so GDAL, DuckDB and the
data browser read windows directly. ThEO's PNG thumbnails send no CORS
header, so the mirror leaves them out and ships its own.

What the mirror adds over ThEO's STAC:

- SHA-256 `file:checksum` for the 106 national COG files (about 90 GB, all
  read once). The Fractional Cover scenes (1.47 TB at the 2026-12-25 harvest) carry
  ThEO's size only.
- ThEO's `classification:classes` (colours and per-year pixel counts),
  bands, uncertainty assets and descriptions, unchanged, plus a "how to use"
  paragraph.
- `items.parquet` per collection with items; for Fractional Cover a scene
  index per year (`index/year=YYYY/items.parquet`).
- A z10 Web Mercator colour overview, a MapLibre style and a thumbnail per
  map, in ThEO's class colours or a measured legend; a `render` per asset
  that the data browser applies to the full-resolution COG.
- README.md and AGENTS.md at every level. The agent guides hold only facts
  quoted from ThEO or measured from the files, and each query in them was run.

**Overlap with FTW.** Fields of The World's harmonized field data
(`de_thuenen`) holds field polygons vectorized from Thünen's earlier
2017-2021 crop type maps (Blickensdörfer et al. 2022). This mirror holds
the current v302 and v101 rasters; the crop collections say so.

## Reading it

```python
import rasterio
from rasterio.windows import from_bounds

href = "https://eodata.thuenen.de/cog/crop_type_map_v302/CTM_GER_2025_rst_v302_COG.tif"
with rasterio.open(href) as ds:
    codes = ds.read(1, window=from_bounds(4365000, 3245000, 4366000, 3246000, ds.transform))
print(codes.shape)  # (100, 100)
```

That is a range read of one 1 km window east of Braunschweig: GDAL downloads
98 KB of the 750 MB file. Most of the window is 0, outside the agricultural
area; 1611 (peas) and 1101 (winter wheat) are the commonest classes.
More recipes are in [catalog/AGENTS.md](catalog/AGENTS.md).

## Layout

```
catalog/                 hand-written: root catalog.json, README.md, AGENTS.md,
                         <group>/<collection>/AGENTS.md and thumbnail.png
tools/                   the build, fetch, checksum, overview and sync tools
tools/checksums.json     size, ETag, Last-Modified and SHA-256 per national COG
tools/state.json         `updated` per collection, kept until its upstream digest moves
build/catalog/           generated: the published catalog (gitignored)
```

`build/catalog/` is the publish boundary (`publish_dir` in
`catalog.publish.yaml`). Besides the catalog it holds `_sync/`: the
gzipped ThEO harvest and `state.json` the last publish was built from.
Nothing links `_sync/`; CI and the sync start from it.

## Rebuild and publish

```bash
PY=.venv/bin/python   # uv venv --python 3.12 .venv && uv pip install -r requirements.txt
env -u AWS_PROFILE $PY tools/fetch_upstream.py   # work/upstream/: collections and items (Fractional Cover is the slow one)
env -u AWS_PROFILE $PY tools/checksums.py        # HEAD every national COG; hash new or changed ones
env -u AWS_PROFILE $PY tools/warp_values.py      # work/derived/: z10 value grids
env -u AWS_PROFILE $PY tools/fc_mosaic.py        # the July-August 2025 Fractional Cover grid
$PY tools/overviews.py                           # overview COGs
$PY tools/thumbnails.py                          # catalog/**/thumbnail.png (look at each)
$PY tools/build.py                               # build/catalog/
$PY tests/run_all.py                             # gates
$PY tests/test_queries.py --live                # every documented block, against the bucket
```

Instead of the first five steps, `tools/sync.py --pull-only` fetches the
published harvest and overviews. The work directory defaults to
`~/thuenen-theo-work` (`THEO_WORK`). The tools need GDAL (built and tested with 3.12); the
gates need rashid (in `requirements.txt`) and
`npm install --global stac-node-validator@2.0.0`.

CI publishes with the org OIDC role. A maintainer publishes by hand through
the Source Cooperative gateway with the `source-coop-proxy` profile (its
`credential_process` is `source-coop creds`; never export the credentials
into the shell):

```bash
export PUBLISH_WRITE_PREFIX=s3://portolan-mirrors/thuenen-theo
export PUBLISH_ENDPOINT_URL=https://data.source.coop
AWS_PROFILE=source-coop-proxy $PY tools/publish.py            # dry run
AWS_PROFILE=source-coop-proxy $PY tools/publish.py --confirm
```

## How this mirror stays current

ThEO adds Fractional Cover scenes almost every day and revises the
preliminary crop type map of the current season in place; the other
collections gain a year about once a year. `.github/workflows/sync.yml`
runs daily at 21:17 UTC, with no person or agent in the loop:

1. **Pull.** `tools/sync.py` downloads `_sync/` and the published overview
   COGs over public HTTPS. Each published overview asset carries
   `thuenen:render_digest`, a hash of the render spec it was painted from;
   an overview whose spec in `tools/renders.py` has changed, or that the
   bucket lacks, is redrawn from ThEO's COGs instead of downloaded. The
   same pull runs in `ci.yml` and `publish.yml`, so a style change reaches
   the bucket on merge; the Fractional Cover overview is rebuilt as its summer
   2025 mosaic by `tools/fc_mosaic.py`. Thumbnails are committed: redraw and commit them
   with `tools/thumbnails.py` in the same pull request.
2. **Probe.** One request lists ThEO's collections; one search per
   collection (`sortby=-properties.updated&limit=1`) returns its most
   recently updated item. A collection is due when its JSON changed or that
   time is newer than the harvest's. When none is due the run prints
   `changed=false` and stops after 13 small requests (one listing,
   twelve searches).
3. **Refresh.** Due collections are fetched again; Fractional Cover only
   incrementally, with the CQL2 filter `updated > TIMESTAMP(...)` from one
   day before the harvest's newest `updated`, merged by id. On Sundays it
   is fetched in full instead (`--full-scenes`): ThEO's API reports no item
   count, so only a full fetch notices a scene ThEO removed.
   `tools/checksums.py` sends one HEAD per national COG and hashes only
   files whose size, ETag or Last-Modified moved.
4. **Redraw.** A national collection whose overview source changed (a new
   year, a renamed or re-uploaded COG, new class colours) gets a new
   overview and thumbnail; the thumbnail title names the new period. The
   Fractional Cover overview is a fixed 2025 mosaic: new scenes do not
   redraw it, only a change to its render spec (step 1).
5. **Build and gate.** `tools/build.py`, then `tests/run_all.py`. A
   collection's `updated` moves only when its content digest does.
6. **Publish.** The job assumes
   `arn:aws:iam::939788573396:role/source-coop-portolan-mirrors` through
   GitHub OIDC (no repository secret) and `tools/publish.py` uploads only
   files whose bytes changed. It never deletes.
7. **Check.** A job with no cloud credentials runs
   `tests/test_queries.py --live`: every SQL and Python block in the
   published guides, and each result a guide states, against the bucket
   and ThEO. It runs after every successful sync, so daily.
8. **Commit.** A separate job with repository write access and no cloud
   credentials commits `tools/state.json`, `tools/checksums.json` and any
   new thumbnail. `_sync/` is uploaded last, after the root catalog, so a
   partly failed publish leaves the old harvest in place and the next run
   tries again.

A failed run opens or updates the issue "Scheduled sync failed". A
collection that ThEO adds opens "ThEO lists a collection this mirror does
not carry": it is not mirrored before a maintainer reviews it. A collection
ThEO removes fails the run. Run the workflow by hand with `force` to
refresh everything, or `dry_run` to build and gate without publishing.
`.github/workflows/publish.yml` publishes a docs or tools change on merge to
`main`, from the published harvest.

If the commit job fails after a publish, the bucket is ahead of git, and
`publish.yml` refuses to publish (`tools/check_ahead.py`) until it is not.
Re-run the commit job, or commit the files from the run's `sync-state`
artifact (kept 30 days) in a pull request.

The sync does not delete from the bucket: a scene ThEO removes leaves the
index at the next Sunday's full fetch, and a removed national item at the
next fetch of its collection, but an orphaned file stays in the bucket
until a maintainer prunes it. It does not re-check the CORS headers of
ThEO's server.

## Licence

The data: CC BY 4.0, © Thünen Institute; cite the publication in each
collection's `cite-as` link. This repository's code and docs: see
[LICENSE](LICENSE).
