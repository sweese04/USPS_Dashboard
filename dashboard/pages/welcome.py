"""Welcome: a full-screen glass map of the United States that opens onto the dashboard.

Decorative only: the terrain, state lines and city lights don't come from the survey
data. The images are rendered by `scripts/build_welcome_map.py`; this module stacks
them into a tilted glass slab, and `assets/welcome.js` plays the entrance (click,
scroll or press Enter) before navigating to the Overview (Topics, for viewer accounts).
"""
from __future__ import annotations

import urllib.parse
from functools import lru_cache

import dash
from dash import Dash, dcc, html

from dashboard import auth
from dashboard.welcome_map import CITIES, MAP_H, MAP_W, ROUTES, city_position

PATH = "/"
NAME = "Welcome"
ICON = "◇"
SECTION = "Explore"
PERMISSION = "explore"

ENTER_HREF = "/overview"
VIEWER_HREF = "/topics"  # viewers can't open the Overview
SLAB_LAYERS = 14  # stacked copies of the land shape that make the glass edge


def layout(**_kwargs) -> html.Div:
    asset = lambda name: dash.get_asset_url(f"welcome/{name}")  # noqa: E731
    plane = [
        *[html.Img(src=asset("slab.svg"), className="wm-slab", style={"--layer": i}, alt="") for i in range(SLAB_LAYERS, 0, -1)],
        html.Img(src=asset("relief.png"), className="wm-relief", alt=""),
        html.Img(src=asset("borders.svg"), className="wm-borders", alt=""),
        html.Div(className="wm-sheen", style={"--mask": f"url({asset('slab.svg')})"}),
        html.Img(src=_routes_svg(), className="wm-routes", alt=""),
        html.Img(src=asset("rim.svg"), className="wm-rim", alt=""),
        html.Div([_city(*c) for c in CITIES], className="wm-cities"),
    ]
    return html.Div(
        [
            html.Div([html.Div(className="wm-stars"), html.Div(className="wm-aurora")], className="wm-sky", **{"aria-hidden": "true"}),
            html.Div(
                # rig: arrival and the dive on entering; float: slow idle drift; plane: the tilt, plus pointer parallax.
                html.Div(html.Div([html.Div(className="wm-glow"), html.Div(plane, className="wm-plane")], className="wm-float"), className="wm-rig"),
                className="wm-camera",
                role="img",
                **{"aria-label": "A glass relief map of the United States with its cities lit up"},
            ),
            html.Div(
                [
                    html.Div("United States Postal Service", className="wm-eyebrow"),
                    html.H1(["Household ", html.Span("Diary Study", className="wm-title-accent")], className="wm-title"),
                    html.P("Four decades of how America's households send and receive mail.", className="wm-subtitle"),
                    html.Button(
                        [html.Span("Enter dashboard"), html.Span("→", className="wm-enter-arrow", **{"aria-hidden": "true"})],
                        id="welcome-enter", className="wm-enter", type="button",
                    ),
                    html.Div(
                        [html.Span(className="wm-mouse", **{"aria-hidden": "true"}), "Click or scroll to enter"],
                        className="wm-hint",
                    ),
                ],
                className="wm-hero",
            ),
            dcc.Link("Overview", href=ENTER_HREF if auth.can("workspace") else VIEWER_HREF, id="welcome-go", className="wm-go"),
        ],
        id="welcome",
        className="welcome",
    )


def register_callbacks(app: Dash, repo) -> None:
    """Nothing server-side: the entrance runs in assets/welcome.js."""


def _city(name: str, lon: float, lat: float, tier: int) -> html.Div:
    x, y = city_position(lon, lat)
    parts = [html.Span(className="wm-city-beam"), html.Span(className="wm-city-dot")]
    if tier == 1:
        parts.append(html.Span(name, className="wm-city-label"))
    return html.Div(
        parts,
        className=f"wm-city tier-{tier}",
        style={"left": f"{100 * x / MAP_W:.2f}%", "top": f"{100 * y / MAP_H:.2f}%", "--delay": f"{(x / MAP_W) * 1.4:.2f}s"},
        title=name,
    )


@lru_cache(maxsize=1)
def _routes_svg() -> str:
    """Faint arcs of light between some of the big cities, as an SVG data URI (animates on its own)."""
    where = {name: city_position(lon, lat) for name, lon, lat, _ in CITIES}
    paths = []
    for i, (a, b) in enumerate(ROUTES):
        (x1, y1), (x2, y2) = where[a], where[b]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2 - abs(x2 - x1) * 0.18  # bow the arc northward
        d = f"M{x1:.1f} {y1:.1f}Q{mx:.1f} {my:.1f} {x2:.1f} {y2:.1f}"
        paths.append(f'<path d="{d}" class="r" style="animation-delay:{i * 0.7:.1f}s"/>')
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {MAP_W:g} {MAP_H:g}">'
        "<style>"
        ".b{fill:none;stroke:#7fe6ff;stroke-width:0.7;stroke-opacity:0.18}"
        ".r{fill:none;stroke:#bff4ff;stroke-width:1.4;stroke-linecap:round;stroke-dasharray:40 400;stroke-dashoffset:440;"
        "animation:f 7s linear infinite;filter:drop-shadow(0 0 2px #5fe3ff)}"
        "@keyframes f{to{stroke-dashoffset:0}}"
        "@media (prefers-reduced-motion:reduce){.r{animation:none;stroke-dasharray:none;stroke-opacity:.3}}"
        "</style>"
        + "".join(p.replace('class="r"', 'class="b"', 1).replace(' style="', ' data-s="', 1) for p in paths)
        + "".join(paths)
        + "</svg>"
    )
    return "data:image/svg+xml;charset=utf-8," + urllib.parse.quote(svg)
