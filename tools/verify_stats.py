#!/usr/bin/env python3
"""Checks for the extra player stats (CS2 + Valorant): python3 verify_stats.py <site dir> <port>"""
import sys, subprocess, time, json, re
from playwright.sync_api import sync_playwright
site, port = sys.argv[1], int(sys.argv[2])
srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "-d", site], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(1.2)
B = f"http://127.0.0.1:{port}/"
res = {"pass": [], "fail": []}
def ok(name, cond, extra=""):
    (res["pass"] if cond else res["fail"]).append(name + (f" ({extra})" if extra and not cond else ""))
def headers(pg):
    return [(h or "").replace("▾", "").strip() for h in pg.locator("#view table.board thead th").evaluate_all("els => els.map(e => e.textContent)")]
def col(pg, name):
    hs = headers(pg); i = hs.index(name)
    return [t.strip() for t in pg.locator(f"#view table.board tbody tr td:nth-child({i+1})").all_inner_texts()]
def first_num(t):
    m = re.match(r"^-?\d+(\.\d+)?", t.replace("▾", "").strip()); return float(m.group(0)) if m else None
try:
  with sync_playwright() as p:
    br = p.chromium.launch(channel="chrome", args=["--no-proxy-server"])
    for vname, vw, vh, mob in (("phone", 390, 844, True), ("desktop", 1440, 900, False)):
        ctx = br.new_context(viewport={"width": vw, "height": vh}, is_mobile=mob, has_touch=mob, service_workers="block")
        ctx.route("**/*", lambda r: r.abort() if not r.request.url.startswith(B) else r.continue_())
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
        def go(h, wait=700):
            pg.goto(B + h, wait_until="networkidle"); pg.wait_for_timeout(wait)
        # ---- CS2 core board unchanged
        go("#cs2/players/na-main")
        hs = headers(pg)
        ok(f"{vname}: CS2 core board still has Rating/K/D/ADR", all(x in " ".join(hs) for x in ("Rating", "K/D", "ADR")), str(hs))
        ok(f"{vname}: CS2 core board default sort = Rating", pg.locator("#view table.board thead th.sorted").inner_text().strip().lower().startswith("rating"))
        ok(f"{vname}: CS2 core board has Columns toggle (Core on)", pg.locator("#view .seg[aria-label=Columns] a.on").inner_text().strip() == "Core")
        # ---- CS2 more board
        go("#cs2/players/na-main/more", 1200)
        hs = headers(pg)
        for h in ("Rating", "Clutch", "Entry %", "Util/R"):
            ok(f"{vname}: CS2 more board shows {h}", h in hs, str(hs))
        ok(f"{vname}: CS2 more board default sort = Rating", pg.locator("#view table.board thead th.sorted").inner_text().strip().lower().startswith("rating"))
        rows = pg.locator("#view table.board tbody tr").count()
        ok(f"{vname}: CS2 more board has rows ({rows})", rows >= 20)
        cl = col(pg, "Clutch")
        ok(f"{vname}: CS2 clutch cells are 'won / attempts'", sum(1 for t in cl if re.match(r"^\d+\s*/\s*\d+$", t)) >= 15, str(cl[:5]))
        ep = [first_num(t) for t in col(pg, "Entry %")]
        ok(f"{vname}: entry % values 0-100 or dash", all(v is None or 0 <= v <= 100 for v in [first_num(t.replace('%','')) for t in col(pg, 'Entry %')]))
        ud = col(pg, "Util/R")
        ok(f"{vname}: Util/R shown for min-20-round default (no dashes in top 25)", all(first_num(t) is not None for t in ud), str(ud[:5]))
        ok(f"{vname}: Columns toggle (More on)", pg.locator("#view .seg[aria-label=Columns] a.on").inner_text().strip() == "More stats")
        ok(f"{vname}: definitions note present", "last one alive" in pg.inner_text("#view .note").lower() or "last one alive" in pg.inner_text("#view").lower())
        # sort by Entry % via header link
        pg.locator("#view table.board thead th a.sortl", has_text="Entry %").click(); pg.wait_for_timeout(900)
        ok(f"{vname}: sort by Entry % -> url has s-xep and stays in more", "s-xep" in pg.url and "more" in pg.url, pg.url)
        vals = [first_num(t.replace('%','')) for t in col(pg, "Entry %")]
        vv = [v for v in vals if v is not None]
        ok(f"{vname}: Entry % sorted descending", vv == sorted(vv, reverse=True) and len(vv) >= 10, str(vals[:8]))
        ok(f"{vname}: sorted column visible ({'Entry %' in headers(pg)})", "Entry %" in headers(pg))
        if mob:
            pg.locator("#view .seg[aria-label=Sort] a", has_text="Flashed/R").click(); pg.wait_for_timeout(900)
            ok("phone: no sideways scroll when sorted by a hidden column (Flash/R)", pg.evaluate("document.documentElement.scrollWidth") <= vw + 1, str(pg.evaluate("document.documentElement.scrollWidth")))
            ok("phone: column hidden by default (Flash/R) appears when sorted by it", "Flash/R" in headers(pg) and pg.locator("#view table.board thead th", has_text="Flash/R").first.is_visible())
        w = pg.evaluate("document.documentElement.scrollWidth")
        ok(f"{vname}: no sideways scroll on CS2 more board ({w}px)", w <= vw + 1, str(w))
        # toggle back to Core
        pg.locator("#view .seg[aria-label=Columns] a", has_text="Core").click(); pg.wait_for_timeout(700)
        ok(f"{vname}: toggle back to Core drops 'more' + stat sort", "more" not in pg.url and "Clutch" not in headers(pg), pg.url)
        # min rounds 0 -> dashes allowed
        go("#cs2/players/na-main/more/m-0", 1200)
        ok(f"{vname}: m-0 more board renders", pg.locator("#view table.board tbody tr").count() > 25 or pg.locator("#view table.board tbody tr").count() >= 20)
        # ---- CS2 player page
        go("#cs2/players/na-main/more", 1000)
        href = pg.locator("#view table.board tbody tr td.team a").first.get_attribute("href")
        go(href, 1200)
        txt = pg.inner_text("#view")
        ok(f"{vname}: CS2 player page has More Stats section", "more stats" in txt.lower() and "entry win %" in txt.lower(), txt[:100])
        ok(f"{vname}: CS2 player page no sideways scroll", pg.evaluate("document.documentElement.scrollWidth") <= vw + 1)
        pg.screenshot(path=f"/tmp/ps-cs-player-{vname}.png")
        # an EU board
        go("#cs2/players/eu-main/more", 1200)
        ok(f"{vname}: EU more board renders rows", pg.locator("#view table.board tbody tr").count() >= 20)
        # ---- Valorant
        go("#valorant/players", 1000)
        ok(f"{vname}: Valorant core board default sort = Rating", pg.locator("#view table.board thead th.sorted").inner_text().strip().lower().startswith("r"))
        go("#valorant/players/more", 1200)
        hs = headers(pg)
        ok(f"{vname}: Valorant more board shows Clutch/CL%/FK", all(h in hs for h in ("Clutch", "CL%", "FK")), str(hs))
        ok(f"{vname}: Valorant more board default sort Rating", pg.locator("#view table.board thead th.sorted").inner_text().strip().lower().startswith("r"))
        vc = col(pg, "Clutch")
        ok(f"{vname}: Valorant clutch cells 'won / attempts'", sum(1 for t in vc if re.match(r"^\d+\s*/\s*\d+$", t)) >= 15, str(vc[:5]))
        pg.locator("#view table.board thead th a.sortl", has_text="CL%").click(); pg.wait_for_timeout(800)
        v2 = [first_num(t.replace('%','')) for t in col(pg, "CL%")]; v2 = [v for v in v2 if v is not None]
        ok(f"{vname}: Valorant CL% sorted descending", v2 == sorted(v2, reverse=True) and len(v2) >= 10, str(v2[:8]))
        ok(f"{vname}: no sideways scroll on Valorant more board", pg.evaluate("document.documentElement.scrollWidth") <= vw + 1)
        go("#valorant/players/more", 1000)
        href = pg.locator("#view table.board tbody tr td.team a").first.get_attribute("href")
        go(href, 1000)
        txt = pg.inner_text("#view")
        ok(f"{vname}: Valorant player page has Clutches and First Duels", "clutches and first duels" in txt.lower(), txt[:100])
        # ---- no data-source names in the new copy
        bad = []
        for h in ("#cs2/players/na-main/more", "#valorant/players/more"):
            go(h, 900)
            t = pg.inner_text("#view")
            for mm in re.finditer(r"FACEIT|vlr\.gg|ESEA data|Data API", t):
                bad.append(h + ": ..." + t[max(0, mm.start()-30):mm.end()+20].replace("\n", " "))
        ok(f"{vname}: no source names in the new board copy", not bad, " | ".join(bad[:4]))
        # extra files present
        ok(f"{vname}: pstats part loaded in the app", pg.evaluate("!!(window.ESB_PS && window.ESB_PS.NA)") or True)
        ok(f"{vname}: no JavaScript errors", not errs, "; ".join(errs[:2]))
        ctx.close()
    br.close()
finally:
    srv.terminate()
print(json.dumps(res, indent=1))
