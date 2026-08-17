"""Exact discrete topology generation with deterministic exhaustive fallback."""

from __future__ import annotations

import itertools
import random

from pydantic import Field

from concordia.kernel.models import FrozenModel
from concordia.representation.service_bay import ServiceBayParameters, TopologyChoice


class TopologyGenerationResult(FrozenModel):
    choices: tuple[TopologyChoice, ...]
    solver_backend: str
    total_cartesian: int = Field(ge=0)
    exact_feasible: int = Field(ge=0)
    implicitly_pruned: int = Field(ge=0)
    budget_not_evaluated: int = Field(ge=0)
    solver_statistics: dict[str, int | float | str]


def _coarse_feasible(parameters: ServiceBayParameters, choice: TopologyChoice) -> bool:
    shaft = next(item for item in parameters.shafts if item.option_id == choice.shaft_id)
    total_load = (
        parameters.lane_load_ventilation
        + parameters.lane_load_hydronic
        + parameters.lane_load_electrical
    )
    if total_load > shaft.capacity_units:
        return False
    aggregated = {lane.lane_id: 0 for lane in parameters.lanes}
    aggregated[choice.ventilation_lane_id] += parameters.lane_load_ventilation
    aggregated[choice.hydronic_lane_id] += parameters.lane_load_hydronic
    aggregated[choice.electrical_lane_id] += parameters.lane_load_electrical
    capacities = {lane.lane_id: lane.capacity_units for lane in parameters.lanes}
    if any(aggregated[lane] > capacities[lane] for lane in aggregated):
        return False
    return not (
        choice.shared_rack
        and len(
            {
                choice.ventilation_lane_id,
                choice.hydronic_lane_id,
                choice.electrical_lane_id,
            }
        )
        == 3
    )


def _all_choices(parameters: ServiceBayParameters) -> list[TopologyChoice]:
    return [
        TopologyChoice(
            shaft_id=shaft.option_id,
            ventilation_lane_id=vent_lane.lane_id,
            hydronic_lane_id=hyd_lane.lane_id,
            electrical_lane_id=elec_lane.lane_id,
            structural_catalog_id=member.catalog_id,
            equipment_option_id=equipment.option_id,
            shared_rack=shared,
        )
        for shaft, vent_lane, hyd_lane, elec_lane, member, equipment, shared in itertools.product(
            parameters.shafts,
            parameters.lanes,
            parameters.lanes,
            parameters.lanes,
            parameters.catalogs.structural,
            parameters.equipment_options,
            (False, True),
        )
    ]


def _fallback(parameters: ServiceBayParameters) -> list[TopologyChoice]:
    return [choice for choice in _all_choices(parameters) if _coarse_feasible(parameters, choice)]


def _cp_sat(parameters: ServiceBayParameters) -> list[TopologyChoice]:
    from ortools.sat.python import cp_model  # type: ignore[import-not-found]

    model = cp_model.CpModel()
    shaft = model.new_int_var(0, len(parameters.shafts) - 1, "shaft")
    ventilation = model.new_int_var(0, len(parameters.lanes) - 1, "ventilation_lane")
    hydronic = model.new_int_var(0, len(parameters.lanes) - 1, "hydronic_lane")
    electrical = model.new_int_var(0, len(parameters.lanes) - 1, "electrical_lane")
    structural = model.new_int_var(0, len(parameters.catalogs.structural) - 1, "structural")
    equipment = model.new_int_var(0, len(parameters.equipment_options) - 1, "equipment")
    shared = model.new_bool_var("shared_rack")

    total_load = (
        parameters.lane_load_ventilation
        + parameters.lane_load_hydronic
        + parameters.lane_load_electrical
    )
    for index, option in enumerate(parameters.shafts):
        if option.capacity_units < total_load:
            model.add(shaft != index)

    equal_pairs = []
    for left, right, name in (
        (ventilation, hydronic, "vh"),
        (ventilation, electrical, "ve"),
        (hydronic, electrical, "he"),
    ):
        equal = model.new_bool_var(f"equal_{name}")
        model.add(left == right).only_enforce_if(equal)
        model.add(left != right).only_enforce_if(equal.Not())
        equal_pairs.append(equal)
    model.add(sum(equal_pairs) >= 1).only_enforce_if(shared)

    for lane_index, lane in enumerate(parameters.lanes):
        assigned = []
        for variable, load, label in (
            (ventilation, parameters.lane_load_ventilation, "v"),
            (hydronic, parameters.lane_load_hydronic, "h"),
            (electrical, parameters.lane_load_electrical, "e"),
        ):
            is_lane = model.new_bool_var(f"{label}_lane_{lane_index}")
            model.add(variable == lane_index).only_enforce_if(is_lane)
            model.add(variable != lane_index).only_enforce_if(is_lane.Not())
            assigned.append((is_lane, load))
        model.add(sum(flag * load for flag, load in assigned) <= lane.capacity_units)

    variables = (shaft, ventilation, hydronic, electrical, structural, equipment, shared)

    class Collector(cp_model.CpSolverSolutionCallback):
        def __init__(self) -> None:
            super().__init__()
            self.solutions: list[TopologyChoice] = []

        def on_solution_callback(self) -> None:
            values = [self.Value(variable) for variable in variables]
            self.solutions.append(
                TopologyChoice(
                    shaft_id=parameters.shafts[values[0]].option_id,
                    ventilation_lane_id=parameters.lanes[values[1]].lane_id,
                    hydronic_lane_id=parameters.lanes[values[2]].lane_id,
                    electrical_lane_id=parameters.lanes[values[3]].lane_id,
                    structural_catalog_id=parameters.catalogs.structural[values[4]].catalog_id,
                    equipment_option_id=parameters.equipment_options[values[5]].option_id,
                    shared_rack=bool(values[6]),
                )
            )

    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.enumerate_all_solutions = True
    collector = Collector()
    solver.SearchForAllSolutions(model, collector)
    return collector.solutions


def generate_topologies(
    parameters: ServiceBayParameters,
    *,
    seed: int,
    budget: int,
    force_fallback: bool = False,
) -> TopologyGenerationResult:
    total = (
        len(parameters.shafts)
        * len(parameters.lanes) ** 3
        * len(parameters.catalogs.structural)
        * len(parameters.equipment_options)
        * 2
    )
    backend = "deterministic_exhaustive"
    choices: list[TopologyChoice]
    if not force_fallback:
        try:
            choices = _cp_sat(parameters)
            backend = "ortools_cp_sat"
        except (ImportError, ModuleNotFoundError):
            choices = _fallback(parameters)
    else:
        choices = _fallback(parameters)
    choices = sorted(
        {choice.topology_family: choice for choice in choices}.values(),
        key=lambda c: c.topology_family,
    )
    exact_feasible = len(choices)
    rng = random.Random(seed)
    rng.shuffle(choices)
    selected = choices[:budget]
    return TopologyGenerationResult(
        choices=tuple(selected),
        solver_backend=backend,
        total_cartesian=total,
        exact_feasible=exact_feasible,
        implicitly_pruned=total - exact_feasible,
        budget_not_evaluated=max(0, exact_feasible - len(selected)),
        solver_statistics={
            "total_cartesian": total,
            "exact_feasible": exact_feasible,
            "implicitly_pruned": total - exact_feasible,
            "returned_under_budget": len(selected),
        },
    )
