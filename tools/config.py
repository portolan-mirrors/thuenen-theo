"""Shared paths and the collection list for the Thünen ThEO mirror.

Every tool imports its paths from here, so the work directory, the upstream
API and the grouping are defined once.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
DOCS = ROOT / "catalog"  # tracked hand-written docs and root catalog.json
WORK = Path(os.environ.get("THEO_WORK", ROOT.parent / "thuenen-theo-work")).resolve()
UPSTREAM = WORK / "upstream"  # harvested STAC: collections.json, items/<id>.jsonl
DERIVED = WORK / "derived"  # overviews and thumbnails, keyed by collection
BUILD = ROOT / "build" / "catalog"  # the published tree (publish_dir)
CHECKSUMS = TOOLS / "checksums.json"

API = "https://eodata.thuenen.de/stac/api/v1"
BROWSER = "https://eodata.thuenen.de/browser/collections"
PUBLIC_BASE = "https://data.source.coop/portolan-mirrors/thuenen-theo"
# The bucket behind Source Cooperative, anonymously listable: partition:glob
# must be a listable non-HTTP URL (Portolan v0.3.0).
S3_BASE = "s3://us-west-2.opendata.source.coop/portolan-mirrors/thuenen-theo"
UA = "portolan-mirrors-thuenen-theo/1.0 (+https://github.com/portolan-mirrors/thuenen-theo)"

# Subcatalogs, in the order the root lists them. Topics follow ThEO's own
# keywords on each collection (crop type, grassland, soil, fractional cover,
# forest), so the grouping is the publisher's vocabulary.
GROUPS: dict[str, dict] = {
    "crop-types": {
        "title": "Crop types",
        "collections": ["crop-type-map-v302", "crop-type-map-latest", "hist-crop-type-map"],
    },
    "grassland": {
        "title": "Grassland",
        "collections": ["grassland-use", "grassland-age"],
    },
    "soil": {
        "title": "Cropland soils",
        "collections": [
            "soil-soc-stock",
            "soil-soc-content",
            "soil-clay-content",
            "soil-reflectance-composite",
        ],
    },
    "cropland-cover": {
        "title": "Cropland cover through the year",
        "collections": ["winter-cover", "fractional-cover"],
    },
    "forest": {
        "title": "Forest",
        "collections": ["tree-species"],
    },
}

COLLECTIONS = [c for g in GROUPS.values() for c in g["collections"]]
GROUP_OF = {c: g for g, v in GROUPS.items() for c in v["collections"]}

# The one collection too large for one item JSON per upstream item: about
# 400,000 single-date tiles. It is indexed by year in GeoParquet instead.
SCENE_COLLECTION = "fractional-cover"
# One map each: the COGs are collection assets and the collection has no
# items, so no items.parquet (tests/test_item_indexes.py exempts exactly these).
# The three soil property maps have two COGs (prediction and uncertainty),
# which Portolan puts on an item (rashid PTL-COL-004), so they are not here.
SINGLE_FILE = frozenset({"grassland-age", "soil-reflectance-composite"})


def load_collections() -> dict[str, dict]:
    data = json.loads((UPSTREAM / "collections.json").read_text())
    return {c["id"]: c for c in data}


def load_items(cid: str) -> list[dict]:
    path = UPSTREAM / "items" / f"{cid}.jsonl"
    with path.open() as fh:
        return [json.loads(line) for line in fh if line.strip()]


def national_hrefs() -> list[str]:
    """Every linked COG outside the scene collection, deduplicated."""
    hrefs = set()
    for cid in COLLECTIONS:
        if cid == SCENE_COLLECTION:
            continue
        for item in load_items(cid):
            for asset in item["assets"].values():
                if "thumbnail" not in asset.get("roles", []):
                    hrefs.add(asset["href"])
    return sorted(hrefs)
