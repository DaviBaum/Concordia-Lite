"""Deterministic bounded finalist perturbations."""

from __future__ import annotations

import random

from pydantic import Field

from concordia.disciplines import evaluate_design
from concordia.kernel.models import FrozenModel, VerificationStatus
from concordia.kernel.units import Quantity, q
from concordia.representation.service_bay import ServiceSpineDesign


class AdversarialSummary(FrozenModel):
    scenario_count: int = Field(gt=0)
    feasible_fraction: Quantity
    worst_status_score: Quantity
    worst_scenario: int
    worst_constraint_margins: dict[str, Quantity]
    worst_constraint_scenarios: dict[str, int]
    metric_percentiles: dict[str, dict[str, Quantity]]


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = fraction * (len(ordered) - 1)
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    weight = index - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def run_adversarial_scenarios(
    design: ServiceSpineDesign,
    *,
    scenario_count: int = 100,
    seed: int = 20260816,
    demand_bounds: tuple[float, float] = (0.90, 1.10),
    load_bounds: tuple[float, float] = (0.90, 1.10),
    efficiency_bounds: tuple[float, float] = (0.95, 1.05),
) -> AdversarialSummary:
    if scenario_count <= 0:
        raise ValueError("scenario_count must be positive")
    for name, bounds in (
        ("demand_bounds", demand_bounds),
        ("load_bounds", load_bounds),
        ("efficiency_bounds", efficiency_bounds),
    ):
        if len(bounds) != 2 or bounds[0] <= 0 or bounds[0] > bounds[1]:
            raise ValueError(f"invalid {name}: {bounds!r}")
    rng = random.Random(seed)
    feasible = 0
    worst_status_score = 1.0
    worst_index = 0
    worst_constraint_margins: dict[str, Quantity] = {}
    worst_constraint_scenarios: dict[str, int] = {}
    units = {"annual_distribution_energy": "kWh"}
    if design.parameters.factors.supported:
        units.update(
            {
                "modeled_cost": "EUR",
                "modeled_carbon_a1_a3": "kgCO2e",
            }
        )
    values: dict[str, list[float]] = {key: [] for key in units}
    for index in range(scenario_count):
        p = design.parameters
        demand_factor = rng.uniform(*demand_bounds)
        load_factor = rng.uniform(*load_bounds)
        efficiency_factor = rng.uniform(*efficiency_bounds)
        perturbed = p.model_copy(
            update={
                "ventilation_flow": q(p.ventilation_flow.to("m3/s").value * demand_factor, "m3/s"),
                "hydronic_flow": q(p.hydronic_flow.to("m3/s").value * demand_factor, "m3/s"),
                "electrical_load": q(p.electrical_load.to("W").value * demand_factor, "W"),
                "imposed_line_load": q(p.imposed_line_load.to("N/m").value * load_factor, "N/m"),
                "fan_efficiency": q(
                    max(0.2, min(0.95, p.fan_efficiency.si_value * efficiency_factor)), "1"
                ),
                "pump_efficiency": q(
                    max(0.2, min(0.95, p.pump_efficiency.si_value * efficiency_factor)), "1"
                ),
            }
        )
        scenario_design = design.model_copy(update={"parameters": perturbed})
        evaluation = evaluate_design(scenario_design)
        if evaluation.feasible:
            feasible += 1
        critical_constraints = [
            constraint
            for constraint in evaluation.constraints
            if constraint.critical and constraint.margin is not None
        ]
        status_scores = {
            VerificationStatus.FAIL: -1.0,
            VerificationStatus.UNKNOWN: 0.0,
            VerificationStatus.NOT_MODELED: 0.0,
            VerificationStatus.PASS: 1.0,
        }
        scenario_status_score = min(
            (status_scores[constraint.status] for constraint in critical_constraints),
            default=-1.0,
        )
        if scenario_status_score < worst_status_score:
            worst_status_score = scenario_status_score
            worst_index = index
        for constraint in critical_constraints:
            assert constraint.margin is not None
            previous = worst_constraint_margins.get(constraint.key)
            if previous is not None and previous.dimension != constraint.margin.dimension:
                raise ValueError(
                    f"constraint {constraint.key!r} changed margin dimension across scenarios"
                )
            if previous is None or constraint.margin.si_value < previous.si_value:
                worst_constraint_margins[constraint.key] = constraint.margin
                worst_constraint_scenarios[constraint.key] = index
        metrics = {
            metric.key: metric.value.to(units[metric.key]).value
            for metric in evaluation.metrics
            if metric.key in units
        }
        for key in values:
            values[key].append(metrics[key])
    percentiles = {
        key: {
            "p10": q(_percentile(series, 0.10), units[key]),
            "p50": q(_percentile(series, 0.50), units[key]),
            "p90": q(_percentile(series, 0.90), units[key]),
        }
        for key, series in values.items()
    }
    return AdversarialSummary(
        scenario_count=scenario_count,
        feasible_fraction=q(feasible / scenario_count, "1"),
        worst_status_score=q(worst_status_score, "1"),
        worst_scenario=worst_index,
        worst_constraint_margins=worst_constraint_margins,
        worst_constraint_scenarios=worst_constraint_scenarios,
        metric_percentiles=percentiles,
    )
