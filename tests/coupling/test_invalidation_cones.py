from __future__ import annotations

from concordia.dependencies import default_dependency_graph
from concordia.optimization.campaign import _baseline_design
from concordia.representation import coupled_service_bay_parameters
from concordia.transformations import move_service_shaft


def test_shaft_move_invalidates_every_required_coupled_domain() -> None:
    graph = default_dependency_graph()
    cone = set(graph.invalidation_cone("MoveServiceShaft"))
    required = {
        "spatial",
        "routing.ventilation",
        "routing.hydronic",
        "routing.electrical",
        "clearance",
        "maintenance",
        "penetrations",
        "ventilation",
        "hydronic",
        "electrical",
        "quantities",
        "distribution_energy",
        "cost_carbon",
        "objectives",
        "evidence",
    }
    assert required <= cone


def test_transformation_record_contains_candidate_specific_invalidation_cone() -> None:
    baseline = _baseline_design(coupled_service_bay_parameters())
    child, record = move_service_shaft(baseline, "shaft_east")
    assert child.parameters == baseline.parameters
    assert "quantities" in record.invalidated_analyses
    assert "distribution_energy" in record.invalidated_analyses
    assert "cost_carbon" in record.invalidated_analyses
    assert "source_import" not in record.invalidated_analyses


def test_grid_and_duct_dependencies_do_not_leave_stale_downstream_results() -> None:
    graph = default_dependency_graph()
    grid = set(graph.invalidation_cone("ResizeStructuralMember"))
    lane = set(graph.invalidation_cone("ChangeServiceLane"))
    assert {"structure", "routing_obstacles", "penetrations", "quantities"} <= grid
    assert {"clearance", "maintenance", "rack_packing", "quantities", "cost_carbon"} <= lane
