#!/usr/bin/env python3
"""Pre-render a static front page into dist/index.html (Esports Scoreboard no-JS fallback; v4.0 calm home).

    python prerender.py dist/index.html dist/data.json

Writes a plain-HTML snapshot (compact intro, two game cards
with live teasers and outbound section buttons, the latest NA ESEA results; North America first)
into #view / #side-news / #side-na-list / #hdr-upd and a live summary into the
description + og/twitter description, so no-JS visitors, search engines and link
previews see real data. app.js replaces it on boot (it renders #view / #side-news
wholesale) and removes the data-prerender marker.

Safety: every data value goes through html.escape(quote=True); links only if http(s)
(safe_url); no data inside <script>. Snapshot links are real outbound URLs (FACEIT,
vlr.gg, articles) - never #routes, which need JavaScript.
The file is replaced atomically and only after the result parses and validates.
"""
import html
import json
import os
import re
import sys
from datetime import datetime, timedelta
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")
MARK = 'data-prerender="1"'
N_TEAMS = 5
ESEA_PAGE = "https://www.faceit.com/en/cs2/league/ESEA%20League/a14b8616-45b9-4581-8637-4dfd0b5f6af8"


def e(s):
    return html.escape("" if s is None else str(s), quote=True)


def safe_url(u):
    u = str(u or "").strip()
    return u if re.match(r"^https?://[^\s\"'<>]+$", u, re.I) else ""


def ext(u, text):
    su = safe_url(u)
    return f'<a href="{e(su)}" target="_blank" rel="noopener">{e(text)}</a>' if su else e(text)


def pt(iso, f="%b %-d, %H:%M %Z"):
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(PT).strftime(f)
    except (TypeError, ValueError):
        return ""


def std(title, meta, inner, sid=""):
    idattr = f' id="{sid}"' if sid else ""
    return (f'<div class="std"{idattr}><div class="std-header"><h1>{title}</h1>'
            + (f'<span class="meta">{meta}</span>' if meta else "") + f"</div>{inner}</div>")


def team_url(t):
    tid = str((t or {}).get("id") or "")
    return t.get("url") or (f"https://www.faceit.com/en/teams/{tid}" if re.match(r"^[0-9a-f-]{36}$", tid, re.I) else "")


def room_url(m):
    mid = str(m.get("id") or "")
    return m.get("url") or (f"https://www.faceit.com/en/cs2/room/{mid}" if re.match(r"^[0-9a-z-]+$", mid, re.I) else "")


def card(game, name, sub, teaser, btns):
    b = "".join(f'<a class="gbtn" href="{e(safe_url(u))}" target="_blank" rel="noopener">{e(t)}</a>' for t, u in btns if safe_url(u))
    return (f'<section class="gcard g-{game}" aria-label="{e(name)}"><div class="gc-head"><span class="gc-name">{e(name)}</span><span class="gc-sub">{e(sub)}</span></div>'
            f'<div class="gc-teaser">{teaser or "<span class=dim>No data yet.</span>"}</div><div class="gc-btns">{b}</div></section>')


def na_first(divs):
    return sorted(divs or [], key=lambda dv: 0 if dv.get("region") == "NA" else 1)


def cs_map_name(m):
    names, maps = [], m.get("maps") or []
    for mp in maps:
        name = (mp or {}).get("map")
        if name and name not in names:
            names.append(name)
    if len(names) == 1:
        return names[0]
    if len(names) > 1:
        return ", ".join(names)
    pick = m.get("pick") or []
    return pick[0] if pick else ""


def cs_div_map(m):
    d, mp = m.get("division") or "", cs_map_name(m)
    return f"{d} · {mp}" if d and mp else (mp or d)


def pred_pick(pred, m):
    """Favorite side (1 or 2) and integer percent, or None."""
    if not pred or not m:
        return None
    rec = (pred.get("matches") or {}).get(m.get("id"))
    if not rec or rec.get("p1") is None:
        return None
    if m.get("region") not in (pred.get("regions") or []) or m.get("division") not in (pred.get("divisions") or []):
        return None
    try:
        p = float(rec["p1"])
    except (TypeError, ValueError):
        return None
    if not 0 <= p <= 1:
        return None
    fav = 1 if p > 0.5 else (2 if p < 0.5 else 0)
    pct = int(round(100 * ((1 - p) if fav == 2 else p)))
    return fav, pct


def load_sidecar(data_path, name):
    side = os.path.join(os.path.dirname(os.path.abspath(data_path)), name)
    try:
        with open(side, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def na_picks_box(d, data_path):
    """Compact Next/Tonight NA Picks for the no-JS snapshot, if rank.json is beside data.json."""
    pred = (load_sidecar(data_path, "rank.json") or {}).get("pred") or {}
    if not pred or pred.get("paused") or not pred.get("matches"):
        return ""
    teams = load_sidecar(data_path, "teams.json") or {}
    cs = d.get("cs") or {}
    seen, rows = set(), []
    for m in (cs.get("live") or []) + (cs.get("upcoming") or []) + (teams.get("upcoming") or []):
        if not m or m.get("id") in seen or m.get("region") != "NA" or not (m.get("t1") and m.get("t2")):
            continue
        seen.add(m["id"])
        rows.append(m)
    rows.sort(key=lambda m: str(m.get("t") or ""))
    picks = []
    for m in rows:
        pk = pred_pick(pred, m)
        if pk:
            picks.append((m, pk[0], pk[1]))
        if len(picks) >= 5:
            break
    if not picks:
        return ""
    first_t = picks[0][0].get("t")
    try:
        first_d = datetime.fromisoformat(str(first_t).replace("Z", "+00:00")).astimezone(PT).date()
    except (TypeError, ValueError):
        first_d = None
    today = datetime.now(PT).date()
    if first_d == today:
        title, meta = "Tonight's NA Picks", ""
    elif first_d:
        title, meta = "Next NA Picks", first_d.strftime("%a %b %-d")
    else:
        title, meta = "Next NA Picks", ""
    trs = []
    for m, fav, pct in picks:
        t1, t2 = m.get("t1") or {}, m.get("t2") or {}
        fav_t, dog_t = (t2, t1) if fav == 2 else (t1, t2)
        href = f"match/cs2/{m.get('id')}/" if re.match(r"^[0-9a-z-]+$", str(m.get("id") or ""), re.I) else ""
        when = pt(m.get("t"), "%H:%M") if m.get("t") else "TBD"
        try:
            md = datetime.fromisoformat(str(m.get("t")).replace("Z", "+00:00")).astimezone(PT).date()
            if first_d and md != first_d:
                when = md.strftime("%a ") + when
        except (TypeError, ValueError):
            pass
        cell = (lambda u, text: f'<a href="{e(u)}">{e(text)}</a>' if u else e(text))
        div = m.get("division") or ""
        score = (f'<a class="wp-chip" href="{e(href)}">{e(str(pct) + "%")}</a>' if href else e(str(pct) + "%"))
        trs.append(
            "<tr>"
            + f'<td class="dim">{cell(href, when)}' + (f'<div class="res-divmap">{e(div)}</div>' if div else "") + "</td>"
            + f'<td class="n tm fav">{cell(href, fav_t.get("name"))}</td>'
            + f'<td class="score">{score}</td>'
            + f'<td class="tm">{cell(href, dog_t.get("name"))}</td>'
            + f'<td class="hide-sm dim">{e(div)}</td></tr>'
        )
    inner = (
        '<div class="rankbox"><table class="tbl res compact na-picks-tbl"><thead><tr>'
        '<th class="first">Time</th><th class="n">Favorite</th><th class="c">Win</th><th>Opponent</th><th class="hide-sm">Division</th>'
        "</tr></thead><tbody>" + "".join(trs) + "</tbody></table></div>"
        '<div class="note">Experimental estimate based on season results.</div>'
    )
    return std(title, meta, inner, "na-picks")


def hb_div(d):
    return {"Intermediate": "Int", "Advanced": "Adv"}.get(d or "", d or "")


def path(u, text, cls=""):
    """In-site path (no leading slash, no hash); these pages are pre-built and work without JS."""
    u = str(u or "").lstrip("/")
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_./%-]*$", u):
        return e(text)
    return f'<a href="{e(u)}"' + (f' class="{cls}"' if cls else "") + f">{e(text)}</a>"


def top20_path(div_key):
    """Static Top 20 path; NA Advanced is the default at cs2/top20/ (same rule as pages.py)."""
    if div_key == "NA Advanced":
        return "cs2/top20/"
    slug = re.sub(r"[^a-z0-9]+", "-", str(div_key or "").replace(" ", "-").lower()).strip("-")
    return f"cs2/top20/{slug}/" if slug else "cs2/top20/"


def val_event_path(v, d):
    """Tracked Valorant event page if one was built; otherwise the events listing at valorant/."""
    listing = "valorant/"
    mid = re.search(r"/event/(\d+)/", str((v or {}).get("url") or ""), re.I)
    if not mid:
        return listing
    ev_id = mid.group(1)
    for ev in ((d.get("valorant") or {}).get("events") or []):
        km = re.search(r"/event/(\d+)/([a-z0-9-]+)", str(ev.get("url") or ""), re.I)
        if km and km.group(1) == ev_id:
            return f"valorant/event-{ev_id}-{km.group(2).lower()[:60]}/"
    return listing


def short_ev(t):
    t = str(t or "")
    t = re.sub(r"^Challengers 20\d\d: ", "VCL ", t)
    t = re.sub(r"^VCL \d\d: ", "VCL ", t)
    t = re.sub(r"^Game Changers 20\d\d: ", "GC ", t)
    return t


def day_label(iso, today):
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(PT).date()
    except (TypeError, ValueError):
        return ""
    if d == today:
        return "Today"
    if d == today - timedelta(days=1):
        return "Yesterday"
    return d.strftime("%a, %b %-d")


def ago(iso, now):
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return ""
    a = max(0, int(round((now - t).total_seconds() / 60)))
    if a < 60:
        return f"{max(1, a)}m ago"
    if a < 1440:
        return f"{a // 60}h ago"
    if a < 14 * 1440:
        return f"{a // 1440}d ago"
    return pt(iso, "%b %-d")


def arrow_html(t):
    if not t.get("prev"):
        return '<span class="arw new" title="newly ranked this week">new</span>'
    d = (t.get("prev") or 0) - (t.get("rank") or 0)
    if d > 0:
        return f'<span class="arw up" title="up {d} since last week">&#9650;{d}</span>'
    if d < 0:
        return f'<span class="arw dn" title="down {-d} since last week">&#9660;{-d}</span>'
    return '<span class="arw eq" title="no change">&ndash;</span>'


def hb_box(sid, title, meta, inner):
    return (f'<section class="hb-box{" newsbox" if sid=="hb-news" else ""}" id="{sid}"><div class="hb-h"><h2>{title}</h2>'
            + (f'<span class="hb-meta">{meta}</span>' if meta else "") + f"</div>{inner}</section>")


def hb_tabs(labels):
    bits = []
    for i, lab in enumerate(labels):
        on = " on" if i == 0 else ""
        sel = "true" if i == 0 else "false"
        bits.append(f'<span class="hb-tab{on}" aria-selected="{sel}">{e(lab)}</span>')
    return '<div class="hb-tabs" role="tablist">' + "".join(bits) + "</div>"


def hb_panes(panes):
    return "".join(f'<div class="hb-pane"{"" if i == 0 else " hidden"} data-i="{i}">{h}</div>'
                   for i, h in enumerate(panes))


def empty_picks(d):
    cs = d.get("cs") or {}
    last = ""
    for m in cs.get("matches") or []:
        if m.get("region") == "NA" and m.get("t") and str(m["t"]) > last:
            last = m["t"]
    last_s = pt(last, "%a, %b %-d") if last else ""
    end = pt((cs.get("season") or {}).get("end"), "%b %-d")
    p = "Picks show up here as soon as the next NA round is posted."
    if last_s:
        p += f" The last NA matches were played <b>{e(last_s)}</b>."
    if end:
        p += f" The regular season runs through <b>{e(end)}</b>."
    return (
        '<div class="std" id="dz-picks"><div class="std-header"><h2>This Week&rsquo;s NA Picks</h2>'
        f'<span class="meta">{path("predictions/", "all predictions »")}</span></div>'
        '<div class="dz-empty"><div class="dz-empty-ic" aria-hidden="true"></div><div>'
        '<div class="dz-empty-t">No NA matches scheduled this week</div>'
        f"<p>{p}</p>"
        f'<p class="dz-empty-a">{path("cs2/results/", "Latest NA results »")} '
        f'{path("cs2/na-main/", "NA standings »")}</p></div></div></div>'
    )


def cs_row(m, st):
    t1, t2 = m.get("t1") or {}, m.get("t2") or {}
    w = m.get("winner")
    w1, w2 = st == "done" and w == 1, st == "done" and w == 2
    href = f"match/cs2/{m.get('id')}/" if re.match(r"^[0-9a-z-]+$", str(m.get("id") or ""), re.I) else ""
    if st == "live":
        mid = '<span class="live-b">LIVE</span>'
    elif st == "up":
        mid = f'<span class="hb-vs">{e(pt(m.get("t"), "%H:%M") or "vs")}</span>'
    else:
        mid = (f'<b class="{"w" if w1 else "l"}">{e(m.get("s1"))}</b><span class="hb-c">:</span>'
               f'<b class="{"w" if w2 else "l"}">{e(m.get("s2"))}</b>')
    inner = (
        f'<span class="hb-tm hb-a{" w" if w1 else ""}">{e(t1.get("name") or "TBD")}</span>'
        f'<span class="hb-sc">{mid}</span>'
        f'<span class="hb-tm hb-b{" w" if w2 else ""}">{e(t2.get("name") or "TBD")}</span>'
        f'<span class="hb-dv">{e(hb_div(m.get("division")))}</span>'
    )
    return (f'<a class="hb-row" href="{e(href)}">{inner}</a>' if href else f'<div class="hb-row">{inner}</div>')


def results_cs(cs, today):
    def m_date(m):
        try:
            return datetime.fromisoformat(str(m.get("t")).replace("Z", "+00:00")).astimezone(PT).date()
        except (TypeError, ValueError):
            return None

    def is_na(m):
        return (m.get("region") or "") == "NA"

    live = [m for m in (cs.get("live") or []) if is_na(m) and m_date(m) == today]
    upcoming = [m for m in (cs.get("upcoming") or []) if is_na(m) and m_date(m) == today]
    finished = sorted([m for m in (cs.get("matches") or []) if m.get("t") and is_na(m)],
                      key=lambda m: m["t"], reverse=True)[:10]
    html, last = "", ""
    if live or upcoming:
        html += '<div class="hb-day">Today</div>'
        for m in live[:6]:
            html += cs_row(m, "live")
        for m in upcoming[: max(0, 6 - len(live))]:
            html += cs_row(m, "up")
    for m in finished:
        lab = day_label(m.get("t"), today)
        if lab != last:
            html += f'<div class="hb-day">{e(lab)}</div>'
            last = lab
        html += cs_row(m, "done")
    if not html:
        html = '<div class="empty">No NA matches tracked yet.</div>'
    html += f'<div class="hb-more">{path("cs2/results/", "All NA results »")} {path("cs2/today/", "Matches today »")}</div>'
    today_n = len(live) + len(upcoming) + sum(1 for m in (cs.get("matches") or []) if is_na(m) and m_date(m) == today)
    return html, today_n


def results_val(val, today):
    rows = sorted((val.get("results") or []), key=lambda m: str(m.get("ts") or ""), reverse=True)[:10]
    html, last = "", ""
    for m in rows:
        lab = day_label(m.get("ts"), today) if m.get("ts") else ""
        if lab != last:
            html += f'<div class="hb-day">{e(lab)}</div>'
            last = lab
        w1, w2 = m.get("winner") == 0, m.get("winner") == 1
        mid = (f'<b class="{"w" if w1 else "l"}">{e(m.get("score1"))}</b><span class="hb-c">:</span>'
               f'<b class="{"w" if w2 else "l"}">{e(m.get("score2"))}</b>')
        ev = short_ev(m.get("event") or "")
        evs = re.sub(r"^.*?(Finals?|Qualifier|Stage \d|Split \d).*$", r"\1", ev, flags=re.I)[:14] if ev else ""
        inner = (
            f'<span class="hb-tm hb-a{" w" if w1 else ""}">{e(m.get("team1"))}</span>'
            f'<span class="hb-sc">{mid}</span>'
            f'<span class="hb-tm hb-b{" w" if w2 else ""}">{e(m.get("team2"))}</span>'
            f'<span class="hb-dv hb-ev" title="{e(m.get("event") or "")}">{e(evs)}</span>'
        )
        u = safe_url(m.get("url"))
        mid_id = re.search(r"vlr\.gg/(\d+)", str(m.get("url") or ""))
        href = f"match/val/{mid_id.group(1)}/" if mid_id else ""
        if href:
            html += f'<a class="hb-row" href="{e(href)}">{inner}</a>'
        elif u:
            html += f'<a class="hb-row" href="{e(u)}" target="_blank" rel="noopener">{inner}</a>'
        else:
            html += f'<div class="hb-row">{inner}</div>'
    if not html:
        html = '<div class="empty">No Valorant results yet.</div>'
    html += f'<div class="hb-more">{path("valorant/results/", "All Valorant results »")}</div>'
    return html


def news_box(d, now):
    items = sorted(((d.get("news") or {}).get("items") or []), key=lambda n: n.get("date") or "", reverse=True)
    pick, seen = [], set()
    for n in items:
        if not n.get("title") or not n.get("url"):
            continue
        k = n["title"].lower()[:40]
        if k in seen:
            continue
        seen.add(k)
        pick.append(n)
        if len(pick) >= 9:
            break
    if not pick:
        return ""
    tags = {"CS": "CS2", "VAL": "Valorant", "ESPORTS": "Esports"}

    def row_html(n, lead=False):
        t = str(n.get("tag") or "ESPORTS").upper()
        chip = tags.get(t, t)
        when = ago(n.get("date"), now) if n.get("date") else ""
        src = n.get("source") or ""
        meta = (f'<span class="hb-chip hb-{e(t.lower())}">{e(chip)}</span>{e(src)}'
                + (f" · {e(when)}" if when else ""))
        body = f'<span class="hb-nt">{e(n["title"])}</span><span class="hb-nm">{meta}</span>'
        u = safe_url(n.get("url"))
        cls = "hb-n lead" if lead else "hb-n"
        if u:
            return f'<a class="{cls}" href="{e(u)}" target="_blank" rel="noopener">{body}</a>'
        return f'<div class="{cls}">{body}</div>'

    inner = row_html(pick[0], True) + '<div class="hb-nl">' + "".join(row_html(n) for n in pick[1:]) + "</div>"
    return hb_box("hb-news", "Top stories", path("news/", "all news »"), inner)


def rank_box(d, data_path):
    rk = (load_sidecar(data_path, "rank.json") or {}) if data_path else {}
    teams = [t for t in (rk.get("teams") or []) if t.get("region") == "NA"]
    teams.sort(key=lambda t: t.get("rank_region") or 99)
    teams = teams[:10]
    if teams:
        esb = '<table class="hb-tbl"><tbody>' + "".join(
            "<tr>"
            f'<td class="hb-rk">{e(t.get("rank_region"))}</td>'
            f'<td class="hb-mv">{arrow_html(t)}</td>'
            f'<td class="hb-nm2">{path("team/cs2/" + t["id"] + "/", t.get("name")) if t.get("id") else e(t.get("name"))}'
            f'<small>{e(hb_div(t.get("division")))}</small></td>'
            f'<td class="hb-pt">{int(round(float(t.get("pts") or 0)))}</td></tr>'
            for t in teams
        ) + f'</tbody></table><div class="hb-more">{path("cs2/ranking/", "Full NA ranking »")}</div>'
        labels, panes = ["ESB Top 10"], [esb]
    else:
        labels, panes = [], []
    for dv in na_first((d.get("cs") or {}).get("divisions") or []):
        if dv.get("region") != "NA" or not dv.get("teams"):
            continue
        lab = hb_div(dv.get("division")) or dv.get("division")
        slug = f"cs2/{(dv.get('region') or 'na').lower()}-{(dv.get('division') or '').lower()}/"
        rows = "".join(
            "<tr>"
            f'<td class="hb-rk">{e(t.get("rank"))}</td>'
            f'<td class="hb-nm2">{path("team/cs2/" + t["id"] + "/", t.get("name")) if t.get("id") else e(t.get("name"))}</td>'
            f'<td class="hb-wl">{e(t.get("w"))}-{e(t.get("l"))}</td>'
            f'<td class="hb-pt">{e(t.get("pts"))} pts</td></tr>'
            for t in (dv.get("teams") or [])[:5]
        )
        labels.append(lab)
        panes.append(f'<table class="hb-tbl"><tbody>{rows}</tbody></table>'
                     f'<div class="hb-more">{path(slug, "Full " + (dv.get("division") or "") + " standings »")}</div>')
    if not panes:
        return ""
    season = (d.get("cs") or {}).get("season") or {}
    meta = f'season {e(season.get("number"))}' if season.get("number") else ""
    return hb_box("hb-rank", "NA Team Ranking", meta, hb_tabs(labels) + hb_panes(panes))


def players_box(d, data_path):
    rk = (load_sidecar(data_path, "rank.json") or {}) if data_path else {}
    labels, panes = [], []
    for key, lab in (("NA Advanced", "Adv"),
                     ("NA Main", "Main"),
                     ("NA Intermediate", "Int")):
        lst = ((rk.get("top20") or {}).get(key) or [])[:5]
        if not lst:
            continue
        rows = "".join(
            "<tr>"
            f'<td class="hb-rk">{i}</td>'
            f'<td class="hb-nm2">{path("player/cs2/" + t.get("nick") + "/", t.get("nick"))}'
            + (f'<small>{e(t.get("team"))}</small>' if t.get("team") else "")
            + f'</td><td class="hb-pt">{float(t.get("rating") or 0):.2f}</td></tr>'
            for i, t in enumerate(lst, 1)
        )
        labels.append(lab)
        panes.append(f'<table class="hb-tbl"><tbody>{rows}</tbody></table>'
                     f'<div class="hb-more">{path(top20_path(key), "Top 20 »")}</div>')
    vp = ((d.get("valorant") or {}).get("top_players") or [])[:5]
    if vp:
        rows = "".join(
            "<tr>"
            f'<td class="hb-rk">{i}</td>'
            f'<td class="hb-nm2">{path("player/val/" + (p.get("name") or "") + "/", p.get("name"))}'
            + (f'<small>{e(p.get("team_name"))}</small>' if p.get("team_name") else "")
            + f'</td><td class="hb-pt">{float(p.get("rating") or 0):.2f}</td></tr>'
            for i, p in enumerate(vp, 1)
        )
        labels.append("Valorant")
        panes.append(f'<table class="hb-tbl"><tbody>{rows}</tbody></table>'
                     f'<div class="hb-more">{path("valorant/players/", "All Valorant players »")}</div>')
    if not panes:
        return ""
    return hb_box("hb-players", "Top Players", "by rating", hb_tabs(labels) + hb_panes(panes))


def events_box(d, now):
    s = (d.get("cs") or {}).get("season") or {}
    html = ""
    if s.get("end"):
        try:
            end = datetime.fromisoformat(str(s["end"]).replace("Z", "+00:00"))
            start = datetime.fromisoformat(str(s.get("start") or "").replace("Z", "+00:00")) if s.get("start") else None
        except (TypeError, ValueError):
            end, start = None, None
        if end:
            secs = (end - now).total_seconds()
            if secs <= 0:
                left_s = "finished"
            else:
                left = int(secs // 86400) + (1 if secs % 86400 else 0)
                left_s = f"{left} day{'s' if left != 1 else ''} left"
            if start and end > start:
                pct = max(0, min(100, round((now - start).total_seconds() / (end - start).total_seconds() * 100)))
            else:
                pct = 0
            teams = s.get("team_count")
            team_s = f" · {int(teams):,} teams" if teams else ""
            html += (
                f'<div class="hb-ev"><div class="hb-ev-t"><b>CS2 {e(s.get("name") or "Season")}</b>'
                f'<span>{e(left_s)}</span></div><div class="hb-bar" aria-hidden="true"><i style="width:{pct}%"></i></div>'
                f'<div class="hb-ev-s">{e(pt(s.get("start"), "%b %-d"))} – {e(pt(s.get("end"), "%b %-d"))}{team_s}</div></div>'
            )
    evs = [v for v in ((d.get("valorant") or {}).get("event_list") or [])
           if v.get("status") in ("ongoing", "upcoming")][:4]
    for v in evs:
        chip = "Ongoing" if v.get("status") == "ongoing" else "Upcoming"
        cls = "live" if v.get("status") == "ongoing" else "soon"
        href = val_event_path(v, d)
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_./%-]*$", href):
            href = "valorant/"
        html += (
            f'<a class="hb-ev" href="{e(href)}"><div class="hb-ev-t"><b>{e(short_ev(v.get("title")))}</b>'
            f'<span class="hb-chip hb-{cls}">{chip}</span></div>'
            f'<div class="hb-ev-s">{e(v.get("circuit") or "")} · {e(v.get("dates") or "")}</div></a>'
        )
    if not html:
        return ""
    return hb_box("hb-events", "Season &amp; Events", path("valorant/", "all events »"), html)


def path_card(game, name, sub, teaser, href, btns):
    b = "".join(f'<a class="gbtn" href="{e(u)}">{e(t)}</a>' for t, u in btns)
    return (f'<section class="gcard g-{game}" aria-label="{e(name)}">'
            f'<a class="gc-head" href="{e(href)}"><span class="gc-name">{e(name)}</span>'
            f'<span class="gc-sub">{e(sub)} »</span></a>'
            f'<div class="gc-teaser">{teaser or "<span class=dim>No data yet.</span>"}</div>'
            f'<div class="gc-btns">{b}</div></section>')


def render(d, data_path=""):
    """v5.22 home board snapshot: results, stories, ranking, players, events, two game cards (NA first)."""
    cs, val = d.get("cs") or {}, d.get("valorant") or {}
    upd = pt(d.get("fetched_at"))
    now = datetime.now(PT)
    today = now.date()
    intro = std("Esports Scoreboard", "updated " + e(upd),
                '<div class="infobox hub-intro">Amateur &amp; semi-pro esports: ESEA League CS2, Valorant Challengers and Game Changers. '
                "This is a static snapshot; with JavaScript enabled you get every division, team and player page, match scoreboards and search. All times Pacific.</div>")
    divs = [dv for dv in na_first(cs.get("divisions")) if dv.get("teams")]
    d0 = divs[0] if divs else None
    cs_t = " · ".join(x for x in [
        e(cs.get("season", {}).get("name")) if cs.get("season") else "",
        (f'{e(d0.get("region"))} {e(d0.get("division"))} leader <b>{e(d0["teams"][0].get("name"))}</b>' if d0 else "")] if x)
    evs = val.get("events") or val.get("event_list") or []
    tp = (val.get("top_players") or [None])[0]
    val_t = " · ".join(x for x in [
        f"{len(evs)} events tracked" if evs else "",
        (f'top player <b>{e(tp.get("name"))}</b> ({float(tp.get("rating") or 0):.2f})' if tp else "")] if x)
    cards = ('<div class="gcards hb-cards">'
             + path_card("cs2", "Counter-Strike 2", "ESEA League", cs_t, "cs2/",
                         [("Standings", "cs2/"), ("Results", "cs2/results/"),
                          ("Top Players", "cs2/players/"), ("Matches Today", "cs2/today/")])
             + path_card("valorant", "Valorant", "Challengers / Game Changers", val_t, "valorant/",
                         [("Events", "valorant/"), ("Results", "valorant/results/"),
                          ("Top Players", "valorant/players/")])
             + "</div>")
    picks = na_picks_box(d, data_path) if data_path else ""
    if not picks:
        picks = empty_picks(d)
    cs_pane, today_n = results_cs(cs, today)
    val_pane = results_val(val, today)
    res_meta = (f"{today_n} NA match{'es' if today_n != 1 else ''} today" if today_n else "latest first")
    results = hb_box("hb-results", "Results", res_meta,
                     hb_tabs(["CS2 · NA", "Valorant"]) + hb_panes([cs_pane, val_pane]))
    main = f'<div class="hb-main">{picks}{results}{news_box(d, now)}{cards}</div>'
    rail = f'<div class="hb-rail">{rank_box(d, data_path)}{players_box(d, data_path)}{events_box(d, now)}</div>'
    parts = [intro, f'<div class="hb">{main}{rail}</div>']

    news = sorted((d.get("news") or {}).get("items") or [], key=lambda n: n.get("date") or "", reverse=True)
    side = "".join(f'<li>{ext(n.get("url"), n.get("title"))}<span class="cnt">{e(pt(n.get("date"), "%b %-d"))}</span></li>' for n in news[:8])

    def m_date(m):
        try:
            return datetime.fromisoformat(str(m.get("t")).replace("Z", "+00:00")).astimezone(PT).date()
        except (TypeError, ValueError):
            return None
    finished_all = sorted([m for m in (cs.get("matches") or []) if m.get("t") and m.get("region") == "NA"],
                          key=lambda m: m["t"], reverse=True)
    chosen = finished_all[:5]
    side_na_items = []
    for m in chosen:
        t1, t2 = m.get("t1") or {}, m.get("t2") or {}
        score = f'{m.get("s1")}:{m.get("s2")}'
        when = pt(m.get("t"), "%-I:%M %p") if m.get("t") else ""
        href = f"match/cs2/{m.get('id')}/" if re.match(r"^[0-9a-z-]+$", str(m.get("id") or ""), re.I) else ""
        sc = path(href, score) if href else e(score)
        t1h = path("team/cs2/" + t1["id"] + "/", t1.get("name")) if t1.get("id") else e(t1.get("name"))
        t2h = path("team/cs2/" + t2["id"] + "/", t2.get("name")) if t2.get("id") else e(t2.get("name"))
        side_na_items.append(
            f'<li class="na-side-item"><span class="na-sides">{t1h} <b class="na-sc">{sc}</b> {t2h}</span>'
            f'<span class="cnt">{e((when + " " if when else "") + cs_div_map(m))}</span></li>'
        )
    side_na = "".join(side_na_items) or '<li class="note">No NA matches yet today.</li>'
    leaders = [f'{dv.get("region")} {dv.get("division")}: {dv["teams"][0].get("name")}' for dv in divs if dv.get("division") == "Advanced"][:3]
    desc = ("Esports Scoreboard - ESEA League CS2 standings and results" + (f" (leaders {', '.join(leaders)})" if leaders else "")
            + ", Valorant tier-2 results and esports news." + (f" Updated {upd}." if upd else ""))
    return "".join(parts), side, side_na, upd, desc



class _Check(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.stack, self.bad = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.bad.append(tag)
        else:
            self.stack.pop()


def well_formed(fragment):
    p = _Check()
    p.feed(fragment)
    p.close()
    return not p.bad and not p.stack


def inject(page, data, data_path=""):
    view, side, side_na, upd, desc = render(data, data_path)
    if not (well_formed(view) and well_formed(side) and well_formed(side_na)):
        raise ValueError("rendered snapshot is not well-formed HTML")
    _e = view.find("</h1>")   # audit2 A7: one h1 in the no-JS front page too (later box titles become h2, same look)
    if _e >= 0:
        view = view[:_e + 5] + re.sub(r"<(/?)h1\b", r"<\1h2", view[_e + 5:])
    reps = [('<div id="view" aria-live="polite"></div>', f'<div id="view" aria-live="polite" {MARK}>{view}</div>'),
            ('<ul class="side-menu counts" id="side-news"></ul>', f'<ul class="side-menu counts" id="side-news">{side}</ul>'),
            ('<ul class="side-menu counts" id="side-na-list"></ul>', f'<ul class="side-menu counts" id="side-na-list">{side_na}</ul>'),
            ('<div class="sb-upd" id="hdr-upd">data: loading&hellip;</div>', f'<div class="sb-upd" id="hdr-upd">updated {e(upd)}</div>')]
    for a, b in reps:
        if page.count(a) != 1:
            raise ValueError(f"insertion point not found exactly once: {a[:40]}")
        page = page.replace(a, b)
    for attr in ('name="description"', 'property="og:description"', 'name="twitter:description"'):
        pat = re.compile(r'(<meta ' + re.escape(attr) + r' content=")[^"]*(">)')
        if pat.search(page):
            page = pat.sub(lambda m: m.group(1) + e(desc) + m.group(2), page, count=1)
        else:
            page = page.replace('<meta name="twitter:card"', f'<meta {attr} content="{e(desc)}">\n<meta name="twitter:card"', 1)
    return page


def check_page(page):
    """Problems with a pre-rendered page ([] = fine or not pre-rendered)."""
    if MARK not in page:
        return []
    probs = []
    if page.count(MARK) != 1:
        probs.append("data-prerender marker not exactly once")
    m = re.search(r'<div id="view" aria-live="polite" ' + re.escape(MARK) + r'>(.*?)</div>\s*</main>', page, re.S)
    if not m:
        probs.append("prerendered #view not found")
    else:
        if not well_formed(m.group(1)):
            probs.append("prerendered #view is not well-formed")
        v = m.group(1)
        if 'class="hb"' not in v or 'id="hb-results"' not in v or v.count('class="gcard ') != 2:
            probs.append("prerendered #view is missing the home board (results + 2 game cards expected)")
        if re.search(r'href="#', m.group(1)):
            probs.append("prerendered #view contains #route links (need JavaScript)")
    return probs


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    index_path, data_path = argv
    with open(data_path, encoding="utf-8") as fh:
        data = json.load(fh)
    with open(index_path, encoding="utf-8") as fh:
        page = fh.read()
    if MARK in page:
        print("[prerender] already pre-rendered; nothing to do")
        return 0
    page = inject(page, data, data_path)
    probs = check_page(page)
    if probs:
        print("[prerender] FAILED: " + "; ".join(probs))
        return 1
    tmp = index_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(page)
    os.replace(tmp, index_path)
    print(f"[prerender] {index_path}: {len(page.encode('utf-8')):,} bytes (snapshot of data fetched {data.get('fetched_at')})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
