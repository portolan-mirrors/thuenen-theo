"""How each collection is drawn: STAC renders, overview colours, style legends.

One table, RENDER_SPECS, drives three outputs so they cannot disagree:

* the ``renders`` object on each item (or single-file collection), which the
  data browser applies to the full-resolution upstream COG;
* the RGBA overview COG per collection (tools/overviews.py);
* the legend in each MapLibre style (tools/build.py).

Kinds:

``classes``    ThEO's own ``classification:classes`` table and its
               ``color_hint`` colours, value by value.
``discrete``   an explicit value -> colour table, for counts and years.
``intervals``  colour classes between measured breaks, for continuous values.
``rgb``        a three-band composite with a fixed stretch.

Breaks and stretches were chosen from value distributions measured on the
zoom-10 overview grids (tools/warp_values.py output); docs/decisions.md
records the measurements.

The render extension requires ``colormap`` to be an object, so an
``intervals`` render is written as a value -> colour table over the
integers of ``INTERVAL_DOMAIN`` (at most 1024 values: portolan-browser's
cap). Values outside it draw transparent.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import load_items  # noqa: E402


def hex_rgb(h: str) -> list[int]:
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


# Sequential ramps, sampled at n stops. Values from matplotlib's published
# colormap tables (viridis, YlGnBu, YlOrBr, Purples, BrBG), which are in the
# public domain; "purples" and "mowing" drop the palest stops so the most
# common low values stay visible on a white or grey basemap.
RAMPS = {
    "viridis": ["440154", "482878", "3e4989", "31688e", "26828e", "1f9e89", "35b779", "6ece58", "b5de2b", "fde725"],
    "ylorbr": ["fff7bc", "fee391", "fec44f", "fe9929", "ec7014", "cc4c02", "993404", "662506"],
    "ylgnbu": ["edf8b1", "c7e9b4", "7fcdbb", "41b6c4", "1d91c0", "225ea8", "253494", "081d58"],
    "brbg_soil": ["f6e8c3", "e7d09a", "d4b06a", "bf812d", "a0632a", "7d4a1e", "5a3414", "3b2004"],
    "plasma": ["0d0887", "5b02a3", "9a179b", "cb4678", "eb7852", "fbb32f", "f0f921"],
    "purples": ["cbc9e2", "9e9ac8", "807dba", "6a51a3", "54278f", "3f007d", "2d004b", "1a0030"],
    "mowing": ["c7e9b4", "7fcdbb", "41b6c4", "1d91c0", "225ea8", "253494", "081d58"],
    "greens": ["f7fcf5", "e5f5e0", "c7e9c0", "a1d99b", "74c476", "41ab5d", "238b45", "005a32"],
}


def resampling_of(spec: dict) -> str:
    """How an overview's value grid is resampled from the upstream COG."""
    return spec.get("resampling") or ("mode" if spec["kind"] in ("classes", "discrete") else "average")


def spec_digest(spec: dict) -> str:
    """SHA-256 of a render spec as drawn (breaks, ramp, band, resampling,
    labels). Published on each overview asset so a pull can tell an
    overview painted from an older spec."""
    blob = json.dumps({**spec, "ramp_stops": RAMPS.get(spec.get("ramp", ""), [])},
                      sort_keys=True, default=list)
    return hashlib.sha256(blob.encode()).hexdigest()


def sample(ramp: str, n: int) -> list[list[int]]:
    stops = RAMPS[ramp]
    if n == 1:
        return [hex_rgb(stops[-1])]
    out = []
    for i in range(n):
        t = i * (len(stops) - 1) / (n - 1)
        lo, hi = int(t), min(int(t) + 1, len(stops) - 1)
        f = t - lo
        a, b = hex_rgb(stops[lo]), hex_rgb(stops[hi])
        out.append([round(a[k] + (b[k] - a[k]) * f) for k in range(3)])
    return out


def _classes(cid: str, asset: str, title: str, name: str = "classes") -> dict:
    return {"name": name, "title": title, "asset": asset, "kind": "classes", "band": 1}


# Grassland age: pixel value = year of the last land-use change, 0 = grassland
# already before 1990 (ThEO's band description).
_AGE_YEARS = list(range(1990, 2024))
_AGE_COLOURS = sample("viridis", len(_AGE_YEARS))

RENDER_SPECS: dict[str, list[dict]] = {
    "crop-type-map-v302": [_classes("crop-type-map-v302", "data", "Crop types (ThEO colours)")],
    "crop-type-map-latest": [_classes("crop-type-map-latest", "data", "Crop types (ThEO colours)")],
    "hist-crop-type-map": [_classes("hist-crop-type-map", "crop_type", "Crop types, 14 classes (ThEO colours)")],
    "winter-cover": [_classes("winter-cover", "data", "Winter cover (ThEO colours)")],
    "tree-species": [_classes("tree-species", "data", "Dominant tree species (ThEO colours)")],
    "grassland-age": [{
        "name": "year-of-change", "title": "Year of the last land-use change", "asset": "data",
        "kind": "discrete", "band": 1,
        "entries": [(0, "Grassland before 1990", [158, 154, 138])]
        + [(y, str(y), c) for y, c in zip(_AGE_YEARS, _AGE_COLOURS)],
    }],
    "grassland-use": [{
        "name": "mowing-count", "title": "Number of mowing events", "asset": "data",
        "kind": "discrete", "band": 1,
        "entries": [(n, f"{n} event" + ("s" if n != 1 else ""), c)
                    for n, c in zip(range(0, 8), [[200, 200, 200]] + sample("mowing", 7))],
    }, {
        # Band 2 holds the day of year of the first mowing event, 0 where
        # no event was detected. Breaks at month starts and mid-months, as
        # days of a non-leap year; the measured distribution behind them is
        # in docs/decisions.md. Mode resampling: an average of dates, or of
        # a date and 0, is no date.
        "name": "first-mowing",
        "title": "Date of the first mowing event (dates for a non-leap year; one day earlier in leap years)",
        "asset": "data",
        "kind": "intervals", "band": 2, "ramp": "plasma", "unit": "day of year", "resampling": "mode",
        "breaks": [1, 121, 135, 152, 166, 182, 213, 244],
        "labels": ["no mowing event (0)", "before 1 May (1 to 120)", "1 to 14 May (121 to 134)",
                   "15 to 31 May (135 to 151)", "1 to 14 June (152 to 165)", "15 to 30 June (166 to 181)",
                   "July (182 to 212)", "August (213 to 243)", "1 September or later (244 and above)"],
        "first_color": [200, 200, 200],
    }],
    "soil-soc-stock": [
        {"name": "soc-stock", "title": "SOC stock, Mg/ha", "asset": "data", "kind": "intervals",
         "band": 1, "ramp": "brbg_soil", "unit": "Mg/ha", "breaks": [35, 40, 50, 60, 75, 100, 130]},
        {"name": "uncertainty", "title": "Uncertainty: 95 % prediction interval, Mg/ha",
         "asset": "uncertainty", "kind": "intervals", "band": 1, "ramp": "purples",
         "unit": "Mg/ha", "breaks": [2, 3, 4, 6, 9, 12, 16]},
    ],
    "soil-soc-content": [
        {"name": "soc-content", "title": "SOC content, g/kg", "asset": "data", "kind": "intervals",
         "band": 1, "ramp": "ylgnbu", "unit": "g/kg", "breaks": [8, 10, 12, 15, 20, 25, 35]},
        {"name": "uncertainty", "title": "Uncertainty: 95 % prediction interval, g/kg",
         "asset": "uncertainty", "kind": "intervals", "band": 1, "ramp": "purples",
         "unit": "g/kg", "breaks": [2, 3, 4, 5, 6, 8, 10]},
    ],
    "soil-clay-content": [
        {"name": "clay", "title": "Clay content, mass %", "asset": "data", "kind": "intervals",
         "band": 1, "ramp": "ylorbr", "unit": "mass %", "breaks": [5, 10, 15, 20, 25, 30, 40]},
        {"name": "uncertainty", "title": "Uncertainty: 95 % prediction interval, mass %",
         "asset": "uncertainty", "kind": "intervals", "band": 1, "ramp": "purples",
         "unit": "mass %", "breaks": [2, 3, 4, 5, 6, 8, 10]},
    ],
    "soil-reflectance-composite": [
        {"name": "true-colour", "title": "True colour (red, green, blue)", "asset": "data",
         "kind": "rgb", "bidx": [3, 2, 1], "rescale": [[0, 2500], [0, 2500], [0, 2500]]},
    ],
}


def source_item(cid: str) -> dict:
    """The item a collection's overview is drawn from: the newest one."""
    items = load_items(cid)
    return max(items, key=lambda i: (i["properties"].get("end_datetime") or i["properties"]["datetime"], i["id"]))


# The scene collection: one RGB render on the three fractions, in the usual
# fractional-cover convention (red = bare soil, green = green vegetation,
# blue = residues). Values are percent (uint8, scale 0.01), nodata 255.
RENDER_SPECS["fractional-cover"] = [
    {"name": "fractions", "title": "Bare soil (red), green vegetation (green), residues (blue)",
     "asset": "data", "kind": "rgb", "bidx": [3, 2, 1], "rescale": [[0, 100], [0, 100], [0, 100]]},
]

INT16_MIN, INT16_MAX = -32767, 32767


def legend(spec: dict, asset: dict | None = None) -> list[dict]:
    """Legend rows: value or interval, label, colour (#rrggbb)."""
    kind = spec["kind"]
    if kind == "classes":
        return [{"value": c["value"], "label": c.get("title") or c["name"], "color": "#" + c["color_hint"].upper()}
                for c in asset["classification:classes"]]
    if kind == "discrete":
        return [{"value": v, "label": lab, "color": "#%02X%02X%02X" % tuple(c)} for v, lab, c in spec["entries"]]
    if kind == "intervals":
        b = spec["breaks"]
        cols = sample(spec["ramp"], len(b) + 1)
        if spec.get("first_color"):
            cols = [spec["first_color"]] + sample(spec["ramp"], len(b))
        unit = spec["unit"]
        rows = [{"min": None, "max": b[0], "label": f"below {b[0]} {unit}"}]
        rows += [{"min": lo, "max": hi, "label": f"{lo} to {hi} {unit}"} for lo, hi in zip(b, b[1:])]
        rows += [{"min": b[-1], "max": None, "label": f"{b[-1]} {unit} and above"}]
        for r, lab in zip(rows, spec.get("labels") or []):
            r["label"] = lab
        for r, c in zip(rows, cols):
            r["color"] = "#%02X%02X%02X" % tuple(c)
        return rows
    return []


def _rgba(color: str) -> list[int]:
    return hex_rgb(color) + [255]


# Integer value range each intervals render covers. Clay is mass %, with a
# few negative predictions (the overview grid's minimum is -13); the others
# are non-negative quantities. 1024 values at most.
INTERVAL_DOMAIN = {"clay": (-200, 823)}


def stac_render(spec: dict, asset: dict) -> dict:
    """A render-extension object for the full-resolution upstream COG."""
    out = {"title": spec["title"], "assets": [spec["asset"]]}
    kind = spec["kind"]
    nodata = asset["bands"][(spec.get("bidx") or [spec.get("band", 1)])[0] - 1].get("nodata")
    if kind in ("classes", "discrete"):
        out["colormap"] = {str(r["value"]): _rgba(r["color"]) for r in legend(spec, asset)}
    elif kind == "intervals":
        lo, hi = INTERVAL_DOMAIN.get(spec["name"], (0, 1023))
        rows = legend(spec, asset)
        cmap = {}
        for v in range(lo, hi + 1):
            for r in rows:
                if (r["min"] is None or v >= r["min"]) and (r["max"] is None or v < r["max"]):
                    cmap[str(v)] = _rgba(r["color"])
                    break
        out["colormap"] = cmap
    elif kind == "rgb":
        out["bidx"] = spec["bidx"]
        out["rescale"] = spec["rescale"]
    if nodata is not None:
        out["nodata"] = nodata
    if kind != "rgb":
        out["bidx"] = [spec.get("band", 1)]
    return out


def paint(spec: dict, asset: dict | None, bands: list, nodata) -> object:
    """RGBA uint8 array (4, h, w) for the overview, from value arrays."""
    import numpy as np

    a = bands[0]
    h, w = a.shape
    rgba = np.zeros((4, h, w), dtype=np.uint8)
    valid = a != nodata
    kind = spec["kind"]
    if kind in ("classes", "discrete"):
        for r in legend(spec, asset):
            m = valid & (a == r["value"])
            for k, c in enumerate(_rgba(r["color"])):
                rgba[k][m] = c
    elif kind == "intervals":
        for r in legend(spec, asset):
            m = valid.copy()
            if r["min"] is not None:
                m &= a >= r["min"]
            if r["max"] is not None:
                m &= a < r["max"]
            for k, c in enumerate(_rgba(r["color"])):
                rgba[k][m] = c
    elif kind == "rgb":
        valid = np.ones_like(a, dtype=bool)
        for k, (band, (lo, hi)) in enumerate(zip(bands, spec["rescale"])):
            valid &= band != nodata
            rgba[k] = np.clip((band.astype("float32") - lo) / (hi - lo) * 255 + 0.5, 0, 255).astype(np.uint8)
        rgba[3][valid] = 255
        rgba[:3, ~valid] = 0
    return rgba
