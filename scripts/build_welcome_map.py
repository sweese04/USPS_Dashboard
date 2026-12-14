"""Render the Welcome page's glass map of the United States into dashboard/assets/welcome/.

    python -m scripts.build_welcome_map          # downloads sources once into data/welcome_cache/

The outputs are committed, so the app never needs the network. Sources (all public domain):
- US state shapes: us-atlas 3.0.1 (US Census Bureau cartographic boundaries, 1:10m)
- Elevation: NOAA ETOPO1, through NOAA CoastWatch ERDDAP (etopo180)
- Lakes and rivers: Natural Earth 1:50m

Writes:
- relief.png   hill-shaded glass terrain, clipped to the land (transparent elsewhere)
- slab.svg     the land filled in pale cyan glass: stacked under the relief for the glass thickness, and used as a mask
- rim.svg      the coastline and borders with neighbours, as a glowing edge
- borders.svg  the state lines etched into the glass
"""
from __future__ import annotations

import io
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dashboard.welcome_map import ALASKA, CONUS, HAWAII, MAP_H, MAP_W, projection_for  # noqa: E402

CACHE = ROOT / "data" / "welcome_cache"
OUT = ROOT / "dashboard" / "assets" / "welcome"
SCALE = 2.2  # relief pixels per canvas unit (2200 x 1364)
EARTH_RADIUS = 6_371_000.0
EXAGGERATION = 14.0

STATES_URL = "https://unpkg.com/us-atlas@3.0.1/states-10m.json"
LAKES_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_lakes.geojson"
RIVERS_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_rivers_lake_centerlines.geojson"
ERDDAP = "https://coastwatch.pfeg.noaa.gov/erddap/griddap/etopo180.csv?altitude"
# name: (lat range, lon range, stride in 1-arc-minute cells)
DEM_BOXES = {
    "conus": ((24.0, 50.0), (-125.0, -66.0), 3),
    "alaska": ((51.0, 72.0), (-180.0, -129.0), 6),
    "hawaii": ((18.5, 22.5), (-161.0, -154.5), 1),
}
REGION_PROJ = {"conus": CONUS, "alaska": ALASKA, "hawaii": HAWAII}


def fetch(url: str, name: str) -> bytes:
    """Download `url` once into data/welcome_cache/<name> and return its bytes (later runs read the cached copy)."""
    path = CACHE / name
    if not path.exists():
        print(f"downloading {name} ...", flush=True)
        CACHE.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=600) as resp:
            path.write_bytes(resp.read())
    return path.read_bytes()


# -- geometry ----------------------------------------------------------------------


def decode_topojson(topo: dict) -> tuple[list[np.ndarray], list[dict]]:
    """Arcs as lon/lat arrays, and the states object's geometries."""
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        q = np.cumsum(np.array(arc, float), axis=0)
        arcs.append(np.column_stack([q[:, 0] * sx + tx, q[:, 1] * sy + ty]))
    return arcs, topo["objects"]["states"]["geometries"]


def polygons(geom: dict) -> list[list[list[int]]]:
    """A TopoJSON geometry's polygons, each a list of rings of arc indexes (empty for anything that isn't a polygon)."""
    return [geom["arcs"]] if geom["type"] == "Polygon" else geom["arcs"] if geom["type"] == "MultiPolygon" else []


def ring_points(arcs: list[np.ndarray], ring: list[int]) -> np.ndarray:
    """Join a ring's arcs into one array of points (a negative index means that arc reversed), dropping repeated joins."""
    parts = []
    for i in ring:
        pts = arcs[i] if i >= 0 else arcs[~i][::-1]
        parts.append(pts if not parts else pts[1:])
    return np.vstack(parts)


def keep_ring(lonlat: np.ndarray) -> bool:
    """Whether to draw a ring: everything except the Aleutian islands west of the 180th meridian."""
    return lonlat[:, 0].mean() < 0  # drop the Aleutian islands west of the 180th meridian


def svg_path(rings: list[np.ndarray], close: bool = True) -> str:
    """SVG path data (M ... L ... Z) for projected rings; `close=False` leaves them open (state lines)."""
    out = []
    for xy in rings:
        if len(xy) < 2:
            continue
        cmds = "L".join(f"{x:.1f} {y:.1f}" for x, y in xy)
        out.append(f"M{cmds}{'Z' if close else ''}")
    return "".join(out)


def write_svg(name: str, body: str) -> None:
    """Write an SVG of the map's size with `body` inside to dashboard/assets/welcome/<name>."""
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {MAP_W:g} {MAP_H:g}">{body}</svg>'
    (OUT / name).write_text(svg, encoding="utf-8")


# -- terrain -------------------------------------------------------------------------


def load_dem(name: str):
    """ETOPO1 elevation for one region (conus, alaska, hawaii) from NOAA's ERDDAP, as a latitude × longitude grid."""
    (lat0, lat1), (lon0, lon1), step = DEM_BOXES[name]
    query = urllib.parse.quote(f"[({lat0}):{step}:({lat1})][({lon0}):{step}:({lon1})]")
    raw = fetch(f"{ERDDAP}{query}", f"etopo_{name}.csv")
    data = np.loadtxt(io.BytesIO(raw), delimiter=",", skiprows=2)
    lats, lons = np.unique(data[:, 0]), np.unique(data[:, 1])
    grid = np.full((len(lats), len(lons)), np.nan)
    grid[np.searchsorted(lats, data[:, 0]), np.searchsorted(lons, data[:, 1])] = data[:, 2]
    return lats, lons, grid


def sample(lats, lons, grid, lon, lat):
    """Bilinear sample of the elevation grid at each (lon, lat)."""
    fy = np.interp(lat, lats, np.arange(len(lats)))
    fx = np.interp(lon, lons, np.arange(len(lons)))
    y0, x0 = np.floor(fy).astype(int), np.floor(fx).astype(int)
    y1, x1 = np.minimum(y0 + 1, len(lats) - 1), np.minimum(x0 + 1, len(lons) - 1)
    wy, wx = fy - y0, fx - x0
    top = grid[y0, x0] * (1 - wx) + grid[y0, x1] * wx
    bottom = grid[y1, x0] * (1 - wx) + grid[y1, x1] * wx
    return top * (1 - wy) + bottom * wy


def hillshade(elev: np.ndarray, metres_per_px: np.ndarray, azimuth=315.0, altitude=40.0) -> np.ndarray:
    """Shade elevation as lit from `azimuth` / `altitude` degrees (0 dark to 1 lit), with vertical exaggeration."""
    gy, gx = np.gradient(elev)
    gx, gy = gx * EXAGGERATION / metres_per_px, gy * EXAGGERATION / metres_per_px
    slope = np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(360 - azimuth + 90), np.radians(altitude)
    shade = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    return np.clip(shade, 0, 1)


def main() -> None:
    """Download the shapes and elevation, project the 50 states and DC (Alaska and Hawaii inset), and write the terrain,
    outline and state-line images the Welcome page uses."""
    OUT.mkdir(parents=True, exist_ok=True)
    topo = json.loads(fetch(STATES_URL, "states-10m.json"))
    arcs, states = decode_topojson(topo)
    states = [s for s in states if s.get("id") and int(s["id"]) <= 56]  # the 50 states and DC, no territories

    # Project each state's rings with its own projection; count how many states use each arc.
    land_rings, region_rings = [], {"conus": [], "alaska": [], "hawaii": []}
    arc_use, arc_proj = {}, {}
    for state in states:
        proj = projection_for(state["id"])
        region = "alaska" if state["id"] == "02" else "hawaii" if state["id"] == "15" else "conus"
        for poly in polygons(state):
            for k, ring in enumerate(poly):
                lonlat = ring_points(arcs, ring)
                if not keep_ring(lonlat):
                    continue
                x, y = proj(lonlat[:, 0], lonlat[:, 1])
                xy = np.column_stack([x, y])
                land_rings.append(xy)
                region_rings[region].append((xy, k == 0))
                for i in ring:
                    j = i if i >= 0 else ~i
                    arc_use[j] = arc_use.get(j, 0) + 1
                    arc_proj[j] = proj

    def arc_xy(j):
        """Arc `j` projected with the projection of the state that uses it, or None for an arc that isn't drawn."""
        pts = arcs[j]
        if not keep_ring(pts):
            return None
        x, y = arc_proj[j](pts[:, 0], pts[:, 1])
        return np.column_stack([x, y])

    outer = [xy for j, n in arc_use.items() if n == 1 and (xy := arc_xy(j)) is not None]
    inner = [xy for j, n in arc_use.items() if n >= 2 and (xy := arc_xy(j)) is not None]

    land = svg_path(land_rings)
    write_svg("slab.svg", f'<path d="{land}" fill="#6fcfff" fill-rule="evenodd"/>')
    write_svg(
        "rim.svg",
        '<defs><filter id="g" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="2.2"/></filter></defs>'
        f'<path d="{svg_path(outer, close=False)}" fill="none" stroke="#5fe3ff" stroke-width="3.2" stroke-opacity="0.55" filter="url(#g)" stroke-linejoin="round"/>'
        f'<path d="{svg_path(outer, close=False)}" fill="none" stroke="#e8fbff" stroke-width="0.9" stroke-opacity="0.95" stroke-linejoin="round"/>',
    )
    write_svg(
        "borders.svg",
        f'<path d="{svg_path(inner, close=False)}" fill="none" stroke="#cfefff" stroke-width="0.55" stroke-opacity="0.42" stroke-linejoin="round"/>',
    )

    # -- relief raster ------------------------------------------------------------
    w, h = int(MAP_W * SCALE), int(MAP_H * SCALE)
    elev = np.full((h, w), np.nan)
    metres = np.ones((h, w))
    land_mask = np.zeros((h, w), bool)
    ys, xs = np.mgrid[0:h, 0:w]
    cx, cy = (xs + 0.5) / SCALE, (ys + 0.5) / SCALE
    for region, rings in region_rings.items():
        mask_img = Image.new("L", (w, h), 0)
        draw = ImageDraw.Draw(mask_img)
        for xy, exterior in rings:
            draw.polygon([(float(x * SCALE), float(y * SCALE)) for x, y in xy], fill=255 if exterior else 0)
        mask = np.asarray(mask_img) > 127
        land_mask |= mask
        proj = REGION_PROJ[region]
        lon, lat = proj.invert(cx[mask], cy[mask])
        lats, lons, grid = load_dem(region)
        elev[mask] = sample(lats, lons, grid, lon, lat)
        metres[mask] = EARTH_RADIUS / (proj.scale * SCALE)
        print(f"{region}: {mask.sum():,} px, elevation {np.nanmin(elev[mask]):.0f}..{np.nanmax(elev[mask]):.0f} m", flush=True)

    # Water: Natural Earth lakes and the larger rivers, drawn in canvas space.
    water = Image.new("L", (w, h), 0)
    rivers = Image.new("L", (w, h), 0)
    wd, rd = ImageDraw.Draw(water), ImageDraw.Draw(rivers)

    def project_lonlat(coords):
        """Project a list of lon/lat points with the projection of the region they fall in (Alaska, Hawaii or the lower 48)."""
        pts = np.asarray(coords, float)[:, :2]
        lon, lat = pts[:, 0], pts[:, 1]
        if lat.mean() > 50 and lon.mean() < -129:
            proj = ALASKA
        elif lat.mean() < 25 and lon.mean() < -150:
            proj = HAWAII
        elif -126 < lon.mean() < -66 and 24 < lat.mean() < 50:
            proj = CONUS
        else:
            return None
        x, y = proj(lon, lat)
        return [(float(a * SCALE), float(b * SCALE)) for a, b in zip(x, y)]

    for feat in json.loads(fetch(LAKES_URL, "ne_50m_lakes.geojson"))["features"]:
        geom = feat["geometry"]
        for poly in ([geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]):
            pts = project_lonlat(poly[0])
            if pts and len(pts) > 2:
                wd.polygon(pts, fill=255)
    for feat in json.loads(fetch(RIVERS_URL, "ne_50m_rivers_lake_centerlines.geojson"))["features"]:
        if (feat["properties"].get("scalerank") or 9) > 6:
            continue
        geom = feat["geometry"]
        for line in ([geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]):
            pts = project_lonlat(line)
            if pts and len(pts) > 1:
                rd.line(pts, fill=255, width=2)
    water_mask = (np.asarray(water) > 127) & land_mask
    river = np.asarray(rivers.filter(ImageFilter.GaussianBlur(0.8)), float) / 255 * land_mask

    # -- glass shading ------------------------------------------------------------
    filled = np.where(np.isnan(elev), 0, np.maximum(elev, 0))
    shade = hillshade(filled, metres)
    height = np.clip(filled / 3200, 0, 1) ** 0.6           # 0 coast .. 1 high peaks
    lit = shade[..., None]

    deep = np.array([12, 34, 74], float)       # lowland glass: deep blue
    frost = np.array([150, 205, 255], float)   # high ground: frosted ice
    rgb = deep + (frost - deep) * height[..., None]
    rgb = rgb * (0.38 + 0.95 * lit) + 255 * np.clip(lit - 0.82, 0, 1) * 1.6  # specular on lit slopes
    alpha = 0.62 + 0.30 * height + 0.10 * shade

    # Water panes: darker, clearer glass with a faint cyan sheen; rivers as thin light lines.
    rgb[water_mask] = np.array([6, 22, 48]) + np.array([20, 70, 110]) * shade[water_mask, None] * 0.4
    alpha[water_mask] = 0.55
    rgb = rgb * (1 - river[..., None] * 0.7) + np.array([110, 220, 255]) * river[..., None] * 0.7

    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.where(land_mask, np.clip(alpha * 255, 0, 255), 0).astype(np.uint8)
    Image.fromarray(rgba, "RGBA").save(OUT / "relief.png", optimize=True)
    for name in ("relief.png", "slab.svg", "rim.svg", "borders.svg"):
        print(f"wrote {name}: {(OUT / name).stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
