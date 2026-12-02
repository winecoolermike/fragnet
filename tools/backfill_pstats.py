#!/usr/bin/env python3
"""One-time (resumable) backfill of the extra CS2 player stats archive (pstats.py) for the whole season.

Reads every finished match of the committed history (data/esea-s<N>-matches.json), asks the official FACEIT Data API
for /matches/{id}/stats (paced by fetch_data.data_api: 0.5 s between calls, 429 back-off) and adds each match to
data/esea-s<N>-pstats.json once. Needs FACEIT_API_KEY in the environment (never printed). Safe to stop and re-run.

  FACEIT_API_KEY=... python3 tools/backfill_pstats.py [--max N] [--season-file data.json]
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import fetch_data as fd   # noqa: E402
import history            # noqa: E402
import pstats             # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=100000, help="stop after this many requests")
    ap.add_argument("--data", default=os.path.join(HERE, "data.json"))
    ap.add_argument("--batch", type=int, default=100)
    args = ap.parse_args()
    if not fd.FACEIT_API_KEY:
        sys.exit("FACEIT_API_KEY is not set")
    season = (json.load(open(args.data, encoding="utf-8")).get("cs") or {}).get("season") or {}
    path = pstats.path_for(season)
    h = history.load(season)
    rows = history.to_matches(h)
    a = pstats.load(season, path)
    print(f"season {season.get('name')}: {len(rows)} finished matches in history; archive has {len(a['_done'])}", flush=True)

    def fetch(mid):
        return fd.data_api(f"/matches/{mid}/stats")
    used_total, t0 = 0, time.time()
    while used_total < args.max:
        todo = len(pstats.pending(a, rows))
        if not todo:
            break
        added, used, err = pstats.catch_up(a, rows, fetch, min(args.batch, args.max - used_total))
        used_total += used
        pstats.save(a, path, force=True)
        want, have = pstats.coverage(a, rows)
        print(f"  +{added} (requests {used}); coverage {have}/{want}; pending {len(pstats.pending(a, rows))}; "
              f"{int(time.time() - t0)} s" + (f"; STOPPED: {err}" if err else ""), flush=True)
        if err:
            break
    want, have = pstats.coverage(a, rows)
    print(f"done: {have}/{want} matches in the archive, {len(a['rows'])} player rows, {len(a['miss'])} without usable stats", flush=True)


if __name__ == "__main__":
    main()
