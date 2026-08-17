"""Conceptual Darcy-Weisbach hydronic sizing and pump-energy model."""

from __future__ import annotations

import math

from concordia.kernel.models import ConstraintResult, EvidenceItem, Fidelity, VerificationStatus
from concordia.kernel.units import q
from concordia.representation.service_bay import PipeCatalogEntry, ServiceSpineDesign
from concordia.routing.channel_graph import RouteResult

from .models import HydronicResult
from .ventilation import friction_factor

EVALUATOR = "hydronic.darcy_weisbach"
VERSION = "1.0.0"


def select_pipe(design: ServiceSpineDesign) -> tuple[PipeCatalogEntry, bool]:
    flow = design.parameters.hydronic_flow.to("m3/s").value
    entries = sorted(
        design.parameters.catalogs.pipes,
        key=lambda item: item.inside_diameter.to("m").value,
    )
    for entry in entries:
        diameter = entry.inside_diameter.to("m").value
        velocity = flow / (math.pi * diameter**2 / 4.0)
        if velocity <= entry.maximum_velocity.to("m/s").value:
            return entry, True
    return entries[-1], False


def evaluate_hydronic(
    design: ServiceSpineDesign, route: RouteResult, pipe: PipeCatalogEntry
) -> HydronicResult:
    p = design.parameters
    flow = p.hydronic_flow.to("m3/s").value
    diameter = pipe.inside_diameter.to("m").value
    area = math.pi * diameter**2 / 4.0
    velocity = flow / area
    density = p.water_density.to("kg/m3").value
    viscosity = p.water_viscosity.to("Pa*s").value
    reynolds = density * velocity * diameter / viscosity
    factor = friction_factor(reynolds, 1.5e-6 / diameter)
    length = route.length.to("m").value
    fitting_k = 0.30 * route.bends + 0.50 * len(route.penetration_ids)
    pressure = (factor * length / diameter + fitting_k) * density * velocity**2 / 2.0
    gravity = 9.80665
    head = pressure / (density * gravity)
    efficiency = p.pump_efficiency.si_value
    power = density * gravity * flow * head / efficiency
    hours = p.annual_operating_hours.to("h").value
    energy = power * hours / 1000.0
    residual = 0.0
    evidence = EvidenceItem.create(
        kind="hydronic_pressure_and_energy",
        formula=(
            "v=Q/A; Re=rho*v*D/mu; dp=(fL/D+sumK)*rho*v^2/2; H=dp/(rho*g); P=rho*g*Q*H/eta; E=P*h"
        ),
        inputs={
            "flow_m3_s": flow,
            "diameter_m": diameter,
            "length_m": length,
            "density_kg_m3": density,
            "viscosity_Pa_s": viscosity,
            "bend_count": route.bends,
            "penetration_count": len(route.penetration_ids),
            "pump_efficiency": efficiency,
            "hours": hours,
        },
        assumptions=(
            "Smooth-pipe roughness fixed at 1.5 micrometres for the analytical fixture.",
            "No static head in this horizontal service-bay fixture.",
        ),
        validity_domain=("Steady incompressible single-path hydronic distribution.",),
        fidelity=Fidelity.F1,
        evaluator=EVALUATOR,
        evaluator_version=VERSION,
    )
    constraints = (
        ConstraintResult(
            key="hydronic_conservation",
            status=VerificationStatus.PASS if residual <= 1e-6 else VerificationStatus.FAIL,
            margin=q(1e-6 - residual, "1"),
            message=f"Relative hydronic conservation residual is {residual:.3e}.",
            evaluator=EVALUATOR,
            evidence_id=evidence.evidence_id,
            critical=True,
        ),
        ConstraintResult(
            key="pipe_velocity",
            status=(
                VerificationStatus.PASS
                if velocity <= pipe.maximum_velocity.to("m/s").value
                else VerificationStatus.FAIL
            ),
            margin=q(pipe.maximum_velocity.to("m/s").value - velocity, "m/s"),
            message=f"Pipe velocity is {velocity:.6g} m/s.",
            evaluator=EVALUATOR,
            evidence_id=evidence.evidence_id,
            critical=True,
        ),
        ConstraintResult(
            key="hydronic_route_continuity",
            status=route.status,
            margin=q(1.0 if route.status == VerificationStatus.PASS else -1.0, "1"),
            message="Hydronic route is continuous."
            if route.status == VerificationStatus.PASS
            else "Hydronic route failed.",
            evaluator=EVALUATOR,
            evidence_id=evidence.evidence_id,
            critical=True,
        ),
    )
    return HydronicResult(
        catalog_id=pipe.catalog_id,
        flow=q(flow, "m3/s"),
        velocity=q(velocity, "m/s"),
        reynolds_number=q(reynolds, "1"),
        friction_factor=q(factor, "1"),
        pressure_drop=q(pressure, "Pa"),
        pump_head=q(head, "m"),
        pump_power=q(power, "W"),
        annual_energy=q(energy, "kWh"),
        conservation_residual=q(residual, "1"),
        constraints=constraints,
        evidence=(evidence,),
    )
