"""Independent rectilinear network reconstruction for release verification.

This implementation intentionally does not import the optimizer routing module.
It rebuilds the state graph and route geometry from the frozen design exchange.
"""

from __future__ import annotations

import heapq
import itertools
import math
from collections import Counter
from typing import Literal

from concordia.geometry.primitives import (
    inflate_box,
    route_edges,
    segment_intersects_box,
)
from concordia.kernel.models import FrozenModel, VerificationStatus
from concordia.kernel.units import q
from concordia.representation.service_bay import Point3D, ServiceSpineDesign

SystemType = Literal["ventilation", "hydronic", "electrical"]
Point2D = tuple[float, float]
SearchState = tuple[Point2D, tuple[int, int]]


class IndependentRoute(FrozenModel):
    system: SystemType
    status: VerificationStatus
    points: tuple[Point3D, ...]
    bends: int
    penetration_ids: tuple[str, ...]
    collision_ids: tuple[str, ...]


def _point(x: float, y: float, z: float) -> Point3D:
    return Point3D(x=q(x, "m"), y=q(y, "m"), z=q(z, "m"))


def _direction(left: Point2D, right: Point2D) -> tuple[int, int]:
    dx, dy = right[0] - left[0], right[1] - left[1]
    return (
        0 if abs(dx) < 1e-12 else (1 if dx > 0 else -1),
        0 if abs(dy) < 1e-12 else (1 if dy > 0 else -1),
    )


def _grid(limit: float, step: float, extras: tuple[float, ...]) -> tuple[float, ...]:
    values = {round(min(limit, index * step), 9) for index in range(int(limit / step) + 1)}
    values.add(round(limit, 9))
    values.update(round(min(limit, max(0.0, value)), 9) for value in extras)
    return tuple(sorted(values))


def _leg(
    design: ServiceSpineDesign,
    *,
    start: Point2D,
    goal: Point2D,
    xs: tuple[float, ...],
    ys: tuple[float, ...],
    z: float,
    clearance_m: float,
    route_cost_factor: float,
    occupied_edges: Counter[object],
) -> tuple[Point3D, ...] | None:
    x_index = {value: index for index, value in enumerate(xs)}
    y_index = {value: index for index, value in enumerate(ys)}

    def neighbors(node: Point2D) -> tuple[Point2D, ...]:
        x, y = node
        ix, iy = x_index[x], y_index[y]
        values: list[Point2D] = []
        if ix:
            values.append((xs[ix - 1], y))
        if ix + 1 < len(xs):
            values.append((xs[ix + 1], y))
        if iy:
            values.append((x, ys[iy - 1]))
        if iy + 1 < len(ys):
            values.append((x, ys[iy + 1]))
        return tuple(sorted(values))

    tie_breaker = itertools.count()
    start_state: SearchState = (start, (0, 0))
    queue: list[tuple[float, float, int, SearchState]] = [
        (
            abs(start[0] - goal[0]) + abs(start[1] - goal[1]),
            0.0,
            next(tie_breaker),
            start_state,
        )
    ]
    costs: dict[SearchState, float] = {start_state: 0.0}
    parents: dict[SearchState, SearchState | None] = {start_state: None}
    final: SearchState | None = None
    while queue:
        _, cost, _, state = heapq.heappop(queue)
        node, prior_direction = state
        if cost > costs.get(state, math.inf) + 1e-12:
            continue
        if node == goal:
            final = state
            break
        for adjacent in neighbors(node):
            left = _point(node[0], node[1], z)
            right = _point(adjacent[0], adjacent[1], z)
            blocked = False
            penetration_penalty = 0.0
            for obstacle in design.parameters.obstacles:
                if not segment_intersects_box(left, right, inflate_box(obstacle, clearance_m)):
                    continue
                if obstacle.penetrable:
                    penetration_penalty += 4.0
                else:
                    blocked = True
                    break
            if blocked:
                continue
            direction = _direction(node, adjacent)
            bend_penalty = 0.0 if prior_direction in ((0, 0), direction) else 0.35
            edge = tuple(sorted((node, adjacent)))
            next_state: SearchState = (adjacent, direction)
            next_cost = (
                cost
                + math.dist(node, adjacent) * route_cost_factor
                + penetration_penalty
                + bend_penalty
                + 0.2 * occupied_edges[edge]
            )
            if next_cost + 1e-12 >= costs.get(next_state, math.inf):
                continue
            costs[next_state] = next_cost
            parents[next_state] = state
            heuristic = abs(adjacent[0] - goal[0]) + abs(adjacent[1] - goal[1])
            heapq.heappush(
                queue,
                (next_cost + heuristic, next_cost, next(tie_breaker), next_state),
            )
    if final is None:
        return None
    reversed_nodes: list[Point2D] = []
    cursor: SearchState | None = final
    while cursor is not None:
        reversed_nodes.append(cursor[0])
        cursor = parents[cursor]
    return tuple(_point(x, y, z) for x, y in reversed(reversed_nodes))


def _rebuild_one(
    design: ServiceSpineDesign,
    system: SystemType,
    clearance_m: float,
    occupied_edges: Counter[object],
) -> IndependentRoute:
    p = design.parameters
    lane_id = getattr(design.choice, f"{system}_lane_id")
    lane = next(item for item in p.lanes if item.lane_id == lane_id)
    shaft = next(item for item in p.shafts if item.option_id == design.choice.shaft_id)
    equipment = next(
        item for item in p.equipment_options if item.option_id == design.choice.equipment_option_id
    )
    source = getattr(p.ports, f"{system}_source")
    terminal = getattr(p.ports, f"{system}_terminal")
    sx, sy, _ = source.meters()
    tx, ty, _ = terminal.meters()
    sy = max(0.0, min(p.depth.to("m").value, sy + equipment.y_offset.to("m").value))
    vx, vy, _ = shaft.center.meters()
    z = lane.elevation.to("m").value
    step = p.grid_step.to("m").value
    xs = _grid(p.width.to("m").value, step, (sx, vx, tx))
    ys = _grid(p.depth.to("m").value, step, (sy, vy, ty))
    first = _leg(
        design,
        start=(round(sx, 9), round(sy, 9)),
        goal=(round(vx, 9), round(vy, 9)),
        xs=xs,
        ys=ys,
        z=z,
        clearance_m=clearance_m,
        route_cost_factor=lane.route_cost_factor,
        occupied_edges=occupied_edges,
    )
    second = _leg(
        design,
        start=(round(vx, 9), round(vy, 9)),
        goal=(round(tx, 9), round(ty, 9)),
        xs=xs,
        ys=ys,
        z=z,
        clearance_m=clearance_m,
        route_cost_factor=lane.route_cost_factor,
        occupied_edges=occupied_edges,
    )
    if first is None or second is None:
        return IndependentRoute(
            system=system,
            status=VerificationStatus.FAIL,
            points=(),
            bends=0,
            penetration_ids=(),
            collision_ids=tuple(
                obstacle.stable_id for obstacle in p.obstacles if not obstacle.penetrable
            ),
        )
    points = first + second[1:]
    penetrations: set[str] = set()
    collisions: set[str] = set()
    for left, right in zip(points, points[1:], strict=False):
        for obstacle in p.obstacles:
            if segment_intersects_box(left, right, inflate_box(obstacle, clearance_m)):
                (penetrations if obstacle.penetrable else collisions).add(obstacle.stable_id)
    directions = [
        _direction(
            (left.meters()[0], left.meters()[1]),
            (right.meters()[0], right.meters()[1]),
        )
        for left, right in zip(points, points[1:], strict=False)
    ]
    bends = sum(left != right for left, right in zip(directions, directions[1:], strict=False))
    return IndependentRoute(
        system=system,
        status=VerificationStatus.PASS if not collisions else VerificationStatus.FAIL,
        points=points,
        bends=bends,
        penetration_ids=tuple(sorted(penetrations)),
        collision_ids=tuple(sorted(collisions)),
    )


def rebuild_routes(
    design: ServiceSpineDesign,
    *,
    duct_half_extent_m: float,
    pipe_radius_m: float,
    tray_half_extent_m: float = 0.10,
) -> tuple[IndependentRoute, IndependentRoute, IndependentRoute]:
    occupied: Counter[object] = Counter()
    results: list[IndependentRoute] = []
    requests: tuple[tuple[SystemType, float], ...] = (
        ("ventilation", duct_half_extent_m),
        ("hydronic", pipe_radius_m + 0.02),
        ("electrical", tray_half_extent_m),
    )
    for system, clearance in requests:
        route = _rebuild_one(design, system, clearance, occupied)
        for edge in route_edges(route.points):
            occupied[edge] += 1
        results.append(route)
    return results[0], results[1], results[2]
