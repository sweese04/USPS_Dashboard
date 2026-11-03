"""Map geometry for the Welcome page: the projection and the cities that light up.

The page shows a decorative glass map of the United States; nothing on it comes
from the survey data. `scripts/build_welcome_map.py` uses the projection here to
render the terrain and outline images into `assets/welcome/`, and the page uses
it to place the city lights, so both line up.

The canvas is MAP_W x MAP_H units. The lower 48 use an Albers equal-area conic
(the USGS parameters) fitted to the canvas; Alaska and Hawaii sit as insets in
the lower left, Alaska at a reduced scale, as on most national maps.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

MAP_W, MAP_H = 1000.0, 620.0


@dataclass(frozen=True)
class Albers:
    """Spherical Albers equal-area conic, then a scale and offset onto the canvas."""

    lat1: float
    lat2: float
    lon0: float
    lat0: float
    scale: float = 1.0
    dx: float = 0.0
    dy: float = 0.0

    def _consts(self):
        p1, p2, p0 = (math.radians(v) for v in (self.lat1, self.lat2, self.lat0))
        n = (math.sin(p1) + math.sin(p2)) / 2
        c = math.cos(p1) ** 2 + 2 * n * math.sin(p1)
        rho0 = math.sqrt(c - 2 * n * math.sin(p0)) / n
        return n, c, rho0

    def raw(self, lon, lat):
        """Unscaled projection; y grows northward."""
        n, c, rho0 = self._consts()
        lon, lat = np.radians(np.asarray(lon, float)), np.radians(np.asarray(lat, float))
        rho = np.sqrt(c - 2 * n * np.sin(lat)) / n
        theta = n * (lon - math.radians(self.lon0))
        return rho * np.sin(theta), rho0 - rho * np.cos(theta)

    def __call__(self, lon, lat):
        """Canvas coordinates (y grows downward)."""
        x, y = self.raw(lon, lat)
        return x * self.scale + self.dx, -y * self.scale + self.dy

    def invert(self, x, y):
        """Canvas coordinates back to (lon, lat) in degrees."""
        n, c, rho0 = self._consts()
        px = (np.asarray(x, float) - self.dx) / self.scale
        py = -(np.asarray(y, float) - self.dy) / self.scale
        rho = np.hypot(px, rho0 - py)
        theta = np.arctan2(px, rho0 - py)
        lat = np.degrees(np.arcsin(np.clip((c - (rho * n) ** 2) / (2 * n), -1, 1)))
        return np.degrees(theta / n) + self.lon0, lat

    def fitted(self, lon_range, lat_range, box) -> "Albers":
        """The same projection scaled so the lon/lat box fills `box` (x0, y0, x1, y1), centred."""
        lons = np.linspace(*lon_range, 60)
        lats = np.linspace(*lat_range, 60)
        grid_lon, grid_lat = np.meshgrid(lons, lats)
        x, y = self.raw(grid_lon, grid_lat)
        x0, y0, x1, y1 = box
        k = min((x1 - x0) / (x.max() - x.min()), (y1 - y0) / (y.max() - y.min()))
        dx = (x0 + x1) / 2 - k * (x.max() + x.min()) / 2
        dy = (y0 + y1) / 2 + k * (y.max() + y.min()) / 2
        return Albers(self.lat1, self.lat2, self.lon0, self.lat0, k, dx, dy)


# Lower 48, fitted to most of the canvas.
CONUS = Albers(29.5, 45.5, -96.0, 23.0).fitted((-124.8, -66.9), (24.4, 49.4), (40, 24, 960, 560))
# Alaska at about a third of the lower 48's scale, Hawaii at the same scale, both lower left.
ALASKA = Albers(55.0, 65.0, -154.0, 50.0).fitted((-170.0, -130.0), (51.2, 71.4), (20, 440, 230, 600))
HAWAII = Albers(8.0, 18.0, -157.0, 3.0).fitted((-160.3, -154.8), (18.9, 22.3), (240, 520, 340, 590))

# FIPS codes of the states drawn with an inset projection.
INSETS = {"02": ALASKA, "15": HAWAII}


def projection_for(state_id: str) -> Albers:
    """The map projection for a state (Alaska and Hawaii are insets with their own)."""
    return INSETS.get(state_id, CONUS)


# Large cities and the main USPS network hubs, (name, lon, lat, tier): tier 1 glows brightest and is labelled.
CITIES = [
    ("New York", -74.01, 40.71, 1), ("Los Angeles", -118.24, 34.05, 1), ("Chicago", -87.63, 41.88, 1),
    ("Houston", -95.37, 29.76, 1), ("Phoenix", -112.07, 33.45, 2), ("Philadelphia", -75.17, 39.95, 2),
    ("San Antonio", -98.49, 29.42, 2), ("San Diego", -117.16, 32.72, 2), ("Dallas", -96.80, 32.78, 1),
    ("San Francisco", -122.42, 37.77, 1), ("Seattle", -122.33, 47.61, 1), ("Denver", -104.99, 39.74, 1),
    ("Washington", -77.04, 38.91, 1), ("Boston", -71.06, 42.36, 2), ("Atlanta", -84.39, 33.75, 1),
    ("Miami", -80.19, 25.76, 1), ("Minneapolis", -93.27, 44.98, 2), ("Detroit", -83.05, 42.33, 2),
    ("Portland", -122.68, 45.52, 2), ("Las Vegas", -115.14, 36.17, 2), ("Salt Lake City", -111.89, 40.76, 2),
    ("Kansas City", -94.58, 39.10, 2), ("St. Louis", -90.20, 38.63, 2), ("Nashville", -86.78, 36.16, 2),
    ("Charlotte", -80.84, 35.23, 2), ("New Orleans", -90.07, 29.95, 2), ("Memphis", -90.05, 35.15, 2),
    ("Albuquerque", -106.65, 35.08, 3), ("Oklahoma City", -97.52, 35.47, 3), ("Omaha", -95.93, 41.26, 3),
    ("Indianapolis", -86.16, 39.77, 3), ("Columbus", -82.99, 39.96, 3), ("Pittsburgh", -79.99, 40.44, 3),
    ("Cleveland", -81.69, 41.50, 3), ("Tampa", -82.46, 27.95, 3), ("Orlando", -81.38, 28.54, 3),
    ("Raleigh", -78.64, 35.78, 3), ("Boise", -116.20, 43.62, 3), ("Billings", -108.50, 45.78, 3),
    ("El Paso", -106.49, 31.76, 3), ("Sacramento", -121.49, 38.58, 3), ("Spokane", -117.43, 47.66, 3),
    ("Milwaukee", -87.91, 43.04, 3), ("Jacksonville", -81.66, 30.33, 3), ("Louisville", -85.76, 38.25, 3),
    ("Anchorage", -149.90, 61.22, 2), ("Fairbanks", -147.72, 64.84, 3), ("Honolulu", -157.86, 21.31, 2),
]

# Pairs of cities joined by a faint arc of light (decorative, not mail flows).
ROUTES = [
    ("Los Angeles", "Chicago"), ("Chicago", "New York"), ("Dallas", "Atlanta"), ("Seattle", "Denver"),
    ("Denver", "Kansas City"), ("Atlanta", "Washington"), ("San Francisco", "Salt Lake City"),
    ("Houston", "Miami"), ("Minneapolis", "Chicago"), ("Phoenix", "Dallas"),
]


def city_position(lon: float, lat: float) -> tuple[float, float]:
    """A city's canvas position, using the inset projection when it's in Alaska or Hawaii."""
    proj = ALASKA if lat > 50 else HAWAII if lon < -150 and lat < 25 else CONUS
    x, y = proj(lon, lat)
    return float(x), float(y)
