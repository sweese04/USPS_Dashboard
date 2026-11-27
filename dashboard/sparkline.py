"""Small trend pictures for the Topics cards, the Dashboard's tiles (and their share rings), the insight cards, and the
Outlook's and What if's projections: SVG drawn on the server, served as data URIs.

Lighter than a Plotly figure per card (a page can hold a dozen of them), and
static, since a card is a doorway to the indicator's interactive page.
"""
from __future__ import annotations

import base64
from typing import Sequence

W, H = 320.0, 96.0
PAD_X, PAD_TOP, PAD_BOTTOM = 6.0, 10.0, 18.0


def render(lines: Sequence[tuple[str, Sequence[int], Sequence[float]]], colors: Sequence[str], *, percent: bool = False) -> str:
    """Up to a few lines on shared axes; the first is drawn boldest with a soft fill beneath it."""
    points = [(x, y) for _, xs, ys in lines for x, y in zip(xs, ys)]
    if not points:
        return _uri(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {H:g}"></svg>')
    x0, x1 = min(p[0] for p in points), max(p[0] for p in points)
    y0, y1 = min(p[1] for p in points), max(p[1] for p in points)
    if percent:
        y0, y1 = max(0.0, y0 - 5), min(100.0, y1 + 5)
    else:
        y0 = min(y0, 0.0) if y0 >= 0 and y0 < 0.35 * y1 else y0  # anchor near-zero series at zero
    xspan, yspan = (x1 - x0) or 1, (y1 - y0) or 1
    sx = lambda x: PAD_X + (x - x0) / xspan * (W - 2 * PAD_X)  # noqa: E731
    sy = lambda y: PAD_TOP + (1 - (y - y0) / yspan) * (H - PAD_TOP - PAD_BOTTOM)  # noqa: E731

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {H:g}">',
        "<defs>",
        f'<linearGradient id="f" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{colors[0]}" stop-opacity="0.22"/>'
        f'<stop offset="1" stop-color="{colors[0]}" stop-opacity="0"/></linearGradient>',
        "</defs>",
        f'<line x1="{PAD_X}" y1="{H - PAD_BOTTOM:.1f}" x2="{W - PAD_X}" y2="{H - PAD_BOTTOM:.1f}" stroke="#b9b0a0" stroke-opacity="0.7"/>',
    ]
    for i, (_, xs, ys) in reversed(list(enumerate(lines))):  # first line last, so it sits on top
        if not xs:
            continue
        coords = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(xs, ys))
        color = colors[i % len(colors)]
        if i == 0:
            area = f"{sx(xs[0]):.1f},{H - PAD_BOTTOM:.1f} {coords} {sx(xs[-1]):.1f},{H - PAD_BOTTOM:.1f}"
            parts.append(f'<polygon points="{area}" fill="url(#f)"/>')
            parts.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>')
            cx, cy = sx(xs[-1]), sy(ys[-1])
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="{color}" fill-opacity="0.3"/>')
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3" fill="#fff" stroke="{color}" stroke-width="1.5"/>')
        else:
            parts.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="1.5" stroke-opacity="0.75" stroke-linejoin="round"/>')
    label = 'font-family="Franklin Gothic Medium, Libre Franklin, Arial, sans-serif" font-size="10.5" fill="#626a79"'
    parts.append(f'<text x="{PAD_X}" y="{H - 4}" {label}>{int(x0)}</text>')
    parts.append(f'<text x="{W - PAD_X}" y="{H - 4}" text-anchor="end" {label}>{int(x1)}</text>')
    parts.append("</svg>")
    return _uri("".join(parts))


def stat(xs: Sequence[int], ys: Sequence[float], *, line: str = "#9aa1ad", accent: str = "#2a5db0", height: float = 44.0) -> str:
    """A stat tile's sparkline: the history in a recessive grey, the latest point (the year the tile shows) in the accent."""
    if len(xs) < 2:
        return _uri(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {height:g}"></svg>')
    pad = 5.0
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    sx = lambda x: pad + (x - x0) / ((x1 - x0) or 1) * (W - 2 * pad)  # noqa: E731
    sy = lambda y: pad + (1 - (y - y0) / ((y1 - y0) or 1)) * (height - 2 * pad)  # noqa: E731
    coords = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(xs, ys))
    cx, cy = sx(xs[-1]), sy(ys[-1])
    return _uri(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {height:g}" preserveAspectRatio="none">'
        f'<polyline points="{coords}" fill="none" stroke="{line}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" '
        f'vector-effect="non-scaling-stroke"/>'
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{accent}" stroke="#fff" stroke-width="2"/></svg>')


def ring(value: float, *, accent: str = "#2a5db0", track: str = "#dbe3f1", size: float = 56.0) -> str:
    """A meter ring for one share out of 100 (a tile's "of households", "of bill payments"): the share as an arc over a
    track of the same hue, lighter (the dataviz meter, drawn round to sit beside a figure). Values are clamped to 0..100."""
    share = min(max(float(value), 0.0), 100.0) / 100.0
    r, c = size / 2 - 5, size / 2
    length = 2 * 3.14159265 * r
    return _uri(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size:g} {size:g}">'
        f'<circle cx="{c:g}" cy="{c:g}" r="{r:g}" fill="none" stroke="{track}" stroke-width="6"/>'
        f'<circle cx="{c:g}" cy="{c:g}" r="{r:g}" fill="none" stroke="{accent}" stroke-width="6" stroke-linecap="round" '
        f'stroke-dasharray="{share * length:.2f} {length:.2f}" transform="rotate(-90 {c:g} {c:g})"/></svg>')


def outlook(xs: Sequence[int], ys: Sequence[float], *, ahead: tuple | None = None, line: str = "#9aa1ad", accent: str = "#2a5db0",
            forecast: str = "#2a5db0", height: float = 52.0) -> str:
    """An insight's sparkline: the history in grey, the newest point in the accent (its direction's colour), and, when
    `ahead` is (year, value, low, high), a dashed step to next year's forecast with its likely range as a whisker, in the
    `forecast` colour."""
    if len(xs) < 2:
        return _uri(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {height:g}"></svg>')
    pad = 6.0
    allx = list(xs) + ([ahead[0]] if ahead else [])
    ally = list(ys) + ([ahead[2], ahead[3]] if ahead else [])
    x0, x1, y0, y1 = min(allx), max(allx), min(ally), max(ally)
    sx = lambda x: pad + (x - x0) / ((x1 - x0) or 1) * (W - 2 * pad)  # noqa: E731
    sy = lambda y: pad + (1 - (y - y0) / ((y1 - y0) or 1)) * (height - 2 * pad)  # noqa: E731
    coords = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(xs, ys))
    cx, cy = sx(xs[-1]), sy(ys[-1])
    extra = ""
    if ahead:
        fx, fy, lo, hi = sx(ahead[0]), sy(ahead[1]), sy(ahead[2]), sy(ahead[3])
        extra = (f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{fx:.1f}" y2="{fy:.1f}" stroke="{forecast}" stroke-width="2" stroke-dasharray="4 3" '
                 f'vector-effect="non-scaling-stroke"/>'
                 f'<line x1="{fx:.1f}" y1="{lo:.1f}" x2="{fx:.1f}" y2="{hi:.1f}" stroke="{forecast}" stroke-opacity="0.45" stroke-width="5" '
                 f'stroke-linecap="round" vector-effect="non-scaling-stroke"/>'
                 f'<circle cx="{fx:.1f}" cy="{fy:.1f}" r="3.5" fill="#fff" stroke="{forecast}" stroke-width="2"/>')
    return _uri(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {height:g}" preserveAspectRatio="none">'
        f'<polyline points="{coords}" fill="none" stroke="{line}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" '
        f'vector-effect="non-scaling-stroke"/>{extra}'
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{accent}" stroke="#fff" stroke-width="2"/></svg>')


def projection(xs: Sequence[int], ys: Sequence[float], fx: Sequence[int], fy: Sequence[float], lo: Sequence[float], hi: Sequence[float],
               *, accent: str = "#2a5db0", base: Sequence[float] | None = None, line: str = "#9aa1ad", height: float = 96.0) -> str:
    """A Topics-style small graph of a projection: the history in grey with a soft fill, the forecast continuing it in the
    accent over its shaded likely range, and, when `base` is given (a scenario), the series' own forecast dashed in grey."""
    if len(xs) < 2 or not fx:
        return _uri(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {height:g}"></svg>')
    allx = list(xs) + list(fx)
    ally = list(ys) + list(lo) + list(hi) + list(base or [])
    x0, x1, y0, y1 = min(allx), max(allx), min(ally), max(ally)
    y0 = min(y0, 0.0) if y0 >= 0 and y0 < 0.3 * y1 else y0
    pad_x, top, bottom = 6.0, 8.0, 14.0
    sx = lambda x: pad_x + (x - x0) / ((x1 - x0) or 1) * (W - 2 * pad_x)  # noqa: E731
    sy = lambda y: top + (1 - (y - y0) / ((y1 - y0) or 1)) * (height - top - bottom)  # noqa: E731
    hist = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in zip(xs, ys))
    floor = sy(y0)
    fill = f"{sx(xs[0]):.1f},{floor:.1f} {hist} {sx(xs[-1]):.1f},{floor:.1f}"
    joined_x, joined_y = [xs[-1], *fx], [ys[-1], *fy]
    band = " ".join(f"{sx(x):.1f},{sy(v):.1f}" for x, v in zip(fx, hi)) + " " + " ".join(f"{sx(x):.1f},{sy(v):.1f}" for x, v in zip(reversed(fx), reversed(lo)))
    ahead = " ".join(f"{sx(x):.1f},{sy(v):.1f}" for x, v in zip(joined_x, joined_y))
    own = ""
    if base:
        own = (f'<polyline points="{" ".join(f"{sx(x):.1f},{sy(v):.1f}" for x, v in zip([xs[-1], *fx], [ys[-1], *base]))}" fill="none" '
               f'stroke="{line}" stroke-width="2" stroke-dasharray="4 3" vector-effect="non-scaling-stroke"/>')
    ex, ey = sx(fx[-1]), sy(fy[-1])
    return _uri(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {height:g}" preserveAspectRatio="none">'
        f'<polygon points="{fill}" fill="{line}" fill-opacity="0.12"/>'
        f'<polyline points="{hist}" fill="none" stroke="{line}" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>'
        f'<polygon points="{band}" fill="{accent}" fill-opacity="0.16"/>{own}'
        f'<polyline points="{ahead}" fill="none" stroke="{accent}" stroke-width="2.5" stroke-dasharray="5 3" stroke-linejoin="round" '
        f'vector-effect="non-scaling-stroke"/>'
        f'<circle cx="{sx(xs[-1]):.1f}" cy="{sy(ys[-1]):.1f}" r="3.5" fill="#fff" stroke="{line}" stroke-width="2"/>'
        f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="4" fill="{accent}" stroke="#fff" stroke-width="2"/></svg>')


def _uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
