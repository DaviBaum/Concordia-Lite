"""Parcel resolution in the local site frame.

Two provenance classes are supported and always labeled explicitly:

1. ``provided_geojson`` — an authoritative parcel polygon supplied by the user
   (GeoJSON in WGS84 longitude/latitude coordinates).
2. ``assumed_rectangle`` — no cadastral source is available, so a rectangular
   lot of the requested frontage and depth is synthesized at the geocoded
   point, oriented to the nearest mapped road.  This is a stand-in, never a
   legal boundary.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from shapely.geometry import Polygon, shape  # type: ignore[import-untyped]

from concordia.kernel.models import FrozenModel

from .geodata import SiteContext


class ParcelModel(FrozenModel):
    provenance: str
    exterior: tuple[tuple[float, float], ...]
    frontage_bearing_deg: float
    front_road_name: str

    def polygon(self) -> Polygon:
        return Polygon(self.exterior)


def _nearest_road_bearing(context: SiteContext) -> tuple[float, str]:
    """Bearing (radians CCW from +x/east) of the nearest road segment to the origin."""

    best_distance = math.inf
    best_bearing = 0.0
    best_name = "unmapped road"
    for road in context.roads:
        if road.highway in {"footway", "path", "steps", "cycleway", "service"}:
            continue
        for (ax, ay), (bx, by) in zip(road.points, road.points[1:], strict=False):
            mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
            distance = math.hypot(mx, my)
            if distance < best_distance:
                best_distance = distance
                best_bearing = math.atan2(by - ay, bx - ax)
                best_name = road.name or road.highway
    return best_bearing, best_name


def synthesize_parcel(
    context: SiteContext, *, frontage_m: float = 40.0, depth_m: float = 32.0
) -> ParcelModel:
    bearing, road_name = _nearest_road_bearing(context)
    ux, uy = math.cos(bearing), math.sin(bearing)  # along the road (frontage axis)
    vx, vy = -uy, ux  # into the lot (depth axis)
    half = frontage_m / 2.0
    corners = (
        (-half * ux, -half * uy),
        (half * ux, half * uy),
        (half * ux + depth_m * vx, half * uy + depth_m * vy),
        (-half * ux + depth_m * vx, -half * uy + depth_m * vy),
    )
    return ParcelModel(
        provenance="assumed_rectangle",
        exterior=tuple((round(x, 4), round(y, 4)) for x, y in corners),
        frontage_bearing_deg=math.degrees(bearing) % 360.0,
        front_road_name=road_name,
    )


def load_parcel_geojson(path: Path, context: SiteContext) -> ParcelModel:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("type") == "FeatureCollection":
        geometry = payload["features"][0]["geometry"]
    elif payload.get("type") == "Feature":
        geometry = payload["geometry"]
    else:
        geometry = payload
    polygon = shape(geometry)
    if polygon.geom_type == "MultiPolygon":
        polygon = max(polygon.geoms, key=lambda geom: geom.area)
    if polygon.geom_type != "Polygon":
        raise ValueError(f"parcel GeoJSON must be polygonal, got {polygon.geom_type}")
    exterior = tuple(
        context.frame.to_local(latitude, longitude)
        for longitude, latitude in polygon.exterior.coords[:-1]
    )
    bearing, road_name = _nearest_road_bearing(context)
    return ParcelModel(
        provenance="provided_geojson",
        exterior=tuple((round(x, 4), round(y, 4)) for x, y in exterior),
        frontage_bearing_deg=math.degrees(bearing) % 360.0,
        front_road_name=road_name,
    )
