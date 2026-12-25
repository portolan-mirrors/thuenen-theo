#!/usr/bin/env python3
"""Run every SQL and Python block in the catalog's README.md and AGENTS.md files.

    python3 tests/test_queries.py          # the docs in build/catalog/
    python3 tests/test_queries.py --live   # the docs as published

Each ```sql fence runs in DuckDB, each ```python fence in a fresh
interpreter. The blocks read the published URLs (the bucket and
eodata.thuenen.de), so this needs the network and a published catalog, and
tests/run_all.py does not run it; sync.yml runs the --live form after every
publish and on its daily schedule.

A block fails when it errors, or when SQL returns no rows or Python prints
nothing. Where a guide states a block's result, EXPECT pins it: the text
must appear in the block's output, so a stated result that stops being
true fails the run.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from config import PUBLIC_BASE  # noqa: E402

OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*([^\s`]*)[^`]*$")

# (document, index of the block among that document's sql+python blocks)
#   -> text the output must contain. Each one is a result a guide states.
EXPECT = {
    ("AGENTS.md", 1): "(100, 100)",
    ("AGENTS.md", 2): "Winter wheat",
    ("crop-types/crop-type-map-v302/AGENTS.md", 0): "Permanent grassland 5322603 ha",
    ("crop-types/crop-type-map-latest/AGENTS.md", 0): "crop-type-map-latest-",
    ("cropland-cover/fractional-cover/AGENTS.md", 0): "fractional-cover-2017",
    ("cropland-cover/fractional-cover/AGENTS.md", 1): "sentinel-2a",
    ("cropland-cover/fractional-cover/AGENTS.md", 2): "2026",
    ("grassland/grassland-use/AGENTS.md", 0): "2 182",
    ("soil/soil-soc-stock/AGENTS.md", 0): "soc_stock.tif 99\nsoc_stock_uncertainty.tif 8",
}
# Blocks whose output must be exactly this many result rows (SQL only).
EXPECT_ROWS = {
    ("crop-types/crop-type-map-latest/AGENTS.md", 0): 1,
}


def fences(text: str) -> list[tuple[str, str]]:
    """(language, body) of the sql and python fences in a Markdown document."""
    out = []
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        m = OPEN.match(lines[i])
        if not m:
            i += 1
            continue
        fence, lang = m.group(1), m.group(2).lower()
        close = re.compile(r"^ {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*$")
        body = []
        i += 1
        while i < len(lines) and not close.match(lines[i]):
            body.append(lines[i])
            i += 1
        i += 1
        if lang in ("sql", "python"):
            out.append((lang, "\n".join(body) + "\n"))
    return out


def documents(live: bool) -> dict[str, str]:
    """Relative path -> text of every README.md and AGENTS.md in the catalog.

    Locally from build/catalog/; live by crawling the published catalog from
    its root through `child` links, so the run checks what readers see.
    """
    if not live:
        local = ROOT / "build" / "catalog"
        rels = sorted(str(p.relative_to(local)) for p in local.rglob("*.md")
                      if p.name in ("README.md", "AGENTS.md") and "_sync" not in p.parts)
        return {r: (local / r).read_text() for r in rels}
    import json
    from urllib.parse import urljoin

    def get(url: str) -> str:
        with urllib.request.urlopen(url, timeout=60) as resp:
            return resp.read().decode()

    out, queue, seen = {}, [f"{PUBLIC_BASE}/catalog.json"], set()
    while queue:
        url = queue.pop()
        if url in seen:
            continue
        seen.add(url)
        doc = json.loads(get(url))
        base = url.rsplit("/", 1)[0]
        rel_dir = base.removeprefix(PUBLIC_BASE).strip("/")
        for name in ("README.md", "AGENTS.md"):
            rel = f"{rel_dir}/{name}" if rel_dir else name
            out[rel] = get(f"{base}/{name}")
        queue += [urljoin(url, link["href"]) for link in doc.get("links", []) if link["rel"] == "child"]
    return dict(sorted(out.items()))


def run_sql(body: str) -> tuple[str, int]:
    import duckdb

    con = duckdb.connect()
    rows: list = []
    for stmt in [s for s in body.split(";") if s.strip()]:
        res = con.execute(stmt)
        if res.description:
            rows = res.fetchall()
    return "\n".join(map(str, rows)), len(rows)


def run_python(body: str) -> str:
    proc = subprocess.run([sys.executable, "-I", "-c", body], capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "exit status "
                           f"{proc.returncode}")
    return proc.stdout


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", action="store_true", help="read the published docs")
    args = ap.parse_args()
    failed, ran, seen = [], 0, set()
    for rel, text in documents(args.live).items():
        for n, (lang, body) in enumerate(fences(text)):
            key = (rel, n)
            seen.add(key)
            ran += 1
            try:
                if lang == "sql":
                    out, rows = run_sql(body)
                    if rows == 0:
                        raise RuntimeError("returned no rows")
                    want = EXPECT_ROWS.get(key)
                    if want is not None and rows != want:
                        raise RuntimeError(f"returned {rows} rows, the guide says {want}")
                else:
                    out = run_python(body)
                    if not out.strip():
                        raise RuntimeError("printed nothing")
                if key in EXPECT and EXPECT[key] not in out:
                    raise RuntimeError(f"output lacks the stated result {EXPECT[key]!r}: {out[:200]!r}")
                print(f"ok     {rel} #{n} ({lang}): {out.strip().splitlines()[0][:100] if out.strip() else ''}")
            except Exception as exc:  # noqa: BLE001 - report every block
                failed.append(key)
                print(f"error  {rel} #{n} ({lang}): {exc}")
    for key in sorted(set(EXPECT) | set(EXPECT_ROWS)):
        if key not in seen:
            failed.append(key)
            print(f"error  {key[0]} #{key[1]}: a pinned result names a block that no longer exists")
    if ran == 0:
        print("error  no blocks found")
        return 1
    print(f"{ran - len(failed)}/{ran} blocks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
