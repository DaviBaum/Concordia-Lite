"""Conservative rectilinear geometry helpers for routing and verification."""

from __future__ import annotations

import math

from concordia.kernel.units import q
from concordia.representation.service_bay import Box, Point3D


def inflate_box(box: Box, distance_m: float) -> Box:
    lo = box.minimum.meters()
    hi = box.maximum.meters()
    return Box(
        stable_id=box.stable_id,
        minimum=Point3D(
            x=q(lo[0] - distance_m, "m"),
            y=q(lo[1] - distance_m, "m"),
            z=q(lo[2] - distance_m, "m"),
        ),
        maximum=Point3D(
            x=q(hi[0] + distance_m, "m"),
            y=q(hi[1] + distance_m, "m"),
            z=q(hi[2] + distance_m, "m"),
        ),
        penetrable=box.penetrable,
        semantic_role=box.semantic_role,
    )


def segment_intersects_box(a: Point3D, b: Point3D, box: Box) -> bool:
    """Slab intersection test, including boundary contact as an intersection."""

    p0 = a.meters()
    p1 = b.meters()
    lo = box.minimum.meters()
    hi = box.maximum.meters()
    t_min, t_max = 0.0, 1.0
    for start, end, lower, upper in zip(p0, p1, lo, hi, strict=True):
        delta = end - start
        if abs(delta) < 1e-12:
            if start < lower or start > upper:
                return False
            continue
        inv = 1.0 / delta
        t0 = (lower - start) * inv
        t1 = (upper - start) * inv
        if t0 > t1:
            t0, t1 = t1, t0
        t_min = max(t_min, t0)
        t_max = min(t_max, t1)
        if t_min > t_max:
            return False
    return True


def polyline_length_m(points: tuple[Point3D, ...]) -> float:
    return sum(math.dist(a.meters(), b.meters()) for a, b in zip(points, points[1:], strict=False))


def _point_key(point: Point3D) -> tuple[float, float, float]:
    x, y, z = point.meters()
    return round(x, 9), round(y, 9), round(z, 9)


def route_edges(
    points: tuple[Point3D, ...],
) -> tuple[tuple[tuple[float, float, float], tuple[float, float, float]], ...]:
    edges = []
    for a, b in zip(points, points[1:], strict=False):
        ka, kb = _point_key(a), _point_key(b)
        edges.append((ka, kb) if ka <= kb else (kb, ka))
    return tuple(edges)
