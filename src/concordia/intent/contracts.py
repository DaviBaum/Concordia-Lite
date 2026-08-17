"""Fail-closed architectural-intent checks."""

from __future__ import annotations

from concordia.kernel.models import ConstraintResult, EvidenceItem, Fidelity, VerificationStatus
from concordia.kernel.units import q
from concordia.representation.service_bay import ServiceSpineDesign

EVALUATOR = "architectural_intent"
VERSION = "1.0.0"


def architectural_intent_evidence(design: ServiceSpineDesign) -> EvidenceItem:
    expected = design.parameters.protected_contract_hash
    actual = design.protected_contract_hash
    return EvidenceItem.create(
        kind="architectural_intent_contract",
        formula="candidate.protected_contract_hash == frozen_baseline.protected_contract_hash",
        inputs={"expected": expected, "actual": actual},
        assumptions=("Protected geometry is content-addressed outside optimization choices.",),
        validity_domain=("Only registered service-spine transformations are allowed.",),
        fidelity=Fidelity.F0,
        evaluator=EVALUATOR,
        evaluator_version=VERSION,
    )


def check_architectural_intent(design: ServiceSpineDesign) -> ConstraintResult:
    expected = design.parameters.protected_contract_hash
    actual = design.protected_contract_hash
    evidence = architectural_intent_evidence(design)
    passed = expected == actual
    return ConstraintResult(
        key="protected_architecture_unchanged",
        status=VerificationStatus.PASS if passed else VerificationStatus.FAIL,
        margin=q(0.0 if passed else -1.0, "1"),
        message=(
            "Protected architectural contract is unchanged."
            if passed
            else "Protected architectural contract hash changed."
        ),
        evaluator=EVALUATOR,
        evidence_id=evidence.evidence_id,
        critical=True,
    )
