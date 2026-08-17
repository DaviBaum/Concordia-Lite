"""Conceptual simply-supported timber member evaluator."""

from __future__ import annotations

from concordia.kernel.models import ConstraintResult, EvidenceItem, Fidelity, VerificationStatus
from concordia.kernel.units import q
from concordia.representation.service_bay import ServiceSpineDesign

from .models import StructuralResult

EVALUATOR = "structure.conceptual_beam"
VERSION = "1.0.0"


def evaluate_structure(design: ServiceSpineDesign, penetration_count: int) -> StructuralResult:
    p = design.parameters
    member = next(
        item
        for item in p.catalogs.structural
        if item.catalog_id == design.choice.structural_catalog_id
    )
    w = p.imposed_line_load.to("N/m").value
    length = p.structural_span.to("m").value
    elastic_modulus = member.elastic_modulus.to("Pa_modulus").value
    inertia = member.second_moment.to("m4").value
    reaction = w * length / 2.0
    maximum_moment = w * length**2 / 8.0
    maximum_deflection = 5.0 * w * length**4 / (384.0 * elastic_modulus * inertia)
    deflection_limit = length / p.deflection_limit_ratio
    raw_capacity = member.moment_capacity.to("N*m").value
    penalty = p.penetration_capacity_penalty.si_value * penetration_count
    effective_capacity = raw_capacity * max(0.1, 1.0 - penalty)
    utilization = maximum_moment / effective_capacity
    equilibrium_residual = abs(2.0 * reaction - w * length) / max(abs(w * length), 1.0)
    member_volume = member.cross_section_area.to("m2").value * length
    evidence = EvidenceItem.create(
        kind="structural_conceptual_member",
        formula=("R=wL/2; Mmax=wL^2/8; delta=5wL^4/(384EI); U=Mmax/[Mcap*(1-n_pen*penalty)]"),
        inputs={
            "line_load_N_per_m": w,
            "span_m": length,
            "E_Pa": elastic_modulus,
            "I_m4": inertia,
            "catalog_capacity_Nm": raw_capacity,
            "penetration_count": penetration_count,
            "penetration_penalty": p.penetration_capacity_penalty.si_value,
        },
        assumptions=(
            "Simply supported conceptual member under uniform gravity line load.",
            "Penetration capacity reduction is a configured conservative screen, not "
            "connection design.",
        ),
        validity_domain=(
            "Linear elastic small-displacement behavior.",
            "Conceptual gravity screening only; no fire, vibration, robustness, or "
            "connection verification.",
        ),
        fidelity=Fidelity.F1,
        evaluator=EVALUATOR,
        evaluator_version=VERSION,
    )
    utilization_constraint = ConstraintResult(
        key="structural_utilization",
        status=VerificationStatus.PASS if utilization <= 1.0 else VerificationStatus.FAIL,
        margin=q(1.0 - utilization, "1"),
        message=f"Conceptual member utilization is {utilization:.6g}.",
        evaluator=EVALUATOR,
        evidence_id=evidence.evidence_id,
        critical=True,
    )
    deflection_constraint = ConstraintResult(
        key="structural_deflection",
        status=(
            VerificationStatus.PASS
            if maximum_deflection <= deflection_limit
            else VerificationStatus.FAIL
        ),
        margin=q(deflection_limit - maximum_deflection, "m"),
        message=(
            f"Conceptual deflection {maximum_deflection:.6g} m versus "
            f"limit {deflection_limit:.6g} m."
        ),
        evaluator=EVALUATOR,
        evidence_id=evidence.evidence_id,
        critical=True,
    )
    equilibrium_constraint = ConstraintResult(
        key="structural_equilibrium",
        status=(
            VerificationStatus.PASS if equilibrium_residual <= 1e-12 else VerificationStatus.FAIL
        ),
        margin=q(1e-12 - equilibrium_residual, "1"),
        message=f"Relative reaction-balance residual is {equilibrium_residual:.3e}.",
        evaluator=EVALUATOR,
        evidence_id=evidence.evidence_id,
        critical=True,
    )
    return StructuralResult(
        catalog_id=member.catalog_id,
        reaction_each=q(reaction, "N"),
        maximum_moment=q(maximum_moment, "N*m"),
        maximum_deflection=q(maximum_deflection, "m"),
        deflection_limit=q(deflection_limit, "m"),
        utilization=q(utilization, "1"),
        equilibrium_residual=q(equilibrium_residual, "1"),
        member_volume=q(member_volume, "m3"),
        constraints=(utilization_constraint, deflection_constraint, equilibrium_constraint),
        evidence=(evidence,),
    )
