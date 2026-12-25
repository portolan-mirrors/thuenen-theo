#!/usr/bin/env python3
"""Every collection with items has a stac-geoparquet index next to it.

For each collection.json under build/catalog/ that has items (item JSON in
its own tree), checks:
- `items.parquet` exists beside it, and the collection's `items` asset
  points at it;
- the file is stac-geoparquet: it has `type`, `stac_version`, `id`,
  `geometry`, `bbox` and `assets` columns;
- it holds one row per item JSON in the collection's tree, with the same ids.

For the scene collection it also checks that every year item's `index`
partition exists and holds `table:row_count` rows.

A single-file collection carries its data at collection level and has no
items, so it has no index. It is exempt, and the exempt set must equal
SINGLE_FILE in tools/config.py, so a collection that lost its items by
accident still fails.

    python3 tests/test_item_indexes.py
"""
import json
import sys
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from config import COLLECTIONS, SCENE_COLLECTION, SINGLE_FILE  # noqa: E402

CAT = ROOT / "build" / "catalog"
REQUIRED = {"type", "stac_version", "id", "geometry", "bbox", "assets"}


def item_ids(cdir: Path) -> Counter:
    ids = Counter()
    for p in cdir.rglob("*.json"):
        if p.name in ("collection.json", "catalog.json") or "styles" in p.parts:
            continue
        d = json.loads(p.read_text())
        if d.get("type") == "Feature":
            ids[d["id"]] += 1
    return ids


def check_collection(cpath: Path, exempt: list) -> list[str]:
    cdir = cpath.parent
    coll = json.loads(cpath.read_text())
    ids = item_ids(cdir)
    if not ids:
        exempt.append(coll["id"])
        return []
    errors = []
    index = cdir / "items.parquet"
    if not index.exists():
        return [f"{coll['id']}: has {sum(ids.values())} items and no items.parquet"]
    href = coll.get("assets", {}).get("items", {}).get("href")
    if href != "./items.parquet":
        errors.append(f"{coll['id']}: items asset href is {href!r}, not ./items.parquet")
    pf = pq.ParquetFile(index)
    missing = REQUIRED - set(pf.schema_arrow.names)
    if missing:
        errors.append(f"{coll['id']}: items.parquet lacks columns {sorted(missing)}")
    rows = Counter(pq.read_table(index, columns=["id"]).column("id").to_pylist())
    if rows != ids:
        errors.append(f"{coll['id']}: items.parquet ids differ from the item JSON "
                      f"({sum(rows.values())} rows, {sum(ids.values())} items)")
    if coll["id"] == SCENE_COLLECTION:
        for p in cdir.glob(f"{SCENE_COLLECTION}-*/*.json"):
            it = json.loads(p.read_text())
            a = it["assets"]["index"]
            part = (p.parent / a["href"]).resolve()
            if not part.exists():
                errors.append(f"{it['id']}: index partition {a['href']} is missing")
                continue
            n = pq.ParquetFile(part).metadata.num_rows
            if n != a["table:row_count"]:
                errors.append(f"{it['id']}: partition holds {n} rows, the item says {a['table:row_count']}")
    return errors


def main() -> int:
    if not CAT.is_dir():
        print("no build/catalog/: run tools/build.py first")
        return 1
    errors, exempt = [], []
    paths = sorted(CAT.rglob("collection.json"))
    seen = {json.loads(p.read_text())["id"] for p in paths}
    if seen != set(COLLECTIONS):
        errors.append(f"collections built {sorted(seen)} differ from tools/config.py")
    for p in paths:
        errors += check_collection(p, exempt)
    if set(exempt) != set(SINGLE_FILE):
        errors.append(f"collections without items {sorted(exempt)} are not exactly "
                      f"SINGLE_FILE {sorted(SINGLE_FILE)}")
    for e in errors:
        print("error ", e)
    if errors:
        return 1
    print(f"OK: {len(paths) - len(exempt)} collections indexed; "
          f"{len(exempt)} single-file collections exempt: {', '.join(sorted(exempt))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
