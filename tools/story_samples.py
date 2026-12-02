#!/usr/bin/env python3
"""Pretend-pre-match story samples (local preview tool, nothing is published).

    python tools/story_samples.py scan  <dist-folder-with-data.json,teams.json,rank.json>
    python tools/story_samples.py build <dist-folder> <out-folder> <match id> [<match id> ...]

For a REAL finished NA match this rebuilds what the site knew just before it started - the ESB map Elo, record, form,
head to head, and every player's season totals and recent matches - using only matches played earlier, then runs the
normal writeups.deep_record() on it. Per-match player lines for the two teams come from the official match stats
endpoint (read only, paced, cached in <out>/cache; the API key is read from the FACEIT_API_KEY environment variable
and never printed or written).
Writes <out>/samples.json (prediction records, same shape as predictions.json) and <out>/samples.md (plain text).
"""
import json
import os
import sys
import time
import urllib.request
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ranking          # noqa: E402
import writeups as W    # noqa: E402

API = "https://open.faceit.com/data/v4"
FIELDS = {"c1a": "1v1Count", "c1w": "1v1Wins", "c2a": "1v2Count", "c2w": "1v2Wins", "ec": "Entry Count", "ew": "Entry Wins",
          "ud": "Utility Damage", "ef": "Enemies Flashed", "k3": "Triple Kills", "k4": "Quadro Kills", "k5": "Penta Kills", "sn": "Sniper Kills"}


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def get_stats(mid, cache_dir):
    path = os.path.join(cache_dir, mid + ".json")
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    key = os.environ.get("FACEIT_API_KEY", "")
    if not key:
        raise SystemExit("FACEIT_API_KEY is not set")
    req = urllib.request.Request(f"{API}/matches/{quote(mid, safe='')}/stats", headers={"Authorization": "Bearer " + key, "Accept": "application/json"})
    time.sleep(0.5)
    with urllib.request.urlopen(req, timeout=30) as r:
        st = json.load(r)
    json.dump(st, open(path, "w", encoding="utf-8"), separators=(",", ":"))
    return st


def lines_of(st, t1id, t2id, mt, mid):
    """{(side team id, player id): line} for one series."""
    acc = {}
    for rd in st.get("rounds") or []:
        rounds = int(num((rd.get("round_stats") or {}).get("Rounds")))
        if rounds < 1:
            continue
        for team in rd.get("teams") or []:
            tid = team.get("team_id")
            if tid not in (t1id, t2id):
                continue
            for p in team.get("players") or []:
                ps = p.get("player_stats") or {}
                if "Kills" not in ps:
                    continue
                a = acc.setdefault((tid, p["player_id"]), {"nick": p.get("nickname") or "", "t": mt, "mid": mid, "rounds": 0, "k": 0.0, "d": 0.0,
                                                           "adrr": 0.0, "hsr": 0.0, **{c: 0.0 for c in FIELDS}})
                a["rounds"] += rounds
                a["k"] += num(ps.get("Kills")); a["d"] += num(ps.get("Deaths"))
                a["adrr"] += num(ps.get("ADR")) * rounds; a["hsr"] += num(ps.get("Headshots %")) * rounds
                for c, k in FIELDS.items():
                    a[c] += num(ps.get(k))
    out = {}
    for key, a in acc.items():
        if a["rounds"] and (a["k"] > 0 or a["adrr"] / a["rounds"] >= 10):     # skip empty rows (missing stats)
            a["adr"] = a["adrr"] / a["rounds"]; a["hs"] = a["hsr"] / a["rounds"]
            out[key] = a
    return out


class TimeMachinePool:
    """Same interface as writeups.SeasonPool, built only from series played before `before`."""

    def __init__(self, lines_by_team, avgs, region, division):
        self.by_team, self.avgs, self.region, self.division = lines_by_team, avgs, region, division

    def team_players(self, tid, region, division, roster_nicks):
        per = {}
        for ln in self.by_team.get(tid, []):
            per.setdefault(ln["pid"], []).append(ln)
        out = []
        for pid, ls in per.items():
            ls.sort(key=lambda x: str(x["t"]))
            R = sum(x["rounds"] for x in ls)
            if R < W.MIN_ROUNDS:
                continue
            K, D = sum(x["k"] for x in ls), sum(x["d"] for x in ls)
            adr = sum(x["adr"] * x["rounds"] for x in ls) / R
            hs = sum(x["hs"] * x["rounds"] for x in ls) / R
            nick = ls[-1]["nick"]
            avg = self.avgs.get(f"{region} {division}")
            q = {"nick": nick, "rounds": int(R), "kills": K, "deaths": D, "adr": adr, "hs": hs, "mp": len(ls),
                 "rating": ranking.rating(K, D, R, adr, hs, avg) if avg else None,
                 "recent": [{"t": x["t"], "mid": x["mid"], "rounds": x["rounds"], "k": x["k"], "d": x["d"], "adr": x["adr"], "hs": x["hs"]} for x in ls],
                 "has_ps": True, "k3p": sum(x["k3"] + x["k4"] + x["k5"] for x in ls)}
            for c in ("c1a", "c1w", "c2a", "c2w", "ec", "ew", "ud", "ef", "sn"):
                q[c] = sum(x[c] for x in ls)
            out.append(q)
        out.sort(key=lambda x: -x["rounds"])
        return out


def load_world(dist):
    data = W.load(os.path.join(dist, "data.json")) or {}
    teams = W.load(os.path.join(dist, "teams.json")) or {}
    rank = W.load(os.path.join(dist, "rank.json")) or {}
    season = W.season_matches(W.season_path(dist))
    finished = W.collect_finished(data, teams, season)
    res = ranking.finished(data, teams)
    return data, teams, rank, finished, res


def na_targets(finished):
    return [m for m in finished if m.get("region") == "NA" and m.get("division") in W.DIVS and not W.is_ff(m) and m.get("t1") and m.get("t2")]


def asof(m, finished, res, rank):
    """Elo points, ESB places, record, win probability for match m using only matches before it."""
    T = ranking.ts(m["t"])
    R, info = ranking.elo(res, T)
    n = ranking.rated_maps(res, T)
    rows = ranking.table(R, info)
    esb_rank = {"teams": [dict(r, rank=r["rank"]) for r in rows]}
    esb = W.esb_map(esb_rank)
    pr = ranking.predict(R, n, m)
    pred = {"matches": {m["id"]: pr}, "regions": ["NA"], "divisions": W.DIVS}
    table = {}
    for t in (m["t1"], m["t2"]):
        i = info.get(t["id"]) or {}
        table[t["id"]] = {"rank": None, "w": i.get("w", 0), "l": i.get("l", 0), "t": 0, "name": t["name"], "roster": [],
                          "region": m["region"], "division": m["division"]}
    places = W.division_places(esb_rank, m["region"], m["division"])
    return esb, pred, table, places, esb_rank


def team_story_scan(m, finished, res, rank):
    esb, pred, table, places, esb_rank = asof(m, finished, res, rank)
    rec = W.deep_record(m, finished, table, esb, pred, [], {}, esb_rank, places, ["scan"], None)
    return rec


def cmd_scan(dist):
    data, teams, rank, finished, res = load_world(dist)
    out = []
    for m in na_targets(finished):
        if str(m["t"]) < "2026-10-25":
            continue
        try:
            rec = team_story_scan(m, finished, res, rank)
        except Exception as e:   # noqa
            continue
        if not rec:
            continue
        sc = rec["headline"]
        out.append((m["t"], m["id"], m["division"], m["t1"]["name"], m["t2"]["name"], rec["pct"], sc))
    for r in out:
        print(" | ".join(str(x) for x in r))


def cmd_build(dist, outdir, ids):
    data, teams, rank, finished, res = load_world(dist)
    cache = os.path.join(outdir, "cache")
    os.makedirs(cache, exist_ok=True)
    by_id = {m["id"]: m for m in na_targets(finished)}
    recs = []
    for mid in ids:
        m = by_id[mid]
        esb, pred, table, places, esb_rank = asof(m, finished, res, rank)
        lines_by_team = {}
        for t in (m["t1"], m["t2"]):
            prior = [x for x in finished if not W.is_ff(x) and not x.get("nostats") and str(x["t"]) < str(m["t"])
                     and t["id"] in ((x["t1"] or {}).get("id"), (x["t2"] or {}).get("id"))]
            for x in prior:
                st = get_stats(x["id"], cache)
                for (tid, pid), ln in lines_of(st, x["t1"]["id"], x["t2"]["id"], x["t"], x["id"]).items():
                    if tid == t["id"]:
                        ln["pid"] = pid
                        lines_by_team.setdefault(tid, []).append(ln)
        pool = TimeMachinePool(lines_by_team, rank.get("avgs") or {}, m["region"], m["division"])
        # player ratings table (as of the match) for the Key Players section
        players, ratings = [], {}
        for t in (m["t1"], m["t2"]):
            for p in pool.team_players(t["id"], m["region"], m["division"], []):
                players.append({"nick": p["nick"], "region": m["region"], "division": m["division"], "team_id": t["id"], "rounds": p["rounds"],
                                "kills": p["kills"], "deaths": p["deaths"], "adr": p["adr"], "hs": p["hs"], "kd": round(p["kills"] / max(p["deaths"], 1), 2)})
                if p["rating"] is not None:
                    ratings[f"{p['nick']}|{m['region']}|{m['division']}"] = p["rating"]
        reasons = ["sample"]
        rec = W.deep_record(m, finished, table, esb, pred, players, ratings, esb_rank, places, reasons, pool)
        rec["actual"] = {"winner": m["t1"]["name"] if m["winner"] == 1 else m["t2"]["name"], "score": f"{m['s1']}-{m['s2']}"}
        recs.append(rec)
    json.dump(recs, open(os.path.join(outdir, "samples.json"), "w"), indent=1)
    lines = ["# Sample prediction writeups (past NA matches, built only from data before each match)\n"]
    for r in recs:
        lines.append(render_text(r))
    open(os.path.join(outdir, "samples.md"), "w").write("\n".join(lines))
    return recs


def render_text(r):
    a, b = r["a"], r["b"]
    out = [f"## {a['name']} vs {b['name']} ({r['division']}, {r['when']})", "",
           f"**{r['headline']}**", "", r["story"], "",
           f"Pick: {(b if r['fav'] == 2 else a)['name']} {r['pct']}%.  (Played result, not shown to readers: {r['actual']['winner']} won {r['actual']['score']}.)", ""]
    for s in r["sections"]:
        out.append(f"### {s['h']}")
        for g in s.get("form") or []:
            out.append(f"- {g['team']} ({g['sum']}): " + ", ".join(f"{x['r']} {x['score']} vs {x['opp']}" for x in g["g"]))
        for p in s.get("p") or []:
            out.append(p)
        if s.get("note"):
            out.append(f"_{s['note']}_")
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "scan":
        cmd_scan(sys.argv[2])
    elif len(sys.argv) >= 5 and sys.argv[1] == "build":
        cmd_build(sys.argv[2], sys.argv[3], sys.argv[4:])
    else:
        print(__doc__)
