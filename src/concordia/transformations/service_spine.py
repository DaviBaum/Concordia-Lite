"""Lawful immutable transactions over service-spine choice domains."""

from __future__ import annotations

from typing import Any

from concordia.dependencies.graph import DependencyGraph, default_dependency_graph
from concordia.kernel.hashing import canonical_hash
from concordia.kernel.models import TransformationRecord
from concordia.representation.service_bay import ServiceSpineDesign, TopologyChoice


class TransformationFailure(ValueError):
    def __init__(self, message: str, record: TransformationRecord):
        super().__init__(message)
        self.record = record


_TRANSFORMATION_FIELDS = {
    "MoveServiceShaft": ("shaft_id",),
    "ChangeServiceLane": (
        "ventilation_lane_id",
        "hydronic_lane_id",
        "electrical_lane_id",
    ),
    "MoveEquipmentWithinEligibleRoom": ("equipment_option_id",),
    "ResizeStructuralMember": ("structural_catalog_id",),
    "PackSharedServiceRack": ("shared_rack",),
    "RepairRouteCollision": (
        "ventilation_lane_id",
        "hydronic_lane_id",
        "electrical_lane_id",
    ),
    "RepairCapacityViolation": (
        "ventilation_lane_id",
        "hydronic_lane_id",
        "electrical_lane_id",
        "structural_catalog_id",
    ),
}


def apply_choice_change(
    design: ServiceSpineDesign,
    *,
    name: str,
    changes: dict[str, Any],
    dependency_graph: DependencyGraph | None = None,
    repair_of: str | None = None,
) -> tuple[ServiceSpineDesign, TransformationRecord]:
    graph = dependency_graph or default_dependency_graph()
    allowed = _TRANSFORMATION_FIELDS.get(name)
    parent_hash = design.design_hash
    before = design.choice.model_dump(mode="json")
    failure: str | None = None
    if allowed is None:
        failure = f"unregistered transformation {name!r}"
    elif not changes or any(field not in allowed for field in changes):
        failure = f"transformation {name} cannot change fields {sorted(changes)}"

    if failure is None:
        proposed = {**before, **changes}
        try:
            choice = TopologyChoice.model_validate(proposed)
            child = ServiceSpineDesign(
                parameters=design.parameters,
                choice=choice,
                protected_contract_hash=design.protected_contract_hash,
                inferred_relationships=design.inferred_relationships,
            )
        except Exception as exc:  # Pydantic supplies detailed failure in the record.
            failure = str(exc)
            child = design
    else:
        child = design

    payload = {
        "name": name,
        "version": "1.0.0",
        "before": before,
        "changes": changes,
        "parent_design_hash": parent_hash,
        "child_design_hash": child.design_hash,
        "repair_of": repair_of,
    }
    transformation_id = canonical_hash(payload, prefix="transformation")
    shaft_ids = tuple(shaft.stable_id for shaft in design.parameters.shafts)
    record = TransformationRecord(
        transformation_id=transformation_id,
        name=name,
        version="1.0.0",
        parameters={"before": before, "changes": changes},
        affected_stable_ids=shaft_ids if "shaft_id" in changes else (),
        preserved_contracts=(design.protected_contract_hash,),
        invalidated_analyses=graph.invalidation_cone(name),
        parent_design_hash=parent_hash,
        child_design_hash=child.design_hash,
        preconditions_passed=failure is None,
        postconditions_passed=(
            failure is None
            and child.protected_contract_hash == design.protected_contract_hash
            and child.design_hash != design.design_hash
        ),
        failure_reason=failure,
        repair_of=repair_of,
    )
    if failure is not None or not record.postconditions_passed:
        if failure is None:
            record = record.model_copy(
                update={"failure_reason": "transformation produced no lawful state change"}
            )
        raise TransformationFailure(record.failure_reason or "transformation failed", record)
    return child, record


def rollback(child: ServiceSpineDesign, record: TransformationRecord) -> ServiceSpineDesign:
    if child.design_hash != record.child_design_hash:
        raise ValueError("rollback child hash does not match transformation record")
    before = record.parameters.get("before")
    if not isinstance(before, dict):
        raise ValueError("transformation record lacks rollback state")
    parent = ServiceSpineDesign(
        parameters=child.parameters,
        choice=TopologyChoice.model_validate(before),
        protected_contract_hash=child.protected_contract_hash,
        inferred_relationships=child.inferred_relationships,
    )
    if parent.design_hash != record.parent_design_hash:
        raise ValueError("rollback did not reconstruct the recorded parent")
    return parent


def move_service_shaft(
    design: ServiceSpineDesign, shaft_id: str
) -> tuple[ServiceSpineDesign, TransformationRecord]:
    return apply_choice_change(design, name="MoveServiceShaft", changes={"shaft_id": shaft_id})


def repair_capacity_violation(
    design: ServiceSpineDesign,
    changes: dict[str, Any],
    *,
    failed_transformation_id: str,
) -> tuple[ServiceSpineDesign, TransformationRecord]:
    return apply_choice_change(
        design,
        name="RepairCapacityViolation",
        changes=changes,
        repair_of=failed_transformation_id,
    )
