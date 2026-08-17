from __future__ import annotations

import pytest

from concordia.optimization.campaign import _baseline_design
from concordia.representation import coupled_service_bay_parameters
from concordia.transformations import (
    TransformationFailure,
    apply_choice_change,
    move_service_shaft,
    rollback,
)


def test_transform_then_rollback_is_identity() -> None:
    baseline = _baseline_design(coupled_service_bay_parameters())
    child, record = move_service_shaft(baseline, "shaft_east")
    assert child.design_hash != baseline.design_hash
    assert rollback(child, record) == baseline
    assert baseline.protected_contract_hash == child.protected_contract_hash


@pytest.mark.parametrize(
    ("name", "changes"),
    [
        ("ChangeServiceLane", {"ventilation_lane_id": "lane_low"}),
        ("ResizeStructuralMember", {"structural_catalog_id": "GLT-H"}),
        ("MoveEquipmentWithinEligibleRoom", {"equipment_option_id": "equipment_south"}),
        ("PackSharedServiceRack", {"shared_rack": True}),
    ],
)
def test_registered_transformations_preserve_intent(name: str, changes: dict[str, object]) -> None:
    baseline = _baseline_design(coupled_service_bay_parameters())
    child, record = apply_choice_change(baseline, name=name, changes=changes)
    assert child.protected_contract_hash == baseline.protected_contract_hash
    assert record.preserved_contracts == (baseline.protected_contract_hash,)
    assert record.postconditions_passed


def test_unrestricted_coordinate_mutation_is_rejected_without_parent_change() -> None:
    baseline = _baseline_design(coupled_service_bay_parameters())
    parent_hash = baseline.design_hash
    with pytest.raises(TransformationFailure) as error:
        apply_choice_change(
            baseline,
            name="MoveServiceShaft",
            changes={"x": 999.0},
        )
    assert baseline.design_hash == parent_hash
    assert error.value.record.parent_design_hash == parent_hash
    assert not error.value.record.preconditions_passed
