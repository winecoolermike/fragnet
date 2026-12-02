#!/usr/bin/env python3
"""Build-time, template-based NA match previews (no paid AI/API).

    python writeups.py dist

Reads data.json, teams.json, rank.json and data/esea-s59-matches.json (Season 59
history). Writes dist/writeups.json and dist/writeups.js for upcoming/live ESEA
NA Main, Intermediate and Advanced matches. Each blurb is 2–4 plain sentences
assembled from several templates so they do not all read the same. A clause is
omitted when the supporting data is missing; the text never states a fact the
data does not support.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")
DIVS = ("Main", "Intermediate", "Advanced")
MIN_ROUNDS = 20
SAFE_ID = re.compile(r"^[0-9a-z-]{8,48}$", re.I)


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def iso(ts):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def is_ff(m):
    try:
        a, b = int(m.get("s1") or 0), int(m.get("s2") or 0)
    except (TypeError, ValueError):
        return False
    return a + b <= 1 and (int(m.get("bo") or 1) == 1 or bool(m.get("nostats")))


def rec_str(w, l, t=0):
    try:
        w, l, t = int(w or 0), int(l or 0), int(t or 0)
    except (TypeError, ValueError):
        return ""
    return f"{w}-{l}-{t}" if t else f"{w}-{l}"


def ordinal(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    if 10 <= (n % 100) <= 20:
        suf = "th"
    else:
        suf = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def pick(mid, salt, options):
    if not options:
        return None
    h = hashlib.sha1(f"{mid}:{salt}".encode()).hexdigest()
    return options[int(h[:8], 16) % len(options)]


def when_pt(ts):
    d = iso(ts)
    if not d:
        return ""
    local = d.astimezone(PT)
    return local.strftime("%A, %b %-d at %-I:%M %p PT").replace(" 0", " ")


def poss(name):
    name = str(name or "")
    if not name:
        return ""
    return name + ("'" if name[-1] in "sS" else "'s")


def numword(n):
    return {2: "two", 3: "three", 4: "four", 5: "five"}.get(int(n), str(n))


def season_path(dist, name="esea-s59-matches.json"):
    root = os.path.dirname(os.path.abspath(dist))
    here = os.path.abspath(os.path.dirname(__file__))
    for p in (
        os.path.join(dist, name),
        os.path.join(root, "data", name),
        os.path.join(here, "data", name),
        os.path.join(os.path.dirname(here), "data", name),
    ):
        if os.path.isfile(p):
            return p
    return None


def season_matches(path):
    raw = load(path) or {}
    cols = raw.get("cols") or []
    out = []
    for row in raw.get("rows") or []:
        if not cols or len(row) < len(cols):
            continue
        d = dict(zip(cols, row))
        out.append({
            "id": d.get("id"),
            "region": d.get("region"),
            "division": d.get("division"),
            "t": d.get("t"),
            "t1": {"id": d.get("t1"), "name": d.get("n1")},
            "t2": {"id": d.get("t2"), "name": d.get("n2")},
            "s1": d.get("s1"),
            "s2": d.get("s2"),
            "winner": d.get("winner"),
            "bo": d.get("bo") or 1,
            "nostats": d.get("nostats"),
            "maps": d.get("maps") or [],
        })
    return out


def collect_finished(data, teams, season):
    seen, out = set(), []
    buckets = []
    cs = (data or {}).get("cs") or {}
    buckets.append(cs.get("matches") or [])
    buckets.append((teams or {}).get("matches") or [])
    buckets.append(season or [])
    for bucket in buckets:
        for m in bucket:
            mid = m.get("id")
            t1, t2 = m.get("t1") or {}, m.get("t2") or {}
            if not mid or mid in seen or not t1.get("id") or not t2.get("id"):
                continue
            if m.get("winner") not in (1, 2):
                continue
            seen.add(mid)
            out.append(m)
    out.sort(key=lambda m: str(m.get("t") or ""))
    return out


def form_of(finished, tid, before=None):
    rows = []
    for m in finished:
        if before and str(m.get("t") or "") >= str(before):
            continue
        if is_ff(m):
            continue
        side = 1 if (m.get("t1") or {}).get("id") == tid else (2 if (m.get("t2") or {}).get("id") == tid else 0)
        if not side:
            continue
        w = m.get("winner")
        rows.append("W" if w == side else "L")
    return rows


def streak_of(form):
    if not form:
        return None
    last, n = form[-1], 0
    for r in reversed(form):
        if r != last:
            break
        n += 1
    if n < 2:
        return None
    return last, n


def h2h_of(finished, a, b, before=None):
    rows = []
    for m in finished:
        if before and str(m.get("t") or "") >= str(before):
            continue
        if is_ff(m):
            continue
        t1, t2 = (m.get("t1") or {}).get("id"), (m.get("t2") or {}).get("id")
        if {t1, t2} != {a, b}:
            continue
        rows.append(m)
    return rows


def standings_map(data):
    out = {}
    for dv in ((data or {}).get("cs") or {}).get("divisions") or []:
        for t in dv.get("teams") or []:
            if t.get("id"):
                out[t["id"]] = {
                    "rank": t.get("rank"),
                    "w": t.get("w"),
                    "l": t.get("l"),
                    "t": t.get("t") or 0,
                    "pts": t.get("pts"),
                    "conf": t.get("conf"),
                    "name": t.get("name"),
                    "roster": t.get("roster") or [],
                    "region": dv.get("region"),
                    "division": dv.get("division"),
                }
    return out


def esb_map(rank):
    out = {}
    for t in (rank or {}).get("teams") or []:
        if t.get("id"):
            out[t["id"]] = t
    return out


def top_player(players, ratings, tid, region, division, roster_nicks):
    """Best rated player on the team with enough rounds; else top by kills if rating missing."""
    cands = []
    nicks = {str(n).lower() for n in roster_nicks if n}
    for p in players:
        if p.get("team_id") == tid:
            cands.append(p)
        elif not p.get("team_id") and str(p.get("nick") or "").lower() in nicks and p.get("region") == region and p.get("division") == division:
            cands.append(p)
    best = None
    for p in cands:
        nick = p.get("nick")
        if not nick:
            continue
        rounds = int(p.get("rounds") or 0)
        kills = int(p.get("kills") or 0)
        rt = ratings.get(f"{nick}|{region}|{division}")
        if rt is None and rounds < MIN_ROUNDS:
            continue
        item = {"nick": nick, "rating": rt, "rounds": rounds, "kills": kills}
        if best is None:
            best = item
            continue
        # prefer a rating when both have one; otherwise more kills
        if item["rating"] is not None and (best["rating"] is None or (item["rating"], item["rounds"]) > (best["rating"], best["rounds"])):
            best = item
        elif item["rating"] is None and best["rating"] is None and item["kills"] > best["kills"]:
            best = item
    if not best:
        return None
    rated = [p for p in cands if ratings.get(f"{p.get('nick')}|{region}|{division}") is not None and int(p.get("rounds") or 0) >= MIN_ROUNDS]
    best["n_rated"] = len(rated)
    return best


def all_players(data, teams):
    cols = (teams or {}).get("player_cols") or []
    out, seen = [], set()
    for row in (teams or {}).get("players") or []:
        p = dict(zip(cols, row))
        k = (p.get("nick"), p.get("region"), p.get("division"), p.get("team_id"))
        if k not in seen:
            seen.add(k)
            out.append(p)
    for p in ((data or {}).get("cs") or {}).get("players") or ((data or {}).get("cs") or {}).get("top_players") or []:
        k = (p.get("nick"), p.get("region"), p.get("division"), p.get("team_id"))
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


def upcoming_na(data, teams):
    seen, out = set(), []
    cs = (data or {}).get("cs") or {}
    for m in (cs.get("live") or []) + (cs.get("upcoming") or []) + ((teams or {}).get("upcoming") or []):
        if not m or not m.get("id") or m["id"] in seen:
            continue
        if m.get("region") != "NA" or m.get("division") not in DIVS:
            continue
        t1, t2 = m.get("t1") or {}, m.get("t2") or {}
        if not t1.get("id") or not t2.get("id") or not t1.get("name") or not t2.get("name"):
            continue
        if not SAFE_ID.match(str(m["id"])):
            continue
        seen.add(m["id"])
        out.append(m)
    out.sort(key=lambda m: str(m.get("t") or ""))
    return out


def facts_for(m, finished, table, esb, pred, players, ratings):
    a, b = m.get("t1") or {}, m.get("t2") or {}
    fa, fb = table.get(a["id"]) or {}, table.get(b["id"]) or {}
    ea, eb = esb.get(a["id"]) or {}, esb.get(b["id"]) or {}
    form_a = form_of(finished, a["id"], m.get("t"))
    form_b = form_of(finished, b["id"], m.get("t"))
    h2h = h2h_of(finished, a["id"], b["id"], m.get("t"))
    pr = (pred.get("matches") or {}).get(m["id"]) if pred else None
    if pred and m.get("region") not in (pred.get("regions") or []):
        pr = None
    if pred and m.get("division") not in (pred.get("divisions") or []):
        pr = None
    ros_a = [r.get("nick") for r in (fa.get("roster") or []) if r.get("nick")]
    ros_b = [r.get("nick") for r in (fb.get("roster") or []) if r.get("nick")]
    return {
        "m": m,
        "id": m["id"],
        "a": a["name"],
        "b": b["name"],
        "aid": a["id"],
        "bid": b["id"],
        "div": f"{m.get('region')} {m.get('division')}".strip(),
        "conf": m.get("conf") or "",
        "round": m.get("round"),
        "bo": int(m.get("bo") or 1),
        "when": when_pt(m.get("t")),
        "sa": fa if fa.get("rank") not in (None, "") else None,
        "sb": fb if fb.get("rank") not in (None, "") else None,
        "ea": ea if ea.get("pts") is not None else None,
        "eb": eb if eb.get("pts") is not None else None,
        "form_a": form_a,
        "form_b": form_b,
        "str_a": streak_of(form_a),
        "str_b": streak_of(form_b),
        "h2h": h2h,
        "pr": pr,
        "pa": top_player(players, ratings, a["id"], m.get("region"), m.get("division"), ros_a),
        "pb": top_player(players, ratings, b["id"], m.get("region"), m.get("division"), ros_b),
    }


def last5(form):
    return "".join(form[-5:]) if form else ""


def s_meeting(f, style):
    a, b, div, when = f["a"], f["b"], f["div"], f["when"]
    extras = []
    if f["bo"] == 3:
        extras.append("best-of-3")
    if f.get("conf"):
        extras.append(f"{f['conf']} conference")
    if f.get("round"):
        try:
            extras.append(f"round {int(f['round'])}")
        except (TypeError, ValueError):
            pass
    mid = ", ".join(extras)
    paren = f" ({mid})" if mid else ""
    when_bit = f" on {when}" if when else ""
    style = style % 4
    if style == 0:
        return f"{a} and {b} meet in {div}{paren}{when_bit}."
    if style == 1:
        return f"{div}'s {a} face {b}{paren}{when_bit}."
    if style == 2:
        return f"{a} play {b} in {div}{paren}{when_bit}."
    return f"{a} and {b} are scheduled in {div}{paren}{when_bit}." if div else f"{a} and {b} are scheduled to play{when_bit}."


def s_table(f, style):
    sa, sb = f["sa"], f["sb"]
    if not sa and not sb:
        return ""
    def bit(name, s):
        if not s:
            return ""
        rec = rec_str(s.get("w"), s.get("l"), s.get("t"))
        rk = s.get("rank")
        try:
            rk = int(rk)
        except (TypeError, ValueError):
            rk = None
        if rk and rec:
            return f"{name} sit {ordinal(rk)} in the {f['div']} table at {rec}"
        if rk:
            return f"{name} sit {ordinal(rk)} in the {f['div']} table"
        if rec:
            return f"{name} are {rec} in the {f['div']} table"
        return ""
    ba, bb = bit(f["a"], sa), bit(f["b"], sb)
    if ba and bb:
        if style % 2 == 0:
            return f"{ba}; {bb}."
        return f"{ba}, while {bb}."
    return (ba or bb) + "."


def s_esb(f, style):
    # only if we have points for at least one side; label clearly as ESB ranking
    parts = []
    for name, e in ((f["a"], f["ea"]), (f["b"], f["eb"])):
        if not e or e.get("pts") is None:
            continue
        try:
            pts = round(float(e["pts"]))
        except (TypeError, ValueError):
            continue
        rk = e.get("rank_region")
        if rk:
            parts.append(f"{name} have {pts} ESB ranking points ({ordinal(rk)} in {e.get('region') or 'NA'})")
        else:
            parts.append(f"{name} have {pts} ESB ranking points")
    if not parts:
        return ""
    if len(parts) == 2:
        return parts[0] + "; " + parts[1] + "."
    return parts[0] + "."


def s_form(f, style):
    bits = []
    for name, form, st in ((f["a"], f["form_a"], f["str_a"]), (f["b"], f["form_b"], f["str_b"])):
        if st:
            n = st[1]
            word = {2: "two", 3: "three", 4: "four", 5: "five"}.get(n, str(n))
            if st[0] == "W":
                bits.append(f"{poss(name)} last {word} tracked matches have been wins")
            else:
                bits.append(f"{poss(name)} last {word} tracked matches have been losses")
        elif len(form) >= 3:
            bits.append(f"{poss(name)} last {numword(len(form[-5:]))} tracked results are {last5(form)}")
    if not bits:
        return ""
    if len(bits) == 2:
        return bits[0] + "; " + bits[1] + "."
    return bits[0] + "."


def s_h2h(f, style):
    rows = f["h2h"]
    if not rows:
        return ""
    a, b, aid = f["a"], f["b"], f["aid"]
    aw = bw = 0
    last = rows[-1]
    for m in rows:
        w = m.get("winner")
        t1 = (m.get("t1") or {}).get("id")
        if w == 1:
            aw += 1 if t1 == aid else 0
            bw += 1 if t1 != aid else 0
        elif w == 2:
            aw += 1 if t1 != aid else 0
            bw += 1 if t1 == aid else 0
    def score(m):
        try:
            return f"{int(m.get('s1'))}-{int(m.get('s2'))}"
        except (TypeError, ValueError):
            return ""
    last_sc = score(last)
    last_w = last.get("winner")
    last_t1 = (last.get("t1") or {}).get("id")
    if last_w == 1:
        last_name = f["a"] if last_t1 == aid else f["b"]
    elif last_w == 2:
        last_name = f["b"] if last_t1 == aid else f["a"]
    else:
        last_name = ""
    last_when = ""
    d = iso(last.get("t"))
    if d:
        last_when = d.astimezone(PT).strftime("%b %-d")
    n = len(rows)
    if n == 1:
        if last_name and last_sc and last_when:
            return f"They met once this season in the tracked results, {last_name} winning {last_sc} on {last_when}."
        if last_name and last_sc:
            return f"They met once this season in the tracked results, {last_name} winning {last_sc}."
        return "They have met once this season in the tracked results."
    lead = ""
    if aw > bw:
        lead = f"{a} lead {aw}-{bw}"
    elif bw > aw:
        lead = f"{b} lead {bw}-{aw}"
    else:
        lead = f"they are split {aw}-{aw}"
    if last_name and last_sc and last_when:
        return f"They have met {n} times this season in the tracked results; {lead}, most recently {last_name} {last_sc} on {last_when}."
    return f"They have met {n} times this season in the tracked results; {lead}."


def s_pred(f, style):
    pr = f["pr"]
    if not pr or pr.get("p1") is None:
        return ""
    try:
        p = float(pr["p1"])
    except (TypeError, ValueError):
        return ""
    if not 0 <= p <= 1:
        return ""
    if p > 0.5:
        fav, pct = f["a"], int(round(100 * p))
    elif p < 0.5:
        fav, pct = f["b"], int(round(100 * (1 - p)))
    else:
        variants = [
            f"An experimental estimate based on season results gives each side a 50% chance.",
            f"The experimental model, built from this season's tracked results, has this match even at 50%.",
        ]
        return pick(f["id"], "pred50", variants)
    variants = [
        f"An experimental estimate based on season results gives {fav} a {pct}% chance to win.",
        f"The experimental model, built from this season's tracked results, puts {fav} at {pct}%.",
        f"A {pct}% win probability for {fav} is the experimental estimate from this season's tracked results.",
        f"Season results so far produce an experimental {pct}% estimate for {fav}.",
    ]
    return pick(f["id"], "pred", variants)


def s_players(f, style):
    bits = []
    for name, p in ((f["a"], f["pa"]), (f["b"], f["pb"])):
        if not p or not p.get("nick"):
            continue
        nick = p["nick"]
        if p.get("rating") is not None and p.get("rounds"):
            if p.get("n_rated", 0) >= 2:
                bits.append(f"{nick} leads {poss(name)} rated players at {p['rating']:.2f} over {int(p['rounds'])} rounds")
            else:
                bits.append(f"{nick} has a {p['rating']:.2f} rating over {int(p['rounds'])} tracked rounds for {name}")
        elif p.get("kills"):
            bits.append(f"{nick} has {int(p['kills'])} kills in the tracked season stats for {name}")
    if not bits:
        return ""
    if len(bits) == 2:
        return bits[0] + "; " + bits[1] + "."
    return bits[0] + "."


# Template orders: which sentence slots to try, and in what sequence.
# Meeting + pred (when present) cover the required core; others fill out 2–4 sentences.
ORDERS = [
    ("meeting", "table", "form", "pred"),
    ("meeting", "pred", "h2h", "players"),
    ("meeting", "h2h", "table", "pred"),
    ("meeting", "form", "pred", "esb"),
    ("meeting", "table", "pred", "players"),
    ("meeting", "esb", "pred", "form"),
    ("meeting", "players", "form", "pred"),
    ("meeting", "pred", "form", "table"),
]

SLOTS = {
    "meeting": s_meeting,
    "table": s_table,
    "esb": s_esb,
    "form": s_form,
    "h2h": s_h2h,
    "pred": s_pred,
    "players": s_players,
}


def render(f):
    order = pick(f["id"], "order", ORDERS)
    style = int(hashlib.sha1(f"{f['id']}:style".encode()).hexdigest()[:4], 16)
    used, sentences = set(), []
    for slot in order:
        text = SLOTS[slot](f, style)
        if text:
            sentences.append(text)
            used.add(slot)
    # Fill up to 2 (preferably 3) if the chosen order skipped too much.
    if len(sentences) < 2:
        for slot in ("meeting", "table", "form", "h2h", "pred", "esb", "players"):
            if slot in used:
                continue
            text = SLOTS[slot](f, style)
            if text:
                sentences.append(text)
                used.add(slot)
            if len(sentences) >= 3:
                break
    pred = s_pred(f, style)
    if pred and "pred" not in used:
        if len(sentences) < 4:
            sentences.insert(min(1, len(sentences)), pred)
        else:
            sentences[-1] = pred
        used.add("pred")
    sentences = sentences[:4]
    return " ".join(sentences).strip()


# ---------------------------------------------------------------------------
# v5.17 deep predictions (Predictions page): NA Main / Intermediate / Advanced
# matches involving a division top-10 team, plus every match of the teams in
# ALWAYS_PREDICT_TEAMS. Longer, sectioned write-ups; every line comes from the
# data (standings, tracked season results, ESB ranking / map Elo, ratings).
# ---------------------------------------------------------------------------
TOP_N = 10
# Teams whose every upcoming NA match always gets a deep prediction (matched by
# name, case/punctuation-insensitive). Add more names here.
ALWAYS_PREDICT_TEAMS = ["High Tech Performance"]
# "esb": top 10 of the division by ESB Team Ranking points (ranking.py order);
# "standings": top 10 by the ESEA division table.
TOP_BY = os.environ.get("ESB_TOP_BY", "esb").strip().lower() or "esb"


def norm_name(s):
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def always_match(name, wanted=None):
    n = norm_name(name)
    if not n:
        return False
    for w in (wanted if wanted is not None else ALWAYS_PREDICT_TEAMS):
        x = norm_name(w)
        if x and (x == n or (len(x) >= 6 and (x in n or n in x))):
            return True
    return False


def division_top(rank, table, region, division, n=TOP_N, by=None):
    """[(team id, place)] for the division's top n, in ranking.py order (ESB points) or standings order."""
    by = by or TOP_BY
    if by == "standings":
        rows = []
        for tid, s in table.items():
            if s.get("region") == region and s.get("division") == division:
                try:
                    rows.append((int(s.get("rank")), tid))
                except (TypeError, ValueError):
                    pass
        rows.sort()
        return [(tid, rk) for rk, tid in rows[:n]]
    rows = [t for t in (rank or {}).get("teams") or [] if t.get("region") == region and t.get("division") == division and t.get("pts") is not None]
    rows.sort(key=lambda t: (-float(t["pts"]), int(t.get("rank") or 9999)))
    return [(t["id"], i + 1) for i, t in enumerate(rows[:n])]


def division_places(rank, region, division):
    rows = [t for t in (rank or {}).get("teams") or [] if t.get("region") == region and t.get("division") == division and t.get("pts") is not None]
    rows.sort(key=lambda t: (-float(t["pts"]), int(t.get("rank") or 9999)))
    return {t["id"]: i + 1 for i, t in enumerate(rows)}


def score_of(m, side):
    try:
        a, b = int(m.get("s1")), int(m.get("s2"))
    except (TypeError, ValueError):
        return ""
    return f"{a}-{b}" if side == 1 else f"{b}-{a}"


def deep_form(finished, tid, before=None, n=5):
    rows = []
    for m in finished:
        if before and str(m.get("t") or "") >= str(before):
            continue
        t1, t2 = m.get("t1") or {}, m.get("t2") or {}
        side = 1 if t1.get("id") == tid else (2 if t2.get("id") == tid else 0)
        if not side:
            continue
        opp = t2 if side == 1 else t1
        d = iso(m.get("t"))
        rows.append({"r": "W" if m.get("winner") == side else "L", "opp": opp.get("name") or "", "score": score_of(m, side),
                     "ff": is_ff(m), "date": d.astimezone(PT).strftime("%b %-d") if d else "", "id": m.get("id")})
    return rows[-n:]


def map_records(finished, tid, before=None):
    rec = {}
    for m in finished:
        if before and str(m.get("t") or "") >= str(before):
            continue
        if is_ff(m):
            continue
        t1, t2 = m.get("t1") or {}, m.get("t2") or {}
        side = 1 if t1.get("id") == tid else (2 if t2.get("id") == tid else 0)
        if not side:
            continue
        maps = m.get("maps") or []
        if maps:
            lst = [(x.get("map"), x.get("s1"), x.get("s2")) if isinstance(x, dict) else tuple((list(x) + [None, None, None])[:3]) for x in maps]
        elif int(m.get("bo") or 1) == 1 and m.get("pick"):
            lst = [(m["pick"][0], m.get("s1"), m.get("s2"))]
        else:
            lst = []
        for name, a, b in lst:
            try:
                a, b = int(a), int(b)
            except (TypeError, ValueError):
                continue
            if not name or a == b:
                continue
            r = rec.setdefault(str(name), {"w": 0, "n": 0})
            r["n"] += 1
            if (a > b) == (side == 1):
                r["w"] += 1
    return rec


def rated_players(players, ratings, tid, region, division, roster_nicks, k=3, min_rounds=None):
    min_rounds = min_rounds or MIN_ROUNDS
    nicks = {str(n).lower() for n in roster_nicks if n}
    seen, out = set(), []
    for p in players:
        nick = p.get("nick")
        if not nick or nick in seen:
            continue
        mine = p.get("team_id") == tid or (not p.get("team_id") and str(nick).lower() in nicks and p.get("region") == region and p.get("division") == division)
        if not mine:
            continue
        rt = ratings.get(f"{nick}|{region}|{division}")
        rounds = int(p.get("rounds") or 0)
        if rt is None or rounds < min_rounds:
            continue
        seen.add(nick)
        kd = p.get("kd")
        out.append({"nick": nick, "rating": float(rt), "rounds": rounds, "kd": kd, "adr": p.get("adr")})
    out.sort(key=lambda x: (-x["rating"], -x["rounds"]))
    return out[:k]


def pct_word(p):
    if p >= 70:
        return "a clear favorite"
    if p >= 60:
        return "the favorite"
    if p >= 53:
        return "a slight favorite"
    return "a narrow pick in a near coin flip"


# ---------------------------------------------------------------------------
# v5.23 stories: a short headline, a 2-3 sentence "story of the match", player roles, the key matchup
# and storylines. Every number comes from tracked results and the per-player season stats (pstats.py);
# a claim is only made when its minimum sample is met, otherwise the sentence is simply left out.
# ---------------------------------------------------------------------------
STORY_MIN_ROUNDS = 100        # ~4 maps of tracked rounds before a player gets a role or a matchup line
ROLE_MIN_TEAM = 3             # players with full stats a team needs before role lines are written for it
STREAK_MIN = 3                # win / loss streak worth a line (played matches only, forfeits ignored)
FORM_MIN = 4                  # played matches each team needs before two forms are compared
ROLE_CUTS = {                 # this season's NA numbers: roughly the top quarter of players with 150+ rounds
    "awp_kills": 25, "awp_share": 0.30,          # sniper kills, and their share of the player's kills
    "entry_att": 25, "entry_rate": 0.22,         # opening duels, and opening duels per round
    "clutch_att": 8, "clutch_wins": 4, "clutch_rate": 0.40,   # 1v1 + 1v2 clutches
    "util_dmg": 5.5, "util_flash": 0.50,         # utility damage per round, enemies flashed per round
}
HOT_MIN_ROUNDS, HOT_BASE_ROUNDS = 60, 120        # rounds in the last 3 matches / in the season before them
HOT_ADR, HOT_KD = 10.0, 0.15                     # swing needed in ADR points and in K/D


def join_and(parts):
    parts = [p for p in parts if p]
    if len(parts) <= 2:
        return " and ".join(parts)
    return ", ".join(parts[:-1]) + ", and " + parts[-1]


def pctf(a, b):
    return int(round(100.0 * a / b)) if b else 0


def map_names(m):
    out = []
    for y in (m or {}).get("maps") or []:
        n = y.get("map") if isinstance(y, dict) else (y[0] if y else None)
        if n:
            out.append(str(n))
    return out


def pt_date(ts):
    d = iso(ts)
    return d.astimezone(PT).strftime("%b %-d") if d else ""


class SeasonPool:
    """Player numbers for the story code, built from what the site already has:
    season totals (teams.json / data.json players), ESB ratings, the per-player season stats archive (pstats.py)
    and the per-map scoreboards of the recent finished matches in data.json (last-3-match form).
    players(tid, region, division, roster_nicks) -> [player dict]."""

    def __init__(self, players, ratings, pstats=None, recent=None):
        self.players, self.ratings = players or [], ratings or {}
        self.ps = pstats or {}          # (nick lower, region, division) -> {col: value}
        self.recent = recent or {}      # (team id, nick lower) -> [{t, mid, rounds, k, d, adr, hs}] oldest first

    @staticmethod
    def pstats_index(archive):
        out = {}
        cols = (archive or {}).get("cols") or []
        for key, r in ((archive or {}).get("rows") or {}).items():
            try:
                _pid, region, division = key.split("|", 2)
            except ValueError:
                continue
            d = dict(zip(cols, r[1:]))
            k = (str(r[0]).lower(), region, division)
            if k not in out or d.get("rnd", 0) > out[k].get("rnd", 0):
                out[k] = d
        return out

    @staticmethod
    def recent_index(finished):
        """Per-player lines (one per finished series) from the map scoreboards kept in data.json."""
        out = {}
        for m in finished:
            if is_ff(m) or not m.get("maps"):
                continue
            acc = {}
            for side, key in ((1, "p1"), (2, "p2")):
                tid = (m.get("t%d" % side) or {}).get("id")
                for mp in m["maps"]:
                    if not isinstance(mp, dict) or not mp.get(key):
                        continue
                    try:
                        rounds = int(mp.get("s1")) + int(mp.get("s2"))
                    except (TypeError, ValueError):
                        continue
                    for row in mp[key]:
                        try:
                            nick, k, d, adr, hs = row[0], float(row[1]), float(row[2]), float(row[3]), float(row[4])
                        except (TypeError, ValueError, IndexError):
                            continue
                        a = acc.setdefault((tid, str(nick).lower()), {"rounds": 0, "k": 0.0, "d": 0.0, "adrr": 0.0, "hsr": 0.0})
                        a["rounds"] += rounds; a["k"] += k; a["d"] += d; a["adrr"] += adr * rounds; a["hsr"] += hs * rounds
            for key, a in acc.items():
                if a["rounds"] > 0:
                    out.setdefault(key, []).append({"t": m.get("t"), "mid": m.get("id"), "rounds": a["rounds"], "k": a["k"], "d": a["d"],
                                                    "adr": a["adrr"] / a["rounds"], "hs": a["hsr"] / a["rounds"]})
        for v in out.values():
            v.sort(key=lambda x: str(x["t"]))
        return out

    def team_players(self, tid, region, division, roster_nicks):
        nicks = {str(n).lower() for n in roster_nicks if n}
        seen, out = set(), []
        for p in self.players:
            nick = p.get("nick")
            if not nick or nick in seen:
                continue
            mine = p.get("team_id") == tid or (not p.get("team_id") and str(nick).lower() in nicks and p.get("region") == region and p.get("division") == division)
            if not mine:
                continue
            rounds = int(p.get("rounds") or 0)
            if rounds < MIN_ROUNDS:
                continue
            seen.add(nick)
            q = {"nick": nick, "rounds": rounds, "kills": float(p.get("kills") or 0), "deaths": float(p.get("deaths") or 0),
                 "adr": float(p.get("adr") or 0), "hs": float(p.get("hs") or 0), "mp": int(p.get("matches") or 0),
                 "rating": self.ratings.get(f"{nick}|{region}|{division}"),
                 "recent": self.recent.get((tid, str(nick).lower())) or []}
            ps = self.ps.get((str(nick).lower(), region, division))
            if ps:
                q.update({c: ps.get(c, 0) for c in ("c1a", "c1w", "c2a", "c2w", "ec", "ew", "ud", "ef", "sn")})
                q["k3p"] = ps.get("k3", 0) + ps.get("k4", 0) + ps.get("k5", 0)
                q["has_ps"] = ps.get("rnd", 0) >= rounds * 0.8     # the extra stats must cover (nearly) all the tracked rounds
            out.append(q)
        out.sort(key=lambda x: -x["rounds"])
        return out


def regulars(pool):
    return [p for p in pool if p["rounds"] >= STORY_MIN_ROUNDS]


def best_rated(pool):
    rows = [p for p in regulars(pool) if p.get("rating") is not None]
    rows.sort(key=lambda x: (-float(x["rating"]), -x["rounds"]))
    return rows[0] if rows else None


def find_roles(pool):
    """{'awp'|'entry'|'clutch'|'util': player} - one role per player, strongest claims first. Needs full stats."""
    c = ROLE_CUTS
    rs = [p for p in regulars(pool) if p.get("has_ps")]
    if len(rs) < ROLE_MIN_TEAM:
        return {}
    taken, roles = set(), {}

    def take(role, cands, key):
        cands = [p for p in cands if p["nick"] not in taken]
        if cands:
            best = max(cands, key=key)
            roles[role] = best
            taken.add(best["nick"])

    take("awp", [p for p in rs if p["sn"] >= c["awp_kills"] and p["kills"] > 0 and p["sn"] / p["kills"] >= c["awp_share"]], lambda p: p["sn"])
    take("entry", [p for p in rs if p["ec"] >= c["entry_att"] and p["ec"] / p["rounds"] >= c["entry_rate"]], lambda p: p["ec"] / p["rounds"])
    take("clutch", [p for p in rs if p["c1a"] + p["c2a"] >= c["clutch_att"] and p["c1w"] + p["c2w"] >= c["clutch_wins"]
                    and (p["c1w"] + p["c2w"]) / (p["c1a"] + p["c2a"]) >= c["clutch_rate"]],
         lambda p: (p["c1w"] + p["c2w"], (p["c1w"] + p["c2w"]) / (p["c1a"] + p["c2a"])))
    take("util", [p for p in rs if p["ud"] / p["rounds"] >= c["util_dmg"] or p["ef"] / p["rounds"] >= c["util_flash"]],
         lambda p: max(p["ud"] / p["rounds"] / c["util_dmg"], p["ef"] / p["rounds"] / c["util_flash"]))
    return roles


def role_line(role, p, mid, tag):
    n = p["nick"]
    if role == "awp":
        tmpl = [f"{n} is the AWPer: {int(p['sn'])} of the {int(p['kills'])} kills this season came with a sniper rifle ({pctf(p['sn'], p['kills'])}%).",
                f"{n} carries the sniper rifle, with {int(p['sn'])} sniper kills out of {int(p['kills'])} ({pctf(p['sn'], p['kills'])}% of {poss(n)} kills).",
                f"The team's AWPer is {n}, who has {int(p['sn'])} sniper kills this season, {pctf(p['sn'], p['kills'])}% of all {poss(n)} kills."]
    elif role == "entry":
        t = f"{int(p['ec'])} opening duels"
        tmpl = [f"{n} is the entry fragger, taking {t} and winning {int(p['ew'])} of them ({pctf(p['ew'], p['ec'])}%).",
                f"{n} goes in first: {t} this season, {int(p['ew'])} won ({pctf(p['ew'], p['ec'])}%).",
                f"Up front it is {n}, who has played {t} and come out ahead in {pctf(p['ew'], p['ec'])}% of them."]
    elif role == "clutch":
        w, a = int(p["c1w"] + p["c2w"]), int(p["c1a"] + p["c2a"])
        tmpl = [f"{n} is the clutch player, winning {w} of {a} 1v1 and 1v2 situations ({pctf(w, a)}%).",
                f"When it comes down to the last players alive, {n} has won {w} of {a} 1v1 and 1v2 clutches ({pctf(w, a)}%).",
                f"{n} closes rounds out, with {w} clutches won from {a} tries in 1v1 and 1v2 spots."]
    else:
        ud, ef = p["ud"] / p["rounds"], p["ef"] / p["rounds"]
        tmpl = [f"{n} does the utility work: {ud:.1f} utility damage and {ef:.2f} enemies flashed per round.",
                f"{n} is the utility player, averaging {ud:.1f} utility damage per round and {ef:.2f} enemies flashed.",
                f"Grenades are {poss(n)} job, with {ud:.1f} utility damage per round and {ef:.2f} enemies flashed per round."]
    return pick(mid, f"role:{role}:{tag}", tmpl)


def streak_info(form):
    s = streak_of(form)
    return s if s and s[1] >= STREAK_MIN else None


def swing_of(p, last3_ids, team_last_ids=None):
    """Hot / cold: the player's last 3 team matches against his season before them. None unless every sample minimum is met."""
    lines = {x["mid"]: x for x in p.get("recent") or []}
    if len(last3_ids) < 3 or any(i not in lines for i in last3_ids):
        return None
    last = [lines[i] for i in last3_ids]
    lr = sum(x["rounds"] for x in last)
    base_r = p["rounds"] - lr
    if lr < HOT_MIN_ROUNDS or base_r < HOT_BASE_ROUNDS:
        return None
    k3, d3 = sum(x["k"] for x in last), sum(x["d"] for x in last)
    adr3 = sum(x["adr"] * x["rounds"] for x in last) / lr
    bk, bd = p["kills"] - k3, p["deaths"] - d3
    badr = (p["adr"] * p["rounds"] - adr3 * lr) / base_r
    if bk <= 0 or bd <= 0:
        return None
    kd3, kdb = k3 / max(d3, 1), bk / max(bd, 1)
    dadr, dkd = adr3 - badr, kd3 - kdb
    if dadr >= HOT_ADR and dkd >= HOT_KD:
        kind = "hot"
    elif dadr <= -HOT_ADR and dkd <= -HOT_KD:
        kind = "cold"
    else:
        return None
    return {"kind": kind, "nick": p["nick"], "adr3": adr3, "kd3": kd3, "adrb": badr, "kdb": kdb, "d": abs(dadr)}


def meeting_info(x, a_id, A, B):
    """One earlier played meeting: winner / loser names, score (winner first), map for a best of 1, date."""
    t1 = (x.get("t1") or {}).get("id")
    a_won = (x.get("winner") == 1) == (t1 == a_id)
    try:
        s1, s2 = int(x.get("s1")), int(x.get("s2"))
    except (TypeError, ValueError):
        return None
    hi, lo = max(s1, s2), min(s1, s2)
    mp = map_names(x)
    return {"w": A if a_won else B, "l": B if a_won else A, "a_won": a_won, "score": f"{hi}-{lo}", "bo": int(x.get("bo") or 1),
            "map": mp[0] if len(mp) == 1 and int(x.get("bo") or 1) == 1 else "", "date": pt_date(x.get("t"))}


def common_map_edge(ra, rb, min_n=3):
    """A map both teams have played >= min_n times where one side is clearly ahead: (map, (w,n) a, (w,n) b) or None."""
    best = None
    for k in set(ra) & set(rb):
        a, b = ra[k], rb[k]
        if a["n"] >= min_n and b["n"] >= min_n:
            gap = a["w"] / a["n"] - b["w"] / b["n"]
            if abs(gap) >= 0.4 and (best is None or abs(gap) > best[0]):
                best = (abs(gap), k, (a["w"], a["n"]), (b["w"], b["n"]), gap > 0)
    return best


def build_story(m, F, U, fa_, fu_, pf, pu, pts_f, pts_u, pl_f, pl_u, roles_f, roles_u, hot, h2h_rows, a_id, A, B,
                maps_f, maps_u, fav_is_a, pct, places):
    """Storylines (each only when true) -> list of dict(kind, pri, head, lead, line, short)."""
    mid = m["id"]
    items = []
    form_f = [x["r"] for x in fa_ if not x["ff"]]
    form_u = [x["r"] for x in fu_ if not x["ff"]]
    # --- rematch
    played = [x for x in h2h_rows if not is_ff(x)]
    if played:
        last = meeting_info(played[-1], a_id, A, B)
        if last:
            n = len(played)
            if n == 1:
                where = f" on {last['map']}" if last["map"] else ""
                lead = pick(mid, "rm1", [
                    f"These two have met once this season, and {last['w']} won it {last['score']}{where} on {last['date']}.",
                    f"It is a rematch of {last['date']}, when {last['w']} beat {last['l']} {last['score']}{where}.",
                    f"{last['l']} have a score to settle: {last['w']} took the first meeting {last['score']}{where} on {last['date']}."])
                head = pick(mid, "rmh", [f"Rematch: {last['w']} beat {last['l']} {last['score']} last time",
                                         f"{last['l']} look for revenge after a {last['score']} loss to {last['w']}"])
            else:
                aw = sum(1 for x in played if (meeting_info(x, a_id, A, B) or {}).get("a_won"))
                lead_n = f"{A if aw > n - aw else B} lead the season series {max(aw, n - aw)}-{min(aw, n - aw)}" if aw != n - aw else f"the season series is tied {aw}-{n - aw}"
                lead = pick(mid, "rmn", [
                    f"This is their {ordinal(n + 1)} meeting of the season, and {lead_n}; {last['w']} won the latest one {last['score']} on {last['date']}.",
                    f"They have already played {'twice' if n == 2 else numword(n) + ' times' if n < 6 else str(n) + ' times'} this season: {lead_n}, with {last['w']} taking the most recent {last['score']} on {last['date']}."])
                head = f"Meeting number {n + 1}: {lead_n}"
            items.append({"kind": "rematch", "pri": 80, "head": head, "lead": lead, "line": "Rematch. " + lead, "short": "the earlier meeting"})
    # --- streaks (each side)
    for name, form, other in ((F, form_f, U), (U, form_u, F)):
        s = streak_info(form)
        if not s:
            continue
        kind, n = s
        if kind == "W":
            lead = pick(mid, f"st{name}", [f"{name} come in on a {n}-match win streak.", f"{name} have won {n} played matches in a row.",
                                           f"{name} are riding {numword(n) if n < 6 else n} straight wins."])
            head = pick(mid, f"sth{name}", [f"{name} bring a {n}-match win streak into the game", f"{n} straight wins for {name}: can {other} stop it?"])
            items.append({"kind": "streak", "pri": 50 + 5 * min(n, 5), "head": head, "lead": lead, "line": "Streak. " + lead, "short": f"a {n}-match win streak", "team": name, "n": n, "w": True})
        else:
            lead = pick(mid, f"sl{name}", [f"{name} have lost {n} played matches in a row.", f"{name} are looking to end a {n}-match losing streak.",
                                           f"{name} come in on {numword(n) if n < 6 else n} straight losses."])
            head = pick(mid, f"slh{name}", [f"{name} try to end a {n}-match losing run", f"{name} are {n} losses deep going into this one"])
            items.append({"kind": "streak", "pri": 45 + 5 * min(n, 5), "head": head, "lead": lead, "line": "Streak. " + lead, "short": "", "team": name, "n": n, "w": False})
    # --- hot / cold players
    for sw in hot:
        who, team = sw["nick"], sw["team"]
        lead = (pick(mid, f"hot{who}", [
            f"{who} has been the hottest hand for {team}, averaging {sw['adr3']:.0f} ADR and a {sw['kd3']:.2f} K/D over the last three matches against {sw['adrb']:.0f} and {sw['kdb']:.2f} before that.",
            f"Over the last three matches {who} is up to {sw['adr3']:.0f} ADR and a {sw['kd3']:.2f} K/D, well above the {sw['adrb']:.0f} ADR and {sw['kdb']:.2f} K/D from earlier this season."])
                if sw["kind"] == "hot" else
                pick(mid, f"cold{who}", [
            f"{who} is in a slump for {team}: {sw['adr3']:.0f} ADR and a {sw['kd3']:.2f} K/D over the last three matches, down from {sw['adrb']:.0f} and {sw['kdb']:.2f} earlier in the season.",
            f"{team} need more from {who}, who has fallen to {sw['adr3']:.0f} ADR and a {sw['kd3']:.2f} K/D over the last three matches after {sw['adrb']:.0f} and {sw['kdb']:.2f} before that."]))
        head = (f"{who} is running hot for {team}: {sw['adr3']:.0f} ADR over the last three" if sw["kind"] == "hot"
                else f"{poss(team)} {who} has cooled off: {sw['adr3']:.0f} ADR over the last three")
        items.append({"kind": sw["kind"], "pri": 62 if sw["kind"] == "hot" else 55, "head": head, "lead": lead,
                      "line": ("Form watch. " if sw["kind"] == "hot" else "Cold streak. ") + lead,
                      "short": f"a hot {who}" if sw["kind"] == "hot" else "", "team": team, "nick": who})
    # --- upset alert: the lower rated team (by ESB points) has an edge somewhere
    if pts_f is not None and pts_u is not None and pts_f > pts_u:
        edges = []                      # (short phrase, verb phrase that follows the underdog's name)
        nf = sum(1 for r in form_f); nu = sum(1 for r in form_u)
        if nf >= FORM_MIN and nu >= FORM_MIN:
            wf, wu = form_f.count("W"), form_u.count("W")
            if wu / nu - wf / nf >= 0.25:
                edges.append(("better recent form", f"have won {wu} of their last {nu} played matches ({F} {wf} of {nf})"))
        su = streak_info(form_u)
        if su and su[0] == "W" and not (streak_info(form_f) and streak_info(form_f)[0] == "W"):
            edges.append((f"a {su[1]}-match win streak", f"are on a {su[1]}-match win streak"))
        if played:
            lm = meeting_info(played[-1], a_id, A, B)
            if lm and lm["w"] == U:
                edges.append(("the earlier meeting", f"won the last meeting {lm['score']}"))
        if pu and pf and pu.get("rating") is not None and pf.get("rating") is not None and float(pu["rating"]) - float(pf["rating"]) >= 0.05:
            edges.append(("the better rated star", f"have the better rated star, {pu['nick']} at {float(pu['rating']):.2f} against {poss(pf['nick'])} {float(pf['rating']):.2f}"))
        ce = common_map_edge(maps_f, maps_u)
        if ce and not ce[4]:    # fav-side gap < 0 -> underdog ahead on that map
            gap, mp, (fw, fn), (uw, un), _ = ce
            edges.append((f"an edge on {mp}", f"are {uw}-{un - uw} on {mp} where {F} are {fw}-{fn - fw}"))
        hh = next((h for h in hot if h["kind"] == "hot" and h["team"] == U), None)
        if hh:
            edges.append((f"a hot {hh['nick']}", f"have a hot {hh['nick']}, averaging {hh['adr3']:.0f} ADR over the last three matches (up from {hh['adrb']:.0f})"))
        if edges:
            names = " and ".join(e[0] for e in edges[:2])
            c2 = join_and([e[1] for e in edges[:2]])
            c3 = join_and([e[1] for e in edges[:3]])
            gap = int(round(pts_f - pts_u))
            lead = pick(mid, "up", [
                f"Do not sleep on {U}, who {c2}.",
                f"{U} have the edge in places: they {c2}.",
                f"On paper {F} are {gap} ESB points better, but {U} {c2}."])
            line = "Upset alert. " + pick(mid, "upl", [
                f"{F} lead on ESB points by {gap}, yet {U} {c3}.",
                f"{U} are the lower rated team by {gap} ESB points, but they {c3}.",
                f"{F} are ahead by {gap} ESB points. {U} answer with this: they {c3}."])
            head = pick(mid, "uph", [f"Upset alert: {U} bring {names}", f"{U} can pull the upset: {names}"]) if len(edges) >= 2 else f"Upset watch: {U} bring {names}"
            folded = {e[0] for e in edges[:3]}
            items.append({"kind": "upset", "pri": 100 if len(edges) >= 2 else 70, "head": head, "lead": lead, "line": line,
                          "short": names, "n": len(edges), "folded": sorted(folded)})
            # what the upset line already says is not repeated as its own storyline
            def covered(it):
                if it["kind"] == "streak" and it.get("team") == U and it.get("w"):
                    return any(e.endswith("-match win streak") for e in folded)
                if it["kind"] == "hot" and it.get("team") == U:
                    return f"a hot {it['nick']}" in folded
                return False
            items = [it for it in items if not covered(it)]
            for it in items:
                if it["kind"] == "rematch" and "the earlier meeting" in folded:
                    it["lead_only_section"] = True      # keep it in the Storylines list, not in the story lead
    items.sort(key=lambda x: -x["pri"])
    return items


def matchup_lines(mid, A, B, pa_, pb_, roles_a, roles_b, regs_a, regs_b):
    """Key matchup: top rated vs top rated, AWPer vs AWPer. Returns ([(kind, text)], short headline or "")."""
    out, head = [], ""
    ta, tb = best_rated(pa_), best_rated(pb_)
    if ta and tb:
        ra, rb = float(ta["rating"]), float(tb["rating"])
        gap = ra - rb
        hi, lo, hit, lot = (ta, tb, A, B) if gap >= 0 else (tb, ta, B, A)
        if abs(gap) >= 0.05:
            out.append(("top", pick(mid, "mu1", [
                f"Top rated against top rated: {hi['nick']} of {hit} ({max(ra, rb):.2f}, {hi['adr']:.0f} ADR) has the edge on {lo['nick']} of {lot} ({min(ra, rb):.2f}, {lo['adr']:.0f} ADR).",
                f"The best players on each side are {ta['nick']} for {A} at {ra:.2f} and {tb['nick']} for {B} at {rb:.2f}, so {hi['nick']} comes in with the better numbers ({hi['adr']:.0f} ADR to {lo['adr']:.0f}).",
                f"{hi['nick']} ({hit}, {max(ra, rb):.2f}) is the highest rated player in the match, ahead of {lo['nick']} ({lot}, {min(ra, rb):.2f})."])))
        else:
            out.append(("top", pick(mid, "mu2", [
                f"Top rated against top rated is close to even: {ta['nick']} of {A} sits at {ra:.2f} and {tb['nick']} of {B} at {rb:.2f}.",
                f"{ta['nick']} ({A}, {ra:.2f}) and {tb['nick']} ({B}, {rb:.2f}) are almost level as each side's best rated player."])))
        head = f"{ta['nick']} vs {tb['nick']}: the best rated players on each side"
    wa, wb = roles_a.get("awp"), roles_b.get("awp")
    if wa and wb:
        ka, kb = wa["sn"] / wa["rounds"], wb["sn"] / wb["rounds"]
        hi = wa if ka >= kb else wb
        out.append(("awp", pick(mid, "mu3", [
            f"The AWP duel: {wa['nick']} ({A}) has {int(wa['sn'])} sniper kills and {wb['nick']} ({B}) has {int(wb['sn'])}. Per round, {hi['nick']} is ahead at {max(ka, kb):.2f} against {min(ka, kb):.2f}.",
            f"Both teams run an AWPer. {wa['nick']} of {A} gets {ka:.2f} sniper kills per round and {wb['nick']} of {B} gets {kb:.2f}."])))
    elif (wa or wb) and len(regs_a) >= 4 and len(regs_b) >= 4 and len([p for p in regs_a + regs_b if p.get("has_ps")]) >= 7:
        w, t, o = (wa, A, B) if wa else (wb, B, A)
        out.append(("awp", f"{w['nick']} gives {t} a clear AWPer ({int(w['sn'])} sniper kills, {pctf(w['sn'], w['kills'])}% of the kills); {o} have no one with {ROLE_CUTS['awp_kills']}+ sniper kills making up {pctf(ROLE_CUTS['awp_share'], 1)}% or more of their kills."))
    return out, head


def build_stories(m, region, division, a, b, A, B, F, U, fav, pct, ea, eb, places, fa, fb, finished, pool, rosters):
    """Everything new for one prediction. Returns dict with headline, story, and the extra sections."""
    mid = m["id"]
    pla = pool.team_players(a["id"], region, division, rosters[0]) if pool else []
    plb = pool.team_players(b["id"], region, division, rosters[1]) if pool else []
    roles_a, roles_b = find_roles(pla), find_roles(plb)
    # last-3 played matches of each team (ids) for hot / cold checks
    def last3(tid):
        ids = []
        for x in finished:
            if m.get("t") and str(x.get("t") or "") >= str(m["t"]):
                continue
            if is_ff(x):
                continue
            if tid in ((x.get("t1") or {}).get("id"), (x.get("t2") or {}).get("id")):
                ids.append(x.get("id"))
        return ids[-3:]
    hot = []
    for tid, name, pl in ((a["id"], A, pla), (b["id"], B, plb)):
        ids = last3(tid)
        sw = [s for s in (swing_of(p, ids) for p in regulars(pl)) if s]
        if sw:
            s = max(sw, key=lambda x: x["d"])
            s["team"] = name
            hot.append(s)
    fav_is_a = fav == 1
    pf, pu = (best_rated(pla), best_rated(plb)) if fav_is_a else (best_rated(plb), best_rated(pla))
    pl_f, pl_u = (pla, plb) if fav_is_a else (plb, pla)
    roles_f, roles_u = (roles_a, roles_b) if fav_is_a else (roles_b, roles_a)
    fa_, fu_ = (fa, fb) if fav_is_a else (fb, fa)
    ef_, eu_ = (ea, eb) if fav_is_a else (eb, ea)
    ma, mb = map_records(finished, a["id"], m.get("t")), map_records(finished, b["id"], m.get("t"))
    mf, mu = (ma, mb) if fav_is_a else (mb, ma)
    h2h_rows = h2h_of(finished, a["id"], b["id"], m.get("t"))
    items = build_story(m, F, U, fa_, fu_, pf, pu, float(ef_["pts"]) if ef_ and ef_.get("pts") is not None else None,
                        float(eu_["pts"]) if eu_ and eu_.get("pts") is not None else None, pl_f, pl_u, roles_f, roles_u, hot, h2h_rows,
                        a["id"], A, B, mf, mu, fav_is_a, pct, places)
    mu_lines, mu_head = matchup_lines(mid, A, B, pla, plb, roles_a, roles_b, regulars(pla), regulars(plb))

    # headline
    if items:
        headline = items[0]["head"]
    elif mu_head:
        headline = mu_head
    else:
        headline = pick(mid, "hl0", [f"{F} are the model's pick at {pct}% over {U}", f"{F} favored at {pct}% against {U}"])

    # story of the match: framing sentence + the two strongest storylines (or the matchup / roles when the storylines run dry)
    pl_f_, pl_u_ = places.get(a["id"] if fav_is_a else b["id"]), places.get(b["id"] if fav_is_a else a["id"])
    pts_f = round(float(ef_["pts"])) if ef_ and ef_.get("pts") is not None else None
    pts_u = round(float(eu_["pts"])) if eu_ and eu_.get("pts") is not None else None
    word = pct_word(pct)
    if pl_f_ and pl_u_ and pts_f is not None and pts_u is not None:
        frame = pick(mid, "fr", [
            f"{F} are {word} at {pct}%: they are {ordinal(pl_f_)} in NA {division} by ESB points ({pts_f}) and {U} are {ordinal(pl_u_)} ({pts_u}).",
            f"The model gives {F} a {pct}% chance. They sit {ordinal(pl_f_)} in NA {division} on ESB points ({pts_f}); {U} are {ordinal(pl_u_)} ({pts_u}).",
            f"{F} ({ordinal(pl_f_)} in NA {division}, {pts_f} ESB points) meet {U} ({ordinal(pl_u_)}, {pts_u}), and the model leans {F} at {pct}%."])
    else:
        frame = pick(mid, "fr2", [f"{F} are {word} at {pct}% against {U}.", f"The model gives {F} a {pct}% chance against {U}."])
    story = [frame]
    used_kinds = set()
    for it in items:
        if len(story) >= 3:
            break
        if it.get("lead_only_section"):
            continue
        key = it["kind"] if it["kind"] not in ("hot", "cold") else "swing"
        if key in used_kinds and key != "streak":
            continue
        used_kinds.add(key)
        story.append(it["lead"])
    star_in_upset = any("the better rated star" in (it.get("folded") or []) for it in items if it["kind"] == "upset")
    if len(story) < 3:
        cand = [t for k, t in mu_lines if not (star_in_upset and k == "top")]
        if cand:
            story.append(cand[0])
    if len(story) < 3:
        for r_, role in ((roles_f, "awp"), (roles_f, "entry"), (roles_f, "clutch"), (roles_f, "util")):
            if r_.get(role):
                story.append(role_line(role, r_[role], mid, "story"))
                break
    story = story[:3]

    # sections
    sections = {}
    if items:
        sections["storylines"] = {"k": "storylines", "h": "Storylines", "p": [x["line"] for x in items[:5]]}
    rl = []
    for name, roles, tag in ((A, roles_a, "a"), (B, roles_b, "b")):
        sents = [role_line(r, roles[r], mid, tag) for r in ("awp", "entry", "clutch", "util") if r in roles]
        if sents:
            rl.append(f"{name}: " + " ".join(sents))
    if rl:
        sections["roles"] = {"k": "roles", "h": "Player Roles", "p": rl,
                             "note": "Roles come from this season's player numbers (sniper kills, opening duels, 1v1 and 1v2 clutches, utility damage and flashes). Players need 100+ tracked rounds. Clutches only count 1v1 and 1v2."}
    if mu_lines:
        sections["matchup"] = {"k": "matchup", "h": "Key Matchup", "p": [t for _k, t in mu_lines]}
    return {"headline": headline, "story": " ".join(story), "sections": sections,
            "debug": {"roles_a": {k: v["nick"] for k, v in roles_a.items()}, "roles_b": {k: v["nick"] for k, v in roles_b.items()},
                      "hot": hot, "items": [x["kind"] for x in items]}}



def deep_record(m, finished, table, esb, pred, players, ratings, rank, places, reasons, pool=None):
    a, b = m.get("t1") or {}, m.get("t2") or {}
    region, division = m.get("region"), m.get("division")
    f = facts_for(m, finished, table, esb, pred, players, ratings)
    pr = f["pr"]
    if not pr or pr.get("p1") is None:
        return None
    try:
        p1 = float(pr["p1"])
    except (TypeError, ValueError):
        return None
    if not 0 <= p1 <= 1:
        return None
    fav = 1 if p1 >= 0.5 else 2
    pct = int(round(100 * (p1 if fav == 1 else 1 - p1)))
    A, B = a["name"], b["name"]
    F, U = (A, B) if fav == 1 else (B, A)
    ea, eb = f["ea"], f["eb"]
    sa, sb = f["sa"], f["sb"]

    def team(t, s, e):
        out = {"id": t["id"], "name": t["name"]}
        if s:
            out["std"] = s.get("rank")
            out["rec"] = rec_str(s.get("w"), s.get("l"), s.get("t"))
        if e and e.get("pts") is not None:
            out["pts"] = round(float(e["pts"]))
        if places.get(t["id"]):
            out["esb"] = places[t["id"]]
        return out

    secs = []
    # The Pick
    pick = [f"{F} at {pct}%, {U} at {100 - pct}%. That makes {F} {pct_word(pct)}."]
    if f["bo"] == 3 and pr.get("map_p1") is not None:
        mp = float(pr["map_p1"])
        mpf = int(round(100 * (mp if fav == 1 else 1 - mp)))
        pick.append(f"Best of 3: {F} win a single map {mpf}% of the time in the model, which becomes {pct}% over the series.")
    conf = {"high": "High", "medium": "Medium", "low": "Low"}.get(pr.get("conf"), "")
    if conf and pr.get("n1") is not None and pr.get("n2") is not None:
        pick.append(f"Data confidence: {conf} ({A} {int(pr['n1'])} rated maps, {B} {int(pr['n2'])}).")
    secs.append({"k": "pick", "h": "The Pick", "p": pick})

    # Standing (table + ESB ranking)
    st = []
    for t, s, e in ((A, sa, ea), (B, sb, eb)):
        bits = []
        if s:
            rec = rec_str(s.get("w"), s.get("l"), s.get("t"))
            rk = ordinal(s.get("rank")) if s.get("rank") else ""
            if rk and rec:
                bits.append(f"{rk} in the {f['div']} table at {rec}")
            elif rec:
                bits.append(f"{rec} in the {f['div']} table")
        tid = a["id"] if t == A else b["id"]
        if e and e.get("pts") is not None:
            pl = places.get(tid)
            bits.append(f"{round(float(e['pts']))} ESB points" + (f" ({ordinal(pl)} in {f['div']} by ESB Team Ranking)" if pl else ""))
        if bits:
            st.append(f"{t}: " + "; ".join(bits) + ".")
    if st:
        secs.append({"k": "standing", "h": "Where They Stand", "p": st})

    # Recent form
    fa, fb = deep_form(finished, a["id"], m.get("t")), deep_form(finished, b["id"], m.get("t"))
    if fa or fb:
        rows = []
        for t, lst in ((A, fa), (B, fb)):
            if not lst:
                continue
            w = sum(1 for x in lst if x["r"] == "W")
            rows.append({"team": t, "sum": f"{w}-{len(lst) - w} in the last {len(lst)}",
                         "g": [{"r": x["r"], "opp": x["opp"], "score": x["score"], "date": x["date"], "ff": x["ff"]} for x in reversed(lst)]})
        secs.append({"k": "form", "h": "Recent Form", "form": rows, "p": ["Newest first. Forfeits are marked and do not count toward the model."] if any(x["ff"] for r in (fa + fb) for x in [r]) else []})

    # Key players
    ros = lambda s: [r.get("nick") for r in ((s or {}).get("roster") or []) if r.get("nick")]
    pa = rated_players(players, ratings, a["id"], region, division, ros(table.get(a["id"])), min_rounds=STORY_MIN_ROUNDS)
    pb = rated_players(players, ratings, b["id"], region, division, ros(table.get(b["id"])), min_rounds=STORY_MIN_ROUNDS)
    if pa or pb:
        pl = []
        for t, lst in ((A, pa), (B, pb)):
            if lst:
                pl.append(f"{t}: " + ", ".join(f"{x['nick']} {x['rating']:.2f} ({x['rounds']} rounds)" for x in lst) + ".")
        txt = []
        if pa and pb:
            ta, tb = pa[0], pb[0]
            if abs(ta["rating"] - tb["rating"]) >= 0.05:
                hi, lo = (ta, tb) if ta["rating"] > tb["rating"] else (tb, ta)
                hit = A if hi is ta else B
                txt.append(f"The top rated player in this match is {hi['nick']} of {hit} at {hi['rating']:.2f}, ahead of {lo['nick']} at {lo['rating']:.2f}.")
            else:
                txt.append(f"The two top rated players are close: {ta['nick']} {ta['rating']:.2f} and {tb['nick']} {tb['rating']:.2f}.")
        secs.append({"k": "players", "h": "Key Players", "p": pl + txt, "note": "ESB Rating 1.0, this season, players with 100+ tracked rounds."})

    # Maps
    ma, mb = map_records(finished, a["id"], m.get("t")), map_records(finished, b["id"], m.get("t"))
    named = lambda rec: sum(v["n"] for v in rec.values())
    if named(ma) >= 3 or named(mb) >= 3:
        mp = []
        for t, rec in ((A, ma), (B, mb)):
            if named(rec) < 3:
                continue
            most = sorted(rec.items(), key=lambda kv: (-kv[1]["n"], -kv[1]["w"], kv[0]))[:4]
            mp.append(f"{t} ({named(rec)} maps with a known map name): " + ", ".join(f"{k} {v['w']}-{v['n'] - v['w']}" for k, v in most) + ".")
            c = sorted([(k, v) for k, v in rec.items() if v["n"] >= 2], key=lambda kv: (-kv[1]["w"] / kv[1]["n"], -kv[1]["n"], kv[0]))
            if c and c[0][1]["w"] / c[0][1]["n"] >= 0.6:
                k, v = c[0]
                mp.append(f"{poss(t)} best map so far is {k}, won {v['w']} of {v['n']}.")
        both = sorted((k for k in set(ma) & set(mb) if ma[k]["n"] + mb[k]["n"] >= 3), key=lambda k: -(ma[k]["n"] + mb[k]["n"]))
        if both:
            k = both[0]
            mp.append(f"Both have played {k}: {A} {ma[k]['w']}-{ma[k]['n'] - ma[k]['w']}, {B} {mb[k]['w']}-{mb[k]['n'] - mb[k]['w']}.")
        if mp:
            secs.append({"k": "maps", "h": "Maps", "p": mp, "note": "Map wins-losses in the tracked season results. No map veto is predicted."})

    # Head to head (only if they met)
    if f["h2h"]:
        h = s_h2h(f, 0)
        rows = []
        for x in reversed(f["h2h"]):
            side = 1 if (x.get("t1") or {}).get("id") == a["id"] else 2
            d = iso(x.get("t"))
            rows.append(f"{d.astimezone(PT).strftime('%b %-d') if d else ''}: {A} {score_of(x, side)} {B}" + (" (forfeit)" if is_ff(x) else ""))
        secs.append({"k": "h2h", "h": "Head to Head", "p": [h] + rows})

    # Why (the model's reasoning, from the numbers)
    why = []
    if ea and eb:
        pf, pu = (ea, eb) if fav == 1 else (eb, ea)
        rf_, ru_ = round(float(pf["pts"])), round(float(pu["pts"]))
        gap = rf_ - ru_
        exp = 1 / (1 + 10 ** (-(float(pf["pts"]) - float(pu["pts"])) / 400))
        if f["bo"] == 3:
            exp = exp * exp * (3 - 2 * exp)
        same = abs(100 * exp - pct) <= 2
        if gap >= 1:
            why.append(f"The model compares ESB ratings, which move after every map this season. {F} sit at {rf_} and {U} at {ru_}, a gap of {gap} points"
                       + (f", and that gap is what produces the {pct}%." if same else f"; the model's latest run puts {F} at {pct}%."))
        else:
            why.append(f"The model compares ESB ratings, which move after every map this season. {F} ({round(float(pf['pts']))}) and {U} ({round(float(pu['pts']))}) are almost level, so this is close to a coin flip.")
    else:
        why.append(f"The model compares the two teams' ESB ratings from this season's tracked maps and lands on {F} at {pct}%.")
    support, against = [], []
    ff_, uf_ = (fa, fb) if fav == 1 else (fb, fa)
    fw = sum(1 for x in ff_ if x["r"] == "W" and not x["ff"]); fn = sum(1 for x in ff_ if not x["ff"])
    uw = sum(1 for x in uf_ if x["r"] == "W" and not x["ff"]); un = sum(1 for x in uf_ if not x["ff"])
    if fn >= 3 and un >= 3:
        if fw / fn > uw / un:
            support.append(f"{F} have the better recent form ({fw}-{fn - fw} against {uw}-{un - uw} in played matches)")
        elif fw / fn < uw / un:
            against.append(f"{U} come in hotter ({uw}-{un - uw} against {fw}-{fn - fw} in recent played matches)")
    sf, su = (sa, sb) if fav == 1 else (sb, sa)
    try:
        rf, ru = int(sf["rank"]), int(su["rank"])
        if rf < ru:
            support.append(f"{F} are higher in the table ({ordinal(rf)} vs {ordinal(ru)})")
        elif rf > ru:
            against.append(f"{U} are higher in the table ({ordinal(ru)} vs {ordinal(rf)})")
    except (TypeError, ValueError, KeyError):
        pass
    if f["h2h"]:
        fid = a["id"] if fav == 1 else b["id"]
        wf = sum(1 for x in f["h2h"] if not is_ff(x) and ((x.get("t1") or {}).get("id") == fid) == (x.get("winner") == 1))
        nh = sum(1 for x in f["h2h"] if not is_ff(x))
        if nh and wf * 2 > nh:
            support.append(f"{F} won {'the earlier meeting' if nh == 1 else f'{wf} of {nh} earlier meetings'}")
        elif nh and wf * 2 < nh:
            against.append(f"{U} won {'the earlier meeting' if nh == 1 else f'{nh - wf} of {nh} earlier meetings'}")
    pfx, pux = (pa, pb) if fav == 1 else (pb, pa)
    if pfx and pux and abs(pfx[0]["rating"] - pux[0]["rating"]) >= 0.05:
        if pfx[0]["rating"] > pux[0]["rating"]:
            support.append(f"{F} have the top rated player ({pfx[0]['nick']} {pfx[0]['rating']:.2f})")
        else:
            against.append(f"{U} have the top rated player ({pux[0]['nick']} {pux[0]['rating']:.2f})")
    if support:
        why.append("Backing the pick: " + "; ".join(support) + ".")
    if against:
        why.append("Pointing the other way: " + "; ".join(against) + ".")
    if conf == "Low":
        why.append("Few rated maps so far, so treat this one with extra caution.")
    secs.append({"k": "why", "h": "Why", "p": why})

    # v5.23 stories: headline, story lead, storylines, player roles, key matchup
    st = build_stories(m, region, division, a, b, A, B, F, U, fav, pct, ea, eb, places, fa, fb, finished, pool, (ros(table.get(a["id"])), ros(table.get(b["id"]))))
    ex = st["sections"]
    ordered = []
    for s_ in secs:
        ordered.append(s_)
        if s_["k"] == "form" and "storylines" in ex:
            ordered.append(ex["storylines"])
        if s_["k"] == "players":
            ordered += [ex[k] for k in ("roles", "matchup") if k in ex]
    if not any(s_["k"] == "players" for s_ in secs):
        i = next((j for j, s_ in enumerate(ordered) if s_["k"] in ("maps", "h2h", "why")), len(ordered))
        ordered[i:i] = [ex[k] for k in ("roles", "matchup") if k in ex]
    secs = ordered

    return {"id": m["id"], "headline": st["headline"], "story": st["story"], "t": m.get("t"), "when": when_pt(m.get("t")), "region": region, "division": division,
            "div": f["div"], "conf": m.get("conf") or "", "round": m.get("round"), "bo": f["bo"],
            "a": team(a, sa, ea), "b": team(b, sb, eb), "p1": round(p1, 3), "fav": fav, "pct": pct,
            "dconf": pr.get("conf") or "", "why_in": reasons, "sections": secs,
            "label": "Experimental estimate based on season results."}


def make_pool(dist, data, finished, players, ratings):
    """Season player numbers for the story code (see SeasonPool). Extra stats are optional: without the archive only the
    storylines and the top-rated matchup are written."""
    ps_path = season_path(dist, "esea-s59-pstats.json")
    ps = SeasonPool.pstats_index(load(ps_path)) if ps_path else {}
    cs_matches = [x for x in finished if x.get("maps") and any(isinstance(y, dict) and y.get("p1") for y in x["maps"])]
    return SeasonPool(players, ratings, ps, SeasonPool.recent_index(cs_matches))


def build_deep(dist, data=None, teams=None, rank=None):
    data = data if data is not None else (load(os.path.join(dist, "data.json")) or {})
    teams = teams if teams is not None else (load(os.path.join(dist, "teams.json")) or {})
    rank = rank if rank is not None else (load(os.path.join(dist, "rank.json")) or {})
    season = season_matches(season_path(dist))
    finished = collect_finished(data, teams, season)
    table = standings_map(data)
    esb = esb_map(rank)
    pred = rank.get("pred") or {}
    players = all_players(data, teams)
    ratings = rank.get("ratings") or {}
    pool = make_pool(dist, data, finished, players, ratings)
    divs, matches, always = [], [], {}
    tops = {}
    for dv in DIVS:
        top = division_top(rank, table, "NA", dv)
        tops[dv] = {tid: pl for tid, pl in top}
        names = []
        for tid, pl in top:
            s, e = table.get(tid) or {}, esb.get(tid) or {}
            names.append({"id": tid, "name": e.get("name") or s.get("name") or "", "place": pl,
                          "rec": rec_str(s.get("w"), s.get("l"), s.get("t")) if s else "", "pts": round(float(e["pts"])) if e.get("pts") is not None else None})
        divs.append({"division": dv, "div": "NA " + dv, "top": names})
    for dv in DIVS:
        places = division_places(rank, "NA", dv)
        for m in upcoming_na(data, teams):
            if m.get("division") != dv:
                continue
            a, b = m.get("t1") or {}, m.get("t2") or {}
            reasons = []
            if a["id"] in tops[dv] or b["id"] in tops[dv]:
                reasons.append("top10")
            for t in (a, b):
                if always_match(t.get("name")):
                    reasons.append("always")
                    always.setdefault(t["name"], 0)
                    always[t["name"]] += 1
            if not reasons:
                continue
            rec = deep_record(m, finished, table, esb, pred, players, ratings, rank, places, sorted(set(reasons)), pool)
            if rec:
                matches.append(rec)
    # names in ALWAYS_PREDICT_TEAMS that exist in the NA tables (reported in the build log)
    found = sorted({s.get("name") for s in table.values() if s.get("region") == "NA" and always_match(s.get("name"))})
    matches.sort(key=lambda r: (DIVS.index(r["division"]), str(r.get("t") or "")))
    return {"generated": datetime.now(PT).isoformat(timespec="minutes"), "top_by": TOP_BY, "top_n": TOP_N,
            "divisions": divs, "matches": matches, "always_found": found, "always_counts": always,
            "label": "Experimental estimate based on season results."}


def write_deep(dist, blob):
    with open(os.path.join(dist, "predictions.json"), "w", encoding="utf-8") as fh:
        json.dump(blob, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    pub = {k: v for k, v in blob.items() if k not in ("always_found", "always_counts")}
    js = "window.ESB_PREDS = " + json.dumps(pub, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n"
    with open(os.path.join(dist, "predictions.js"), "w", encoding="utf-8") as fh:
        fh.write(js)


def build(dist):
    data = load(os.path.join(dist, "data.json")) or {}
    teams = load(os.path.join(dist, "teams.json")) or {}
    rank = load(os.path.join(dist, "rank.json")) or {}
    season = season_matches(season_path(dist))
    finished = collect_finished(data, teams, season)
    table = standings_map(data)
    esb = esb_map(rank)
    pred = rank.get("pred") or {}
    players = all_players(data, teams)
    ratings = rank.get("ratings") or {}
    out = {}
    for m in upcoming_na(data, teams):
        text = render(facts_for(m, finished, table, esb, pred, players, ratings))
        if text:
            out[m["id"]] = {"text": text, "a": (m.get("t1") or {}).get("name"), "b": (m.get("t2") or {}).get("name"),
                            "div": f"{m.get('region')} {m.get('division')}", "t": m.get("t")}
    return out


def write(dist, blob):
    path = os.path.join(dist, "writeups.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(blob, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    slim = {k: v["text"] for k, v in blob.items()}
    js = "window.ESB_WRITEUPS = " + json.dumps(slim, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n"
    with open(os.path.join(dist, "writeups.js"), "w", encoding="utf-8") as fh:
        fh.write(js)
    return path


def main(argv=None):
    argv = argv or sys.argv[1:]
    dist = argv[0] if argv else "dist"
    blob = build(dist)
    write(dist, blob)
    print(f"[writeups] {len(blob)} NA match previews")
    deep = build_deep(dist)
    write_deep(dist, deep)
    per = {dv: sum(1 for r in deep["matches"] if r["division"] == dv) for dv in DIVS}
    print(f"[writeups] deep predictions ({deep['top_by']} top {deep['top_n']}): {per}; always-predict teams found: {deep['always_found']} -> {deep['always_counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
