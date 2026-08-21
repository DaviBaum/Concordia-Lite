"""User-declared zoning rules and the derived buildable envelope.

The rules are inputs, not lookups: no jurisdictional zoning database is
consulted.  The setback model is simplified — the front setback applies along
the road-facing parcel edge and the general setback applies elsewhere — and is
recorded as such in every report.
"""

from __future__ import annotations

import math

from pydantic import Field
from shapely.geometry import Polygon  # type: ignore[import-untyped]

from concordia.kernel.models import FrozenModel

from .parcel import ParcelModel


class ZoningRules(FrozenModel):
    front_setback_m: float = Field(default=5.0, ge=0.0)
    side_setback_m: float = Field(default=3.0, ge=0.0)
    rear_setback_m: float = Field(default=5.0, ge=0.0)
    max_height_m: float = Field(default=24.0, gt=0.0)
    max_far: float = Field(default=3.0, gt=0.0)
    max_coverage: float = Field(default=0.6, gt=0.0, le=1.0)
    floor_height_m: float = Field(default=3.6, gt=0.0)

    @property
    def max_floors(self) -> int:
        return max(1, int(self.max_height_m / self.floor_height_m))


class BuildableEnvelope(FrozenModel):
    exterior: tuple[tuple[float, float], ...]
    area_m2: float
    parcel_area_m2: float
    max_gfa_m2: float
    max_footprint_m2: float

    def polygon(self) -> Polygon:
        return Polygon(self.exterior)


def buildable_envelope(parcel: ParcelModel, rules: ZoningRules) -> BuildableEnvelope:
    lot = parcel.polygon()
    general = min(rules.side_setback_m, rules.rear_setback_m)
    inset = lot.buffer(-general, join_style="mitre")
    if inset.is_empty:
        raise ValueError("setbacks consume the entire parcel")

    # Push the road-facing boundary further back by the remaining front setback,
    # and the opposite boundary by the remaining rear setback, via half-plane cuts
    # perpendicular to the frontage bearing.
    bearing = math.radians(parcel.frontage_bearing_deg)
    vx, vy = -math.sin(bearing), math.cos(bearing)  # depth axis (away from road)
    depths = [x * vx + y * vy for x, y in parcel.exterior]
    lo, hi = min(depths), max(depths)
    front_extra = max(0.0, rules.front_setback_m - general)
    rear_extra = max(0.0, rules.rear_setback_m - general)
    span = 10_000.0
    if front_extra > 0.0:
        inset = inset.difference(_half_plane(vx, vy, lo, lo + general + front_extra, span))
    if rear_extra > 0.0:
        inset = inset.difference(_half_plane(vx, vy, hi - general - rear_extra, hi, span))
    if inset.is_empty:
        raise ValueError("setbacks consume the entire parcel")
    if inset.geom_type == "MultiPolygon":
        inset = max(inset.geoms, key=lambda geom: geom.area)
    exterior = tuple((round(x, 4), round(y, 4)) for x, y in inset.exterior.coords[:-1])
    return BuildableEnvelope(
        exterior=exterior,
        area_m2=round(inset.area, 3),
        parcel_area_m2=round(lot.area, 3),
        max_gfa_m2=round(lot.area * rules.max_far, 3),
        max_footprint_m2=round(lot.area * rules.max_coverage, 3),
    )


def _half_plane(vx: float, vy: float, lo: float, hi: float, span: float) -> Polygon:
    """Rectangle covering depth-band [lo, hi] along axis (vx, vy), unbounded laterally."""

    ux, uy = vy, -vx
    corners = []
    for depth, lateral in ((lo, -span), (lo, span), (hi, span), (hi, -span)):
        corners.append((depth * vx + lateral * ux, depth * vy + lateral * uy))
    return Polygon(corners)
