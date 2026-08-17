"""Deterministic capacity-aware rectilinear A* routing."""

from __future__ import annotations

import heapq
import itertools
import math
from collections import Counter
from typing import Literal

from pydantic import Field, model_validator

from concordia.dependencies.graph import trace_read
from concordia.geometry.primitives import (
    inflate_box,
    polyline_length_m,
    route_edges,
    segment_intersects_box,
)
from concordia.kernel.hashing import canonical_hash
from concordia.kernel.models import FrozenModel, VerificationStatus
from concordia.kernel.units import Quantity, q
from concordia.representation.service_bay import (
    Point3D,
    ServiceBayParameters,
    ServiceLane,
    ServiceSpineDesign,
)

SystemType = Literal["ventilation", "hydronic", "electrical"]
Point2D = tuple[float, float]
SearchState = tuple[Point2D, tuple[int, int]]


class RouteResult(FrozenModel):
    system: SystemType
    status: VerificationStatus
    route_id: str
    points: tuple[Point3D, ...]
    length: Quantity
    bends: int = Field(ge=0)
    penetration_ids: tuple[str, ...]
    collision_ids: tuple[str, ...]
    lane_id: str
    cost: float = Field(ge=0.0)
    method: str = "deterministic_a_star"

    @model_validator(mode="after")
    def _length(self) -> RouteResult:
        self.length.require("length")
        if self.status == VerificationStatus.PASS and len(self.points) < 2:
            raise ValueError("passing route requires at least two points")
        return self


def _lane(parameters: ServiceBayParameters, lane_id: str) -> ServiceLane:
    return next(item for item in parameters.lanes if item.lane_id == lane_id)


def _port_pair(parameters: ServiceBayParameters, system: SystemType) -> tuple[Point3D, Point3D]:
    return (
        getattr(parameters.ports, f"{system}_source"),
        getattr(parameters.ports, f"{system}_terminal"),
    )


def _direction(a: tuple[float, float], b: tuple[float, float]) -> tuple[int, int]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    return (
        0 if abs(dx) < 1e-12 else (1 if dx > 0 else -1),
        0 if abs(dy) < 1e-12 else (1 if dy > 0 else -1),
    )


def _grid_values(limit: float, step: float, extras: tuple[float, ...]) -> tuple[float, ...]:
    values = {round(min(limit, index * step), 9) for index in range(int(limit / step) + 1)}
    values.add(round(limit, 9))
    values.update(round(min(limit, max(0.0, value)), 9) for value in extras)
    return tuple(sorted(values))


def _point(x: float, y: float, z: float) -> Point3D:
    return Point3D(x=q(x, "m"), y=q(y, "m"), z=q(z, "m"))


def _a_star_leg(
    *,
    start: tuple[float, float],
    goal: tuple[float, float],
    xs: tuple[float, ...],
    ys: tuple[float, ...],
    z: float,
    parameters: ServiceBayParameters,
    clearance_m: float,
    route_cost_factor: float,
    used_edges: Counter[object],
) -> tuple[tuple[Point3D, ...], float] | None:
    nodes = {(x, y) for x in xs for y in ys}
    x_index, y_index = {v: i for i, v in enumerate(xs)}, {v: i for i, v in enumerate(ys)}

    def neighbors(node: tuple[float, float]) -> tuple[tuple[float, float], ...]:
        x, y = node
        result: list[tuple[float, float]] = []
        ix, iy = x_index[x], y_index[y]
        if ix > 0:
            result.append((xs[ix - 1], y))
        if ix + 1 < len(xs):
            result.append((xs[ix + 1], y))
        if iy > 0:
            result.append((x, ys[iy - 1]))
        if iy + 1 < len(ys):
            result.append((x, ys[iy + 1]))
        return tuple(sorted(result))

    counter = itertools.count()
    start_state = (start, (0, 0))
    queue: list[tuple[float, float, int, SearchState]] = [
        (abs(start[0] - goal[0]) + abs(start[1] - goal[1]), 0.0, next(counter), start_state)
    ]
    best: dict[SearchState, float] = {start_state: 0.0}
    parent: dict[SearchState, SearchState | None] = {start_state: None}

    final_state = None
    while queue:
        _, cost, _, state = heapq.heappop(queue)
        node, prior_direction = state
        if cost > best.get(state, math.inf) + 1e-12:
            continue
        if node == goal:
            final_state = state
            break
        for adjacent in neighbors(node):
            if adjacent not in nodes:
                continue
            a, b = _point(node[0], node[1], z), _point(adjacent[0], adjacent[1], z)
            blocked = False
            penetration_penalty = 0.0
            for obstacle in parameters.obstacles:
                inflated = inflate_box(obstacle, clearance_m)
                if segment_intersects_box(a, b, inflated):
                    if obstacle.penetrable:
                        penetration_penalty += 4.0
                    else:
                        blocked = True
                        break
            if blocked:
                continue
            current_direction = _direction(node, adjacent)
            bend = 0.0 if prior_direction in ((0, 0), current_direction) else 0.35
            length = math.dist(node, adjacent)
            edge_key = tuple(sorted((node, adjacent)))
            congestion = 0.2 * used_edges[edge_key]
            step_cost = length * route_cost_factor + penetration_penalty + bend + congestion
            next_state = (adjacent, current_direction)
            candidate_cost = cost + step_cost
            if candidate_cost + 1e-12 < best.get(next_state, math.inf):
                best[next_state] = candidate_cost
                parent[next_state] = state
                heuristic = abs(adjacent[0] - goal[0]) + abs(adjacent[1] - goal[1])
                heapq.heappush(
                    queue,
                    (candidate_cost + heuristic, candidate_cost, next(counter), next_state),
                )
    if final_state is None:
        return None
    nodes_reversed = []
    cursor: SearchState | None = final_state
    while cursor is not None:
        nodes_reversed.append(cursor[0])
        cursor = parent[cursor]
    path = tuple(_point(x, y, z) for x, y in reversed(nodes_reversed))
    return path, best[final_state]


def _count_bends(points: tuple[Point3D, ...]) -> int:
    directions = [
        _direction((a.meters()[0], a.meters()[1]), (b.meters()[0], b.meters()[1]))
        for a, b in zip(points, points[1:], strict=False)
    ]
    return sum(a != b for a, b in zip(directions, directions[1:], strict=False))


def route_system(
    design: ServiceSpineDesign,
    system: SystemType,
    *,
    clearance_m: float,
    used_edges: Counter[object] | None = None,
) -> RouteResult:
    parameters = design.parameters
    trace_read(f"choice.{system}_lane_id")
    trace_read("choice.shaft_id")
    trace_read("choice.equipment_option_id")
    lane_id = getattr(design.choice, f"{system}_lane_id")
    lane = _lane(parameters, lane_id)
    shaft = next(item for item in parameters.shafts if item.option_id == design.choice.shaft_id)
    equipment = next(
        item
        for item in parameters.equipment_options
        if item.option_id == design.choice.equipment_option_id
    )
    source, terminal = _port_pair(parameters, system)
    sx, sy, _ = source.meters()
    tx, ty, _ = terminal.meters()
    sy = max(0.0, min(parameters.depth.to("m").value, sy + equipment.y_offset.to("m").value))
    vx, vy, _ = shaft.center.meters()
    z = lane.elevation.to("m").value
    step = parameters.grid_step.to("m").value
    width, depth = parameters.width.to("m").value, parameters.depth.to("m").value
    xs = _grid_values(width, step, (sx, vx, tx))
    ys = _grid_values(depth, step, (sy, vy, ty))
    occupancy = used_edges if used_edges is not None else Counter()
    first = _a_star_leg(
        start=(round(sx, 9), round(sy, 9)),
        goal=(round(vx, 9), round(vy, 9)),
        xs=xs,
        ys=ys,
        z=z,
        parameters=parameters,
        clearance_m=clearance_m,
        route_cost_factor=lane.route_cost_factor,
        used_edges=occupancy,
    )
    second = _a_star_leg(
        start=(round(vx, 9), round(vy, 9)),
        goal=(round(tx, 9), round(ty, 9)),
        xs=xs,
        ys=ys,
        z=z,
        parameters=parameters,
        clearance_m=clearance_m,
        route_cost_factor=lane.route_cost_factor,
        used_edges=occupancy,
    )
    if first is None or second is None:
        payload = {"system": system, "lane": lane_id, "shaft": shaft.option_id, "status": "fail"}
        return RouteResult(
            system=system,
            status=VerificationStatus.FAIL,
            route_id=canonical_hash(payload, prefix="route"),
            points=(),
            length=q(0.0, "m"),
            bends=0,
            penetration_ids=(),
            collision_ids=tuple(
                obstacle.stable_id for obstacle in parameters.obstacles if not obstacle.penetrable
            ),
            lane_id=lane_id,
            cost=0.0,
        )
    points = first[0] + second[0][1:]
    penetrations: set[str] = set()
    collisions: set[str] = set()
    for a, b in zip(points, points[1:], strict=False):
        for obstacle in parameters.obstacles:
            if segment_intersects_box(a, b, inflate_box(obstacle, clearance_m)):
                (penetrations if obstacle.penetrable else collisions).add(obstacle.stable_id)
    payload = {
        "system": system,
        "lane": lane_id,
        "shaft": shaft.option_id,
        "points": [point.meters() for point in points],
        "clearance_m": clearance_m,
    }
    return RouteResult(
        system=system,
        status=VerificationStatus.PASS if not collisions else VerificationStatus.FAIL,
        route_id=canonical_hash(payload, prefix="route"),
        points=points,
        length=q(polyline_length_m(points), "m"),
        bends=_count_bends(points),
        penetration_ids=tuple(sorted(penetrations)),
        collision_ids=tuple(sorted(collisions)),
        lane_id=lane_id,
        cost=first[1] + second[1],
    )


def route_all_systems(
    design: ServiceSpineDesign,
    *,
    duct_half_extent_m: float,
    pipe_radius_m: float,
    tray_half_extent_m: float = 0.10,
) -> tuple[RouteResult, RouteResult, RouteResult]:
    used: Counter[object] = Counter()
    results: list[RouteResult] = []
    systems: tuple[tuple[SystemType, float], ...] = (
        ("ventilation", duct_half_extent_m),
        ("hydronic", pipe_radius_m + 0.02),
        ("electrical", tray_half_extent_m),
    )
    for system, clearance in systems:
        result = route_system(design, system, clearance_m=clearance, used_edges=used)
        for edge in route_edges(result.points):
            used[edge] += 1
        results.append(result)
    return results[0], results[1], results[2]
