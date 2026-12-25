"""The generated prose: collection descriptions, READMEs, and group guides.

Every number written here is computed from the harvest or the built files at
build time. ThEO's own descriptions are copied verbatim and say so.
Hand-written guides live in catalog/: the root README.md and AGENTS.md, and
one AGENTS.md per collection, which build.py copies in unchanged.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import API, BROWSER, DOCS, GROUP_OF, GROUPS, SCENE_COLLECTION, SINGLE_FILE  # noqa: E402
from renders import RENDER_SPECS, legend  # noqa: E402

SOURCE_COOP = "https://source.coop/portolan-mirrors/thuenen-theo"
FC_MOSAIC_LABEL = "summer 2025 mosaic"
FC_MOSAIC_DESCRIPTION = (
    "Fractional cover, July and August 2025: for each FORCE tile, the newest valid observation of each "
    "pixel in that window, read from the scene COGs' coarsest internal overview (80 m) and drawn as 8-bit "
    "RGBA in Web Mercator at zoom 10 (red = bare soil, green = green vegetation, blue = residues, each "
    "stretched from 0 to 100 %). Built by tools/fc_mosaic.py. Its pixels are colours, not fractions: use "
    "the scene COGs for analysis."
)
# {period} is filled from the item the overview and thumbnail are drawn from
# (renders.source_item), so a redrawn thumbnail never keeps an old year.
THUMB_TITLES = {
    "crop-type-map-v302": "Crop types {period}, Magdeburger Börde and the Harz",
    "crop-type-map-latest": "Crop types {period}, Magdeburger Börde and the Harz",
    "hist-crop-type-map": "Crop types {period}, 14 classes, Magdeburger Börde and the Harz",
    "grassland-use": "Mowing events {period}, East Frisia and the Ems",
    "grassland-age": "Year of the last land-use change on grassland, East Frisia and the Ems",
    "soil-soc-stock": "Soil organic carbon stock, northwest Germany",
    "soil-soc-content": "Soil organic carbon content, northwest Germany",
    "soil-clay-content": "Clay content, Saxony and Thuringia",
    "soil-reflectance-composite": "Bare-soil reflectance, true colour, Saxony and Thuringia",
    "winter-cover": "Winter cover {period}, Saxony-Anhalt",
    "fractional-cover": "Fractional cover, summer 2025, Saxony-Anhalt",
    "tree-species": "Dominant tree species {period}, Black Forest",
}


def thumb_period(cid: str, item: dict) -> str:
    """The period an item shows, as a thumbnail title gives it."""
    iid = item["id"]
    if cid == "tree-species":
        return iid.removeprefix("tree-species-").replace("-", "/")
    year = int(iid[-4:])
    if cid == "winter-cover":
        return f"{year}/{(year + 1) % 100:02d}"
    if cid == "crop-type-map-latest" and not item["assets"]["data"]["href"].endswith("_v302_COG.tif"):
        return f"{year} (preliminary)"
    return str(year)


def thumb_title(cid: str, item: dict | None) -> str:
    title = THUMB_TITLES.get(cid, "Thumbnail")
    return title.format(period=thumb_period(cid, item)) if "{period}" in title else title

FTW_NOTE = (
    "**Overlap with Fields of the World.** The registry's FTW "
    "[harmonized-field-data](https://source.coop/ftw/harmonized-field-data) catalog holds one German crop "
    "layer, `de_thuenen`: field polygons (fiboa) vectorized from Thünen's earlier crop type maps for "
    "2017 to 2021 (Blickensdörfer et al., 2022, Sentinel-1, Sentinel-2 and Landsat, "
    "[Zenodo 10619783](https://doi.org/10.5281/zenodo.10619783)). This collection holds Thünen's own rasters "
    "from the later model, {model}."
)
MODEL = {
    "crop-type-map-v302": "v302 (Pham et al., 2024), finalized years since 2017",
    "crop-type-map-latest": "v302 (Pham et al., 2024), 2017 to the preliminary current season",
    "hist-crop-type-map": "the historical 1D-CNN maps v101 (Tetteh et al., 2026), annual since 1990, in 14 classes",
}


def _items_sentence(cid: str, items: list) -> str:
    if cid == "fractional-cover":
        rows = sum(y["rows"] for y in items)
        return (f"{rows:,} single-date tile scenes, too many for one JSON file each: the catalog holds one "
                f"item per year ({len(items)} years), whose `index` asset is that year's stac-geoparquet "
                "partition of ThEO's items, one row per scene.")
    if cid in SINGLE_FILE:
        return "One map, so the COG is a collection asset (single-file layout), with no item."
    if len(items) == 1:
        return ("One item, as in ThEO's STAC, holding the prediction and its uncertainty map, "
                "each linked in place.")
    return f"{len(items)} items, as in ThEO's STAC, each linking its COG in place."


PROVENANCE_MAPS = "Each data file carries an SHA-256 `file:checksum` this mirror computed by reading it. "
PROVENANCE_SCENES = (
    "Each scene row is ThEO's item, with the band `raster:scale` (0.01) copied in from ThEO's collection "
    "`item_assets`. The scene COGs carry ThEO's `file:size` and no checksum: this mirror does not read "
    "{tb:.2f} TB to hash them. ")


def collection_description(cid: str, up: dict, items: list) -> str:
    extra = [
        "",
        f"**In this mirror.** The description above is ThEO's own. {_items_sentence(cid, items)} "
        + ("The data browser draws a July to August 2025 mosaic of the scenes as an overview; the scenes "
           "themselves are read from their COGs on Thünen's server. "
           if cid == SCENE_COLLECTION else
           "The data browser draws the full-resolution COGs from Thünen's server with ThEO's class colours or "
           "the measured legend, and a zoom-10 overview covers the whole country. ")
        + "Queries, band meanings and quirks are in [AGENTS.md](AGENTS.md).",
    ]
    if cid in MODEL:
        extra += ["", FTW_NOTE.format(model=MODEL[cid])]
    return up["description"].rstrip() + "\n" + "\n".join(extra)


def scene_year_description(y: dict) -> str:
    return (f"The {y['year']} partition of the Fractional Cover scene index: {y['rows']:,} stac-geoparquet rows, "
            f"one per ThEO item, over {y['tiles']} FORCE tiles, observed {y['first'][:10]} to {y['last'][:10]}. "
            f"The rows link {y['bytes'] / 1e9:.1f} GB of COGs in place on eodata.thuenen.de.")


def _legend_md(cid: str, coll: dict) -> list[str]:
    out = []
    ia = coll.get("item_assets") or coll["assets"]
    for spec in RENDER_SPECS[cid]:
        asset = ia.get(spec["asset"], {})
        rows = legend(spec, asset)
        out += ["", f"**{spec['title']}**" + (" (default style)" if spec is RENDER_SPECS[cid][0] else "")]
        if spec["kind"] == "rgb":
            out.append(f"Bands {spec['bidx']} as red, green, blue, each stretched linearly over "
                       f"{spec['rescale'][0][0]} to {spec['rescale'][0][1]}.")
            continue
        out += ["", "| Value | Meaning | Colour |", "|---|---|---|"]
        for r in rows:
            v = r.get("value")
            if v is None:
                lo = "" if r["min"] is None else r["min"]
                hi = "" if r["max"] is None else r["max"]
                v = f"{lo} to {hi}" if lo != "" and hi != "" else (f"< {hi}" if lo == "" else f"≥ {lo}")
            out.append(f"| {v} | {r['label']} | `{r['color']}` |")
    return out


def _glance_md(cid: str, up: dict, coll: dict, items: list) -> list[str]:
    """At-a-glance facts, every one read from the built collection JSON."""
    t0, t1 = coll["extent"]["temporal"]["interval"][0]
    summ = coll.get("summaries", {})
    rows = [("Period", f"{t0[:10]} to {t1[:10]}")]
    if cid in SINGLE_FILE:
        rows.append(("Items", "none: one file, a collection-level asset"))
    else:
        rows.append(("Items", f"{len(items):,}" + (" year items over the scene index" if cid == SCENE_COLLECTION else "")))
    if summ.get("gsd"):
        rows.append(("Resolution", " or ".join(f"{g:g} m" for g in summ["gsd"])))
    if summ.get("proj:code"):
        rows.append(("CRS", ", ".join(summ["proj:code"])))
    if summ.get("platform"):
        rows.append(("Platforms", ", ".join(summ["platform"])))
    lines = ["## At a glance", "", "| | |", "|---|---|"] + [f"| {k} | {v} |" for k, v in rows]
    if cid == SCENE_COLLECTION:
        # The year items hold only the index; the bands are the scene COG's.
        groups = {"data": up["item_assets"]["data"]}
    else:
        groups = coll.get("item_assets") or {k: a for k, a in coll["assets"].items()
                                             if "data" in a.get("roles", [])}
    bands = [(k, b) for k, a in groups.items() for b in a.get("bands", [])]
    if bands:
        lines += ["", "| Asset | Band | Meaning | Type | Unit | Nodata |", "|---|---|---|---|---|---|"]
        for k, b in bands:
            lines.append(f"| `{k}` | `{b.get('name', '')}` | {b.get('description', '')} | {b.get('data_type', '')} "
                         f"| {b.get('unit', '')} | {b.get('nodata', '')} |")
    lines += ["", "Reading recipes and quirks are in the [agent guide](AGENTS.md)."]
    return lines


def write_collection_docs(cid: str, up: dict, coll: dict, items: list, cdir: Path) -> None:
    src = DOCS / GROUP_OF[cid] / cid / "AGENTS.md"
    if not src.exists():
        raise SystemExit(f"{cid}: no hand-written {src.relative_to(DOCS.parent)}")
    shutil.copy2(src, cdir / "AGENTS.md")
    rel = f"{GROUP_OF[cid]}/{cid}"
    lines = [
        f"# {up['title']}",
        "",
        f"A mirror of ThEO's [{cid}]({BROWSER}/{cid}) collection, part of the "
        f"[Thünen ThEO Portolan catalog]({SOURCE_COOP}). "
        f"[Open in the data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/thuenen-theo/{rel}/collection.json)"
        f" · [agent guide](AGENTS.md)",
        "",
        "## Description (from ThEO)",
        "",
        up["description"].rstrip(),
        "",
        *_glance_md(cid, up, coll, items),
        "",
        "## What this mirror holds",
        "",
        _items_sentence(cid, items),
        "",
        "| Asset | Where | What |",
        "|---|---|---|",
    ]
    for key, a in coll["assets"].items():
        where = "Thünen (linked in place)" if a["href"].startswith("https://eodata") else "this mirror"
        size = f", {a['file:size'] / 1e6:,.1f} MB" if "file:size" in a else ""
        lines.append(f"| `{key}` | {where} | {a.get('title', '')}{size} |")
    if coll.get("item_assets"):
        source = ("this mirror's year items; the scene rows carry ThEO's `data` asset"
                  if cid == SCENE_COLLECTION else "ThEO's `item_assets`")
        lines += ["", f"Each item carries these assets ({source}):", "",
                  "| Asset | Roles | What |", "|---|---|---|"]
        for key, a in coll["item_assets"].items():
            what = (a.get("title") or a.get("description")
                    or "; ".join(b["description"] for b in a.get("bands", []) if b.get("description")))
            lines.append(f"| `{key}` | {', '.join(a.get('roles', []))} | {what} |")
    lines += ["", "## Styles and legends", "",
              "How the colours and breaks were chosen: [catalog README](../../README.md)."] + _legend_md(cid, coll)
    lines += [
        "", "## License and citation", "",
        "ThEO's STAC gives `license: CC-BY-4.0` for this collection "
        "([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Attribution: "
        "Thünen Institute, Thünen Earth Observation (ThEO). Cite:",
        "",
    ]
    for l in up.get("links", []):
        if l.get("rel") == "cite-as":
            lines.append(f"- [{l.get('title', l['href'])}]({l['href']})")
    for p in up.get("sci:publications", []):
        if p.get("citation"):
            lines.append(f"- {p['citation']}" + (f" [doi:{p['doi']}](https://doi.org/{p['doi']})" if p.get("doi") else ""))
    lines += [
        "", "## Provenance", "",
        f"Harvested from ThEO's [collection JSON]({API}/collections/{cid}). "
        + (PROVENANCE_SCENES.format(tb=sum(y["bytes"] for y in items) / 1e12)
           if cid == SCENE_COLLECTION else PROVENANCE_MAPS) +
        "What the mirror changes, and what `updated` means: [catalog README](../../README.md).",
        "",
    ]
    (cdir / "README.md").write_text("\n".join(lines))


def group_description(g: str, colls: list[dict]) -> str:
    names = ", ".join(f"[{c['title']}](./{c['id']}/collection.json)" for c in colls)
    return (f"{GROUPS[g]['title']} from Thünen Earth Observation (ThEO), Germany: {names}. "
            "The guide in [AGENTS.md](AGENTS.md) says which collection answers which question.")


GROUP_GUIDES = {
    "crop-types": [
        "- `crop-type-map-v302`: finalized annual maps from 2017, 25 classes. Use it for anything you will cite or compare across years; ThEO does not change a finalized year.",
        "- `crop-type-map-latest`: the same finalized years plus a preliminary map of the current season, which ThEO revises in place. Its finalized years link the very same files as v302 (same href and checksum).",
        "- `hist-crop-type-map`: annual maps since 1990 at 30 m in 14 broader classes, with a monthly clear-sky observation count (`cso`) per year as a quality layer.",
        "- Class codes differ: v302 splits cereals (1101 winter wheat, 1102 winter barley, ...), the historical maps lump them (110 winter cereals, 120 summer cereals). Map one onto the other with the `classification:classes` tables, not by code.",
    ],
    "grassland": [
        "- `grassland-use`: one item per year, seven bands: `mowing_count` and the day of year of mowing events 1 to 6.",
        "- `grassland-age`: one map, the year of the last land-use change on grassland since 1990; 0 means grassland already before 1990.",
        "- Both extents come from the crop type maps and include temporary grassland, so mask with the year's crop type map before area statistics (ThEO's descriptions).",
    ],
    "soil": [
        "- `soil-soc-stock`, `soil-soc-content`, `soil-clay-content`: topsoil (0 to 30 cm) predictions on cropland, each with an `uncertainty` asset (95 % prediction interval).",
        "- `soil-reflectance-composite`: the ten-band bare-soil Sentinel-2 composite (2015 to 2024) the three maps are predicted from. Reflectance is int16 scaled by 0.0001.",
        "- All four share one 10 m EPSG:3035 grid (66,000 x 84,000 pixels, same origin), so they stack pixel for pixel.",
    ],
    "cropland-cover": [
        "- `winter-cover`: one class map per winter (October to January), four classes.",
        "- `fractional-cover`: every clear observation since 2017 as a 30 km FORCE tile of three fractions (green vegetation, residues, bare soil). Query the yearly scene index in GeoParquet, then read the COGs you need.",
        "- Winter cover is derived from the fractional cover time series (ThEO's description).",
    ],
    "forest": [
        "- `tree-species`: the dominant tree species group of German forests for 2017/2018 and 2022/2023, eleven groups, restricted to stocked forest area.",
    ],
}


def write_decade_docs(cat: dict, items: list[dict], ddir: Path) -> None:
    """README.md and AGENTS.md for one decade subcatalog of hist-crop-type-map."""
    years = ", ".join(i["id"][-4:] for i in sorted(items, key=lambda i: i["id"]))
    (ddir / "README.md").write_text(
        f"# {cat['title']}\n\n{cat['description']}\n\nYears: {years}. The collection's "
        "[README](../README.md) describes the maps, their classes and their licence.\n")
    (ddir / "AGENTS.md").write_text(
        f"# {cat['title']}: agent guide\n\n"
        "This decade folder only groups the items; nothing here differs from the rest of the collection. "
        "Query every year at once with the collection's `items.parquet`, and read the class codes, the `cso` "
        "quality bands and the grid in the collection's [AGENTS.md](../AGENTS.md).\n")


def write_group_docs(g: str, cat: dict, colls: list[dict], gdir: Path) -> None:
    rows = ["| Collection | Items | Period |", "|---|---|---|"]
    for c in colls:
        index = gdir / c["id"] / "items.parquet"
        if c.get("table:row_count"):
            n = f"{c['table:row_count']:,} scenes in yearly indexes"
        elif index.exists():
            import pyarrow.parquet as pq
            n = pq.ParquetFile(index).metadata.num_rows
            if any(l["rel"] == "child" for l in c["links"]):
                n = f"{n}, in decade subcatalogs"
        else:
            n = "single file"
        t = c["extent"]["temporal"]["interval"][0]
        rows.append(f"| [{c['title']}](./{c['id']}/README.md) | {n} | {t[0][:10]} to {t[1][:10]} |")
    readme = [f"# {GROUPS[g]['title']}", "", cat["description"], ""] + rows + [""]
    (gdir / "README.md").write_text("\n".join(readme))
    agents = [f"# {GROUPS[g]['title']}: which collection to use", "",
              "Shared reading recipes (range-read a COG, query an item index) are in the "
              "[root agent guide](../AGENTS.md). Collection quirks are in each collection's AGENTS.md.", ""]
    agents += GROUP_GUIDES[g] + [""]
    (gdir / "AGENTS.md").write_text("\n".join(agents))


def write_root_docs(root: dict, colls: dict, build: Path) -> None:
    for name in ("README.md", "AGENTS.md"):
        shutil.copy2(DOCS / name, build / name)
