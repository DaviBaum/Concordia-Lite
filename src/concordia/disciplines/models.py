"""Typed outputs of conceptual engineering evaluators."""

from __future__ import annotations

from pydantic import Field

from concordia.kernel.models import ConstraintResult, EvidenceItem, FrozenModel, MetricValue
from concordia.kernel.units import Quantity
from concordia.routing.channel_graph import RouteResult


class StructuralResult(FrozenModel):
    catalog_id: str
    reaction_each: Quantity
    maximum_moment: Quantity
    maximum_deflection: Quantity
    deflection_limit: Quantity
    utilization: Quantity
    equilibrium_residual: Quantity
    member_volume: Quantity
    constraints: tuple[ConstraintResult, ...]
    evidence: tuple[EvidenceItem, ...]


class VentilationResult(FrozenModel):
    catalog_id: str
    flow: Quantity
    velocity: Quantity
    reynolds_number: Quantity
    friction_factor: Quantity
    pressure_drop: Quantity
    fan_power: Quantity
    annual_energy: Quantity
    conservation_residual: Quantity
    duct_surface_area: Quantity
    constraints: tuple[ConstraintResult, ...]
    evidence: tuple[EvidenceItem, ...]


class HydronicResult(FrozenModel):
    catalog_id: str
    flow: Quantity
    velocity: Quantity
    reynolds_number: Quantity
    friction_factor: Quantity
    pressure_drop: Quantity
    pump_head: Quantity
    pump_power: Quantity
    annual_energy: Quantity
    conservation_residual: Quantity
    constraints: tuple[ConstraintResult, ...]
    evidence: tuple[EvidenceItem, ...]


class ElectricalResult(FrozenModel):
    catalog_id: str
    connected_load: Quantity
    diversified_demand: Quantity
    current: Quantity
    ampacity: Quantity
    voltage_drop: Quantity
    voltage_drop_ratio: Quantity
    feeder_loss: Quantity
    annual_energy: Quantity
    tray_fill: Quantity
    constraints: tuple[ConstraintResult, ...]
    evidence: tuple[EvidenceItem, ...]


class QuantityResult(FrozenModel):
    usable_area: Quantity
    shaft_area: Quantity
    duct_length: Quantity
    duct_surface_area: Quantity
    pipe_length: Quantity
    tray_length: Quantity
    structural_volume: Quantity
    penetration_count: Quantity
    rack_length: Quantity
    unique_assembly_families: Quantity
    supported_quantity_categories: int = Field(ge=0)
    total_quantity_categories: int = Field(gt=0)
    evidence: tuple[EvidenceItem, ...]


class CostCarbonResult(FrozenModel):
    modeled_cost_p50: Quantity
    modeled_cost_p10: Quantity
    modeled_cost_p90: Quantity
    modeled_carbon_p50: Quantity
    modeled_carbon_p10: Quantity
    modeled_carbon_p90: Quantity
    supported_cost_coverage: Quantity
    constraints: tuple[ConstraintResult, ...]
    evidence: tuple[EvidenceItem, ...]


class IntegratedEvaluation(FrozenModel):
    input_hash: str
    routes: tuple[RouteResult, ...]
    structure: StructuralResult
    ventilation: VentilationResult
    hydronic: HydronicResult
    electrical: ElectricalResult
    quantities: QuantityResult
    cost_carbon: CostCarbonResult
    metrics: tuple[MetricValue, ...]
    constraints: tuple[ConstraintResult, ...]
    evidence: tuple[EvidenceItem, ...]

    @property
    def feasible(self) -> bool:
        """Engineering feasibility is distinct from fail-closed release readiness."""

        return all(
            not constraint.critical or constraint.status.value != "fail"
            for constraint in self.constraints
        )

    @property
    def failure_reasons(self) -> tuple[str, ...]:
        return tuple(
            constraint.message
            for constraint in self.constraints
            if constraint.critical and constraint.status.value == "fail"
        )
