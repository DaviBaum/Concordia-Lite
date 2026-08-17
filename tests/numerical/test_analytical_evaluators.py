from __future__ import annotations

import pytest

from concordia.disciplines import evaluate_design
from concordia.kernel.models import CandidateRecord, CandidateStatus, Fidelity, VerificationStatus
from concordia.kernel.units import q
from concordia.optimization.campaign import _baseline_design
from concordia.representation import coupled_service_bay_parameters
from concordia.uncertainty import run_adversarial_scenarios
from concordia.verification import verify_candidate


@pytest.mark.numerical
def test_conceptual_models_conserve_and_match_beam_closed_form() -> None:
    design = _baseline_design(coupled_service_bay_parameters())
    result = evaluate_design(design)
    p = design.parameters
    w = p.imposed_line_load.to("N/m").value
    span = p.structural_span.to("m").value
    assert result.structure.reaction_each.to("N").value == pytest.approx(w * span / 2)
    assert result.structure.maximum_moment.to("N*m").value == pytest.approx(w * span**2 / 8)
    assert result.structure.equilibrium_residual.value <= 1e-12
    assert result.ventilation.conservation_residual.value == 0
    assert result.hydronic.conservation_residual.value <= 1e-6
    assert result.electrical.current.to("A").value < result.electrical.ampacity.to("A").value
    assert result.feasible


@pytest.mark.numerical
def test_unsupported_cost_proxy_has_zero_noncritical_coverage() -> None:
    evaluation = evaluate_design(_baseline_design(coupled_service_bay_parameters()))
    coverage = next(
        metric for metric in evaluation.metrics if metric.key == "supported_cost_coverage"
    )
    cost_constraint = next(
        constraint
        for constraint in evaluation.constraints
        if constraint.key == "cost_carbon_factor_coverage"
    )
    assert coverage.value.value == 0
    assert cost_constraint.status == VerificationStatus.UNKNOWN
    assert cost_constraint.critical is False
    assert evaluation.feasible


@pytest.mark.numerical
def test_zero_perturbation_energy_percentiles_match_stored_kwh() -> None:
    design = _baseline_design(coupled_service_bay_parameters())
    evaluation = evaluate_design(design)
    stored = next(
        metric.value.to("kWh").value
        for metric in evaluation.metrics
        if metric.key == "annual_distribution_energy"
    )
    summary = run_adversarial_scenarios(
        design,
        scenario_count=5,
        seed=17,
        demand_bounds=(1.0, 1.0),
        load_bounds=(1.0, 1.0),
        efficiency_bounds=(1.0, 1.0),
    )
    percentiles = summary.metric_percentiles["annual_distribution_energy"]
    for key in ("p10", "p50", "p90"):
        assert percentiles[key].unit == "kWh"
        assert percentiles[key].value == pytest.approx(stored, rel=1e-12)
        assert 0.5 * stored <= percentiles[key].value <= 2.0 * stored


@pytest.mark.numerical
def test_integrated_energy_metric_resolves_to_its_own_aggregation_evidence() -> None:
    evaluation = evaluate_design(_baseline_design(coupled_service_bay_parameters()))
    metric = next(item for item in evaluation.metrics if item.key == "annual_distribution_energy")
    evidence = next(item for item in evaluation.evidence if item.evidence_id == metric.evidence_id)

    assert metric.evaluator == "integrated_service_spine"
    assert evidence.evaluator == metric.evaluator
    assert evidence.kind == "integrated_distribution_energy"
    assert evidence.formula == (
        "annual_distribution_energy = fan_distribution_energy "
        "+ pump_distribution_energy + feeder_loss_energy"
    )
    component_total = sum(
        float(evidence.inputs[key]["value"])
        for key in (
            "fan_distribution_energy",
            "pump_distribution_energy",
            "feeder_loss_energy",
        )
    )
    assert component_total == pytest.approx(metric.value.to("kWh").value)


@pytest.mark.numerical
def test_independent_verifier_rejects_tampered_metric() -> None:
    design = _baseline_design(coupled_service_bay_parameters())
    evaluation = evaluate_design(design)
    candidate = CandidateRecord(
        candidate_id=design.candidate_id,
        parent_id=None,
        design_hash=design.design_hash,
        status=CandidateStatus.PARETO,
        fidelity=Fidelity.F1,
        topology_family=design.choice.topology_family,
        verification_status=VerificationStatus.UNKNOWN,
        metrics=evaluation.metrics,
        constraints=evaluation.constraints,
        evidence=evaluation.evidence,
        design=design.model_dump(mode="json"),
    )
    assert verify_candidate(design, candidate).status == VerificationStatus.PASS
    tampered_metrics = tuple(
        metric.model_copy(update={"value": q(metric.value.value * 1.2, metric.value.unit)})
        if metric.key == "annual_distribution_energy"
        else metric
        for metric in candidate.metrics
    )
    tampered = candidate.model_copy(update={"metrics": tampered_metrics})
    report = verify_candidate(design, tampered)
    assert report.status == VerificationStatus.FAIL
    assert any(
        item.key == "metric_reconciliation:annual_distribution_energy"
        and item.status == VerificationStatus.FAIL
        for item in report.obligations
    )
