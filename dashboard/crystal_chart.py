"""Crystal column chart: a static SVG of glass columns on a glass floor, in true perspective.

The chart's axis lies flat on a glass floor and the columns rise out of it:

- the floor (x = year, y = depth) carries the year axis, printed flat on the glass;
- each year's column rises along z, its height the value and its tint the brightness.

There is no value axis: an upright scale would break the flat-glass look, and a
scale lying on the floor can't measure height. Values are printed on the columns
instead (the busiest gets a callout), so the numbers stay exact.

A small pinhole camera projects the 3D scene (`_Camera`). Faces are drawn back to
front, and a column's hidden faces are drawn faintly first, so the glass reads as
see-through. Text on a plane is drawn with that plane's local transform at the
label, so it lies on the glass like the rest of the scene.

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

INK = "#eef1f8"
INK_2 = "#b8c0d6"
INK_3 = "#8a94b0"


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
        '<filter id="bloom" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="14"/></filter>',
        '<linearGradient id="floor" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#d8e8ff" stop-opacity="0.05"/><stop offset="1" stop-color="#d8e8ff" stop-opacity="0.14"/></linearGradient>',
        '<linearGradient id="slab" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#e6f2ff" stop-opacity="0.45"/><stop offset="1" stop-color="#9ec3ff" stop-opacity="0.05"/></linearGradient>',
        # Prismatic fringe where light catches the floor's bevel.
        '<linearGradient id="prism" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#ff6f91" stop-opacity="0"/><stop offset="0.18" stop-color="#ff8a6b" stop-opacity="0.55"/>'
        '<stop offset="0.34" stop-color="#ffd36b" stop-opacity="0.45"/><stop offset="0.5" stop-color="#7dffb2" stop-opacity="0.4"/>'
        '<stop offset="0.66" stop-color="#6bc8ff" stop-opacity="0.5"/><stop offset="0.82" stop-color="#b48bff" stop-opacity="0.5"/>'
        '<stop offset="1" stop-color="#b48bff" stop-opacity="0"/></linearGradient>',
        '<linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#ffffff" stop-opacity="0.32"/><stop offset="0.35" stop-color="#ffffff" stop-opacity="0.04"/>'
        '<stop offset="1" stop-color="#ffffff" stop-opacity="0"/></linearGradient>',
    ]
    floor_poly = [(x0, 0, 0), (x1, 0, 0), (x1, FLOOR_DEPTH, 0), (x0, FLOOR_DEPTH, 0)]
    defs.append(f'<clipPath id="in-floor"><polygon points="{_pts(cam, floor_poly)}"/></clipPath>')
    for i, tint in enumerate(tints):
        # Fresnel: glass is brightest at its edges and clearest through the middle.
        defs.append(
            f'<linearGradient id="face{i}" x1="0" y1="0" x2="1" y2="0">'
            f'<stop offset="0" stop-color="#ffffff" stop-opacity="0.55"/>'
            f'<stop offset="0.07" stop-color="{tint}" stop-opacity="0.6"/>'
            f'<stop offset="0.3" stop-color="{tint}" stop-opacity="0.13"/>'
            f'<stop offset="0.62" stop-color="{tint}" stop-opacity="0.08"/>'
            f'<stop offset="0.9" stop-color="{tint}" stop-opacity="0.4"/>'
            f'<stop offset="1" stop-color="#ffffff" stop-opacity="0.45"/></linearGradient>'
        )
        defs.append(
            f'<linearGradient id="side{i}" x1="0" y1="0" x2="1" y2="0">'
            f'<stop offset="0" stop-color="{tint}" stop-opacity="0.42"/>'
            f'<stop offset="0.45" stop-color="{tint}" stop-opacity="0.05"/>'
            f'<stop offset="1" stop-color="{tint}" stop-opacity="0.5"/></linearGradient>'
        )

    out: list[str] = []
    # Reflections inside the glass floor: each column mirrored below it, faint and clipped to the floor.
    out.append('<g clip-path="url(#in-floor)" opacity="0.22">')
    for i in sorted(range(n), key=lambda i: -xs[i]):
        h = min(h_of(values[i]) * 0.3, 1.4)  # short, so they never reach the year labels
        for face in _box_faces(xs[i], COLUMN_Y, COLUMN, -h, 0):
            out.append(f'<polygon points="{_pts(cam, face[0])}" fill="{tints[i]}" fill-opacity="0.5"/>')
    out.append("</g>")

    # The floor's glass surface, with the year grid printed on it.
    out.append(f'<polygon points="{_pts(cam, floor_poly)}" fill="url(#floor)" stroke="#e3efff" stroke-opacity="0.35" stroke-width="1"/>')
    for year in range(lo, max(years) + 1):
        x = year - lo
        decade = year % 10 == 0
        out.append(_line(cam, (x, YEAR_Y + 0.5, 0), (x, FLOOR_DEPTH, 0), "#b9d6ff", 0.16 if decade else 0.07, 1))
    for depth in (COLUMN_Y - COLUMN - 0.25, COLUMN_Y + COLUMN + 0.25):
        out.append(_line(cam, (x0, depth, 0), (x1, depth, 0), "#b9d6ff", 0.08, 1))
    for year in range(lo, max(years) + 1):
        decade = year % 10 == 0
        out.append(_plane_text(
            cam, (year - lo, YEAR_Y, 0), (1, 0, 0), (0, 1, 0), str(year), 12.5 if decade else 11,
            INK if decade else INK_2, weight=700 if decade else 500,
        ))
    out.append(_plane_text(cam, ((x0 + x1) / 2, 0.45, 0), (1, 0, 0), (0, 1, 0), "Year the values describe", 15, INK_2, weight=600))

    # Light gathering on the floor under each column, tinted by the glass.
    for i in range(n):
        if values[i] <= 0:
            continue
        r = COLUMN * (2.4 if i == peak else 1.8)
        ring = [(xs[i] + r * math.cos(a), COLUMN_Y + r * 0.8 * math.sin(a), 0) for a in (k * math.pi / 8 for k in range(16))]
        glow = 0.95 if i == peak else 0.35 + 0.5 * values[i] / top
        out.append(f'<polygon points="{_pts(cam, ring)}" fill="{tints[i]}" opacity="{glow:.2f}" filter="url(#soft)" style="mix-blend-mode:screen"/>')

    # Floor slab: front and left edges of the glass, a bright bevel, and its prismatic fringe.
    front = [(x0, 0, 0), (x1, 0, 0), (x1, 0, -SLAB), (x0, 0, -SLAB)]
    left = [(x0, FLOOR_DEPTH, 0), (x0, 0, 0), (x0, 0, -SLAB), (x0, FLOOR_DEPTH, -SLAB)]
    out.append(f'<polygon points="{_pts(cam, left)}" fill="url(#slab)" opacity="0.7"/>')
    out.append(f'<polygon points="{_pts(cam, front)}" fill="url(#slab)"/>')
    out.append(_line(cam, (x0, 0, 0), (x1, 0, 0), "#f2f8ff", 0.8, 1.3))
    out.append(_line(cam, (x0, 0, 0), (x0, FLOOR_DEPTH, 0), "#f2f8ff", 0.5, 1.1))
    fa, fb = cam((x0, 0, -SLAB)), cam((x0 + (x1 - x0) * 0.55, 0, -SLAB))
    out.append(
        f'<line x1="{fa[0]:.1f}" y1="{fa[1] + 2:.1f}" x2="{fb[0]:.1f}" y2="{fb[1] + 2:.1f}" stroke="url(#prism)" stroke-width="3" '
        'filter="url(#soft)" style="mix-blend-mode:screen"/>'
    )

    # Columns, far to near. Each: hidden faces faint, then visible faces, edges and highlights.
    for i in sorted(range(n), key=lambda i: -xs[i]):
        out += _column(cam, i, xs[i], h_of(values[i]), tints[i], i == peak)
        if i in labelled and i != peak:
            tx, ty = cam((xs[i], COLUMN_Y, h_of(values[i]) + 0.35))
            out.append(
                f'<text x="{tx:.1f}" y="{ty:.1f}" text-anchor="middle" font-size="12" font-weight="650" fill="{INK}" '
                f'opacity="0.92">{_compact(values[i])}</text>'
            )

    # The busiest year: a bloom at its top and a callout card.
    px, py = cam((xs[peak], COLUMN_Y, h_of(values[peak])))
    out.append(f'<ellipse cx="{px:.1f}" cy="{py:.1f}" rx="34" ry="22" fill="#e8f6ff" opacity="0.55" filter="url(#bloom)" style="mix-blend-mode:screen"/>')
    out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="#ffffff"/>')
    for (dx, dy), length in (((1, 0), 26), ((0, 1), 18)):
        out.append(
            f'<line x1="{px - dx * length:.1f}" y1="{py - dy * length:.1f}" x2="{px + dx * length:.1f}" y2="{py + dy * length:.1f}" '
            'stroke="#ffffff" stroke-opacity="0.8" stroke-width="1" filter="url(#soft)"/>'
        )
    box_w, box_h = 196, 60
    right = px + 52 + box_w < VIEW_W - 12
    bx = px + 52 if right else px - 52 - box_w
    by = max(py - 92, 10)
    elbow_x = px + 40 if right else px - 40
    out.append(
        f'<polyline points="{px:.1f},{py - 8:.1f} {elbow_x:.1f},{by + box_h / 2:.1f} {bx if right else bx + box_w:.1f},{by + box_h / 2:.1f}" '
        'fill="none" stroke="#9fe6ff" stroke-opacity="0.85" stroke-width="1.2"/>'
    )
    out.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{box_w}" height="{box_h}" rx="12" fill="#0a1426" fill-opacity="0.82" stroke="#9fe6ff" stroke-opacity="0.65"/>')
    out.append(f'<rect x="{bx + 1:.1f}" y="{by + 1:.1f}" width="{box_w - 2}" height="{box_h / 2:.1f}" rx="11" fill="url(#sheen)" opacity="0.5"/>')
    out.append(f'<text x="{bx + 18:.1f}" y="{by + 29:.1f}" font-size="23" font-weight="800" fill="#ffffff">{values[peak]:,.0f}</text>')
    out.append(f'<text x="{bx + 18:.1f}" y="{by + 48:.1f}" font-size="13" fill="{INK_2}">{note}</text>')

    if legend:
        caption, stops, low, high = legend
        defs.append(f'<linearGradient id="legend" x1="0" y1="0" x2="1" y2="0">{stops}</linearGradient>')
        out.append(f'<text x="40" y="30" font-size="13" font-weight="600" fill="{INK_2}">{caption}</text>')
        out.append('<rect x="40" y="40" width="168" height="6" rx="3" fill="url(#legend)"/>')
        out.append(f'<text x="40" y="62" font-size="12" fill="{INK_3}">{low}</text>')
        out.append(f'<text x="208" y="62" text-anchor="end" font-size="12" fill="{INK_3}">{high}</text>')

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VIEW_W} {VIEW_H}" '
        f"font-family=\"Inter, 'Segoe UI', system-ui, sans-serif\"><defs>{''.join(defs)}</defs>{''.join(out)}</svg>"
    )


def peak_at(values: Sequence[float]) -> int:
    """Index of the largest value (the first, on a tie)."""
    return max(range(len(values)), key=lambda i: values[i])


def empty(message: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VIEW_W} {VIEW_H}" font-family="\'Segoe UI\', system-ui, sans-serif">'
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
    faces = _box_faces(x, COLUMN_Y, COLUMN, 0, h)
    shown, hidden = [], []
    for corners, normal in faces:
        centre = tuple(sum(c[k] for c in corners) / 4 for k in range(3))
        (shown if cam.faces_camera(centre, normal) else hidden).append((corners, normal))
    for corners, _ in hidden:  # seen through the glass
        out.append(f'<polygon points="{_pts(cam, corners)}" fill="{tint}" fill-opacity="0.06" stroke="{tint}" stroke-opacity="0.35" stroke-width="0.8"/>')
    if peak:  # light inside the busiest column
        core = _box_faces(x, COLUMN_Y, COLUMN * 0.45, 0, h)[0][0]
        out.append(f'<polygon points="{_pts(cam, core)}" fill="#ffffff" opacity="0.55" filter="url(#soft)"/>')
    for corners, normal in shown:
        if normal[2] > 0:  # lit top
            out.append(f'<polygon points="{_pts(cam, corners)}" fill="{tint}" fill-opacity="0.55" stroke="#ffffff" stroke-opacity="0.95" stroke-width="1"/>')
            out.append(f'<polygon points="{_pts(cam, corners)}" fill="#ffffff" fill-opacity="0.35"/>')
        else:
            fill = f"url(#face{i})" if normal[1] else f"url(#side{i})"
            out.append(f'<polygon points="{_pts(cam, corners)}" fill="{fill}"/>')
            if normal[1]:  # sheen falling down the front face
                out.append(f'<polygon points="{_pts(cam, corners)}" fill="url(#sheen)" opacity="0.55"/>')
    # Specular edges: the near vertical edge brightest, the silhouette edges next.
    b0, t0 = (x - COLUMN, COLUMN_Y - COLUMN, 0), (x - COLUMN, COLUMN_Y - COLUMN, h)
    b1, t1 = (x + COLUMN, COLUMN_Y - COLUMN, 0), (x + COLUMN, COLUMN_Y - COLUMN, h)
    b3, t3 = (x - COLUMN, COLUMN_Y + COLUMN, 0), (x - COLUMN, COLUMN_Y + COLUMN, h)
    out.append(_line(cam, b0, t0, "#ffffff", 0.9, 1.3))
    out.append(_line(cam, b1, t1, "#ffffff", 0.45, 1))
    out.append(_line(cam, b3, t3, "#ffffff", 0.35, 1))
    if h > 0.8:  # a refraction streak inside the front face
        sx = x - COLUMN * 0.45
        out.append(_line(cam, (sx, COLUMN_Y - COLUMN, h * 0.08), (sx, COLUMN_Y - COLUMN, h * 0.94), "#ffffff", 0.3, 1.6))
    if peak:  # faint chromatic fringe along the bright edge
        ax, ay = cam(b0)
        bx, by = cam(t0)
        out.append(f'<line x1="{ax - 1.6:.1f}" y1="{ay:.1f}" x2="{bx - 1.6:.1f}" y2="{by:.1f}" stroke="#ff7aa8" stroke-opacity="0.45" stroke-width="1"/>')
        out.append(f'<line x1="{ax + 1.6:.1f}" y1="{ay:.1f}" x2="{bx + 1.6:.1f}" y2="{by:.1f}" stroke="#6fe3ff" stroke-opacity="0.55" stroke-width="1"/>')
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


def _compact(value: float) -> str:
    """32222 -> '32.2k', 6 -> '6'."""
    if value < 1000:
        return f"{value:,.0f}"
    return f"{value / 1000:.1f}".rstrip("0").rstrip(".") + "k"
