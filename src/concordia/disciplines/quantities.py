"""Geometry-derived quantities and factor-based modeled cost/carbon."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from concordia.geometry.primitives import route_edges
from concordia.kernel.models import ConstraintResult, EvidenceItem, Fidelity, VerificationStatus
from concordia.kernel.units import q
from concordia.representation.service_bay import ServiceSpineDesign
from concordia.routing.channel_graph import RouteResult

from .models import CostCarbonResult, QuantityResult, StructuralResult, VentilationResult

QUANTITY_EVALUATOR = "construction.geometry_quantities"
QUANTITY_VERSION = "1.0.0"
COST_EVALUATOR = "cost_carbon.versioned_factors"
COST_VERSION = "1.0.0"


def _shared_rack_length(routes: tuple[RouteResult, ...], shared: bool) -> float:
    if not shared:
        return 0.0
    counts: Counter[tuple[tuple[float, float, float], tuple[float, float, float]]] = Counter()
    for route in routes:
        counts.update(route_edges(route.points))
    return sum(math.dist(edge[0], edge[1]) for edge, count in counts.items() if count >= 2)


def recompute_quantities(
    design: ServiceSpineDesign,
    routes: tuple[RouteResult, ...],
    structure: StructuralResult,
    ventilation: VentilationResult,
) -> QuantityResult:
    p = design.parameters
    shaft = next(item for item in p.shafts if item.option_id == design.choice.shaft_id)
    by_system = {route.system: route for route in routes}
    shaft_area = shaft.area_m2
    usable_area = p.gross_usable_area.to("m2").value - shaft_area
    penetration_count = sum(len(route.penetration_ids) for route in routes)
    rack_length = _shared_rack_length(routes, design.choice.shared_rack)
    groups: dict[str, list[str]] = defaultdict(list)
    for system in ("ventilation", "hydronic", "electrical"):
        groups[getattr(design.choice, f"{system}_lane_id")].append(system)
    support_families = len(groups) if design.choice.shared_rack else 3
    unique_families = support_families + 1 + (1 if penetration_count else 0)
    evidence = EvidenceItem.create(
        kind="integrated_geometry_quantities",
        formula=(
            "usable=gross-shaft; route quantities=sum(polyline segments); "
            "duct surface=perimeter*length with explicit fitting allowance; "
            "rack length=sum edges used by >=2 systems"
        ),
        inputs={
            "gross_usable_area_m2": p.gross_usable_area.to("m2").value,
            "shaft_area_m2": shaft_area,
            "route_ids": [route.route_id for route in routes],
            "structural_volume_m3": structure.member_volume.to("m3").value,
            "shared_rack": design.choice.shared_rack,
        },
        assumptions=("Centerline lengths are used for conceptual installed quantities.",),
        validity_domain=("Modeled service-bay scope only.",),
        fidelity=Fidelity.F1,
        evaluator=QUANTITY_EVALUATOR,
        evaluator_version=QUANTITY_VERSION,
    )
    supported = 7 if p.factors.supported else 0
    return QuantityResult(
        usable_area=q(usable_area, "m2"),
        shaft_area=q(shaft_area, "m2"),
        duct_length=by_system["ventilation"].length,
        duct_surface_area=ventilation.duct_surface_area,
        pipe_length=by_system["hydronic"].length,
        tray_length=by_system["electrical"].length,
        structural_volume=structure.member_volume,
        penetration_count=q(float(penetration_count), "1"),
        rack_length=q(rack_length, "m"),
        unique_assembly_families=q(float(unique_families), "1"),
        supported_quantity_categories=supported,
        total_quantity_categories=7,
        evidence=(evidence,),
    )


def evaluate_cost_carbon(
    design: ServiceSpineDesign, quantities: QuantityResult
) -> CostCarbonResult:
    f = design.parameters.factors
    # Unsupported factors remain explicit numeric search proxies. They do not gain
    # coverage or headline eligibility merely because a prototype value exists.
    cost = (
        quantities.duct_surface_area.to("m2").value * f.duct_cost.value
        + quantities.pipe_length.to("m").value * f.pipe_cost.value
        + quantities.tray_length.to("m").value * f.tray_cost.value
        + quantities.structural_volume.to("m3").value * f.structure_cost.value
        + quantities.shaft_area.to("m2").value * f.shaft_cost.value
        + quantities.penetration_count.value * f.penetration_cost.value
        + quantities.rack_length.to("m").value * f.rack_cost.value
    )
    carbon = (
        quantities.duct_surface_area.to("m2").value * f.duct_carbon.value
        + quantities.pipe_length.to("m").value * f.pipe_carbon.value
        + quantities.tray_length.to("m").value * f.tray_carbon.value
        + quantities.structural_volume.to("m3").value * f.structure_carbon.value
        + quantities.shaft_area.to("m2").value * f.shaft_carbon.value
        + quantities.penetration_count.value * f.penetration_carbon.value
        + quantities.rack_length.to("m").value * f.rack_carbon.value
    )
    uncertainty = f.relative_uncertainty.si_value
    coverage = quantities.supported_quantity_categories / quantities.total_quantity_categories
    evidence = EvidenceItem.create(
        kind="modeled_cost_and_a1_a3_carbon",
        formula="C=sum(q_i*r_i); G_A1-A3=sum(q_i*g_i); bounds=p50*(1+/-configured uncertainty)",
        inputs={
            "quantity_evidence": quantities.evidence[0].artifact_hash,
            "factor_source": f.source_label,
            "factor_source_date": f.source_date,
            "geography": f.geography,
            "supported": f.supported,
            "relative_uncertainty": uncertainty,
        },
        assumptions=(
            "Fixture low/high values are symmetric scenario bounds, not statistical "
            "confidence intervals.",
            "Unsupported categories are excluded and lower coverage.",
            "When supported=false, totals are prototype search proxies excluded from "
            "headline claims.",
        ),
        validity_domain=("Modeled service-bay installed scope and A1-A3 proxy only.",),
        fidelity=Fidelity.F1,
        evaluator=COST_EVALUATOR,
        evaluator_version=COST_VERSION,
    )
    status = VerificationStatus.PASS if f.supported else VerificationStatus.UNKNOWN
    constraint = ConstraintResult(
        key="cost_carbon_factor_coverage",
        status=status,
        margin=q(coverage - 1.0, "1"),
        message=f"Supported modeled quantity-category coverage is {coverage:.1%}.",
        evaluator=COST_EVALUATOR,
        evidence_id=evidence.evidence_id,
        critical=False,
    )
    return CostCarbonResult(
        modeled_cost_p50=q(cost, "EUR"),
        modeled_cost_p10=q(cost * (1.0 - uncertainty), "EUR"),
        modeled_cost_p90=q(cost * (1.0 + uncertainty), "EUR"),
        modeled_carbon_p50=q(carbon, "kgCO2e"),
        modeled_carbon_p10=q(carbon * (1.0 - uncertainty), "kgCO2e"),
        modeled_carbon_p90=q(carbon * (1.0 + uncertainty), "kgCO2e"),
        supported_cost_coverage=q(coverage, "1"),
        constraints=(constraint,),
        evidence=(evidence,),
    )
