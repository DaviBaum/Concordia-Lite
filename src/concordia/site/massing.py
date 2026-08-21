"""Deterministic massing generation inside the buildable envelope.

Massings are assembled from rectangular wings on the frontage-aligned axis of
the envelope: bars, L, U, courtyard, and a compact tower.  Every candidate is
screened against the declared height, coverage, and FAR limits.  Generation is
fully deterministic for a given envelope and rule set.
"""

from __future__ import annotations

from shapely import affinity  # type: ignore[import-untyped]
from shapely.geometry import Polygon, box  # type: ignore[import-untyped]
from shapely.ops import unary_union  # type: ignore[import-untyped]

from concordia.kernel.models import FrozenModel

from .parcel import ParcelModel
from .zoning import BuildableEnvelope, ZoningRules

WING_DEPTH_M = 16.0
MIN_WING_LENGTH_M = 18.0
COURT_MIN_M = 12.0


class Wing(FrozenModel):
    """Axis-aligned rectangle in the frontage frame (u along road, v into the lot)."""

    u_min: float
    v_min: float
    u_max: float
    v_max: float

    @property
    def length(self) -> float:
        return max(self.u_max - self.u_min, self.v_max - self.v_min)

    @property
    def depth(self) -> float:
        return min(self.u_max - self.u_min, self.v_max - self.v_min)


class MassingCandidate(FrozenModel):
    name: str
    typology: str
    floors: int
    floor_height_m: float
    wings: tuple[Wing, ...]
    footprint_exterior: tuple[tuple[float, float], ...]
    footprint_holes: tuple[tuple[tuple[float, float], ...], ...]
    footprint_area_m2: float
    gfa_m2: float
    far: float
    coverage: float
    height_m: float

    def footprint_polygon(self) -> Polygon:
        return Polygon(self.footprint_exterior, [list(hole) for hole in self.footprint_holes])


def _inscribed_rectangle(envelope_uv: Polygon) -> tuple[float, float, float, float]:
    """Largest centered axis-aligned rectangle inside the envelope (binary search)."""

    u_min, v_min, u_max, v_max = envelope_uv.bounds
    cu, cv = (u_min + u_max) / 2.0, (v_min + v_max) / 2.0
    hu, hv = (u_max - u_min) / 2.0, (v_max - v_min) / 2.0
    lo, hi = 0.0, 1.0
    for _ in range(28):
        mid = (lo + hi) / 2.0
        candidate = box(cu - hu * mid, cv - hv * mid, cu + hu * mid, cv + hv * mid)
        if envelope_uv.buffer(0.05).contains(candidate):
            lo = mid
        else:
            hi = mid
    return cu - hu * lo, cv - hv * lo, cu + hu * lo, cv + hv * lo


def _wing_union(wings: tuple[Wing, ...]) -> Polygon:
    shapes = [box(w.u_min, w.v_min, w.u_max, w.v_max) for w in wings]
    merged = unary_union(shapes)
    if merged.geom_type == "MultiPolygon":
        merged = max(merged.geoms, key=lambda geom: geom.area)
    return merged


def _typologies(
    u_min: float, v_min: float, u_max: float, v_max: float
) -> tuple[tuple[str, tuple[Wing, ...]], ...]:
    width = u_max - u_min
    depth = v_max - v_min
    wing = min(WING_DEPTH_M, depth)
    results: list[tuple[str, tuple[Wing, ...]]] = []
    if width < MIN_WING_LENGTH_M or wing < 10.0:
        return ()
    front = Wing(u_min=u_min, v_min=v_min, u_max=u_max, v_max=v_min + wing)
    results.append(("bar", (front,)))
    if depth >= wing + COURT_MIN_M:
        side = Wing(u_min=u_min, v_min=v_min, u_max=u_min + wing, v_max=v_max)
        results.append(("L", (front, side)))
        if width >= 2.0 * wing + COURT_MIN_M:
            other = Wing(u_min=u_max - wing, v_min=v_min, u_max=u_max, v_max=v_max)
            results.append(("U", (front, side, other)))
            if depth >= 2.0 * wing + COURT_MIN_M:
                rear = Wing(u_min=u_min, v_min=v_max - wing, u_max=u_max, v_max=v_max)
                results.append(("courtyard", (front, side, other, rear)))
    tower_side = min(32.0, width, depth)
    if tower_side >= MIN_WING_LENGTH_M:
        cu, cv = (u_min + u_max) / 2.0, (v_min + v_max) / 2.0
        half = tower_side / 2.0
        results.append(
            ("tower", (Wing(u_min=cu - half, v_min=cv - half, u_max=cu + half, v_max=cv + half),))
        )
    return tuple(results)


def generate_massings(
    parcel: ParcelModel, envelope: BuildableEnvelope, rules: ZoningRules
) -> tuple[MassingCandidate, ...]:
    bearing = parcel.frontage_bearing_deg
    envelope_uv = affinity.rotate(envelope.polygon(), -bearing, origin=(0.0, 0.0))
    u_min, v_min, u_max, v_max = _inscribed_rectangle(envelope_uv)
    candidates: list[MassingCandidate] = []
    for typology, wings in _typologies(u_min, v_min, u_max, v_max):
        footprint_uv = _wing_union(wings)
        area = footprint_uv.area
        if area <= 0.0 or area > envelope.max_footprint_m2 + 1e-6:
            continue
        far_floor_cap = int(envelope.max_gfa_m2 / area)
        top = min(rules.max_floors, max(1, far_floor_cap))
        floor_options = sorted({top, max(1, round(top * 0.6)), max(1, round(top * 0.35))})
        for floors in floor_options:
            footprint_world = affinity.rotate(footprint_uv, bearing, origin=(0.0, 0.0))
            exterior = tuple(
                (round(x, 4), round(y, 4)) for x, y in footprint_world.exterior.coords[:-1]
            )
            holes = tuple(
                tuple((round(x, 4), round(y, 4)) for x, y in ring.coords[:-1])
                for ring in footprint_world.interiors
            )
            gfa = area * floors
            candidates.append(
                MassingCandidate(
                    name=f"{typology}-{floors:02d}f",
                    typology=typology,
                    floors=floors,
                    floor_height_m=rules.floor_height_m,
                    wings=wings,
                    footprint_exterior=exterior,
                    footprint_holes=holes,
                    footprint_area_m2=round(area, 2),
                    gfa_m2=round(gfa, 2),
                    far=round(gfa / envelope.parcel_area_m2, 3),
                    coverage=round(area / envelope.parcel_area_m2, 3),
                    height_m=round(floors * rules.floor_height_m, 2),
                )
            )
    unique: dict[str, MassingCandidate] = {}
    for candidate in candidates:
        unique.setdefault(candidate.name, candidate)
    return tuple(sorted(unique.values(), key=lambda item: (item.typology, item.floors)))
