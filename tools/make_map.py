"""Draws the "Anfahrt" map on the Kontakt page as an inline SVG in the site's own colours.

    python tools/make_map.py            # fetch streets from OpenStreetMap (Overpass API), write the SVG
    python tools/make_map.py osm.json   # reuse a saved Overpass response (no network)

Output: templates/partials/anfahrt-karte.svg (included by templates/pages/kontakt.html).
Run it again only when the markers below change. Nothing is loaded from third parties at page view time:
the street data is baked into the SVG. Map data © OpenStreetMap contributors (ODbL), credited on the page.
"""
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "templates" / "partials" / "anfahrt-karte.svg"

# map extent (lat/lon) and drawing size
S, W_, N, E = 48.1952, 16.3480, 48.2038, 16.3660
WIDTH = 1200

# ---- what the map shows (coordinates from OpenStreetMap) ---------------------------------------------
PRACTICE = (48.19794, 16.35688, "The Chiropractor Wien")
SUBWAY = [  # line, colour (Wiener Linien), lat, lon, label, label side
    ("U2", "#A762A3", 48.20271, 16.36122, "Museumsquartier", "right"),
    ("U3", "#EE7D00", 48.19932, 16.35267, "Neubaugasse", "left"),
    ("U4", "#319F49", 48.19663, 16.35806, "Kettenbrückengasse", "right"),
]
BUS = [  # lat, lon, label, label side
    (48.19899, 16.35858, "Köstlergasse · 57A", "right"),
    (48.19738, 16.35360, "Haus des Meeres · 57A, 13A, 14A", "left"),
]
PARKING = [  # lat, lon, label, label side
    (48.19873, 16.35591, "WIPARK Windmühlgasse", "left"),
    (48.19620, 16.35730, "Parken Kettenbrückengasse", "left"),
]
# street name -> position of the label along the street (marker labels already name the other streets)
STREET_LABELS = {"Mariahilfer Straße": "50%", "Gumpendorfer Straße": "50%", "Linke Wienzeile": "50%",
                 "Rechte Wienzeile": "50%", "Joanelligasse": "70%", "Getreidemarkt": "50%", "Theobaldgasse": "50%"}
ROAD_WIDTH = {"primary": 20, "secondary": 17, "tertiary": 14, "residential": 10, "living_street": 10,
              "unclassified": 10, "pedestrian": 10, "service": 4}

# ---- projection --------------------------------------------------------------------------------------
KX = math.cos(math.radians((S + N) / 2))
SCALE = WIDTH / ((E - W_) * KX)
HEIGHT = round((N - S) * SCALE)


def xy(lat, lon):
    return ((lon - W_) * KX * SCALE, (N - lat) * SCALE)


def path(points):
    return "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in points)


def fetch():
    m = 0.002
    q = f"""[out:json][timeout:90];
(
 way({S - m},{W_ - m},{N + m},{E + m})[highway~"^({'|'.join(ROAD_WIDTH)})$"];
 way({S - m},{W_ - m},{N + m},{E + m})[leisure=park];
 way({S - m},{W_ - m},{N + m},{E + m})[amenity=marketplace];
);
out geom tags;"""
    for ep in ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"] * 2:
        try:
            req = urllib.request.Request(ep, urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": "thechiropractor-at-map/1.0"})
            return json.load(urllib.request.urlopen(req, timeout=120))
        except Exception as ex:  # the public Overpass servers are often busy
            print("overpass failed:", ep, ex)
            time.sleep(10)
    sys.exit("Overpass not reachable, try again later")


def chains(ways):
    """Join ways of one street that share end points, so a label can run along the whole street."""
    segs = [list(w) for w in ways]
    out = []
    while segs:
        cur = segs.pop()
        grown = True
        while grown:
            grown = False
            for s in segs:
                if s[0] == cur[-1]:
                    cur += s[1:]
                elif s[-1] == cur[0]:
                    cur = s[:-1] + cur
                elif s[0] == cur[0]:
                    cur = s[::-1][:-1] + cur
                elif s[-1] == cur[-1]:
                    cur += s[::-1][1:]
                else:
                    continue
                segs.remove(s)
                grown = True
                break
        out.append(cur)
    return out


def inside(p, pad=0):
    return -pad <= p[0] <= WIDTH + pad and -pad <= p[1] <= HEIGHT + pad


def street_label(name, ways, n):
    pts = [[xy(p["lat"], p["lon"]) for p in w] for w in ways]
    best = max(chains(pts), key=lambda c: sum(math.dist(a, b) for a, b in zip(c, c[1:]) if inside(a) and inside(b)))
    best = [p for p in best if inside(p, -30)]
    if len(best) < 2 or sum(math.dist(a, b) for a, b in zip(best, best[1:])) < 140:
        return ""
    if best[0][0] > best[-1][0]:  # text must read left to right
        best.reverse()
    return (f'<path id="st{n}" d="{path(best)}" fill="none"/>'
            f'<text class="st" dy="5"><textPath href="#st{n}" startOffset="{STREET_LABELS[name]}" text-anchor="middle">{escape(name)}</textPath></text>')


def label(x, y, text, side, cls="lb", gap=24):
    dx, anchor = (gap, "start") if side == "right" else (-gap, "end")
    return f'<text class="{cls}" x="{x + dx:.1f}" y="{y + 6:.1f}" text-anchor="{anchor}">{escape(text)}</text>'


def main():
    data = json.load(open(sys.argv[1], encoding="utf-8")) if len(sys.argv) > 1 else fetch()
    roads = {k: [] for k in ROAD_WIDTH}
    areas, named = [], {}
    for e in data["elements"]:
        t, g = e.get("tags", {}), e.get("geometry")
        if not g:
            continue
        pts = [xy(p["lat"], p["lon"]) for p in g]
        if t.get("highway") in roads:
            roads[t["highway"]].append(pts)
            if t.get("name") in STREET_LABELS:
                named.setdefault(t["name"], []).append(g)
        elif t.get("leisure") == "park" or t.get("amenity") == "marketplace":
            areas.append(pts)

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-labelledby="map-t map-d" class="block h-auto w-full">',
         '<title id="map-t">Lageplan der Praxis</title>',
         '<desc id="map-d">Die Praxis liegt in der Joanelligasse 10 in 1060 Wien. In der Nähe: U4 Kettenbrückengasse, '
         'U3 Neubaugasse, U2 Museumsquartier, die Bushaltestellen Köstlergasse und Haus des Meeres sowie das '
         'WIPARK Parkhaus Windmühlgasse und Parkmöglichkeiten bei der U4 Kettenbrückengasse.</desc>',
         """<style>
.bg{fill:var(--sand)}.ar{fill:var(--blush)}.rd{fill:none;stroke:var(--paper);stroke-linecap:round;stroke-linejoin:round}
.st{font:500 15px Archivo,system-ui,sans-serif;fill:var(--muted);letter-spacing:.02em}
.lb,.lp,.st{paint-order:stroke;stroke:var(--paper);stroke-width:5px;stroke-linejoin:round}
.lb{font:600 17px Archivo,system-ui,sans-serif;fill:var(--ink)}
.lp{font:700 21px Archivo,system-ui,sans-serif;fill:var(--ink)}
.mk{font:700 15px Archivo,system-ui,sans-serif;fill:#fff;text-anchor:middle}
</style>""",
         f'<rect class="bg" width="{WIDTH}" height="{HEIGHT}"/>']
    o += [f'<path class="ar" d="{path(a)}Z"/>' for a in areas]
    for kind, width in sorted(ROAD_WIDTH.items(), key=lambda kv: kv[1]):
        if roads[kind]:
            o.append(f'<path class="rd" stroke-width="{width}" d="{"".join(path(r) for r in roads[kind])}"/>')
    o += [street_label(name, ws, i) for i, (name, ws) in enumerate(sorted(named.items()))]

    for lat, lon, text, side in PARKING:
        x, y = xy(lat, lon)
        o.append(f'<rect x="{x - 15:.1f}" y="{y - 15:.1f}" width="30" height="30" rx="6" fill="#1F5FA8" stroke="#fff" stroke-width="2"/>'
                 f'<text class="mk" x="{x:.1f}" y="{y + 5.5:.1f}" style="font-size:18px">P</text>' + label(x, y, text, side))
    for lat, lon, text, side in BUS:
        x, y = xy(lat, lon)
        o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="15" fill="var(--ink)" stroke="#fff" stroke-width="2"/>'
                 f'<g fill="#fff" transform="translate({x - 7:.1f},{y - 8:.1f})"><rect width="14" height="13" rx="2.5"/>'
                 f'<rect x="2" y="2" width="10" height="5" rx="1" fill="var(--ink)"/><circle cx="3.5" cy="15" r="1.8"/><circle cx="10.5" cy="15" r="1.8"/></g>'
                 + label(x, y, text, side))
    for line, colour, lat, lon, text, side in SUBWAY:
        x, y = xy(lat, lon)
        o.append(f'<rect x="{x - 18:.1f}" y="{y - 15:.1f}" width="36" height="30" rx="6" fill="{colour}" stroke="#fff" stroke-width="2"/>'
                 f'<text class="mk" x="{x:.1f}" y="{y + 5.5:.1f}">{line}</text>' + label(x, y, text, side, gap=27))
    lat, lon, text = PRACTICE
    x, y = xy(lat, lon)
    o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="24" fill="var(--ink)" opacity=".12"/>'
             f'<circle cx="{x:.1f}" cy="{y:.1f}" r="15" fill="var(--ink)" stroke="#fff" stroke-width="3"/>'
             f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="#fff"/>' + label(x, y, text, "right", "lp", 38))
    o.append("</svg>")
    OUT.write_text("\n".join(x for x in o if x) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB, {WIDTH}x{HEIGHT})")


if __name__ == "__main__":
    main()
