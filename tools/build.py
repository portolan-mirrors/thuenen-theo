#!/usr/bin/env python3
"""Generate the published catalog, build/catalog/, from ThEO's STAC.

    .venv/bin/python tools/build.py

Inputs: the harvest in the work directory (tools/fetch_upstream.py), the
checksums (tools/checksums.json), the overviews (tools/overviews.py,
tools/fc_mosaic.py), the hand-written docs and thumbnails under catalog/, and
tools/state.json, which keeps each collection's ``updated`` date until its
upstream content changes.

Layout of build/catalog/:

    catalog.json, README.md, AGENTS.md
    <group>/catalog.json, README.md, AGENTS.md
    <group>/<collection>/collection.json, README.md, AGENTS.md, items.parquet,
        thumbnail.png, overview-<render>.tif, styles/<render>.json
    <group>/<collection>/<item>/<item>.json          items linked in place
    hist-crop-type-map/<decade>/catalog.json         34 years, grouped by decade
    fractional-cover/fractional-cover-<year>/...     one index item per year
    fractional-cover/index/year=<year>/items.parquet the scene index (hive)

Every upstream COG stays on eodata.thuenen.de and is linked by its own URL.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs  # noqa: E402
from config import (  # noqa: E402
    API, BROWSER, BUILD, CHECKSUMS, COLLECTIONS, DERIVED, DOCS, GROUP_OF, GROUPS,
    PUBLIC_BASE, S3_BASE, SCENE_COLLECTION, SINGLE_FILE, TOOLS, UPSTREAM, load_collections, load_items,
)
from renders import RENDER_SPECS, legend, resampling_of, source_item, spec_digest, stac_render  # noqa: E402

STATE = TOOLS / "state.json"
DECADE_GROUPED = {"hist-crop-type-map"}

PORTOLAN = "https://schemas.portolan-sdi.org/portolan/v0.3.0/schema.json"
EXT = {
    "file": "https://stac-extensions.github.io/file/v2.1.0/schema.json",
    "proj": "https://stac-extensions.github.io/projection/v2.0.0/schema.json",
    "raster": "https://stac-extensions.github.io/raster/v2.0.0/schema.json",
    "class": "https://stac-extensions.github.io/classification/v2.0.0/schema.json",
    "sci": "https://stac-extensions.github.io/scientific/v1.0.0/schema.json",
    "render": "https://stac-extensions.github.io/render/v2.0.0/schema.json",
    "item_assets": "https://stac-extensions.github.io/item-assets/v1.0.0/schema.json",
    "contacts": "https://stac-extensions.github.io/contacts/v1.0.0/schema.json",
    "table": "https://stac-extensions.github.io/table/v1.2.0/schema.json",
    "partition": "https://schemas.portolan-sdi.org/incubating/partition/v1.0.0/schema.json",
}
COG = "image/tiff; application=geotiff; profile=cloud-optimized"
PARQUET = "application/vnd.apache.parquet"
STYLE = "application/vnd.mapbox.style+json"
HOST = {
    "name": "Portolan Mirrors",
    "roles": ["host"],
    "url": "https://source.coop/portolan-mirrors/thuenen-theo",
    "email": "nissim@radiant.earth",
    "description": "Maintains this catalog: the STAC metadata, item indexes, overviews, styles and "
                   "documentation. Thünen's COGs stay on eodata.thuenen.de and are linked in place.",
}
CONTACTS = [{
    "name": "Portolan Mirrors",
    "organization": "Portolan Mirrors",
    "roles": ["host", "maintainer"],
    "emails": [{"value": "nissim@radiant.earth"}],
}]
LICENSE_LINK = {"rel": "license", "href": "https://creativecommons.org/licenses/by/4.0/",
                "type": "text/html", "title": "Creative Commons Attribution 4.0 International (CC BY 4.0)"}
ATTRIBUTION = "Thünen Institute, Thünen Earth Observation (ThEO), CC BY 4.0"
BASEMAP = {
    "type": "raster", "tileSize": 256,
    "attribution": "Esri, HERE, Garmin, (c) OpenStreetMap contributors",
    "tiles": ["https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"],
}


# ----------------------------------------------------------------- helpers

def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def file_fields(path: Path) -> dict:
    return {"file:size": path.stat().st_size, "file:checksum": "1220" + sha256_file(path)}


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def link(rel: str, href: str, typ: str = "application/json", title: str | None = None) -> dict:
    out = {"rel": rel, "href": href, "type": typ}
    if title:
        out["title"] = title
    return out


def proj_v2(props: dict) -> None:
    """Projection v1.1 `proj:epsg` -> v2 `proj:code`; drop the 3x3 transform tail."""
    if "proj:epsg" in props:
        props["proj:code"] = f"EPSG:{props.pop('proj:epsg')}"
    t = props.get("proj:transform")
    if isinstance(t, list) and len(t) == 9:
        props["proj:transform"] = t[:6]


def upstream_links(obj: dict, keep=("cite-as", "related")) -> list[dict]:
    out = []
    for l in obj.get("links", []):
        if l.get("rel") in keep:
            l = dict(l)
            l.setdefault("type", "text/html")
            out.append(l)
    return out


class Dates:
    """`updated` per collection: kept until the collection's upstream digest moves."""

    def __init__(self) -> None:
        self.state = json.loads(STATE.read_text()) if STATE.exists() else {}
        self.stamp = now()

    def updated(self, cid: str, dig: str) -> str:
        cur = self.state.get(cid)
        if not cur or cur["digest"] != dig:
            self.state[cid] = {"digest": dig, "updated": self.stamp}
        return self.state[cid]["updated"]

    def save(self) -> None:
        STATE.write_text(json.dumps(dict(sorted(self.state.items())), indent=1) + "\n")


# ------------------------------------------------------------------ assets

def checksum_of(checks: dict, href: str, stated_size: int | None) -> dict:
    meta = checks.get(href)
    if not meta:
        raise SystemExit(f"no checksum for {href}: run tools/checksums.py")
    if stated_size is not None and stated_size != meta["size"]:
        raise SystemExit(f"{href}: ThEO's STAC says {stated_size} bytes, the server sends {meta['size']}")
    return {"file:size": meta["size"], "file:checksum": "1220" + meta["sha256"]}


def data_asset(key: str, asset: dict, checks: dict, visual: bool) -> dict:
    a = {k: v for k, v in asset.items() if k not in ("file:size",)}
    a.update(checksum_of(checks, asset["href"], asset.get("file:size")))
    roles = list(a.get("roles", ["data"]))
    if visual and "visual" not in roles:
        roles.append("visual")
    a["roles"] = roles
    a["description"] = (a.get("description", "").rstrip()
                        + " Linked in place on Thünen's server, which answers cross-origin range"
                        " requests, so the data browser and GDAL read it directly.").strip()
    return a


def primary_asset(cid: str) -> str:
    return RENDER_SPECS[cid][0]["asset"]


# ------------------------------------------------------------------ styles

def style_for(cid: str, spec: dict, asset: dict, overview_href: str) -> dict:
    rows = legend(spec, asset)
    meta = {
        "portolan:description": f"{spec['title']}: the collection's zoom-10 RGBA overview "
                                f"(about 94 m over Germany) in the colours of the data browser's render. "
                                f"Transparent outside the data. Item pages draw the full-resolution "
                                f"COG from Thünen with the same colours. Needs maplibre-cog-protocol for cog:// sources.",
    }
    if rows:
        meta["portolan:legend"] = [{k: v for k, v in r.items() if v is not None} for r in rows]
    return {
        "version": 8,
        "name": f"{cid}: {spec['title']}",
        "metadata": meta,
        "sources": {
            "basemap": BASEMAP,
            "theo": {"type": "raster", "tileSize": 256, "url": f"cog://{overview_href}",
                     "attribution": ATTRIBUTION},
        },
        "layers": [
            {"id": "basemap", "type": "raster", "source": "basemap"},
            {"id": "theo", "type": "raster", "source": "theo",
             "paint": {"raster-resampling": "linear" if spec["kind"] == "rgb" else "nearest"}},
        ],
    }


def overview_assets(cid: str, cdir: Path, rel_base: str, item: dict, visual: bool) -> dict:
    """Copy the overviews in; return the overview and style assets."""
    assets = {}
    (cdir / "styles").mkdir(parents=True, exist_ok=True)
    for i, spec in enumerate(RENDER_SPECS[cid]):
        src = DERIVED / cid / f"overview-{spec['name']}.tif"
        if not src.exists():
            raise SystemExit(f"{cid}: no {src.name}: run tools/overviews.py")
        dst = cdir / src.name
        shutil.copy2(src, dst)
        href = f"{PUBLIC_BASE}/{rel_base}/{src.name}"
        roles = ["overview"] + (["visual"] if visual and i == 0 else [])
        assets[f"overview-{spec['name']}"] = {
            "href": f"./{src.name}", "type": COG, "roles": roles,
            "title": f"Overview: {spec['title']}",
            "description": (f"{spec['title']}, drawn from `{item['id']}` as 8-bit RGBA in Web Mercator at zoom 10 "
                            "(152.87 m at the equator, about 94 m over Germany), read from the upstream COG's "
                            "internal overviews and resampled by "
                            + resampling_of(spec)
                            + ". Its pixels are colours, not values: use the data assets for analysis."),
            "proj:code": "EPSG:3857",
            "thuenen:render_digest": spec_digest(spec),
            **overview_time(item),
            "bands": [{"name": n, "data_type": "uint8"} for n in ("red", "green", "blue", "alpha")],
            **file_fields(dst),
        }
        style = style_for(cid, spec, item["assets"][spec["asset"]], href)
        spath = cdir / "styles" / f"{spec['name']}.json"
        write_json(spath, style)
        assets[f"style-{spec['name']}"] = {
            "href": f"./styles/{spec['name']}.json", "type": STYLE,
            "roles": ["style", "default"] if i == 0 else ["style"],
            "title": spec["title"],
            "description": f"MapLibre style drawing the overview above in the legend of `{spec['name']}`.",
            **file_fields(spath),
        }
    return assets


def overview_time(item: dict) -> dict:
    """The period an overview shows: its source item's interval (PTL-VIZ-008)."""
    p = item.get("properties", {})
    if p.get("start_datetime") and p.get("end_datetime"):
        return {"start_datetime": p["start_datetime"], "end_datetime": p["end_datetime"]}
    if p.get("datetime"):
        return {"datetime": p["datetime"]}
    raise SystemExit(f"{item['id']}: no time for its overview")


# ------------------------------------------------------------------- items

def build_item(cid: str, up: dict, checks: dict, item_dir: Path, coll_href_rel: str,
               parent_rel: str, root_rel: str, rel_path: str) -> dict:
    it = copy.deepcopy(up)
    props = it["properties"]
    proj_v2(props)
    assets = {}
    for key, a in up["assets"].items():
        if "thumbnail" in a.get("roles", []):
            continue  # Thünen's thumbnails send no CORS header (docs/decisions.md)
        assets[key] = data_asset(key, a, checks, visual=(key == primary_asset(cid)))
    it["assets"] = assets
    props["renders"] = {spec["name"]: stac_render(spec, up["assets"][spec["asset"]])
                        for spec in RENDER_SPECS[cid] if spec["asset"] in up["assets"]}
    it["stac_version"] = "1.1.0"
    it["stac_extensions"] = sorted({EXT[k] for k in ("file", "proj", "raster", "sci", "render")}
                                   | ({EXT["class"]} if any("classification:classes" in a for a in assets.values()) else set()))
    it["links"] = [
        link("root", root_rel, title="Thünen Earth Observation (ThEO)"),
        link("parent", parent_rel),
        link("collection", coll_href_rel),
        link("self", f"{PUBLIC_BASE}/{rel_path}", "application/geo+json"),
        link("via", f"{BROWSER}/{cid}/items/{up['id']}", "text/html", "This item in the ThEO STAC browser"),
        link("canonical", f"{API}/collections/{cid}/items/{up['id']}", "application/geo+json",
             "This item in ThEO's STAC API"),
        LICENSE_LINK,
    ] + upstream_links(up, keep=("cite-as",))
    it["collection"] = cid
    write_json(item_dir / f"{up['id']}.json", it)
    return it


def decade(item: dict) -> str:
    y = int((item["properties"].get("start_datetime") or item["properties"]["datetime"])[:4])
    return f"{y // 10 * 10}s"


# -------------------------------------------------------------- collections

def base_collection(cid: str, up: dict, updated: str, rel: str, items: list[dict]) -> dict:
    c = {
        "type": "Collection",
        "stac_version": "1.1.0",
        "stac_extensions": [PORTOLAN] + sorted({EXT[k] for k in ("file", "proj", "raster", "sci", "contacts", "item_assets")}),
        "id": cid,
        "title": up["title"],
        "description": docs.collection_description(cid, up, items),
        "keywords": sorted(set(up.get("keywords", [])) - {"STAC"} | {"Thünen", "ThEO"}),
        "license": up["license"],
        "attribution": ATTRIBUTION,
        "providers": [{"name": "Thünen Institute, Thünen Earth Observation (ThEO)",
                       "roles": ["producer", "licensor"], "url": "https://thuenen.de/theo",
                       "description": "Produces the maps and publishes them in its STAC API at eodata.thuenen.de."},
                      HOST],
        "contacts": CONTACTS,
        "extent": up["extent"],
        "updated": updated,
        "thuenen:source_updated": max((i["properties"].get("updated") or "") for i in items) or None,
    }
    for k in ("sci:doi", "sci:citation", "sci:publications"):
        if k in up:
            c[k] = up[k]
    summ = copy.deepcopy(up.get("summaries", {}))
    if "proj:epsg" in summ:
        summ["proj:code"] = [f"EPSG:{e}" for e in summ.pop("proj:epsg")]
    if summ:
        c["summaries"] = summ
    c["links"] = [
        link("root", "../../catalog.json", title="Thünen Earth Observation (ThEO)"),
        link("parent", "../catalog.json", title=GROUPS[GROUP_OF[cid]]["title"]),
        link("self", f"{PUBLIC_BASE}/{rel}/collection.json"),
        link("describedby", "./README.md", "text/markdown", "Collection README"),
        link("agents", "./AGENTS.md", "text/markdown", "Collection agent guide"),
        link("via", f"{BROWSER}/{cid}", "text/html", "This collection in the ThEO STAC browser"),
        link("canonical", f"{API}/collections/{cid}", "application/json", "This collection in ThEO's STAC API"),
        LICENSE_LINK,
    ] + upstream_links(up) + [
        link("alternate", f"https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/thuenen-theo/{rel}/collection.json",
             "text/html", "Open in the data browser"),
    ]
    return c


def item_assets_of(cid: str, up: dict) -> dict:
    ia = copy.deepcopy(up.get("item_assets", {}))
    ia.pop("thumbnail", None)
    prim = primary_asset(cid)
    if prim in ia and "visual" not in ia[prim].get("roles", []):
        ia[prim]["roles"] = ia[prim].get("roles", ["data"]) + ["visual"]
    return ia


def thumbnail_asset(cid: str, cdir: Path) -> dict:
    src = DOCS / GROUP_OF[cid] / cid / "thumbnail.png"
    if not src.exists():
        raise SystemExit(f"{cid}: no {src.relative_to(DOCS.parent)}: run tools/thumbnails.py")
    shutil.copy2(src, cdir / "thumbnail.png")
    return {"href": "./thumbnail.png", "type": "image/png", "roles": ["thumbnail"],
            "title": docs.thumb_title(cid, None if cid == SCENE_COLLECTION else source_item(cid)),
            "description": "A 3:2 preview of the default style over a light basemap, for catalog cards.",
            **file_fields(cdir / "thumbnail.png")}


def build_collection(cid: str, up: dict, checks: dict, dates: Dates) -> dict:
    group = GROUP_OF[cid]
    rel = f"{group}/{cid}"
    cdir = BUILD / rel
    items_up = load_items(cid)
    dig = digest([up, items_up, {h: checks.get(h) for i in items_up for h in
                                 (a["href"] for a in i["assets"].values())}])
    updated = dates.updated(cid, dig)
    c = base_collection(cid, up, updated, rel, items_up)
    src = source_item(cid)
    assets: dict = {}

    if cid in SINGLE_FILE:
        if len(items_up) != 1:
            raise SystemExit(f"{cid}: expected one upstream item, found {len(items_up)}")
        props = copy.deepcopy(src["properties"])
        proj_v2(props)
        for key, a in src["assets"].items():
            if "thumbnail" in a.get("roles", []):
                continue
            da = data_asset(key, a, checks, visual=(key == primary_asset(cid)))
            for k in ("proj:code", "proj:shape", "proj:transform", "proj:bbox", "gsd"):
                if k in props:
                    da[k] = props[k]
            for k in ("start_datetime", "end_datetime"):
                if k in props:
                    da[k] = props[k]
            assets[key] = da
        c["renders"] = {spec["name"]: stac_render(spec, src["assets"][spec["asset"]]) for spec in RENDER_SPECS[cid]}
        c["stac_extensions"] = sorted(set(c["stac_extensions"]) | {EXT["render"]})
        c["links"].append(link("canonical", f"{API}/collections/{cid}/items/{src['id']}", "application/geo+json",
                               "The single upstream item this collection holds"))
        if any("classification:classes" in a for a in assets.values()):
            c["stac_extensions"].append(EXT["class"])
        c["stac_extensions"].remove(EXT["item_assets"])
    else:
        c["item_assets"] = item_assets_of(cid, up)
        if any("classification:classes" in a for a in c["item_assets"].values()):
            c["stac_extensions"] = sorted(set(c["stac_extensions"]) | {EXT["class"]})
        built = []
        if cid in DECADE_GROUPED:
            by_dec: dict[str, list[dict]] = {}
            for i in items_up:
                by_dec.setdefault(decade(i), []).append(i)
            for dec, its in sorted(by_dec.items()):
                ddir = cdir / dec
                cat = {
                    "type": "Catalog", "stac_version": "1.1.0", "stac_extensions": [PORTOLAN],
                    "id": f"{cid}-{dec}",
                    "title": f"{up['title']}, {dec}",
                    "description": f"The {dec[:-1]}s of [{up['title']}](../collection.json): "
                                   f"{len(its)} annual maps, {its[0]['id'][-4:]} to {its[-1]['id'][-4:]}.",
                    "links": [link("root", "../../../catalog.json"), link("parent", "../collection.json"),
                              link("self", f"{PUBLIC_BASE}/{rel}/{dec}/catalog.json"),
                              link("describedby", "./README.md", "text/markdown", "About this decade"),
                              link("agents", "./AGENTS.md", "text/markdown", "Agent guide")],
                }
                for i in sorted(its, key=lambda x: x["id"]):
                    path = f"{rel}/{dec}/{i['id']}/{i['id']}.json"
                    built.append((path, build_item(cid, i, checks, ddir / i["id"], "../../collection.json",
                                                   "../catalog.json", "../../../../catalog.json", path)))
                    cat["links"].append(link("item", f"./{i['id']}/{i['id']}.json", "application/geo+json",
                                             title=built[-1][1]["properties"].get("title") or i["id"]))
                write_json(ddir / "catalog.json", cat)
                docs.write_decade_docs(cat, its, ddir)
                c["links"].append(link("child", f"./{dec}/catalog.json", title=f"{dec}: {len(its)} years"))
        else:
            for i in sorted(items_up, key=lambda x: x["id"]):
                path = f"{rel}/{i['id']}/{i['id']}.json"
                built.append((path, build_item(cid, i, checks, cdir / i["id"], "../collection.json",
                                               "../collection.json", "../../../catalog.json", path)))
                c["links"].append(link("item", f"./{i['id']}/{i['id']}.json", "application/geo+json",
                                       title=built[-1][1]["properties"].get("title") or i["id"]))
        import indexes
        pf = indexes.write_items_parquet(cdir / "items.parquet", built)
        assets["items"] = {"href": "./items.parquet", "type": PARQUET, "roles": ["collection-mirror"],
                           "title": "Item index (stac-geoparquet)",
                           "description": "Every item of this collection as one stac-geoparquet row, links absolute.",
                           "table:row_count": pf.metadata.num_rows, **file_fields(cdir / "items.parquet")}
        c["stac_extensions"].append(EXT["table"])

    assets.update(overview_assets(cid, cdir, rel, src, visual=cid not in SINGLE_FILE))
    assets["thumbnail"] = thumbnail_asset(cid, cdir)
    c["assets"] = assets
    c["stac_extensions"] = sorted(set(c["stac_extensions"]))
    write_json(cdir / "collection.json", c)
    docs.write_collection_docs(cid, up, c, items_up, cdir)
    return c


def build_scene_collection(cid: str, up: dict, dates: Dates) -> dict:
    import indexes
    group = GROUP_OF[cid]
    rel = f"{group}/{cid}"
    cdir = BUILD / rel
    years = indexes.write_scene_partitions(cid, cdir / "index", up["item_assets"]["data"]["bands"])
    items_dig = digest(sorted((y["year"], y["digest"]) for y in years))
    updated = dates.updated(cid, digest([up, items_dig]))
    c = base_collection(cid, up, updated, rel, [{"properties": {"updated": y["max_updated"]}, "rows": y["rows"]} for y in years])
    # The year items carry tables, not rasters: no raster fields at this level.
    c["stac_extensions"] = [e for e in c["stac_extensions"] if e != EXT["raster"]] + [EXT["table"], EXT["partition"]]
    c["partition:scheme"] = "hive"
    c["partition:glob"] = f"{S3_BASE}/{rel}/index/year=*/items.parquet"
    c["partition:strategy"] = "attribute"
    c["partition:keys"] = [{"name": "year", "type": "string",
                            "description": "Calendar year of the observation, `YYYY`. In the path only, not in the files."}]
    c["item_assets"] = {"index": {"type": PARQUET, "roles": ["data"],
                                  "title": "Scene index for one year (stac-geoparquet)"}}
    built = []
    for y in years:
        iid = f"{cid}-{y['year']}"
        idir = cdir / iid
        path = f"{rel}/{iid}/{iid}.json"
        part = cdir / "index" / f"year={y['year']}" / "items.parquet"
        it = {
            "type": "Feature", "stac_version": "1.1.0",
            "stac_extensions": sorted([EXT["file"], EXT["table"], EXT["proj"]]),
            "id": iid, "collection": cid,
            "bbox": y["bbox"],
            "geometry": {"type": "Polygon", "coordinates": [[
                [y["bbox"][0], y["bbox"][1]], [y["bbox"][2], y["bbox"][1]], [y["bbox"][2], y["bbox"][3]],
                [y["bbox"][0], y["bbox"][3]], [y["bbox"][0], y["bbox"][1]]]]},
            "properties": {
                "title": f"{y['year']}: index of {y['rows']:,} single-date tiles",
                "description": docs.scene_year_description(y),
                "datetime": None,
                "start_datetime": f"{y['year']}-01-01T00:00:00Z",
                "end_datetime": f"{y['year']}-12-31T23:59:59Z",
                "thuenen:source_updated": y["max_updated"],
                "thuenen:first_observation": y["first"],
                "thuenen:last_observation": y["last"],
                "thuenen:tiles": y["tiles"],
                "table:columns": indexes.scene_columns(part),
            },
            "assets": {"index": {
                "href": f"../index/year={y['year']}/items.parquet", "type": PARQUET, "roles": ["data"],
                "title": f"Scene index, {y['year']} (stac-geoparquet)",
                "description": f"One stac-geoparquet row per ThEO item observed in {y['year']}; each row's "
                               "`assets.data.href` is the scene's COG on eodata.thuenen.de.",
                "table:row_count": y["rows"], "table:primary_geometry": "geometry",
                **file_fields(part),
            }},
            "links": [
                link("root", "../../../catalog.json", title="Thünen Earth Observation (ThEO)"),
                link("parent", "../collection.json"), link("collection", "../collection.json"),
                link("self", f"{PUBLIC_BASE}/{path}", "application/geo+json"),
                link("via", f"{BROWSER}/{cid}", "text/html", "The collection in the ThEO STAC browser"),
                LICENSE_LINK,
            ],
        }
        write_json(idir / f"{iid}.json", it)
        built.append((path, it))
        c["links"].append(link("item", f"./{iid}/{iid}.json", "application/geo+json", title=it["properties"]["title"]))
    pf = indexes.write_items_parquet(cdir / "items.parquet", built)
    first_spec = RENDER_SPECS[cid][0]
    assets = {"items": {"href": "./items.parquet", "type": PARQUET, "roles": ["collection-mirror"],
                        "title": "Year item index (stac-geoparquet)",
                        "description": "The year items of this collection, one stac-geoparquet row each. The scenes "
                                       "themselves are in `index/year=*/items.parquet`.",
                        "table:row_count": pf.metadata.num_rows, **file_fields(cdir / "items.parquet")}}
    mosaic_item = {"id": docs.FC_MOSAIC_LABEL, "assets": {"data": up["item_assets"]["data"]},
                   "properties": {"start_datetime": "2025-07-01T00:00:00Z", "end_datetime": "2025-08-31T23:59:59Z"}}
    assets.update(overview_assets(cid, cdir, rel, mosaic_item, visual=True))
    assets[f"overview-{first_spec['name']}"]["description"] = docs.FC_MOSAIC_DESCRIPTION
    assets["thumbnail"] = thumbnail_asset(cid, cdir)
    c["assets"] = assets
    c["stac_extensions"] = sorted(set(c["stac_extensions"]))
    c["table:row_count"] = sum(y["rows"] for y in years)
    write_json(cdir / "collection.json", c)
    docs.write_collection_docs(cid, up, c, years, cdir)
    return c


# ------------------------------------------------------------- root/groups

def build_root(colls: dict[str, dict], dates: Dates) -> None:
    root = json.loads((DOCS / "catalog.json").read_text())
    root["links"] = [l for l in root["links"] if l["rel"] != "child"]
    for g, spec in GROUPS.items():
        gdir = BUILD / g
        cat = {
            "type": "Catalog", "stac_version": "1.1.0", "stac_extensions": [PORTOLAN],
            "id": g, "title": spec["title"],
            "description": docs.group_description(g, [colls[c] for c in spec["collections"]]),
            "updated": max(colls[c]["updated"] for c in spec["collections"]),
            "links": [link("root", "../catalog.json", title=root["title"]),
                      link("parent", "../catalog.json", title=root["title"]),
                      link("self", f"{PUBLIC_BASE}/{g}/catalog.json"),
                      link("describedby", "./README.md", "text/markdown", "Group README"),
                      link("agents", "./AGENTS.md", "text/markdown", "Group agent guide")]
            + [link("child", f"./{c}/collection.json", title=colls[c]["title"]) for c in spec["collections"]],
        }
        write_json(gdir / "catalog.json", cat)
        docs.write_group_docs(g, cat, [colls[c] for c in spec["collections"]], gdir)
        root["links"].append(link("child", f"./{g}/catalog.json", title=spec["title"]))
    root["updated"] = max(c["updated"] for c in colls.values())
    # catalog/icon.png: a 30 km crop of the v302 2025 overview near
    # Magdeburg, in ThEO's crop class colours, cut once and committed.
    shutil.copy2(DOCS / "icon.png", BUILD / "icon.png")
    root["links"] = [l for l in root["links"] if l["rel"] != "icon"] + [
        link("icon", "./icon.png", "image/png", "Catalog icon: crop types near Magdeburg, 2025 (ThEO colours)")]
    write_json(BUILD / "catalog.json", root)
    docs.write_root_docs(root, colls, BUILD)


def export_sync_state() -> None:
    """Publish the harvest under _sync/ so CI and the daily sync start from it.

    gzip with mtime 0, so unchanged items give unchanged bytes and publish.py
    skips them. Nothing links _sync/: it is state, not catalog.
    """
    import gzip
    out = BUILD / "_sync"
    (out / "items").mkdir(parents=True, exist_ok=True)
    shutil.copy2(UPSTREAM / "collections.json", out / "collections.json")
    shutil.copy2(STATE, out / "state.json")
    for cid in COLLECTIONS:
        src = UPSTREAM / "items" / f"{cid}.jsonl"
        with src.open("rb") as fh, open(out / "items" / f"{cid}.jsonl.gz", "wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=6) as gz:
                shutil.copyfileobj(fh, gz)


def main() -> int:
    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True)
    checks = json.loads(CHECKSUMS.read_text())
    ups = load_collections()
    dates = Dates()
    colls = {}
    for cid in COLLECTIONS:
        if cid == SCENE_COLLECTION:
            colls[cid] = build_scene_collection(cid, ups[cid], dates)
        else:
            colls[cid] = build_collection(cid, ups[cid], checks, dates)
        print(f"{cid}: built", file=sys.stderr)
    build_root(colls, dates)
    dates.save()
    export_sync_state()
    return 0


if __name__ == "__main__":
    sys.exit(main())
