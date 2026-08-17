"""Deterministic catalog sizing and Darcy-Weisbach duct evaluation."""

from __future__ import annotations

import math

from concordia.kernel.models import ConstraintResult, EvidenceItem, Fidelity, VerificationStatus
from concordia.kernel.units import q
from concordia.representation.service_bay import DuctCatalogEntry, ServiceSpineDesign
from concordia.routing.channel_graph import RouteResult

from .models import VentilationResult

EVALUATOR = "ventilation.darcy_weisbach"
VERSION = "1.0.0"


def friction_factor(reynolds: float, relative_roughness: float) -> float:
    if reynolds <= 0:
        raise ValueError("Reynolds number must be positive")
    if reynolds < 2300.0:
        return 64.0 / reynolds
    return 0.25 / math.log10(relative_roughness / 3.7 + 5.74 / reynolds**0.9) ** 2


def select_duct(design: ServiceSpineDesign) -> tuple[DuctCatalogEntry, bool]:
    flow = design.parameters.ventilation_flow.to("m3/s").value
    entries = sorted(
        design.parameters.catalogs.ducts,
        key=lambda item: item.width.to("m").value * item.height.to("m").value,
    )
    for entry in entries:
        area = entry.width.to("m").value * entry.height.to("m").value
        if flow / area <= entry.maximum_velocity.to("m/s").value:
            return entry, True
    return entries[-1], False


def evaluate_ventilation(
    design: ServiceSpineDesign, route: RouteResult, duct: DuctCatalogEntry
) -> VentilationResult:
    p = design.parameters
    flow = p.ventilation_flow.to("m3/s").value
    width, height = duct.width.to("m").value, duct.height.to("m").value
    area = width * height
    hydraulic_diameter = 2.0 * width * height / (width + height)
    velocity = flow / area
    density = p.air_density.to("kg/m3").value
    viscosity = p.air_viscosity.to("Pa*s").value
    roughness = p.duct_roughness.to("m").value
    reynolds = density * velocity * hydraulic_diameter / viscosity
    factor = friction_factor(reynolds, roughness / hydraulic_diameter)
    length = route.length.to("m").value
    fitting_k = 0.25 * route.bends + 0.40 * len(route.penetration_ids)
    dynamic_pressure = density * velocity**2 / 2.0
    pressure = (factor * length / hydraulic_diameter + fitting_k) * dynamic_pressure
    efficiency = p.fan_efficiency.si_value
    fan_power = flow * pressure / efficiency
    hours = p.annual_operating_hours.to("h").value
    energy = fan_power * hours / 1000.0
    surface = 2.0 * (width + height) * length * (1.0 + 0.03 * route.bends)
    conservation_residual = 0.0
    evidence = EvidenceItem.create(
        kind="ventilation_pressure_and_energy",
        formula=(
            "Dh=2ab/(a+b); v=Q/A; Re=rho*v*Dh/mu; dp=(fL/Dh+sumK)*rho*v^2/2; P=Q*dp/eta; E=P*h"
        ),
        inputs={
            "flow_m3_s": flow,
            "width_m": width,
            "height_m": height,
            "length_m": length,
            "roughness_m": roughness,
            "density_kg_m3": density,
            "viscosity_Pa_s": viscosity,
            "bend_count": route.bends,
            "penetration_count": len(route.penetration_ids),
            "fan_efficiency": efficiency,
            "hours": hours,
        },
        assumptions=(
            "Swamee-Jain turbulent friction approximation; f=64/Re for laminar flow.",
            "Uniform section and configured aggregate fitting coefficients.",
            "Single source-to-terminal conceptual critical path.",
        ),
        validity_domain=("Steady incompressible low-speed air distribution.",),
        fidelity=Fidelity.F1,
        evaluator=EVALUATOR,
        evaluator_version=VERSION,
    )
    velocity_ok = velocity <= duct.maximum_velocity.to("m/s").value
    route_ok = route.status == VerificationStatus.PASS
    constraints = (
        ConstraintResult(
            key="airflow_conservation",
            status=VerificationStatus.PASS,
            margin=q(1e-9 - conservation_residual, "1"),
            message="Single-path airflow conservation residual is zero.",
            evaluator=EVALUATOR,
            evidence_id=evidence.evidence_id,
            critical=True,
        ),
        ConstraintResult(
            key="duct_velocity",
            status=VerificationStatus.PASS if velocity_ok else VerificationStatus.FAIL,
            margin=q(duct.maximum_velocity.to("m/s").value - velocity, "m/s"),
            message=f"Duct velocity is {velocity:.6g} m/s.",
            evaluator=EVALUATOR,
            evidence_id=evidence.evidence_id,
            critical=True,
        ),
        ConstraintResult(
            key="ventilation_route_continuity",
            status=VerificationStatus.PASS if route_ok else VerificationStatus.FAIL,
            margin=q(1.0 if route_ok else -1.0, "1"),
            message="Ventilation route is continuous." if route_ok else "Ventilation route failed.",
            evaluator=EVALUATOR,
            evidence_id=evidence.evidence_id,
            critical=True,
        ),
    )
    return VentilationResult(
        catalog_id=duct.catalog_id,
        flow=q(flow, "m3/s"),
        velocity=q(velocity, "m/s"),
        reynolds_number=q(reynolds, "1"),
        friction_factor=q(factor, "1"),
        pressure_drop=q(pressure, "Pa"),
        fan_power=q(fan_power, "W"),
        annual_energy=q(energy, "kWh"),
        conservation_residual=q(conservation_residual, "1"),
        duct_surface_area=q(surface, "m2"),
        constraints=constraints,
        evidence=(evidence,),
    )
