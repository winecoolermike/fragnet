#!/usr/bin/env python3
"""v6 ESB Team Ranking + ESB Player Rating 1.0 (Esports Scoreboard), from real ESEA/FACEIT data only.

TEAM RANKING (Elo on maps):
  start = tier prior (Advanced 1600, Main 1450, Intermediate 1300); per map E = 1/(1+10^((Ro-R)/400)),
  R += K*(S-E)*M with K=32, S=1 win/0 loss, M = 1 + min(round diff, 10)/20 (margin cap 1.5x).
  Maps = per-map FACEIT scores; a Bo1 without map stats counts as one map from the series score.
  Forfeits and 13:0 results without stats are skipped. Ranked once a team has 3+ matches.
  Regions never play each other, so NA vs EU order comes only from the tier prior (disclosed).
PLAYER RATING 1.0 (season):
  0.30*KPR/avgKPR + 0.25*avgDPR/DPR + 0.30*ADR/avgADR + 0.10*KD/avgKD + 0.05*HS/avgHS,
  averages = round-weighted over the player's division (region + division), so the division average = 1.00.
  Min 20 rounds. No division multipliers: Top 20s/awards/weekly picks are per division (Top 20/MVP/awards need 30+ rounds until Nov 11, 2026 PT, then 60+);
  a combined "ESEA Top 20 (just for fun)" lists Advanced players only until opponent-strength weighting exists. Per-map rating uses the same formula with map rounds.
Usage: python ranking.py dist [--archive rankings]
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

# Top 20 / MVP / awards minimum rounds: 30 until midseason, then 60 (Season 59: Oct 3 - Dec 20; midseason Nov 11, 2026 PT)
TOP_MIN_EARLY, TOP_MIN_LATE, TOP_MIN_SWITCH = 30, 60, "2026-11-11T00:00:00-08:00"


def top_min(now):
    return TOP_MIN_EARLY if now < datetime.fromisoformat(TOP_MIN_SWITCH) else TOP_MIN_LATE


PRIOR = {"Advanced": 1600.0, "Main": 1450.0, "Intermediate": 1300.0}
K, MARGIN_CAP_ROUNDS = 32.0, 10
MIN_MATCHES, MIN_ROUNDS, TOP_MIN_ROUNDS = int(os.environ.get("ESB_RANK_MIN_MATCHES_TEST", 3)), 20, 60   # env override for local UI tests only
DIVS = [f"{r} {d}" for r in ("NA", "EU") for d in ("Advanced", "Main", "Intermediate")]
W = {"kpr": 0.30, "dpr": 0.25, "adr": 0.30, "kd": 0.10, "hs": 0.05}
FORMULA_TEAM = ("Elo on maps: start Advanced 1600 / Main 1450 / Intermediate 1300; per map R += 32 x (result - expected) x "
                "(1 + min(round diff, 10)/20); expected = 1/(1+10^((opp - R)/400)); forfeits skipped; ranked after 3 matches.")
FORMULA_PLAYER = ("Rating 1.0 = 0.30 KPR/avg + 0.25 avg/DPR + 0.30 ADR/avg + 0.10 K/D/avg + 0.05 HS%/avg, averages over the player's "
                  "division (so division average = 1.00); DPR is floored at half the division average, and incomplete rows (0 kills with under 10 ADR, or deaths under 0.15 per round: missing FACEIT stats) are not rated; min 20 rounds. No division multipliers: Top 20s, awards and weekly picks compare players "
                  "within one division (Top 20, MVP and awards need 30+ rounds until Nov 11, 2026 PT, then 60+). Opponent-strength weighting is planned for midseason.")


def ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def finished(data, teams):
    """Every finished match: this run's data.json + teams.json, then the committed full-season history (history.py,
    Nov 13, 2026) so the Elo covers the whole season, not only the newest ~100 matches per conference."""
    seen, out = set(), []
    hist = []
    if os.environ.get("ESB_HISTORY", "1").strip() != "0":
        try:
            import history
            h = history.load_current(data)
            hist = history.to_matches(h) if h else []
        except Exception as e:   # never break the ranking over the archive
            print("ranking: match history skipped:", e)
    for m in ((data.get("cs") or {}).get("matches") or []) + ((teams or {}).get("matches") or []) + hist:
        if m and m.get("id") not in seen and m.get("winner") in (1, 2) and ts(m.get("t")) and m.get("t1") and m.get("t2"):
            seen.add(m["id"]); out.append(m)
    return sorted(out, key=lambda m: m["t"])


def is_skip(m):
    s1, s2 = int(m.get("s1") or 0), int(m.get("s2") or 0)
    return s1 + s2 <= 1 or m.get("nostats") or (min(s1, s2) == 0 and not m.get("maps"))


def maps_of(m):
    if m.get("maps"):
        return [(int(x.get("s1") or 0), int(x.get("s2") or 0)) for x in m["maps"] if int(x.get("s1") or 0) != int(x.get("s2") or 0)]
    if int(m.get("bo") or 1) == 1:
        return [(int(m.get("s1") or 0), int(m.get("s2") or 0))]
    return [(1, 0) if m["winner"] == 1 else (0, 1)]   # series without map stats: one game, no margin


def elo(results, upto=None):
    R, info = {}, {}
    for m in results:
        if upto and ts(m["t"]) >= upto:
            break
        a, b = m["t1"], m["t2"]
        for t in (a, b):
            if t["id"] not in R:
                R[t["id"]] = PRIOR.get(m.get("division"), 1300.0)
                info[t["id"]] = {"id": t["id"], "name": t["name"], "region": m.get("region"), "division": m.get("division"), "matches": 0, "w": 0, "l": 0}
            info[t["id"]]["name"] = t["name"]
        info[a["id"]]["matches"] += 1; info[b["id"]]["matches"] += 1
        info[a["id"]]["w" if m["winner"] == 1 else "l"] += 1; info[b["id"]]["w" if m["winner"] == 2 else "l"] += 1
        if is_skip(m):
            continue
        for s1, s2 in maps_of(m):
            ea = 1 / (1 + 10 ** ((R[b["id"]] - R[a["id"]]) / 400))
            sa = 1.0 if s1 > s2 else 0.0
            mult = 1 + min(abs(s1 - s2), MARGIN_CAP_ROUNDS) / 20 if (s1 > 1 or s2 > 1) else 1.0
            d = K * (sa - ea) * mult
            R[a["id"]] += d; R[b["id"]] -= d
    return R, info


def table(R, info):
    rows = [dict(info[k], pts=round(v, 1)) for k, v in R.items() if info[k]["matches"] >= MIN_MATCHES]
    rows.sort(key=lambda r: (-r["pts"], r["name"].lower()))
    reg = {}
    for i, r in enumerate(rows):
        r["rank"] = i + 1
        reg[r["region"]] = reg.get(r["region"], 0) + 1
        r["rank_region"] = reg[r["region"]]
    return rows


def week_start(now):
    from zoneinfo import ZoneInfo
    lp = now.astimezone(ZoneInfo("America/Los_Angeles"))
    return (lp - timedelta(days=lp.weekday())).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


# ---------------------------------------------------------------- player rating
def players_of(data, teams):
    cols = (teams or {}).get("player_cols") or []
    out = {}
    for row in (teams or {}).get("players") or []:
        p = dict(zip(cols, row))
        out[(p.get("nick"), p.get("region"), p.get("division"))] = p
    for p in ((data.get("cs") or {}).get("players") or (data.get("cs") or {}).get("top_players") or []):
        out.setdefault((p.get("nick"), p.get("region"), p.get("division")), p)
    return list(out.values())


DPR_FLOOR = 0.5   # survival term: DPR is floored at half the division average so a near-deathless tiny sample can't explode


def no_stats(p):
    """FACEIT sometimes returns rounds with all-zero kills/deaths/ADR (missing stats): treat as no stats, never rate them."""
    k, d, adr, r = (float(p.get(x) or 0) for x in ("kills", "deaths", "adr", "rounds"))
    return (k == 0 and adr < 10) or (r >= 10 and d < 0.15 * r)   # no kills and ~no damage, or implausibly few deaths = incomplete row


def div_avgs(players):
    acc = {}
    for p in players:
        r = float(p.get("rounds") or 0)
        if r < MIN_ROUNDS or no_stats(p):
            continue
        a = acc.setdefault(f"{p.get('region')} {p.get('division')}", {"r": 0, "k": 0, "d": 0, "adr": 0, "kd": 0, "hs": 0, "n": 0})
        a["r"] += r; a["k"] += float(p.get("kills") or 0); a["d"] += float(p.get("deaths") or 0)
        a["adr"] += float(p.get("adr") or 0) * r; a["kd"] += float(p.get("kd") or 0) * r; a["hs"] += float(p.get("hs") or 0) * r; a["n"] += 1
    return {k: {"kpr": a["k"] / a["r"], "dpr": a["d"] / a["r"], "adr": a["adr"] / a["r"], "kd": a["kd"] / a["r"], "hs": a["hs"] / a["r"], "n": a["n"]}
            for k, a in acc.items() if a["r"] > 0 and a["k"] > 0 and a["d"] > 0}


def rating(kills, deaths, rounds, adr, hs, avg):
    if not avg or rounds <= 0 or no_stats({"kills": kills, "deaths": deaths, "adr": adr, "rounds": rounds}):
        return None
    kpr, dpr = kills / rounds, max(deaths / rounds, DPR_FLOOR * avg["dpr"])
    kd = kills / max(deaths, 1)
    v = (W["kpr"] * kpr / avg["kpr"] + W["dpr"] * avg["dpr"] / dpr + W["adr"] * adr / avg["adr"] + W["kd"] * kd / avg["kd"]
         + W["hs"] * (hs / avg["hs"] if avg["hs"] else 1))
    return round(v, 2)


def player_ratings(players, avgs):
    out = []
    for p in players:
        r = float(p.get("rounds") or 0)
        key = f"{p.get('region')} {p.get('division')}"
        if r < MIN_ROUNDS or key not in avgs:
            continue
        rt = rating(float(p.get("kills") or 0), float(p.get("deaths") or 0), r, float(p.get("adr") or 0), float(p.get("hs") or 0), avgs[key])
        if rt is not None:
            out.append({"nick": p.get("nick"), "region": p.get("region"), "division": p.get("division"), "team_id": p.get("team_id"), "team": p.get("team"),
                        "rounds": int(r), "rating": rt})
    return out


def map_rating(row, map_rounds, avg):
    """row = [nick, K, D, ADR, HS%] from a FACEIT map scoreboard."""
    try:
        return rating(float(row[1]), float(row[2]), float(map_rounds), float(row[3]), float(row[4]), avg)
    except (TypeError, ValueError, IndexError):
        return None


# ---------------------------------------------------------------- weekly picks (used by spotlight.py)
def player_of_week(results, avgs, start, end, min_maps=2):
    per = {}
    for m in results:
        t = ts(m["t"])
        if not (start <= t < end) or not m.get("maps"):
            continue
        avg = avgs.get(f"{m.get('region')} {m.get('division')}")
        if not avg:
            continue
        for mp in m["maps"]:
            rounds = int(mp.get("s1") or 0) + int(mp.get("s2") or 0)
            if rounds < 13:
                continue
            for side, team in (("p1", m["t1"]), ("p2", m["t2"])):
                for row in mp.get(side) or []:
                    r = map_rating(row, rounds, avg)
                    if r is None:
                        continue
                    p = per.setdefault(row[0], {"nick": row[0], "team": team["name"], "team_id": team["id"], "div": f"{m['region']} {m['division']}", "sum": 0.0, "rounds": 0, "maps": 0, "k": 0, "d": 0, "best": m["id"]})
                    p["sum"] += r * rounds; p["rounds"] += rounds; p["maps"] += 1; p["k"] += int(row[1] or 0); p["d"] += int(row[2] or 0)
    c = [dict(p, rating=round(p["sum"] / p["rounds"], 2)) for p in per.values() if p["maps"] >= min_maps]
    out = {}
    for p in c:
        p.pop("sum", None)
        if p["div"] not in out or (p["rating"], p["rounds"]) > (out[p["div"]]["rating"], out[p["div"]]["rounds"]):
            out[p["div"]] = p
    return out    # {"NA Advanced": pick, ...}; divisions without an eligible player are absent


def team_of_week(results, start, end):
    r0, _ = elo(results, start)
    r1, info = elo(results, end)
    played = {}
    for m in results:
        if start <= ts(m["t"]) < end:
            for t in (m["t1"], m["t2"]):
                played[t["id"]] = played.get(t["id"], 0) + 1
    c = []
    for k, n in played.items():
        if n >= 2 and info.get(k, {}).get("matches", 0) >= MIN_MATCHES:
            c.append(dict(info[k], gain=round(r1[k] - r0.get(k, PRIOR.get(info[k]["division"], 1300.0)), 1), pts=round(r1[k], 1), played=n))
    out = {}
    for t in c:
        k = f"{t['region']} {t['division']}"
        if k not in out or (t["gain"], t["pts"]) > (out[k]["gain"], out[k]["pts"]):
            out[k] = t
    return out


# ---------------------------------------------------------------- build
def build(data, teams, now=None):
    now = now or datetime.now(timezone.utc)
    res = finished(data, teams)
    R, info = elo(res)
    cur = table(R, info)
    prov = sorted([dict(info[k], pts=round(v, 1)) for k, v in R.items() if info[k]["matches"] == MIN_MATCHES - 1], key=lambda r: (-r["pts"], r["name"].lower()))[:400]
    ws = week_start(now)
    prev = {r["id"]: r for r in table(*elo(res, ws))}
    for r in cur:
        p = prev.get(r["id"])
        r["prev"] = p["rank"] if p else None
        r["prev_pts"] = p["pts"] if p else None
    pl = players_of(data, teams)
    avgs = div_avgs(pl)
    pr = player_ratings(pl, avgs)
    names = {}
    for m in res:
        names[m["t1"]["id"]] = m["t1"]["name"]; names[m["t2"]["id"]] = m["t2"]["name"]
    for p in pr:
        p["team"] = p.get("team") or names.get(p.get("team_id"))
    tmin = top_min(now)
    elig = sorted([p for p in pr if p["rounds"] >= tmin], key=lambda p: (-p["rating"], -p["rounds"]))
    top = {k: [p for p in elig if f"{p['region']} {p['division']}" == k][:20] for k in DIVS}
    fun = [p for p in elig if p["division"] == "Advanced"][:20]   # "just for fun" until opponent-strength weighting exists
    season = (data.get("cs") or {}).get("season") or {}
    # v6.3 season awards (only what the data supports: no rookie-team flag, no weapon stats in FACEIT data we fetch)
    awards = {"divs": {}, "omitted": ["Top rookie team: FACEIT data here does not say which teams are new this season.",
                          "Top AWPer: FACEIT match stats here have no per-weapon data."]}
    for k in DIVS:
        dt = [r for r in cur if f"{r['region']} {r['division']}" == k]
        br = max(dt, key=lambda r: (r["pts"] - PRIOR.get(r["division"], 1300.0), r["pts"])) if dt else None
        awards["divs"][k] = {"mvp": top[k][0] if top[k] else None, "best_team": dt[0] if dt else None,
                             "breakout": dict(br, gain=round(br["pts"] - PRIOR.get(br["division"], 1300.0), 1)) if br else None}
    # v6.4 playoffs: stages/matches marked as playoffs by fetch_data.py (none until FACEIT publishes them)
    cs = data.get("cs") or {}
    def _na(d):
        return 0 if (d.get("region") or "") == "NA" else 1
    po_divs = [d for d in sorted(cs.get("divisions") or [], key=_na) if re.search(r"playoff", str(d.get("stage") or ""), re.I)]
    po_matches = [m for m in (cs.get("matches") or []) + (cs.get("upcoming") or []) if re.search(r"playoff", str(m.get("stage") or ""), re.I)]
    po_done = [m for m in res if re.search(r"playoff", str(m.get("stage") or ""), re.I)]
    mvp = player_of_week(po_done, avgs, datetime(2000, 1, 1, tzinfo=timezone.utc), now + timedelta(days=1), min_maps=3) if po_done else {}
    playoffs = {"divisions": [{"region": d.get("region"), "division": d.get("division"), "stage": d.get("stage"), "link": d.get("link")} for d in po_divs],
                "matches": [{k: m.get(k) for k in ("id", "region", "division", "round", "t", "t1", "t2", "s1", "s2", "winner", "bo")} for m in po_matches], "mvp": mvp,
                "links": [{"region": d.get("region"), "division": d.get("division"), "link": d.get("link")} for d in sorted(cs.get("divisions") or [], key=_na)]}
    return {"awards": awards, "playoffs": playoffs, "generated": now.isoformat(timespec="seconds"), "week_start": ws.isoformat(), "season": {"name": season.get("name"), "end": season.get("end"), "start": season.get("start")},
            "formula_team": FORMULA_TEAM, "formula_player": FORMULA_PLAYER, "prior": PRIOR, "divs": DIVS, "weights": W, "min_rounds": MIN_ROUNDS,
            "teams": cur, "avgs": {k: {kk: round(vv, 4) for kk, vv in v.items()} for k, v in avgs.items()},
            "ratings": {p["nick"] + "|" + p["region"] + "|" + p["division"]: p["rating"] for p in pr}, "top20": top, "top20_fun": fun, "provisional": prov,
            "top_min": {"current": tmin, "early": TOP_MIN_EARLY, "late": TOP_MIN_LATE, "switch": TOP_MIN_SWITCH},
            "pred": predictions(data, teams, res)}


# ---------------------------------------------------------------- v6.5 experimental win probability (Nov 13, 2026)
# Reuses the map Elo above: per map p = 1/(1+10^((Rb-Ra)/400)); a best-of-3 becomes p^2 (3 - 2p). No predicted score or veto.
# US first: NA Main, Intermediate and Advanced (ESB_PRED_REGIONS="NA,EU" would add EU later). Confidence is about the DATA
# (rated maps both teams have in the tracked results), not about the pick.
PRED_REGIONS = [r.strip().upper() for r in os.environ.get("ESB_PRED_REGIONS", "NA").split(",") if r.strip()]
PRED_DIVISIONS = ["Main", "Intermediate", "Advanced"]
PRED_DISCLAIMER = "Experimental estimate based on season results."
PRED_MODEL = ("ESB map Elo (same numbers as the ESB Team Ranking): chance per map = 1/(1+10^((opponent - team)/400)); "
              "best of 3 = p^2 x (3 - 2p). Built only from tracked ESEA results this season.")


def series_p(p, bo):
    bo = int(bo or 1)
    return p * p * (3 - 2 * p) if bo == 3 else p


def rated_maps(results, upto=None):
    n = {}
    for m in results:
        if upto and ts(m["t"]) >= upto:
            break
        if is_skip(m):
            continue
        k = len(maps_of(m))
        for s in ("t1", "t2"):
            n[m[s]["id"]] = n.get(m[s]["id"], 0) + k
    return n


def confidence(n1, n2):
    lo = min(n1, n2)
    return "high" if lo >= 6 else "medium" if lo >= 3 else "low"


def predict(R, n, m):
    pri = PRIOR.get(m.get("division"), 1300.0)
    ra, rb = R.get(m["t1"]["id"], pri), R.get(m["t2"]["id"], pri)
    pm = 1 / (1 + 10 ** ((rb - ra) / 400))
    n1, n2 = n.get(m["t1"]["id"], 0), n.get(m["t2"]["id"], 0)
    return {"p1": round(series_p(pm, m.get("bo")), 3), "map_p1": round(pm, 3), "conf": confidence(n1, n2), "n1": n1, "n2": n2, "bo": int(m.get("bo") or 1)}


def backtest(results, region, division):
    """Walk forward in time: predict each finished match from earlier matches only, then compare with the result.
    Returns Brier score vs the 50/50 coin flip (0.25), log loss, accuracy and calibration bins (favourite's side)."""
    import math
    rows = []
    for m in results:
        if m.get("region") != region or m.get("division") != division or is_skip(m):
            continue
        R, _ = elo(results, ts(m["t"]))
        pr = predict(R, rated_maps(results, ts(m["t"])), m)
        rows.append((pr["p1"], 1.0 if m["winner"] == 1 else 0.0, pr["conf"], m["t"]))
    if not rows:
        return {"n": 0}
    def stats(rs):
        if not rs:
            return {"n": 0}
        b = sum((p - y) ** 2 for p, y, *_ in rs) / len(rs)
        ll = -sum(y * math.log(max(p, 1e-6)) + (1 - y) * math.log(max(1 - p, 1e-6)) for p, y, *_ in rs) / len(rs)
        dec = [r for r in rs if abs(r[0] - 0.5) > 1e-9]
        acc = sum(1 for p, y, *_ in dec if (p > 0.5) == (y == 1.0)) / len(dec) if dec else None
        return {"n": len(rs), "brier": round(b, 4), "brier_coinflip": 0.25, "skill_vs_coinflip": round(1 - b / 0.25, 3),
                "logloss": round(ll, 4), "logloss_coinflip": round(math.log(2), 4), "accuracy": round(acc, 3) if acc is not None else None, "decided": len(dec)}
    bins = []
    for lo, hi in ((0.5, 0.55), (0.55, 0.65), (0.65, 0.75), (0.75, 1.01)):
        sel = [(max(p, 1 - p), y if p >= 0.5 else 1 - y) for p, y, *_ in rows if lo <= max(p, 1 - p) < hi]
        if sel:
            bins.append({"range": f"{round(lo * 100)}-{min(100, round(hi * 100))}%", "n": len(sel), "predicted": round(sum(a for a, _ in sel) / len(sel), 3),
                         "actual": round(sum(b for _, b in sel) / len(sel), 3)})
    return dict(stats(rows), first=rows[0][3], last=rows[-1][3], calibration=bins,
                by_confidence={c: stats([r for r in rows if r[2] == c]) for c in ("high", "medium", "low")})


def pre_match(results, want):
    """v5.24: the chance the model gave team 1 BEFORE each wanted finished match (walk forward, one pass;
    same numbers backtest() scores). Home page cards show it as the pre-match win % bar."""
    R, n, out = {}, {}, {}
    for m in results:
        a, b = m["t1"]["id"], m["t2"]["id"]
        pri = PRIOR.get(m.get("division"), 1300.0)
        if m["id"] in want:
            ra, rb = R.get(a, pri), R.get(b, pri)
            out[m["id"]] = round(series_p(1 / (1 + 10 ** ((rb - ra) / 400)), m.get("bo")), 3)
        for t in (a, b):
            R.setdefault(t, pri)
        if is_skip(m):
            continue
        k = maps_of(m)
        n[a] = n.get(a, 0) + len(k); n[b] = n.get(b, 0) + len(k)
        for s1, s2 in k:
            ea = 1 / (1 + 10 ** ((R[b] - R[a]) / 400))
            mult = 1 + min(abs(s1 - s2), MARGIN_CAP_ROUNDS) / 20 if (s1 > 1 or s2 > 1) else 1.0
            d = K * ((1.0 if s1 > s2 else 0.0) - ea) * mult
            R[a] += d; R[b] -= d
    return out


def predictions(data, teams, res):
    R, _ = elo(res)
    n = rated_maps(res)
    cs = data.get("cs") or {}
    seen, out, divkey = set(), {}, {}
    for m in (cs.get("live") or []) + (cs.get("upcoming") or []) + ((teams or {}).get("upcoming") or []):
        if not m or m.get("id") in seen or not m.get("t1") or not m.get("t2") or not m["t1"].get("id") or not m["t2"].get("id"):
            continue
        seen.add(m["id"])
        if m.get("region") in PRED_REGIONS and m.get("division") in PRED_DIVISIONS:
            out[m["id"]] = predict(R, n, m)
            divkey[m["id"]] = f"{m['region']} {m['division']}"
    bt = {f"{r} {d}": backtest(res, r, d) for r in PRED_REGIONS for d in PRED_DIVISIONS}
    held = []
    paused = os.environ.get("ESB_PRED_PAUSED", "0").strip() != "0"   # default on; set ESB_PRED_PAUSED=1 to hide estimates
    if paused:
        held = sorted(bt)
        out = {}
    elif os.environ.get("ESB_PRED_REQUIRE_SKILL", "1").strip() == "1":   # quality gate (default on): hide estimates while the backtest is no better than 50/50   # optional quality gate: hide estimates while the backtest is no better than 50/50
        held = [k for k, v in bt.items() if not v.get("n") or (v.get("brier") or 1) >= 0.25]
        out = {mid: v for mid, v in out.items() if divkey.get(mid) not in held}
    want = {m["id"] for m in ((data.get("cs") or {}).get("matches") or [])
            if m.get("region") in PRED_REGIONS and m.get("division") in PRED_DIVISIONS and f"{m['region']} {m['division']}" not in held and not is_skip(m)}
    pre = {} if paused else pre_match(res, want)
    return {"held": held, "paused": paused, "regions": PRED_REGIONS, "divisions": PRED_DIVISIONS, "model": PRED_MODEL, "disclaimer": PRED_DISCLAIMER,
            "backtest": {k: {kk: v.get(kk) for kk in ("n", "brier", "brier_coinflip", "skill_vs_coinflip", "accuracy", "first", "last")} for k, v in bt.items()},
            "matches": out, "pre": pre}


def browser_blob(rk):
    """Audit 2 A6: the browser's rank.js leaves out what the app never reads. rank.json stays whole for
    pages.py. Dropped: per-player "ratings" (the app computes ratings from the averages), and provisional
    teams beyond the 100 per region the ranking page can show."""
    slim = {k: v for k, v in rk.items() if k not in ("ratings", "weights", "prior")}
    seen, prov = {}, []
    for t in rk.get("provisional") or []:
        n = seen.get(t.get("region"), 0)
        if n < 100:
            prov.append(t); seen[t.get("region")] = n + 1
    slim["provisional"] = prov
    return json.dumps(slim, ensure_ascii=False, separators=(",", ":"))


def archive(rk, folder):
    """Freeze finished weeks: rankings/YYYY-wNN.json = the table as of that week's end (append-only)."""
    os.makedirs(folder, exist_ok=True)
    ws = datetime.fromisoformat(rk["week_start"])
    iso = (ws - timedelta(days=1)).isocalendar()
    wid = f"{iso[0]}-w{iso[1]:02d}"
    path = os.path.join(folder, wid + ".json")
    if os.path.exists(path):
        return None
    rows = [{"id": r["id"], "rank": r["prev"], "pts": r["prev_pts"]} for r in rk["teams"] if r["prev"]]
    if not rows:
        return None
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"week": wid, "teams": sorted(rows, key=lambda r: r["rank"])}, fh, separators=(",", ":"))
        fh.write("\n")
    return wid


def main(argv=None):
    argv = argv or sys.argv[1:]
    arch = None
    if "--archive" in argv:
        i = argv.index("--archive"); arch = argv[i + 1]; argv = argv[:i] + argv[i + 2:]
    dist = argv[0] if argv else "dist"
    data = json.load(open(os.path.join(dist, "data.json"), encoding="utf-8"))
    try:
        teams = json.load(open(os.path.join(dist, "teams.json"), encoding="utf-8"))
    except Exception:
        teams = None
    rk = build(data, teams)
    blob = json.dumps(rk, ensure_ascii=False, separators=(",", ":"))
    open(os.path.join(dist, "rank.json"), "w", encoding="utf-8").write(blob)
    open(os.path.join(dist, "rank.js"), "w", encoding="utf-8").write("window.ESB_RANK = " + browser_blob(rk).replace("</", "<\\/") + ";\n")
    w = archive(rk, arch) if arch else None
    pd = rk.get("pred") or {}
    print(f"[ranking] {len(rk['teams'])} ranked teams, {len(rk['ratings'])} rated players, top20 {len(rk['top20'])}" + (f"; archived {w}" if w else "")
          + f"; win-probability previews {len(pd.get('matches') or {})} ({', '.join(pd.get('regions') or [])} {', '.join(pd.get('divisions') or [])})"
          + "".join(f"; backtest {k}: Brier {v.get('brier')} vs 0.25 over {v.get('n')} matches" for k, v in (pd.get("backtest") or {}).items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
