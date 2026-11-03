"""Stone column chart: a static SVG of stone columns on a polished marble floor, in true perspective.

The chart's axis is engraved into the marble floor and the columns rise out of it:

- the floor (x = year, y = depth) carries the year axis, cut flat into the stone;
- each year's column rises along z, its height the value and its stone the shade.

There is no value axis: an upright scale would break the floor-and-columns look,
and a scale lying on the floor can't measure height. Values are carved on top of
the columns instead (the busiest gets a bronze plaque), so the numbers stay exact.

A small pinhole camera projects the 3D scene (`_Camera`). Faces are drawn back to
front and shaded by which way they face (lit from the front left). Text on a plane
is drawn with that plane's local transform at the label, so it lies on the floor
like the rest of the scene. The SVG is shown as an image, so it can't use the
page's web fonts; it names the closest system faces.

Pure functions, no Dash: `render(years, values, tints, ...)` returns SVG markup.
"""
from __future__ import annotations

import math
from typing import Optional, Sequence

VIEW_W, VIEW_H = 1200, 600
FIT_BOX = (40, 92, 1160, 586)   # left, top, right, bottom the scene is scaled into

COLUMN = 0.3          # half-width of a column, in year slots
COLUMN_Y = 3.3        # depth of the columns' centres on the floor
YEAR_Y = 1.55         # depth of the year labels, in front of the columns
FLOOR_DEPTH = 5.4     # floor runs from y = 0 (front edge) back to FLOOR_DEPTH
HEIGHT = 8.5          # height of the tallest column, in year slots
SLAB = 0.24           # thickness of the glass floor
YAW = math.radians(23)     # camera swings left: the year axis recedes to the right
PITCH = math.radians(29)   # and looks down onto the floor, so the axis printed on it reads
DISTANCE = 44.0            # further = flatter perspective
LABEL_GAP = 2              # labelled columns are at least this many years apart
LABELLED = 7               # columns after the tallest that print their value (plus the latest year)

INK = "#1d2433"
INK_2 = "#4a5263"
INK_3 = "#626a79"
ENGRAVE = "#6e5122"   # lines cut into the floor
FONT = "'Franklin Gothic Medium', 'Libre Franklin', Arial, sans-serif"
SERIF = "Georgia, 'Times New Roman', serif"


class _Camera:
    """Pinhole camera looking at `target` from the front-left, `DISTANCE` away."""

    def __init__(self, target: tuple[float, float, float]):
        st, ct, sp, cp = math.sin(YAW), math.cos(YAW), math.sin(PITCH), math.cos(PITCH)
        self.forward = (st * cp, ct * cp, -sp)
        self.right = (ct, -st, 0.0)
        self.up = (st * sp, ct * sp, cp)
        self.position = tuple(t - f * DISTANCE for t, f in zip(target, self.forward))
        self.scale, self.offset = 1.0, (0.0, 0.0)

    def raw(self, p) -> tuple[float, float]:
        v = [a - b for a, b in zip(p, self.position)]
        depth = _dot(v, self.forward)
        return _dot(v, self.right) / depth, -_dot(v, self.up) / depth

    def fit(self, points) -> None:
        """Scale and centre the projection so `points` fill FIT_BOX."""
        raw = [self.raw(p) for p in points]
        xs, ys = [r[0] for r in raw], [r[1] for r in raw]
        left, top, right, bottom = FIT_BOX
        self.scale = min((right - left) / (max(xs) - min(xs)), (bottom - top) / (max(ys) - min(ys)))
        self.offset = (
            (left + right) / 2 - self.scale * (min(xs) + max(xs)) / 2,
            (top + bottom) / 2 - self.scale * (min(ys) + max(ys)) / 2,
        )

    def __call__(self, p) -> tuple[float, float]:
        x, y = self.raw(p)
        return self.offset[0] + self.scale * x, self.offset[1] + self.scale * y

    def faces_camera(self, centre, normal) -> bool:
        return _dot([c - a for a, c in zip(centre, self.position)], normal) > 0

    def plane_matrix(self, origin, along, up, size: float) -> str:
        """SVG matrix that lays text on a plane: text runs along `along`, its top points along `up`.

        `size` is world units per text pixel. The plane's local (perspective) transform at
        `origin` is used, which is exact at the label's anchor and close across a short label.
        """
        o = self(origin)
        a = self(tuple(c + d * size for c, d in zip(origin, along)))
        u = self(tuple(c + d * size for c, d in zip(origin, up)))
        # text space: x along `along`, y down = against `up`
        return (
            f"matrix({a[0] - o[0]:.4f} {a[1] - o[1]:.4f} {o[0] - u[0]:.4f} {o[1] - u[1]:.4f} {o[0]:.1f} {o[1]:.1f})"
        )


def render(
    years: Sequence[int],
    values: Sequence[float],
    tints: Sequence[str],
    *,
    legend: Optional[tuple[str, str, str, str]] = None,
    note: str = "",
) -> str:
    """SVG markup for the chart.

    `tints` is each column's colour (from the caller's brightness scale);
    `legend` is (caption, gradient CSS stops markup, low label, high label);
    `note` names the busiest year in the callout ("values describe {year}").
    """
    n = len(years)
    lo = min(years)
    top = max(values) or 1.0
    xs = [year - lo for year in years]
    x0, x1 = -0.9, (max(years) - lo) + 0.9

    def h_of(value: float) -> float:
        return max(HEIGHT * value / top, 0.06 if value > 0 else 0.0)

    cam = _Camera(((x0 + x1) / 2, FLOOR_DEPTH / 2, HEIGHT * 0.32))
    cam.fit([
        (x0, 0, -SLAB), (x1, 0, -SLAB), (x0, FLOOR_DEPTH, 0), (x1, FLOOR_DEPTH, 0),
        (xs[peak_at(values)], COLUMN_Y, HEIGHT), (x0, COLUMN_Y, HEIGHT * 0.8),
    ])
    peak = peak_at(values)
    by_size = sorted(range(n), key=lambda i: -values[i])
    labelled: set[int] = set()
    for i in [n - 1] + by_size[1:]:  # the latest year, then the tallest, skipping crowded neighbours
        if len(labelled) > LABELLED:
            break
        if i != peak and all(abs(xs[i] - xs[j]) >= LABEL_GAP for j in labelled | {peak}):
            labelled.add(i)

    defs = [
        '<filter id="soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="6"/></filter>',
        '<linearGradient id="floor" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#e9e6df"/><stop offset="1" stop-color="#f7f5f1"/></linearGradient>',
        '<linearGradient id="slab" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#d8d2c6"/><stop offset="1" stop-color="#b8af9f"/></linearGradient>',
        '<linearGradient id="polish" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#ffffff" stop-opacity="0"/><stop offset="0.45" stop-color="#ffffff" stop-opacity="0.55"/>'
        '<stop offset="0.6" stop-color="#ffffff" stop-opacity="0"/></linearGradient>',
    ]
    floor_poly = [(x0, 0, 0), (x1, 0, 0), (x1, FLOOR_DEPTH, 0), (x0, FLOOR_DEPTH, 0)]
    defs.append(f'<clipPath id="in-floor"><polygon points="{_pts(cam, floor_poly)}"/></clipPath>')
    for i, tint in enumerate(tints):
        # Stone lit from the front left: the front face bright at its left edge, the side in shade.
        defs.append(
            f'<linearGradient id="face{i}" x1="0" y1="0" x2="1" y2="0">'
            f'<stop offset="0" stop-color="{_shade(tint, 0.18)}"/>'
            f'<stop offset="0.55" stop-color="{tint}"/>'
            f'<stop offset="1" stop-color="{_shade(tint, -0.12)}"/></linearGradient>'
        )
        defs.append(
            f'<linearGradient id="side{i}" x1="0" y1="0" x2="1" y2="0">'
            f'<stop offset="0" stop-color="{_shade(tint, -0.22)}"/>'
            f'<stop offset="1" stop-color="{_shade(tint, -0.34)}"/></linearGradient>'
        )

    out: list[str] = []
    # The floor: polished marble, with the columns faintly reflected in it.
    out.append(f'<polygon points="{_pts(cam, floor_poly)}" fill="url(#floor)" stroke="#b9b0a0" stroke-width="1"/>')
    out.append('<g clip-path="url(#in-floor)" opacity="0.16">')
    for i in sorted(range(n), key=lambda i: -xs[i]):
        h = min(h_of(values[i]) * 0.3, 1.4)  # short, so they never reach the year labels
        for face in _box_faces(xs[i], COLUMN_Y, COLUMN, -h, 0):
            out.append(f'<polygon points="{_pts(cam, face[0])}" fill="{tints[i]}"/>')
    out.append("</g>")
    out.append(f'<polygon points="{_pts(cam, floor_poly)}" fill="url(#polish)" opacity="0.6"/>')
    # The year grid, engraved.
    for year in range(lo, max(years) + 1):
        x = year - lo
        decade = year % 10 == 0
        out.append(_line(cam, (x, YEAR_Y + 0.5, 0), (x, FLOOR_DEPTH, 0), ENGRAVE, 0.22 if decade else 0.09, 1))
    for depth in (COLUMN_Y - COLUMN - 0.25, COLUMN_Y + COLUMN + 0.25):
        out.append(_line(cam, (x0, depth, 0), (x1, depth, 0), ENGRAVE, 0.12, 1))
    for year in range(lo, max(years) + 1):
        decade = year % 10 == 0
        out.append(_plane_text(
            cam, (year - lo, YEAR_Y, 0), (1, 0, 0), (0, 1, 0), str(year), 12.5 if decade else 11,
            INK if decade else INK_2, weight=700 if decade else 500,
        ))
    out.append(_plane_text(cam, ((x0 + x1) / 2, 0.45, 0), (1, 0, 0), (0, 1, 0), "Year the values describe", 15, INK_2, weight=600))

    # Each column's contact shadow on the floor.
    for i in range(n):
        if values[i] <= 0:
            continue
        r = COLUMN * 1.7
        ring = [(xs[i] + r * math.cos(a) + 0.12, COLUMN_Y + r * 0.8 * math.sin(a) + 0.18, 0) for a in (k * math.pi / 8 for k in range(16))]
        out.append(f'<polygon points="{_pts(cam, ring)}" fill="#2a2118" opacity="0.22" filter="url(#soft)"/>')

    # Floor slab: front and left edges of the marble, with a lit top edge.
    front = [(x0, 0, 0), (x1, 0, 0), (x1, 0, -SLAB), (x0, 0, -SLAB)]
    left = [(x0, FLOOR_DEPTH, 0), (x0, 0, 0), (x0, 0, -SLAB), (x0, FLOOR_DEPTH, -SLAB)]
    out.append(f'<polygon points="{_pts(cam, left)}" fill="url(#slab)" opacity="0.85"/>')
    out.append(f'<polygon points="{_pts(cam, front)}" fill="url(#slab)"/>')
    out.append(_line(cam, (x0, 0, 0), (x1, 0, 0), "#ffffff", 0.9, 1.3))
    out.append(_line(cam, (x0, 0, 0), (x0, FLOOR_DEPTH, 0), "#ffffff", 0.6, 1.1))

    # Columns, far to near, with the value carved above the labelled ones.
    for i in sorted(range(n), key=lambda i: -xs[i]):
        out += _column(cam, i, xs[i], h_of(values[i]), tints[i], i == peak)
        if i in labelled and i != peak:
            tx, ty = cam((xs[i], COLUMN_Y, h_of(values[i]) + 0.35))
            out.append(
                f'<text x="{tx:.1f}" y="{ty:.1f}" text-anchor="middle" font-size="12" font-weight="700" fill="{INK}" '
                f'stroke="#ffffff" stroke-width="3" paint-order="stroke">{_compact(values[i])}</text>'
            )

    # The busiest year: a brass marker on its top and a bronze plaque.
    px, py = cam((xs[peak], COLUMN_Y, h_of(values[peak])))
    out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="#d3a956" stroke="#6b4f22" stroke-width="1.2"/>')
    box_w, box_h = 200, 62
    right = px + 52 + box_w < VIEW_W - 12
    bx = px + 52 if right else px - 52 - box_w
    by = max(py - 92, 10)
    elbow_x = px + 40 if right else px - 40
    out.append(
        f'<polyline points="{px:.1f},{py - 8:.1f} {elbow_x:.1f},{by + box_h / 2:.1f} {bx if right else bx + box_w:.1f},{by + box_h / 2:.1f}" '
        'fill="none" stroke="#8a6326" stroke-width="1.4"/>'
    )
    out.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{box_w}" height="{box_h}" rx="3" fill="#3a2e22" stroke="#1c160f" stroke-width="1"/>')
    out.append(f'<rect x="{bx + 4:.1f}" y="{by + 4:.1f}" width="{box_w - 8}" height="{box_h - 8}" rx="2" fill="none" stroke="#e2c47e" stroke-opacity="0.6"/>')
    out.append(f'<text x="{bx + 18:.1f}" y="{by + 31:.1f}" font-family="{SERIF}" font-size="24" font-weight="700" fill="#e7cf95">{values[peak]:,.0f}</text>')
    out.append(f'<text x="{bx + 18:.1f}" y="{by + 49:.1f}" font-size="13" fill="#d8c089">{note}</text>')

    if legend:
        caption, stops, low, high = legend
        defs.append(f'<linearGradient id="legend" x1="0" y1="0" x2="1" y2="0">{stops}</linearGradient>')
        out.append(f'<text x="40" y="30" font-size="13" font-weight="600" fill="{INK_2}">{caption}</text>')
        out.append('<rect x="40" y="40" width="168" height="7" rx="1" fill="url(#legend)" stroke="#b9b0a0" stroke-width="0.6"/>')
        out.append(f'<text x="40" y="63" font-size="12" fill="{INK_3}">{low}</text>')
        out.append(f'<text x="208" y="63" text-anchor="end" font-size="12" fill="{INK_3}">{high}</text>')

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VIEW_W} {VIEW_H}" '
        f'font-family="{FONT}"><defs>{"".join(defs)}</defs>{"".join(out)}</svg>'
    )


def peak_at(values: Sequence[float]) -> int:
    """Index of the largest value (the first, on a tie)."""
    return max(range(len(values)), key=lambda i: values[i])


def empty(message: str) -> str:
    """The chart's empty state: an SVG with just `message`."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VIEW_W} {VIEW_H}" font-family="{FONT}">'
        f'<text x="{VIEW_W / 2}" y="{VIEW_H / 2}" text-anchor="middle" font-size="16" fill="{INK_3}">{message}</text></svg>'
    )


# -- pieces -------------------------------------------------------------------


def _box_faces(x: float, y: float, w: float, z0: float, z1: float):
    """The five faces of a column (no bottom) as (corners, outward normal)."""
    b = [(x - w, y - w, z0), (x + w, y - w, z0), (x + w, y + w, z0), (x - w, y + w, z0)]
    t = [(px, py, z1) for px, py, _ in b]
    return [
        ([b[0], b[1], t[1], t[0]], (0, -1, 0)),   # front
        ([b[1], b[2], t[2], t[1]], (1, 0, 0)),    # right
        ([b[2], b[3], t[3], t[2]], (0, 1, 0)),    # back
        ([b[3], b[0], t[0], t[3]], (-1, 0, 0)),   # left
        ([t[0], t[1], t[2], t[3]], (0, 0, 1 if z1 >= z0 else -1)),  # top
    ]


def _column(cam: _Camera, i: int, x: float, h: float, tint: str, peak: bool) -> list[str]:
    if h <= 0:
        return []
    out = []
    for corners, normal in _box_faces(x, COLUMN_Y, COLUMN, 0, h):
        centre = tuple(sum(c[k] for c in corners) / 4 for k in range(3))
        if not cam.faces_camera(centre, normal):
            continue
        if normal[2] > 0:  # the top: lighter stone, with a brass edge on the busiest
            edge = 'stroke="#b08a3e" stroke-width="1.4"' if peak else 'stroke="#ffffff" stroke-opacity="0.7" stroke-width="0.8"'
            out.append(f'<polygon points="{_pts(cam, corners)}" fill="{_shade(tint, 0.3)}" {edge}/>')
        else:
            fill = f"url(#face{i})" if normal[1] else f"url(#side{i})"
            out.append(f'<polygon points="{_pts(cam, corners)}" fill="{fill}" stroke="#2a2118" stroke-opacity="0.18" stroke-width="0.6"/>')
    return out


def _plane_text(cam: _Camera, origin, along, up, text: str, size: float, fill: str, *, anchor: str = "middle", weight: int = 500) -> str:
    """Text lying on a plane at `origin`; ~0.028 world units per text pixel."""
    return (
        f'<text transform="{cam.plane_matrix(origin, along, up, 0.028)}" text-anchor="{anchor}" font-size="{size}" '
        f'font-weight="{weight}" fill="{fill}">{text}</text>'
    )


def _line(cam: _Camera, a, b, color: str, opacity: float, width: float) -> str:
    (ax, ay), (bx, by) = cam(a), cam(b)
    return f'<line x1="{ax:.1f}" y1="{ay:.1f}" x2="{bx:.1f}" y2="{by:.1f}" stroke="{color}" stroke-opacity="{opacity}" stroke-width="{width}"/>'


def _pts(cam: _Camera, points) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in (cam(p) for p in points))


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _shade(hex_color: str, amount: float) -> str:
    """Lighten (amount > 0, toward white) or darken (< 0, toward black) a #rrggbb colour."""
    rgb = [int(hex_color[k:k + 2], 16) for k in (1, 3, 5)]
    target = 255 if amount > 0 else 0
    return "#" + "".join(f"{round(c + (target - c) * abs(amount)):02x}" for c in rgb)


def _compact(value: float) -> str:
    """32222 -> '32.2k', 6 -> '6'."""
    if value < 1000:
        return f"{value:,.0f}"
    return f"{value / 1000:.1f}".rstrip("0").rstrip(".") + "k"
