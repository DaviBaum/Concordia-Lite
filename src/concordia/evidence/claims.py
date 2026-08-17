"""Machine-readable claims compiled only from stored verified metrics."""

from __future__ import annotations

from concordia.kernel.models import CandidateRecord, ClaimRecord, VerificationStatus
from concordia.kernel.units import q

INDEPENDENTLY_RECONCILED_CLAIM_METRICS = {
    "modeled_cost",
    "modeled_carbon_a1_a3",
    "annual_distribution_energy",
    "usable_area",
    "unique_assembly_families",
}


def _claim_source_inputs(baseline: CandidateRecord, comparison: CandidateRecord) -> tuple[str, ...]:
    values = [baseline.design_hash, comparison.design_hash]
    for candidate in (baseline, comparison):
        parameters = candidate.design.get("parameters")
        if isinstance(parameters, dict):
            source_hash = parameters.get("source_hash")
            if isinstance(source_hash, str) and source_hash:
                values.append(source_hash)
    return tuple(dict.fromkeys(values))


def build_claim_records(
    baseline: CandidateRecord,
    comparison: CandidateRecord,
    *,
    baseline_verification_status: VerificationStatus | None = None,
    baseline_verification_artifact_hash: str | None = None,
    verification_artifact_hash: str | None = None,
) -> tuple[ClaimRecord, ...]:
    if (
        baseline_verification_status != VerificationStatus.PASS
        or baseline_verification_artifact_hash is None
        or comparison.verification_status != VerificationStatus.PASS
        or verification_artifact_hash is None
    ):
        return ()
    base_metrics = {metric.key: metric for metric in baseline.metrics}
    comparison_metrics = {metric.key: metric for metric in comparison.metrics}
    coverage = comparison_metrics.get("supported_cost_coverage")
    supported_cost_carbon = coverage is not None and coverage.value.si_value >= 1.0 - 1e-12
    source_inputs = _claim_source_inputs(baseline, comparison)
    claims = []
    claimable = (
        set(base_metrics)
        .intersection(comparison_metrics)
        .intersection(INDEPENDENTLY_RECONCILED_CLAIM_METRICS)
    )
    for key in sorted(claimable):
        if key in {"modeled_cost", "modeled_carbon_a1_a3"} and not supported_cost_carbon:
            continue
        before = base_metrics[key]
        after = comparison_metrics[key]
        converted = after.value.to(before.value.unit)
        delta = converted.value - before.value.value
        if abs(delta) <= 1e-12:
            continue
        relative = None
        if abs(before.value.value) > 1e-12:
            relative = q(delta / abs(before.value.value), "1")
        unit_suffix = "" if before.value.unit == "1" else f" {before.value.unit}"
        payload = {
            "statement": (
                f"{after.label} changed from {before.value.value:.6g}{unit_suffix} "
                f"to {converted.value:.6g}{unit_suffix} within the declared "
                "conceptual modeled scope."
            ),
            "baseline_candidate": baseline.candidate_id,
            "comparison_candidate": comparison.candidate_id,
            "metric": key,
            "absolute_value": q(delta, before.value.unit),
            "relative_value": relative,
            "unit": before.value.unit,
            "uncertainty": after.uncertainty,
            "model_scope": after.model_scope,
            "fidelity": after.fidelity,
            "evaluator": after.evaluator,
            "source_inputs": source_inputs,
            "artifacts": tuple(
                dict.fromkeys(
                    (
                        before.evidence_id,
                        after.evidence_id,
                        baseline_verification_artifact_hash,
                        verification_artifact_hash,
                    )
                )
            ),
            "verification_status": comparison.verification_status,
            "limitations": (
                "Conceptual modeled scope only.",
                "Not a permit-ready, stamped, or measured-building validation claim.",
            ),
            "report_ui_locations": ("demo_bundle.json:candidates", "demo_bundle.json:claims"),
        }
        claims.append(ClaimRecord.from_payload(**payload))
    return tuple(claims)
