"""Static and runtime dependency tracing for incremental recomputation."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DependencyGraph:
    transformation_to_analyses: dict[str, tuple[str, ...]]
    analysis_dependencies: dict[str, tuple[str, ...]]

    def invalidation_cone(self, transformation_name: str) -> tuple[str, ...]:
        direct = set(self.transformation_to_analyses.get(transformation_name, ()))
        changed = True
        while changed:
            changed = False
            for analysis, dependencies in self.analysis_dependencies.items():
                if analysis not in direct and direct.intersection(dependencies):
                    direct.add(analysis)
                    changed = True
        return tuple(sorted(direct))


_ACTIVE_TRACE: ContextVar[set[str] | None] = ContextVar("concordia_read_trace", default=None)


@dataclass
class ReadTrace:
    """Runtime record of candidate fields actually consumed by an evaluator."""

    reads: set[str] = field(default_factory=set)

    def read(self, path: str) -> None:
        self.reads.add(path)

    @contextmanager
    def activate(self) -> Iterator[ReadTrace]:
        token = _ACTIVE_TRACE.set(self.reads)
        try:
            yield self
        finally:
            _ACTIVE_TRACE.reset(token)

    @property
    def canonical_reads(self) -> tuple[str, ...]:
        return tuple(sorted(self.reads))


def trace_read(path: str) -> None:
    active = _ACTIVE_TRACE.get()
    if active is not None:
        active.add(path)


def default_dependency_graph() -> DependencyGraph:
    transformations = {
        "MoveServiceShaft": (
            "spatial",
            "routing.ventilation",
            "routing.hydronic",
            "routing.electrical",
            "clearance",
            "maintenance",
            "penetrations",
        ),
        "ResizeServiceShaft": (
            "spatial",
            "routing.ventilation",
            "routing.hydronic",
            "routing.electrical",
            "clearance",
            "maintenance",
        ),
        "ChangeServiceLane": (
            "routing.ventilation",
            "routing.hydronic",
            "routing.electrical",
            "clearance",
            "maintenance",
            "rack_packing",
            "penetrations",
        ),
        "MoveEquipmentWithinEligibleRoom": (
            "routing.ventilation",
            "routing.hydronic",
            "routing.electrical",
            "maintenance",
        ),
        "ResizeStructuralMember": ("structure", "routing_obstacles", "penetrations"),
        "PackSharedServiceRack": ("rack_packing", "clearance", "maintenance"),
        "RepairRouteCollision": (
            "routing.ventilation",
            "routing.hydronic",
            "routing.electrical",
            "clearance",
            "maintenance",
            "penetrations",
        ),
        "RepairCapacityViolation": (
            "routing.ventilation",
            "routing.hydronic",
            "routing.electrical",
            "structure",
        ),
    }
    dependencies = {
        "ventilation": ("routing.ventilation",),
        "hydronic": ("routing.hydronic",),
        "electrical": ("routing.electrical",),
        "structure": ("routing_obstacles", "penetrations"),
        "quantities": (
            "spatial",
            "routing.ventilation",
            "routing.hydronic",
            "routing.electrical",
            "structure",
            "penetrations",
            "rack_packing",
        ),
        "distribution_energy": ("ventilation", "hydronic", "electrical"),
        "cost_carbon": ("quantities",),
        "objectives": (
            "spatial",
            "distribution_energy",
            "cost_carbon",
            "rack_packing",
        ),
        "evidence": (
            "objectives",
            "clearance",
            "maintenance",
            "structure",
            "ventilation",
            "hydronic",
            "electrical",
        ),
    }
    return DependencyGraph(transformations, dependencies)
