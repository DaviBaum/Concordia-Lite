"""Single authoritative coupled evaluation pipeline."""

from __future__ import annotations

from collections import defaultdict

from concordia.dependencies.graph import ReadTrace
from concordia.intent.contracts import architectural_intent_evidence, check_architectural_intent
from concordia.kernel.hashing import canonical_hash
from concordia.kernel.models import (
    ConstraintResult,
    EvidenceItem,
    Fidelity,
    MetricValue,
    UncertaintyInterval,
    VerificationStatus,
)
from concordia.kernel.units import q
from concordia.representation.service_bay import ServiceSpineDesign
from concordia.routing.channel_graph import route_all_systems

from .electrical import evaluate_electrical, select_conductor
from .hydronic import evaluate_hydronic, select_pipe
from .models import IntegratedEvaluation
from .quantities import evaluate_cost_carbon, recompute_quantities
from .structure import evaluate_structure
from .ventilation import evaluate_ventilation, select_duct

EVALUATOR = "integrated_service_spine"
VERSION = "1.0.0"


def _geometry_constraints(
    design: ServiceSpineDesign,
    *,
    duct_height_m: float,
    pipe_diameter_m: float,
) -> tuple[tuple[ConstraintResult, ...], tuple[EvidenceItem, ...]]:
    p = design.parameters
    top_extents = {
        "ventilation": duct_height_m / 2.0,
        "hydronic": pipe_diameter_m / 2.0 + 0.02,
        "electrical": 0.10,
    }
    constraints: list[ConstraintResult] = []
    evidence_items: list[EvidenceItem] = []
    lanes = {lane.lane_id: lane for lane in p.lanes}
    clear_height = p.clear_height.to("m").value
    maintenance = p.maintenance_clearance.to("m").value
    for system, extent in top_extents.items():
        lane_id = getattr(design.choice, f"{system}_lane_id")
        elevation = lanes[lane_id].elevation.to("m").value
        margin = clear_height - elevation - extent - maintenance
        evidence = EvidenceItem.create(
            kind="maintenance_clearance",
            formula="margin=clear_height-route_centerline-top_extent-maintenance_allowance",
            inputs={
                "system": system,
                "clear_height_m": clear_height,
                "route_elevation_m": elevation,
                "top_extent_m": extent,
                "maintenance_allowance_m": maintenance,
            },
            assumptions=("Vertical clearance is a conservative service-bay screen.",),
            validity_domain=("Rectilinear route sections in the configured ceiling zone.",),
            fidelity=Fidelity.F1,
            evaluator="geometry.clearance",
            evaluator_version="1.0.0",
        )
        evidence_items.append(evidence)
        constraints.append(
            ConstraintResult(
                key=f"{system}_maintenance_clearance",
                status=VerificationStatus.PASS if margin >= -1e-9 else VerificationStatus.FAIL,
                margin=q(margin, "m"),
                message=f"{system.capitalize()} vertical maintenance margin is {margin:.6g} m.",
                evaluator="geometry.clearance",
                evidence_id=evidence.evidence_id,
                critical=True,
            )
        )
    return tuple(constraints), tuple(evidence_items)


def _capacity_constraints(
    design: ServiceSpineDesign,
) -> tuple[tuple[ConstraintResult, ...], tuple[EvidenceItem, ...]]:
    p = design.parameters
    loads = {
        "ventilation": p.lane_load_ventilation,
        "hydronic": p.lane_load_hydronic,
        "electrical": p.lane_load_electrical,
    }
    lane_loads: dict[str, int] = defaultdict(int)
    for system, load in loads.items():
        lane_loads[getattr(design.choice, f"{system}_lane_id")] += load
    evidence = EvidenceItem.create(
        kind="service_lane_and_shaft_capacity",
        formula="used_capacity=sum(system capacity units assigned to lane/shaft)",
        inputs={"lane_loads": dict(sorted(lane_loads.items())), "system_loads": loads},
        assumptions=("Capacity units are configured discrete packing screens.",),
        validity_domain=("Coarse topology capacity; fine rack geometry checked separately.",),
        fidelity=Fidelity.F0,
        evaluator="routing.capacity",
        evaluator_version="1.0.0",
    )
    constraints: list[ConstraintResult] = []
    for lane in p.lanes:
        used = lane_loads[lane.lane_id]
        constraints.append(
            ConstraintResult(
                key=f"lane_capacity:{lane.lane_id}",
                status=VerificationStatus.PASS
                if used <= lane.capacity_units
                else VerificationStatus.FAIL,
                margin=q(float(lane.capacity_units - used), "1"),
                message=f"Lane {lane.lane_id} uses {used}/{lane.capacity_units} capacity units.",
                evaluator="routing.capacity",
                evidence_id=evidence.evidence_id,
                critical=True,
            )
        )
    shaft = next(item for item in p.shafts if item.option_id == design.choice.shaft_id)
    total = sum(loads.values())
    constraints.append(
        ConstraintResult(
            key="shaft_capacity",
            status=VerificationStatus.PASS
            if total <= shaft.capacity_units
            else VerificationStatus.FAIL,
            margin=q(float(shaft.capacity_units - total), "1"),
            message=f"Shaft {shaft.option_id} uses {total}/{shaft.capacity_units} capacity units.",
            evaluator="routing.capacity",
            evidence_id=evidence.evidence_id,
            critical=True,
        )
    )
    return tuple(constraints), (evidence,)


def evaluate_design(design: ServiceSpineDesign) -> IntegratedEvaluation:
    """Fully recompute all coupled quantities and metrics for one immutable design."""

    with ReadTrace().activate():
        duct, _ = select_duct(design)
        pipe, _ = select_pipe(design)
        duct_half_extent = max(duct.width.to("m").value, duct.height.to("m").value) / 2.0
        pipe_radius = pipe.inside_diameter.to("m").value / 2.0
        routes = route_all_systems(
            design,
            duct_half_extent_m=duct_half_extent,
            pipe_radius_m=pipe_radius,
            tray_half_extent_m=design.parameters.electrical_tray_half_extent.to("m").value,
        )
        ventilation_route, hydronic_route, electrical_route = routes
        conductor, _ = select_conductor(design, electrical_route.length.to("m").value)
        ventilation = evaluate_ventilation(design, ventilation_route, duct)
        hydronic = evaluate_hydronic(design, hydronic_route, pipe)
        electrical = evaluate_electrical(design, electrical_route, conductor)
        penetration_count = sum(len(route.penetration_ids) for route in routes)
        structure = evaluate_structure(design, penetration_count)
        quantities = recompute_quantities(design, routes, structure, ventilation)
        cost_carbon = evaluate_cost_carbon(design, quantities)

    intent_constraint = check_architectural_intent(design)
    intent_evidence = architectural_intent_evidence(design)
    qualification_evidence = EvidenceItem.create(
        kind="source_optimization_qualification",
        formula="optimization_qualification == 'qualified'",
        inputs={
            "qualification": design.parameters.optimization_qualification,
            "evidence": design.parameters.qualification_evidence,
        },
        assumptions=(
            "Observed source route bands are not optimization eligibility without "
            "architectural-intent review.",
        ),
        validity_domain=("Source-parameterized campaigns only.",),
        fidelity=Fidelity.F0,
        evaluator="intent.source_qualification",
        evaluator_version="1.0.0",
    )
    source_qualified = design.parameters.optimization_qualification == "qualified"
    qualification_constraint = ConstraintResult(
        key="source_optimization_qualification",
        status=VerificationStatus.PASS if source_qualified else VerificationStatus.UNKNOWN,
        margin=q(1.0 if source_qualified else -1.0, "1"),
        message=(
            "Source choice domains are qualified for this campaign."
            if source_qualified
            else "Source observations are unqualified for optimizer release pending intent review."
        ),
        evaluator="intent.source_qualification",
        evidence_id=qualification_evidence.evidence_id,
        critical=True,
    )
    geometry_constraints, geometry_evidence = _geometry_constraints(
        design,
        duct_height_m=duct.height.to("m").value,
        pipe_diameter_m=pipe.inside_diameter.to("m").value,
    )
    capacity_constraints, capacity_evidence = _capacity_constraints(design)
    route_evidence = EvidenceItem.create(
        kind="deterministic_route_embedding",
        formula="capacity-screened rectilinear A* via selected shaft and service lane",
        inputs={
            "routes": [route.model_dump(mode="json") for route in routes],
            "obstacle_hash": canonical_hash(design.parameters.obstacles, prefix="obstacles"),
        },
        assumptions=("Routing graph uses configured rectilinear grid resolution.",),
        validity_domain=("Configured service-bay routing domain only.",),
        fidelity=Fidelity.F1,
        evaluator="routing.deterministic_a_star",
        evaluator_version="1.0.0",
    )
    all_constraints = (
        (intent_constraint, qualification_constraint)
        + capacity_constraints
        + geometry_constraints
        + structure.constraints
        + ventilation.constraints
        + hydronic.constraints
        + electrical.constraints
        + cost_carbon.constraints
    )
    energy = (
        ventilation.annual_energy.to("kWh").value
        + hydronic.annual_energy.to("kWh").value
        + electrical.annual_energy.to("kWh").value
    )
    energy_evidence = EvidenceItem.create(
        kind="integrated_distribution_energy",
        formula=(
            "annual_distribution_energy = fan_distribution_energy "
            "+ pump_distribution_energy + feeder_loss_energy"
        ),
        inputs={
            "fan_distribution_energy": ventilation.annual_energy.to("kWh").model_dump(mode="json"),
            "pump_distribution_energy": hydronic.annual_energy.to("kWh").model_dump(mode="json"),
            "feeder_loss_energy": electrical.annual_energy.to("kWh").model_dump(mode="json"),
        },
        assumptions=(
            "The total covers modeled distribution fan, pump, and feeder-loss energy only.",
        ),
        validity_domain=(
            "Configured conceptual service-spine operating profile; not whole-building EUI.",
        ),
        fidelity=Fidelity.F1,
        evaluator=EVALUATOR,
        evaluator_version=VERSION,
    )
    u = design.parameters.factors.relative_uncertainty.si_value
    cost_uncertainty = UncertaintyInterval(
        p10=cost_carbon.modeled_cost_p10,
        p50=cost_carbon.modeled_cost_p50,
        p90=cost_carbon.modeled_cost_p90,
    )
    carbon_uncertainty = UncertaintyInterval(
        p10=cost_carbon.modeled_carbon_p10,
        p50=cost_carbon.modeled_carbon_p50,
        p90=cost_carbon.modeled_carbon_p90,
    )
    energy_uncertainty = UncertaintyInterval(
        p10=q(energy * (1.0 - min(u, 0.10)), "kWh"),
        p50=q(energy, "kWh"),
        p90=q(energy * (1.0 + min(u, 0.10)), "kWh"),
    )
    construction_evidence_id = quantities.evidence[0].evidence_id
    metrics = (
        MetricValue(
            key="modeled_cost",
            value=cost_carbon.modeled_cost_p50,
            label=(
                f"Modeled-scope installed cost ({design.parameters.factors.currency})"
                if design.parameters.factors.supported
                else "Prototype unsupported modeled-cost proxy (not a headline claim)"
            ),
            fidelity=Fidelity.F1,
            evaluator="cost_carbon.versioned_factors",
            evaluator_version="1.0.0",
            evidence_id=cost_carbon.evidence[0].evidence_id,
            uncertainty=cost_uncertainty,
            model_scope=(
                "conceptual modeled scope"
                if design.parameters.factors.supported
                else "prototype unsupported search proxy"
            ),
        ),
        MetricValue(
            key="modeled_carbon_a1_a3",
            value=cost_carbon.modeled_carbon_p50,
            label=(
                "Modeled A1-A3 embodied-carbon proxy"
                if design.parameters.factors.supported
                else "Prototype unsupported A1-A3 carbon proxy (not a headline claim)"
            ),
            fidelity=Fidelity.F1,
            evaluator="cost_carbon.versioned_factors",
            evaluator_version="1.0.0",
            evidence_id=cost_carbon.evidence[0].evidence_id,
            uncertainty=carbon_uncertainty,
            model_scope=(
                "conceptual modeled scope"
                if design.parameters.factors.supported
                else "prototype unsupported search proxy"
            ),
        ),
        MetricValue(
            key="annual_distribution_energy",
            value=q(energy, "kWh"),
            label="Annual modeled distribution energy",
            fidelity=Fidelity.F1,
            evaluator=EVALUATOR,
            evaluator_version=VERSION,
            evidence_id=energy_evidence.evidence_id,
            uncertainty=energy_uncertainty,
        ),
        MetricValue(
            key="usable_area",
            value=quantities.usable_area,
            label="Usable area inside protected envelope",
            fidelity=Fidelity.F1,
            evaluator="construction.geometry_quantities",
            evaluator_version="1.0.0",
            evidence_id=construction_evidence_id,
        ),
        MetricValue(
            key="unique_assembly_families",
            value=quantities.unique_assembly_families,
            label="Unique service-rack/assembly families",
            fidelity=Fidelity.F1,
            evaluator="construction.geometry_quantities",
            evaluator_version="1.0.0",
            evidence_id=construction_evidence_id,
        ),
        MetricValue(
            key="ventilation_route_length",
            value=quantities.duct_length,
            label="Major ventilation route length",
            fidelity=Fidelity.F1,
            evaluator="routing.deterministic_a_star",
            evaluator_version="1.0.0",
            evidence_id=route_evidence.evidence_id,
        ),
        MetricValue(
            key="penetration_count",
            value=quantities.penetration_count,
            label="Modeled structural penetration count",
            fidelity=Fidelity.F1,
            evaluator="construction.geometry_quantities",
            evaluator_version="1.0.0",
            evidence_id=construction_evidence_id,
        ),
        MetricValue(
            key="fan_energy",
            value=ventilation.annual_energy,
            label="Annual modeled fan distribution energy",
            fidelity=Fidelity.F1,
            evaluator="ventilation.darcy_weisbach",
            evaluator_version="1.0.0",
            evidence_id=ventilation.evidence[0].evidence_id,
        ),
        MetricValue(
            key="pump_energy",
            value=hydronic.annual_energy,
            label="Annual modeled pump distribution energy",
            fidelity=Fidelity.F1,
            evaluator="hydronic.darcy_weisbach",
            evaluator_version="1.0.0",
            evidence_id=hydronic.evidence[0].evidence_id,
        ),
        MetricValue(
            key="feeder_loss_energy",
            value=electrical.annual_energy,
            label="Annual modeled feeder loss",
            fidelity=Fidelity.F1,
            evaluator="electrical.conceptual_radial",
            evaluator_version="1.0.0",
            evidence_id=electrical.evidence[0].evidence_id,
        ),
        MetricValue(
            key="supported_cost_coverage",
            value=cost_carbon.supported_cost_coverage,
            label="Supported modeled cost coverage",
            fidelity=Fidelity.F1,
            evaluator="cost_carbon.versioned_factors",
            evaluator_version="1.0.0",
            evidence_id=cost_carbon.evidence[0].evidence_id,
        ),
    )
    all_evidence = (
        (route_evidence, intent_evidence, qualification_evidence, energy_evidence)
        + capacity_evidence
        + geometry_evidence
        + structure.evidence
        + ventilation.evidence
        + hydronic.evidence
        + electrical.evidence
        + quantities.evidence
        + cost_carbon.evidence
    )
    return IntegratedEvaluation(
        input_hash=design.design_hash,
        routes=routes,
        structure=structure,
        ventilation=ventilation,
        hydronic=hydronic,
        electrical=electrical,
        quantities=quantities,
        cost_carbon=cost_carbon,
        metrics=metrics,
        constraints=all_constraints,
        evidence=all_evidence,
    )
