"""The two marks for the icon palette, as one flat path each on the 24 canvas.

    python tools/make_saturn_marks.py assets/icons-src      (needs shapely)

Heavier than the logo and without its fine gaps: in the tray they are 16 to 24
pixels. One path with holes and no masks inside, because the same file is a CSS
mask in the window and is tinted by the dock.
"""
import math, sys
from pathlib import Path
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

C = 12.0


def arrow(rx, ry, tilt, tip, neck, tail, band, head, half):
    a = math.radians(tilt)

    def at(deg):
        t = math.radians(deg)
        x, y = rx * math.cos(t), ry * math.sin(t)
        return C + x * math.cos(a) - y * math.sin(a), C + x * math.sin(a) + y * math.cos(a)
    pts = [at(tail + (neck - tail) * i / 80) for i in range(81)]
    (tx, ty), (nx, ny) = at(tip), pts[-1]
    d = math.hypot(tx - nx, ty - ny)
    ux, uy = (tx - nx) / d, (ty - ny) / d
    bx, by = tx - ux * head, ty - uy * head
    tri = Polygon([(tx, ty), (bx - uy * half, by + ux * half), (bx + uy * half, by - ux * half)])
    return unary_union([LineString(pts).buffer(band / 2, cap_style="flat"), tri])


def mark(body, solid, gap, **ring):
    """`body` with its holes, `solid` its outline: the back arrow hides behind it."""
    front = arrow(**ring)
    from shapely.affinity import rotate
    back = rotate(front, 180, origin=(C, C)).difference(solid.buffer(gap))
    return unary_union([body.difference(front.buffer(gap, join_style="mitre")), front, back])


def path(shape):
    out = []
    for g in getattr(shape, "geoms", [shape]):
        if g.area < .25:
            continue                     # crumbs left by the cuts
        for ringline in (g.exterior, *g.interiors):
            pts = list(ringline.simplify(.012).coords)[:-1]
            out.append("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "Z")
    return "".join(out)


def saturn():
    r, wall, dot = 7.4, 2.4, 2.5
    disc = Point(C, C).buffer(r, 64)
    body = disc.difference(Point(C, C).buffer(r - wall, 64)).union(Point(C, C).buffer(dot, 48))
    return mark(body, disc, .8, rx=11.6, ry=3.7, tilt=-25, tip=3, neck=32, tail=172, band=2.3, head=4.8, half=2.9)


def speaker():
    w, h = 10.4, 19.6
    cab = box(C - w / 2 + 1.6, C - h / 2 + 1.6, C + w / 2 - 1.6, C + h / 2 - 1.6).buffer(1.6, 24)
    body = cab.difference(Point(C, 6.0).buffer(1.55, 32)).difference(Point(C, 12.0).buffer(3.1, 48))
    return mark(body, cab, .75, rx=11.0, ry=5.3, tilt=-20, tip=10, neck=42, tail=172, band=1.9, head=4.6, half=2.75)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    for name, shape in (("mark-saturn", saturn()), ("mark-saturn-speaker", speaker())):
        (out / f"{name}.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24">'
            f'<path fill="currentColor" fill-rule="evenodd" d="{path(shape)}"/></svg>\n', "utf-8")
        print(name, [round(v, 2) for v in shape.bounds])
