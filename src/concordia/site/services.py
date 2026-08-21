"""Bridge from generated massings to the frozen service-spine evaluator.

Each massing is represented by one representative per-floor service bay carved
from its primary wing.  That bay is evaluated with the authoritative
``evaluate_design`` pipeline over a deterministic sample of topology choices,
and whole-building figures are obtained by scaling the per-bay result by
``GFA / bay area``.  The scaling is a declared proxy: it assumes every floor
plate behaves like the representative bay, and results carry that label.
"""

from __future__ import annotations

import random

from concordia.disciplines.integrated import evaluate_design
from concordia.disciplines.models import IntegratedEvaluation
from concordia.kernel.hashing import canonical_hash, imported_stable_id
from concordia.kernel.models import FrozenModel
from concordia.kernel.units import q
from concordia.representation.service_bay import (
    Box,
    Point3D,
    ServiceBayParameters,
    ServiceLane,
    ServicePorts,
    ServiceSpineDesign,
    ShaftOption,
    TopologyChoice,
    coupled_service_bay_parameters,
)

from .massing import MassingCandidate
from .parcel import ParcelModel
from .zoning import ZoningRules

VENTILATION_FLOW_M3_S_PER_M2 = 0.0015  # 1.5 L/s/m2 office outdoor-air proxy
HEATING_POWER_W_PER_M2 = 40.0
HEATING_DELTA_T_K = 5.0
WATER_HEAT_CAPACITY_J_PER_KG_K = 4186.0
ELECTRICAL_LOAD_W_PER_M2 = 60.0
NET_TO_GROSS = 0.82
MAX_BAY_LENGTH_M = 36.0
SLAB_ZONE_M = 0.4

PROXY_LABEL = "prototype unsupported whole-building proxy (per-bay result x GFA/bay-area)"


class BuildingTotals(FrozenModel):
    annual_distribution_energy_kwh: float
    modeled_cost_eur: float
    modeled_carbon_kgco2e: float
    usable_area_m2: float
    scale_factor: float
    label: str = PROXY_LABEL


class EvaluatedBuilding(FrozenModel):
    massing: MassingCandidate
    candidate_id: str
    feasible: bool
    failure_reasons: tuple[str, ...]
    choice: TopologyChoice | None
    bay_width_m: float
    bay_depth_m: float
    bay_clear_height_m: float
    bay_area_m2: float
    per_bay_energy_kwh: float
    per_bay_cost_eur: float
    per_bay_carbon_kgco2e: float
    per_bay_usable_m2: float
    totals: BuildingTotals
    topologies_evaluated: int
    topologies_feasible: int
    shaft_center_uv: tuple[float, float]
    shaft_side_m: float
    route_points: tuple[tuple[str, tuple[tuple[float, float, float], ...]], ...]
    headline_evidence_ids: tuple[str, ...]


def _sid(source_hash: str, role: str, index: str) -> str:
    return imported_stable_id(
        source_file_hash=source_hash,
        discipline="site_prototype",
        ifc_guid=index,
        source_phase="generated-massing",
        semantic_role=role,
    )


def service_parameters_for(
    massing: MassingCandidate, parcel: ParcelModel, rules: ZoningRules
) -> ServiceBayParameters:
    fixture = coupled_service_bay_parameters()
    primary = max(massing.wings, key=lambda wing: wing.length * wing.depth)
    width = min(primary.length, MAX_BAY_LENGTH_M)
    depth = primary.depth
    clear_height = rules.floor_height_m - SLAB_ZONE_M
    bay_area = width * depth
    source_hash = canonical_hash(
        {
            "parcel": parcel.model_dump(mode="json"),
            "massing": massing.model_dump(mode="json"),
            "bay": {"width_m": width, "depth_m": depth},
        },
        prefix="sha256",
    )
    protected = ("parcel boundary", "zoning envelope", "massing footprint", "floor elevations")
    contract_payload = {
        "protected": protected,
        "width_m": width,
        "depth_m": depth,
        "height_m": clear_height,
        "massing": massing.name,
    }
    shaft_side = min(2.2, max(1.2, 1.0 + 0.06 * massing.floors))
    shafts = tuple(
        ShaftOption(
            stable_id=_sid(source_hash, "eligible_shaft", option_id),
            option_id=option_id,
            center=Point3D(x=q(width * fraction, "m"), y=q(depth / 2.0, "m"), z=q(0.0, "m")),
            width=q(shaft_side, "m"),
            depth=q(shaft_side, "m"),
            capacity_units=capacity,
        )
        for option_id, fraction, capacity in (
            ("shaft_third", 1.0 / 3.0, 6),
            ("shaft_two_thirds", 2.0 / 3.0, 5),
        )
    )
    lane_band = clear_height - 0.25
    lanes = tuple(
        ServiceLane(
            lane_id=lane_id,
            elevation=q(round(lane_band * fraction, 3), "m"),
            capacity_units=capacity,
            route_cost_factor=cost_factor,
        )
        for lane_id, fraction, capacity, cost_factor in (
            ("lane_low", 0.695, 4, 1.03),
            ("lane_mid", 0.773, 5, 1.00),
            ("lane_high", 0.875, 5, 1.02),
            ("lane_top", 1.000, 3, 1.08),
        )
    )
    beam = Box(
        stable_id=_sid(source_hash, "secondary_beam", "beam-mid"),
        minimum=Point3D(x=q(width / 2.0 - 0.25, "m"), y=q(0.0, "m"), z=q(clear_height - 0.9, "m")),
        maximum=Point3D(
            x=q(width / 2.0 + 0.25, "m"), y=q(depth, "m"), z=q(clear_height - 0.58, "m")
        ),
        penetrable=True,
        semantic_role="generated secondary beam crossing the service bay",
    )
    hydronic_flow = (
        HEATING_POWER_W_PER_M2
        * bay_area
        / (998.0 * WATER_HEAT_CAPACITY_J_PER_KG_K * HEATING_DELTA_T_K)
    )
    return fixture.model_copy(
        update={
            "source_kind": "site_prototype_massing",
            "source_hash": source_hash,
            "building_name": f"Generated massing {massing.name}",
            "attribution": "Concordia-Lite site prototype; massing generated, not authored",
            "source_status": "generated massing; no professional design authority",
            "limitations": (
                "Massing is machine-generated from declared zoning inputs, not a design.",
                "One representative per-floor bay stands in for the whole building.",
                "Cost and carbon factors are illustrative fixture inputs.",
                "No code-compliance or permit-ready conclusion is supported.",
            ),
            "optimization_qualification": "unqualified",
            "qualification_evidence": (
                "No architectural-intent review exists for a generated massing.",
            ),
            "width": q(width, "m"),
            "depth": q(depth, "m"),
            "clear_height": q(clear_height, "m"),
            "gross_usable_area": q(round(bay_area * NET_TO_GROSS, 2), "m2"),
            "protected_contract_hash": canonical_hash(contract_payload, prefix="intent"),
            "protected_architecture": protected,
            "shafts": shafts,
            "lanes": lanes,
            "ports": ServicePorts(
                ventilation_source=Point3D(
                    x=q(0.0, "m"), y=q(round(depth * 0.15, 3), "m"), z=q(0.0, "m")
                ),
                ventilation_terminal=Point3D(
                    x=q(width, "m"), y=q(round(depth * 0.85, 3), "m"), z=q(0.0, "m")
                ),
                hydronic_source=Point3D(x=q(0.0, "m"), y=q(depth / 2.0, "m"), z=q(0.0, "m")),
                hydronic_terminal=Point3D(x=q(width, "m"), y=q(depth / 2.0, "m"), z=q(0.0, "m")),
                electrical_source=Point3D(
                    x=q(0.0, "m"), y=q(round(depth * 0.85, 3), "m"), z=q(0.0, "m")
                ),
                electrical_terminal=Point3D(
                    x=q(width, "m"), y=q(round(depth * 0.15, 3), "m"), z=q(0.0, "m")
                ),
            ),
            "obstacles": (beam,),
            "ventilation_flow": q(round(VENTILATION_FLOW_M3_S_PER_M2 * bay_area, 4), "m3/s"),
            "hydronic_flow": q(round(hydronic_flow, 6), "m3/s"),
            "electrical_load": q(round(ELECTRICAL_LOAD_W_PER_M2 * bay_area / 1000.0, 2), "kW"),
        }
    )


def _topology_space(parameters: ServiceBayParameters) -> tuple[TopologyChoice, ...]:
    choices = []
    lane_ids = [lane.lane_id for lane in parameters.lanes]
    for shaft in parameters.shafts:
        for ventilation in lane_ids:
            for hydronic in lane_ids:
                for electrical in lane_ids:
                    for structural in parameters.catalogs.structural:
                        for equipment in parameters.equipment_options:
                            for shared in (False, True):
                                choices.append(
                                    TopologyChoice(
                                        shaft_id=shaft.option_id,
                                        ventilation_lane_id=ventilation,
                                        hydronic_lane_id=hydronic,
                                        electrical_lane_id=electrical,
                                        structural_catalog_id=structural.catalog_id,
                                        equipment_option_id=equipment.option_id,
                                        shared_rack=shared,
                                    )
                                )
    return tuple(choices)


def _score(evaluation: IntegratedEvaluation) -> float:
    metrics = {metric.key: metric.value for metric in evaluation.metrics}
    return (
        metrics["annual_distribution_energy"].to("kWh").value
        + metrics["modeled_cost"].value / 100.0
        + metrics["modeled_carbon_a1_a3"].value * 2.0
    )


def evaluate_building(
    massing: MassingCandidate,
    parcel: ParcelModel,
    rules: ZoningRules,
    *,
    seed: int,
    topology_budget: int = 32,
) -> EvaluatedBuilding:
    parameters = service_parameters_for(massing, parcel, rules)
    space = _topology_space(parameters)
    rng = random.Random(seed ^ int(parameters.source_hash[-8:], 16))
    sample = sorted(rng.sample(range(len(space)), min(topology_budget, len(space))))
    best: tuple[float, ServiceSpineDesign, IntegratedEvaluation] | None = None
    fallback: tuple[ServiceSpineDesign, IntegratedEvaluation] | None = None
    feasible_count = 0
    for index in sample:
        design = ServiceSpineDesign(
            parameters=parameters,
            choice=space[index],
            protected_contract_hash=parameters.protected_contract_hash,
        )
        evaluation = evaluate_design(design)
        if evaluation.feasible:
            feasible_count += 1
            score = _score(evaluation)
            if best is None or score < best[0]:
                best = (score, design, evaluation)
        elif fallback is None:
            fallback = (design, evaluation)
    bay_area = parameters.width.to("m").value * parameters.depth.to("m").value
    scale = massing.gfa_m2 / bay_area
    if best is None:
        failed_design = fallback[0] if fallback is not None else None
        failed_evaluation = fallback[1] if fallback is not None else None
        return EvaluatedBuilding(
            massing=massing,
            candidate_id=failed_design.candidate_id if failed_design else "candidate:none",
            feasible=False,
            failure_reasons=(
                failed_evaluation.failure_reasons if failed_evaluation else ("no evaluation",)
            ),
            choice=failed_design.choice if failed_design else None,
            bay_width_m=parameters.width.to("m").value,
            bay_depth_m=parameters.depth.to("m").value,
            bay_clear_height_m=parameters.clear_height.to("m").value,
            bay_area_m2=round(bay_area, 2),
            per_bay_energy_kwh=0.0,
            per_bay_cost_eur=0.0,
            per_bay_carbon_kgco2e=0.0,
            per_bay_usable_m2=0.0,
            totals=BuildingTotals(
                annual_distribution_energy_kwh=0.0,
                modeled_cost_eur=0.0,
                modeled_carbon_kgco2e=0.0,
                usable_area_m2=0.0,
                scale_factor=round(scale, 3),
            ),
            topologies_evaluated=len(sample),
            topologies_feasible=0,
            shaft_center_uv=(0.0, 0.0),
            shaft_side_m=0.0,
            route_points=(),
            headline_evidence_ids=(),
        )
    _, design, evaluation = best
    metrics = {metric.key: metric for metric in evaluation.metrics}
    energy = metrics["annual_distribution_energy"].value.to("kWh").value
    cost = metrics["modeled_cost"].value.value
    carbon = metrics["modeled_carbon_a1_a3"].value.value
    usable = metrics["usable_area"].value.to("m2").value
    shaft = next(item for item in parameters.shafts if item.option_id == design.choice.shaft_id)
    shaft_x, shaft_y, _ = shaft.center.meters()
    return EvaluatedBuilding(
        massing=massing,
        candidate_id=design.candidate_id,
        feasible=True,
        failure_reasons=(),
        choice=design.choice,
        bay_width_m=parameters.width.to("m").value,
        bay_depth_m=parameters.depth.to("m").value,
        bay_clear_height_m=parameters.clear_height.to("m").value,
        bay_area_m2=round(bay_area, 2),
        per_bay_energy_kwh=round(energy, 2),
        per_bay_cost_eur=round(cost, 2),
        per_bay_carbon_kgco2e=round(carbon, 2),
        per_bay_usable_m2=round(usable, 2),
        totals=BuildingTotals(
            annual_distribution_energy_kwh=round(energy * scale, 1),
            modeled_cost_eur=round(cost * scale, 1),
            modeled_carbon_kgco2e=round(carbon * scale, 1),
            usable_area_m2=round(usable * scale, 1),
            scale_factor=round(scale, 3),
        ),
        topologies_evaluated=len(sample),
        topologies_feasible=feasible_count,
        shaft_center_uv=(round(shaft_x, 3), round(shaft_y, 3)),
        shaft_side_m=shaft.width.to("m").value,
        route_points=tuple(
            (
                route.system,
                tuple(
                    (round(x, 3), round(y, 3), round(z, 3))
                    for x, y, z in (point.meters() for point in route.points)
                ),
            )
            for route in evaluation.routes
        ),
        headline_evidence_ids=tuple(
            metrics[key].evidence_id
            for key in (
                "annual_distribution_energy",
                "modeled_cost",
                "modeled_carbon_a1_a3",
                "usable_area",
            )
        ),
    )


def _intensities(item: EvaluatedBuilding) -> tuple[float, float, float]:
    """Energy, cost, and carbon per m2 of usable area (absolute totals favor tiny buildings)."""

    usable = max(item.totals.usable_area_m2, 1e-9)
    return (
        item.totals.annual_distribution_energy_kwh / usable,
        item.totals.modeled_cost_eur / usable,
        item.totals.modeled_carbon_kgco2e / usable,
    )


def pareto_front(buildings: tuple[EvaluatedBuilding, ...]) -> tuple[str, ...]:
    """Candidate IDs of non-dominated feasible buildings on intensity + capacity axes."""

    feasible = [item for item in buildings if item.feasible]

    def objectives(item: EvaluatedBuilding) -> tuple[float, float, float, float]:
        energy, cost, carbon = _intensities(item)
        return (energy, cost, carbon, -item.totals.usable_area_m2)

    front = []
    for item in feasible:
        dominated = any(
            all(a <= b for a, b in zip(objectives(other), objectives(item), strict=True))
            and any(a < b for a, b in zip(objectives(other), objectives(item), strict=True))
            for other in feasible
            if other is not item
        )
        if not dominated:
            front.append(item.candidate_id)
    return tuple(front)


def select_hero(
    buildings: tuple[EvaluatedBuilding, ...], front: tuple[str, ...]
) -> EvaluatedBuilding | None:
    """Frozen selection rule: minimum equal-weight normalized score over the front."""

    members = [item for item in buildings if item.candidate_id in front]
    if not members:
        return None
    energies = [_intensities(item)[0] for item in members]
    costs = [_intensities(item)[1] for item in members]
    carbons = [_intensities(item)[2] for item in members]
    usables = [item.totals.usable_area_m2 for item in members]

    def normalized(value: float, values: list[float]) -> float:
        spread = max(values) - min(values)
        return 0.0 if spread <= 0.0 else (value - min(values)) / spread

    def score(item: EvaluatedBuilding) -> float:
        energy, cost, carbon = _intensities(item)
        return (
            0.35 * normalized(energy, energies)
            + 0.25 * normalized(cost, costs)
            + 0.25 * normalized(carbon, carbons)
            + 0.15 * (1.0 - normalized(item.totals.usable_area_m2, usables))
        )

    return min(members, key=lambda item: (score(item), item.candidate_id))
