#!/usr/bin/env python3
"""The facts the guides state, checked against the built catalog.

The catalog/**/AGENTS.md files state grids, nodata values, class tables and
which files two collections share. Each fact is checked here against
build/catalog/, which carries ThEO's metadata, so a change upstream that
makes a guide wrong fails the gate instead of misleading a reader.

    python3 tests/test_claims.py
"""
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
CAT = ROOT / "build" / "catalog"

ORIGIN_10M = (4016026.363, 3554919.608)
errors: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        errors.append(msg)


def collection(group: str, cid: str) -> dict:
    return json.loads((CAT / group / cid / "collection.json").read_text())


def items(group: str, cid: str) -> list[dict]:
    out = []
    for p in sorted((CAT / group / cid).rglob("*.json")):
        if p.name == "collection.json" or "styles" in p.parts:
            continue
        d = json.loads(p.read_text())
        if d.get("type") == "Feature":
            out.append(d)
    return sorted(out, key=lambda i: i["id"])


def grid(obj: dict, asset: str) -> tuple:
    a = obj["assets"][asset]
    props = obj.get("properties", {})
    shape = a.get("proj:shape") or props.get("proj:shape") or obj.get("proj:shape")
    tr = a.get("proj:transform") or props.get("proj:transform") or obj.get("proj:transform")
    return tuple(shape), (round(tr[0], 3), round(tr[2], 3), round(tr[5], 3))


def nodata(obj: dict, asset: str) -> set:
    return {b.get("nodata") for b in obj["assets"][asset]["bands"]}


def classes(obj: dict, asset: str) -> list[dict]:
    return obj["assets"][asset]["classification:classes"]


def contiguous(years: list[str], first: str, at_least: int) -> bool:
    """Every year from `first` to the newest, at least `at_least` of them."""
    ys = sorted(int(y) for y in years)
    return bool(ys) and ys[0] == int(first) and ys == list(range(ys[0], ys[-1] + 1)) and len(ys) >= at_least


def main() -> int:
    if not CAT.is_dir():
        print("no build/catalog/: run tools/build.py first")
        return 1

    v302 = items("crop-types", "crop-type-map-v302")
    latest = items("crop-types", "crop-type-map-latest")
    hist = items("crop-types", "hist-crop-type-map")
    gu = items("grassland", "grassland-use")
    wc = items("cropland-cover", "winter-cover")
    ts = items("forest", "tree-species")

    # crop-type-map-latest links the v302 files for every finalized year.
    by_year = {i["id"][-4:]: i["assets"]["data"] for i in v302}
    prelim = []
    for it in latest:
        a = it["assets"]["data"]
        y = it["id"][-4:]
        if y in by_year:
            for k in ("href", "file:size", "file:checksum"):
                check(a[k] == by_year[y][k], f"latest {y}: {k} differs from v302")
        if not a["href"].endswith("_v302_COG.tif"):
            prelim.append(it["id"])
    # Counts grow by a year at a time, so they are checked as floors and
    # contiguous ranges: a new year passes, a lost one fails.
    check(len(prelim) <= 1 and (not prelim or prelim[0] == latest[-1]["id"]),
          f"only the newest latest year may be preliminary, found {prelim}")
    check(set(by_year) <= {i["id"][-4:] for i in latest}, "latest lacks a finalized v302 year")
    check(contiguous([i["id"][-4:] for i in latest], "2017", 10),
          f"latest years {[i['id'][-4:] for i in latest]}: a year is missing")
    check(contiguous([i["id"][-4:] for i in v302], "2017", 9), f"v302 years {[i['id'][-4:] for i in v302]}")

    # Classes.
    for it in v302:
        cl = classes(it, "data")
        check(len(cl) == 25, f"{it['id']}: {len(cl)} classes, the guide says 25")
        check(all("count" in c for c in cl), f"{it['id']}: a class lacks ThEO's count")
    check({c["value"] for c in classes(hist[0], "crop_type")} ==
          {110, 120, 130, 200, 1401, 1402, 1501, 1502, 1601, 1603, 3003, 4001, 4002, 4003},
          "hist-crop-type-map codes differ from the guide")
    check(contiguous([i["id"][-4:] for i in hist], "1990", 34), "hist-crop-type-map years are not 1990 onwards")
    check(len(hist[0]["assets"]["cso"]["bands"]) == 12, "cso is not 12 bands")
    check([(c["value"], "count" in c) for c in classes(wc[0], "data")] ==
          [(1, False), (2, False), (3, False), (4, False)], "winter-cover classes differ from the guide")
    check({c["value"] for c in classes(ts[0], "data")} == {2, 3, 4, 5, 6, 8, 9, 10, 14, 16, 17},
          "tree-species codes differ from the guide")

    # Nodata per product (catalog/AGENTS.md).
    expect = [(v302[0], "data", {0}), (hist[0], "crop_type", {0}), (hist[0], "cso", {255}),
              (gu[0], "data", {-9999}), (wc[0], "data", {255}), (ts[0], "data", {255})]
    for obj, asset, nd in expect:
        check(nodata(obj, asset) == nd, f"{obj['id']} {asset}: nodata {nodata(obj, asset)}, guide says {nd}")
    # The three property maps are one item each; the reflectance composite is
    # a single-file collection with its COG at collection level.
    soils = {cid: items("soil", cid)[0] for cid in ("soil-soc-stock", "soil-soc-content", "soil-clay-content")}
    soils["soil-reflectance-composite"] = collection("soil", "soil-reflectance-composite")
    for cid in ("soil-soc-stock", "soil-soc-content", "soil-clay-content"):
        check(len(items("soil", cid)) == 1 and set(soils[cid]["assets"]) >= {"data", "uncertainty"},
              f"{cid}: the guide says one item with data and uncertainty")
    age = collection("grassland", "grassland-age")
    for c in (*soils.values(), age):
        for k, a in c["assets"].items():
            if "bands" in a and k in ("data", "uncertainty"):
                check(nodata(c, k) == {-32768}, f"{c['id']} {k}: nodata {nodata(c, k)}")

    # Grids.
    for it in v302 + latest + gu + wc:
        check(grid(it, "data") == ((90000, 66000), (10.0, *ORIGIN_10M)), f"{it['id']}: grid {grid(it, 'data')}")
    for c in soils.values():
        for k in ("data", "uncertainty"):
            if k in c["assets"]:
                check(grid(c, k) == ((84000, 66000), (10.0, *ORIGIN_10M)), f"{c['id']} {k}: grid {grid(c, k)}")
    check(grid(age, "data") == ((30000, 22000), (30.0, *ORIGIN_10M)), f"grassland-age grid {grid(age, 'data')}")
    for it in hist:
        check(grid(it, "crop_type") == ((28913, 21373), (30.0, 4031326.363, 3551469.608)),
              f"{it['id']}: grid {grid(it, 'crop_type')}")
    for it in ts:
        check(grid(it, "data") == ((87000, 66000), (10.0, 4016026.25, 3554919.5)), f"{it['id']}: grid {grid(it, 'data')}")

    # Bands.
    check([b["name"] for b in gu[0]["assets"]["data"]["bands"]] ==
          ["mowing_count"] + [f"mowing_doy_{n}" for n in range(1, 7)], "grassland-use bands differ")
    refl = soils["soil-reflectance-composite"]["assets"]["data"]["bands"]
    check([b["name"] for b in refl] == ["blue", "green", "red", "rededge1", "rededge2", "rededge3",
                                        "broadnir", "nir", "swir1", "swir2"], "reflectance bands differ")
    check({b.get("raster:scale") for b in refl} == {0.0001}, "reflectance scale is not 0.0001")

    # Fractional Cover: scale in item_assets only; platforms.
    fc = collection("cropland-cover", "fractional-cover")
    part = sorted((CAT / "cropland-cover" / "fractional-cover" / "index").glob("year=*/items.parquet"))
    check(contiguous([p.parent.name.removeprefix("year=") for p in part], "2017", 10),
          f"Fractional Cover partitions {[p.parent.name for p in part]} are not every year from 2017")
    platforms = set()
    for p in part:
        platforms |= set(pq.read_table(p, columns=["platform"]).column("platform").to_pylist())
    check(platforms == {"sentinel-2a", "sentinel-2b", "sentinel-2c", "landsat-7", "landsat-8", "landsat-9"},
          f"Fractional Cover platforms {sorted(platforms)}")
    first = pq.read_table(part[-1], columns=["assets"]).slice(0, 1).to_pylist()[0]
    check([b.get("raster:scale") for b in first["assets"]["data"]["bands"]] == [0.01] * 3,
          "Fractional Cover rows lack raster:scale 0.01 on their bands")
    check(fc["table:row_count"] > 390000, f"Fractional Cover has {fc['table:row_count']} scenes")

    for e in errors:
        print("error ", e)
    if errors:
        return 1
    print("OK: every checked guide claim holds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
