"""Balanced aggregated three-phase radial feeder sizing."""

from __future__ import annotations

import math

from concordia.kernel.models import ConstraintResult, EvidenceItem, Fidelity, VerificationStatus
from concordia.kernel.units import q
from concordia.representation.service_bay import ConductorCatalogEntry, ServiceSpineDesign
from concordia.routing.channel_graph import RouteResult

from .models import ElectricalResult

EVALUATOR = "electrical.conceptual_radial"
VERSION = "1.0.0"


def _current(design: ServiceSpineDesign) -> float:
    p = design.parameters
    load = p.electrical_load.to("W").value * p.electrical_diversity_factor.si_value
    voltage = p.line_voltage.to("V").value
    return load / (math.sqrt(3.0) * voltage * p.power_factor.si_value)


def select_conductor(
    design: ServiceSpineDesign, route_length_m: float
) -> tuple[ConductorCatalogEntry, bool]:
    p = design.parameters
    current = _current(design)
    voltage = p.line_voltage.to("V").value
    maximum_drop = p.maximum_voltage_drop.si_value
    entries = sorted(p.catalogs.conductors, key=lambda item: item.area.to("m2").value)
    for entry in entries:
        resistance = entry.resistance_per_length.to("ohm/m").value * route_length_m
        drop = math.sqrt(3.0) * current * resistance * p.power_factor.si_value
        if current <= entry.ampacity.to("A").value and drop / voltage <= maximum_drop:
            return entry, True
    return entries[-1], False


def evaluate_electrical(
    design: ServiceSpineDesign, route: RouteResult, conductor: ConductorCatalogEntry
) -> ElectricalResult:
    p = design.parameters
    load = p.electrical_load.to("W").value
    diversified = load * p.electrical_diversity_factor.si_value
    current = _current(design)
    length = route.length.to("m").value
    resistance = conductor.resistance_per_length.to("ohm/m").value * length
    voltage = p.line_voltage.to("V").value
    drop = math.sqrt(3.0) * current * resistance * p.power_factor.si_value
    drop_ratio = drop / voltage
    loss = 3.0 * current**2 * resistance
    hours = p.annual_operating_hours.to("h").value
    energy = loss * hours / 1000.0
    tray_area = p.electrical_tray_usable_area.to("m2").value
    tray_fill = 3.0 * conductor.area.to("m2").value / tray_area
    evidence = EvidenceItem.create(
        kind="electrical_radial_feeder",
        formula=("I=P/(sqrt(3)*V*pf); dV=sqrt(3)*I*R*L*pf; Ploss=3*I^2*R*L; Eloss=Ploss*h"),
        inputs={
            "load_W": load,
            "diversity_factor": p.electrical_diversity_factor.si_value,
            "line_voltage_V": voltage,
            "power_factor": p.power_factor.si_value,
            "length_m": length,
            "resistance_ohm_per_m": conductor.resistance_per_length.to("ohm/m").value,
            "ampacity_A": conductor.ampacity.to("A").value,
            "tray_usable_area_m2": tray_area,
            "maximum_tray_fill": p.maximum_tray_fill.si_value,
            "hours": hours,
        },
        assumptions=(
            "Balanced aggregated three-phase radial feeder.",
            "Reactance, harmonics, fault duty, and final-circuit design are outside scope.",
            "Diversity is an explicit unit-bearing frozen parameter.",
        ),
        validity_domain=("Conceptual major electrical distribution only.",),
        fidelity=Fidelity.F1,
        evaluator=EVALUATOR,
        evaluator_version=VERSION,
    )
    ampacity_ok = current <= conductor.ampacity.to("A").value
    drop_ok = drop_ratio <= p.maximum_voltage_drop.si_value
    fill_ok = tray_fill <= p.maximum_tray_fill.si_value
    constraints = (
        ConstraintResult(
            key="feeder_ampacity",
            status=VerificationStatus.PASS if ampacity_ok else VerificationStatus.FAIL,
            margin=q(conductor.ampacity.to("A").value - current, "A"),
            message=f"Conceptual feeder current is {current:.6g} A.",
            evaluator=EVALUATOR,
            evidence_id=evidence.evidence_id,
            critical=True,
        ),
        ConstraintResult(
            key="feeder_voltage_drop",
            status=VerificationStatus.PASS if drop_ok else VerificationStatus.FAIL,
            margin=q(p.maximum_voltage_drop.si_value - drop_ratio, "1"),
            message=f"Conceptual voltage-drop ratio is {drop_ratio:.6g}.",
            evaluator=EVALUATOR,
            evidence_id=evidence.evidence_id,
            critical=True,
        ),
        ConstraintResult(
            key="tray_fill",
            status=VerificationStatus.PASS if fill_ok else VerificationStatus.FAIL,
            margin=q(p.maximum_tray_fill.si_value - tray_fill, "1"),
            message=f"Conceptual tray-fill ratio is {tray_fill:.6g}.",
            evaluator=EVALUATOR,
            evidence_id=evidence.evidence_id,
            critical=True,
        ),
        ConstraintResult(
            key="electrical_route_continuity",
            status=route.status,
            margin=q(1.0 if route.status == VerificationStatus.PASS else -1.0, "1"),
            message="Electrical route is continuous."
            if route.status == VerificationStatus.PASS
            else "Electrical route failed.",
            evaluator=EVALUATOR,
            evidence_id=evidence.evidence_id,
            critical=True,
        ),
    )
    return ElectricalResult(
        catalog_id=conductor.catalog_id,
        connected_load=q(load, "W"),
        diversified_demand=q(diversified, "W"),
        current=q(current, "A"),
        ampacity=conductor.ampacity,
        voltage_drop=q(drop, "V"),
        voltage_drop_ratio=q(drop_ratio, "1"),
        feeder_loss=q(loss, "W"),
        annual_energy=q(energy, "kWh"),
        tray_fill=q(tray_fill, "1"),
        constraints=constraints,
        evidence=(evidence,),
    )
