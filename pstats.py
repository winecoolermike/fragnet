#!/usr/bin/env python3
"""Extra CS2 player stats (Dec 2026): clutches, entry duels, utility damage, enemies flashed, multi-kills.

FACEIT's per-match stats (/matches/{id}/stats) carry ~47 numbers per player; the site's scoreboards keep five of
them. This module adds up the rest per player and division over the season.

Archive (committed, append-only like the match history): data/esea-s<season>-pstats.json
  {"v":1, "season":{..}, "saved":iso, "cols":[...], "done":[match ids added], "miss":{id: iso} (no usable stats),
   "rows":{"<player id>|<REGION>|<Division>": [nick, <COLS values>...]}}
A match is added once (its id goes to "done"), so a refresh only adds new matches; catch_up() pages older ones in
a few requests per run until the whole season is covered (tools/backfill_pstats.py does it in one go locally).

Definitions (FACEIT's own per-match fields):
  clutch attempts/wins = 1v1Count/1v1Wins + 1v2Count/1v2Wins (FACEIT does not count 1v3 or larger)
  entry kills = Entry Wins, entry attempts = Entry Count (first duel of the round)
  utility damage = Utility Damage, enemies flashed = Enemies Flashed
  triple+ = Triple + Quadro + Penta kills (rounds with 3, 4 or 5 kills)
  v2 columns: assists, MVPs, double kills, flashes thrown / successful flashes, utility thrown / successful utility, pistol kills

build(dist) writes the browser files pstats-na.js / pstats-eu.js (lazy, one per region); the app loads the region it needs.
"""
import json
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "data")
VERSION = 2   # v2 (Dec 2026): adds assists, MVPs, double kills, flash/utility counts, pistol kills; a v1 archive is rebuilt
SAVE_EVERY_H = 3
# value columns after the nick (browser file rows: [nick, ...these...])
COLS = ["mp", "rnd", "c1a", "c1w", "c2a", "c2w", "ck", "ec", "ew", "ud", "ef", "k3", "k4", "k5", "sn", "t",
        "ast", "mvp", "k2", "fc", "fs", "uc", "us", "pk"]
FIELDS = {   # col -> FACEIT player_stats key
    "c1a": "1v1Count", "c1w": "1v1Wins", "c2a": "1v2Count", "c2w": "1v2Wins", "ck": "Clutch Kills",
    "ec": "Entry Count", "ew": "Entry Wins", "ud": "Utility Damage", "ef": "Enemies Flashed",
    "k3": "Triple Kills", "k4": "Quadro Kills", "k5": "Penta Kills", "sn": "Sniper Kills",
    "ast": "Assists", "mvp": "MVPs", "k2": "Double Kills", "fc": "Flash Count", "fs": "Flash Successes",
    "uc": "Utility Count", "us": "Utility Successes", "pk": "Pistol Kills"}
MISS_RETRY_DAYS = 3


def path_for(season):
    n = (season or {}).get("number")
    return os.path.join(DIR, f"esea-s{int(n)}-pstats.json") if n else None


def empty(season):
    return {"v": VERSION, "season": {k: (season or {}).get(k) for k in ("id", "name", "number", "start", "end")},
            "saved": None, "cols": COLS, "done": [], "miss": {}, "rows": {}}


def load(season=None, path=None):
    path = path or path_for(season)
    try:
        with open(path, encoding="utf-8") as fh:
            a = json.load(fh)
        if a.get("v") != VERSION or (season and (a.get("season") or {}).get("id") not in (None, season.get("id"))):
            a = empty(season)
            a["_done"] = set()
            return a
        a["_done"] = set(a.get("done") or [])
        return a
    except (OSError, ValueError, TypeError):
        a = empty(season)
        a["_done"] = set()
        return a


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def parse(st):
    """/matches/{id}/stats JSON -> list of (player id, nick, rounds, {col: value}) one per player per map; [] when unusable."""
    out = []
    for rd in (st or {}).get("rounds") or []:
        rounds = int(_num((rd.get("round_stats") or {}).get("Rounds")))
        if rounds < 1:
            continue
        for t in rd.get("teams") or []:
            for p in t.get("players") or []:
                ps = p.get("player_stats") or {}
                pid = p.get("player_id")
                if not pid or "Kills" not in ps:
                    continue
                out.append((pid, p.get("nickname") or "", rounds, {c: int(_num(ps.get(k))) for c, k in FIELDS.items()},
                            int(_num(ps.get("Kills"))), _num(ps.get("ADR"))))
    return out


def usable(lines):
    """FACEIT sometimes publishes a match with every row empty (0 kills, ~0 ADR): not usable (yet)."""
    return bool(lines) and any(k > 0 or adr >= 10 for *_, k, adr in lines)


def add(a, match_id, region, division, st, t=None):
    """Add one match to the archive. Returns True when added, False when it has no usable stats (goes to "miss")."""
    if match_id in a["_done"]:
        return False
    lines = parse(st)
    if not usable(lines):
        a["miss"][match_id] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return False
    ts = 0
    try:
        ts = int(datetime.fromisoformat(t).timestamp()) if t else 0
    except (TypeError, ValueError):
        pass
    seen = set()
    for pid, nick, rounds, v, _k, _adr in lines:
        key = f"{pid}|{region}|{division}"
        r = a["rows"].get(key)
        if r is None:
            r = a["rows"][key] = [nick] + [0] * len(COLS)
        vals = r[1:]
        i = {c: j for j, c in enumerate(COLS)}
        if key not in seen:               # one "match played" per player (a best-of-3 has up to 3 maps)
            vals[i["mp"]] += 1
            seen.add(key)
        # "maps" counts matches (series); rounds are summed over all maps
        vals[i["rnd"]] += rounds
        for c, x in v.items():
            vals[i[c]] += x
        if ts >= vals[i["t"]]:
            vals[i["t"]] = ts
            if nick:
                r[0] = nick
        r[1:] = vals
    a["_done"].add(match_id)
    a["miss"].pop(match_id, None)
    return True


def pending(a, rows, now=None):
    """History rows ((id, region, division, t, nostats) tuples) still to add, newest first (recent misses wait)."""
    now = now or datetime.now(timezone.utc)
    out = []
    for r in rows:
        mid = r["id"]
        if mid in a["_done"] or r.get("nostats"):
            continue
        m = a["miss"].get(mid)
        if m:
            try:
                if (now - datetime.fromisoformat(m)).days < MISS_RETRY_DAYS:
                    continue
                if (now - datetime.fromisoformat(r.get("t") or m)).days > 14:
                    continue                        # long finished and still no stats: give up
            except ValueError:
                continue
        out.append(r)
    out.sort(key=lambda r: r.get("t") or "", reverse=True)
    return out


def save(a, path, force=False, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        last = datetime.fromisoformat(a.get("saved")) if a.get("saved") else None
    except ValueError:
        last = None
    if not force and last and (now - last).total_seconds() < SAVE_EVERY_H * 3600:
        return False
    a["saved"] = now.isoformat(timespec="seconds")
    a["done"] = sorted(a["_done"])
    head = {k: a[k] for k in ("v", "season", "saved", "cols", "miss")}
    head = json.dumps(head, ensure_ascii=False, separators=(",", ":"), sort_keys=True)[:-1]
    text = (head + ',"done":' + json.dumps(a["done"], separators=(",", ":")) + ',"rows":{\n'
            + ",\n".join(json.dumps(k) + ":" + json.dumps(a["rows"][k], ensure_ascii=False, separators=(",", ":")) for k in sorted(a["rows"]))
            + "\n}}\n")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)
    return True


def catch_up(a, rows, fetch_stats, budget, delay_note=None):
    """Fetch and add up to `budget` pending matches. fetch_stats(match_id) -> stats JSON or None (raises on rate limit / auth).
    Returns (added, requests, error or None)."""
    added = used = 0
    for r in pending(a, rows)[:budget]:
        used += 1
        try:
            st = fetch_stats(r["id"])
        except Exception as e:   # rate limit / auth / network: stop, keep what we have
            return added, used, str(e)[:80]
        if add(a, r["id"], r["region"], r["division"], st, r.get("t")):
            added += 1
    return added, used, None


def coverage(a, rows):
    """(matches with stats in the history, added to the archive)"""
    want = [r["id"] for r in rows if not r.get("nostats")]
    return len(want), sum(1 for m in want if m in a["_done"])


def build(dist, season=None):
    """Write dist/pstats-<region>.js from the archive of the season in dist/data.json. Rows are only kept with >= 1 round."""
    data = json.load(open(os.path.join(dist, "data.json"), encoding="utf-8"))
    season = season or (data.get("cs") or {}).get("season") or {}
    path = path_for(season)
    if not path or not os.path.exists(path):
        print("[pstats] no archive for this season: nothing to build")
        return {}
    a = load(season, path)
    by = {}
    for key, r in a["rows"].items():
        _pid, region, division = key.split("|", 2)
        by.setdefault(region, []).append([r[0], division] + r[1:])
    out = {}
    for region, rows in sorted(by.items()):
        rows.sort(key=lambda x: (x[1], x[0].lower()))
        blob = json.dumps({"cols": ["nick", "division"] + COLS, "rows": rows, "built": a.get("saved")}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        name = f"pstats-{region.lower()}.js"
        with open(os.path.join(dist, name), "w", encoding="utf-8") as fh:
            fh.write("(window.ESB_PS = window.ESB_PS || {})[" + json.dumps(region) + "] = " + blob + ";\n")
        out[name] = len(blob)
    print("[pstats] " + ", ".join(f"{k} {v // 1024} KB" for k, v in out.items()))
    return out


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "dist")
