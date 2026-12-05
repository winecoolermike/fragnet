"""Draw the Esports Scoreboard wordmark (designs/sb/*.svg) as plain vector paths.

Letters are outlined from Inter ExtraBold (SIL Open Font License, already self-hosted in designs/fonts),
so the logo needs no web font and looks the same everywhere. Run once when the logo changes:
    python designs/sb/make_wordmark.py      (needs fonttools + brotli for the .woff2)
"""
import os
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, "..", "fonts", "inter-latin-800-normal.woff2")
INK, CYAN, GOLD, GREEN, NAVY, EDGE = "#EAF2FF", "#46D9F0", "#F2C14E", "#4FDB9A", "#0E1A2F", "#24406A"
SKEW = 0.2   # forward lean, like a scoreboard font


def text_path(font, text, size, x0, base, track=0.0):
    gs, cmap, upm = font.getGlyphSet(), font.getBestCmap(), font["head"].unitsPerEm
    hmtx, s = font["hmtx"], size / upm
    pen = SVGPathPen(gs)
    x = x0
    for ch in text:
        g = cmap[ord(ch)]
        # font units -> px, flip y, lean forward
        t = TransformPen(pen, (s, 0, s * SKEW, -s, x, base))
        gs[g].draw(t)
        x += hmtx[g][0] * s + track
    return pen.getCommands(), x - track


def mark(x, y, h):
    """scoreboard tile: two split-flap score panels, a neon colon, gold baseline tick."""
    w = h
    r = h * 0.24
    p = h * 0.2
    pw, ph = (w - 2 * p) * 0.36, h - 2 * p - h * 0.1
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r:.1f}" fill="{NAVY}" stroke="{EDGE}" stroke-width="{h*0.04:.2f}"/>'
            f'<rect x="{x+p:.1f}" y="{y+p:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="{h*0.06:.1f}" fill="{INK}"/>'
            f'<rect x="{x+w-p-pw:.1f}" y="{y+p:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="{h*0.06:.1f}" fill="{CYAN}"/>'
            f'<circle cx="{x+w/2:.1f}" cy="{y+p+ph*0.3:.1f}" r="{h*0.055:.2f}" fill="{CYAN}"/>'
            f'<circle cx="{x+w/2:.1f}" cy="{y+p+ph*0.7:.1f}" r="{h*0.055:.2f}" fill="{CYAN}"/>'
            f'<rect x="{x+p*0.7:.1f}" y="{y+p+ph/2-h*0.022:.1f}" width="{w-1.4*p:.1f}" height="{h*0.044:.2f}" fill="{NAVY}"/>'
            f'<rect x="{x+p:.1f}" y="{y+h-p*0.95:.1f}" width="{w-2*p:.1f}" height="{h*0.07:.1f}" rx="{h*0.035:.2f}" fill="{GOLD}"/>')


def build():
    f = TTFont(FONT)
    H = 40
    m = mark(1, 2, 36)
    d1, x1 = text_path(f, "ESPORTS", 20, 46, 28, 0.2)
    d2, x2 = text_path(f, "SCOREBOARD", 20, x1 + 6, 28, 0.2)
    W = round(x2 + 6)
    full = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Esports Scoreboard">'
            f'{m}<path d="{d1}" fill="{INK}"/><path d="{d2}" fill="{CYAN}"/>'
            '</svg>')
    # stacked version for narrow phones: ESPORTS small on top, SCOREBOARD big below
    d3, x3 = text_path(f, "ESPORTS", 11, 44, 15, 2.2)
    d4, x4 = text_path(f, "SCOREBOARD", 17, 43, 34, 0.4)
    W2 = round(max(x3, x4) + 6)
    stack = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W2} {H}" width="{W2}" height="{H}" role="img" aria-label="Esports Scoreboard">'
             f'{mark(1, 3, 34)}<path d="{d3}" fill="{INK}"/><path d="{d4}" fill="{CYAN}"/></svg>')
    icon = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1 -1 38 38">{mark(0, 0, 36)}</svg>')
    for name, svg in (("wordmark.svg", full), ("wordmark-stack.svg", stack), ("favicon.svg", icon)):
        with open(os.path.join(HERE, name), "w", encoding="utf-8") as fh:
            fh.write(svg + "\n")
        print(name, len(svg), "bytes")


if __name__ == "__main__":
    build()
