#!/usr/bin/env python3
"""Exit 1 when the bucket was published from newer state than this checkout.

A sync run that publishes and then fails to commit leaves the bucket ahead
of git. Publishing from git then would move collections' `updated`
backwards. Compares tools/state.json with the published _sync/state.json:
for every collection the bucket knows, git must hold the same or a later
`updated`. Recover by committing the state from the failed run's
`sync-state` artifact (README.md).
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import PUBLIC_BASE, UA  # noqa: E402

STATE = Path(__file__).resolve().parent / "state.json"


def main() -> int:
    req = urllib.request.Request(f"{PUBLIC_BASE}/_sync/state.json", headers={"User-Agent": UA})
    try:
        published = json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            print("no published state yet")
            return 0
        raise
    local = json.loads(STATE.read_text())
    behind = [cid for cid, v in published.items()
              if cid not in local or local[cid]["updated"] < v["updated"]]
    if behind:
        print(f"the bucket is ahead of git for: {', '.join(sorted(behind))}", file=sys.stderr)
        return 1
    print("git is level with or ahead of the bucket")
    return 0


if __name__ == "__main__":
    sys.exit(main())
