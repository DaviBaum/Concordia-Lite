"""Exhaustive oracle and deterministic normalized-hypervolume recovery check."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import Field

from concordia.kernel.models import (
    CandidateRecord,
    CandidateStatus,
    FrozenModel,
    VerificationStatus,
)
from concordia.representation.service_bay import (
    ServiceBayParameters,
    coupled_service_bay_parameters,
)

from .campaign import _baseline_design, _materialize_choice, _record_from_evaluation
from .pareto import ParetoArchive, objective_vector
from .topology import generate_topologies


class ExhaustiveBenchmarkResult(FrozenModel):
    source_hash: str
    enumerated_topologies: int = Field(gt=0)
    feasible_candidates: int = Field(ge=0)
    infeasible_candidates: int = Field(ge=0)
    pareto_candidate_ids: tuple[str, ...]
    candidates: tuple[CandidateRecord, ...]
    normalized_hypervolume: float = Field(ge=0.0)
    hypervolume_method: str = "deterministic_halton_5d_8192"


class BenchmarkValidation(FrozenModel):
    source_hash: str
    oracle_enumerated_topologies: int
    oracle_feasible_candidates: int
    oracle_infeasible_candidates: int
    oracle_pareto_candidates: int
    oracle_normalized_hypervolume: float
    search_candidate_count: int
    search_explicit_proposals: int
    search_fidelity_1_evaluations: int
    search_normalized_hypervolume: float
    hypervolume_recovery: float
    target_recovery: float = 0.95
    passed: bool
    hypervolume_method: str
    explicit_proposals_are_oracle_count: bool = False
    note: str = (
        "Oracle topology enumeration is reported separately from explicit campaign proposals."
    )


def _halton(index: int, base: int) -> float:
    result, fraction = 0.0, 1.0 / base
    cursor = index
    while cursor:
        result += fraction * (cursor % base)
        cursor //= base
        fraction /= base
    return result


def _normalized_points(
    candidates: tuple[CandidateRecord, ...], reference_candidates: tuple[CandidateRecord, ...]
) -> tuple[tuple[float, ...], ...]:
    reference_vectors = [objective_vector(item) for item in reference_candidates]
    ideal = [min(vector[index] for vector in reference_vectors) for index in range(5)]
    nadir = [max(vector[index] for vector in reference_vectors) for index in range(5)]
    return tuple(
        tuple(
            0.0
            if abs(nadir[index] - ideal[index]) < 1e-15
            else max(0.0, min(1.0, (value - ideal[index]) / (nadir[index] - ideal[index])))
            for index, value in enumerate(objective_vector(candidate))
        )
        for candidate in candidates
    )


def normalized_hypervolume(
    candidates: tuple[CandidateRecord, ...],
    *,
    reference_candidates: tuple[CandidateRecord, ...] | None = None,
    samples: int = 8192,
) -> float:
    if not candidates:
        return 0.0
    reference = reference_candidates or candidates
    points = _normalized_points(candidates, reference)
    bases = (2, 3, 5, 7, 11)
    dominated = 0
    for sample_index in range(1, samples + 1):
        sample = tuple(_halton(sample_index, base) for base in bases)
        if any(all(point[i] <= sample[i] for i in range(5)) for point in points):
            dominated += 1
    return dominated / samples


def run_exhaustive_benchmark(
    parameters: ServiceBayParameters | None = None,
    *,
    output_path: Path | None = None,
) -> ExhaustiveBenchmarkResult:
    p = parameters or coupled_service_bay_parameters()
    baseline = _baseline_design(p)
    baseline_candidate = _record_from_evaluation(baseline, parent_id=None, transformations=())
    generation = generate_topologies(p, seed=0, budget=10**9, force_fallback=True)
    candidates = [baseline_candidate]
    seen = {baseline_candidate.candidate_id}
    for choice in generation.choices:
        design, transformations = _materialize_choice(baseline, choice)
        if design.candidate_id in seen:
            continue
        seen.add(design.candidate_id)
        candidates.append(
            _record_from_evaluation(
                design,
                parent_id=baseline_candidate.candidate_id,
                transformations=transformations,
            )
        )
    archive = ParetoArchive.build(tuple(candidates))
    updated = tuple(
        candidate.model_copy(
            update={
                "status": (
                    CandidateStatus.PARETO
                    if candidate.candidate_id in archive.candidate_ids
                    else CandidateStatus.DOMINATED
                    if candidate.candidate_id in archive.dominated_ids
                    else candidate.status
                )
            }
        )
        for candidate in candidates
    )
    feasible = tuple(
        candidate
        for candidate in updated
        if candidate.status in (CandidateStatus.PARETO, CandidateStatus.DOMINATED)
    )
    pareto = tuple(
        candidate for candidate in updated if candidate.candidate_id in archive.candidate_ids
    )
    result = ExhaustiveBenchmarkResult(
        source_hash=p.source_hash,
        enumerated_topologies=len(updated),
        feasible_candidates=len(feasible),
        infeasible_candidates=len(updated) - len(feasible),
        pareto_candidate_ids=archive.candidate_ids,
        candidates=updated,
        normalized_hypervolume=normalized_hypervolume(pareto, reference_candidates=feasible),
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return result


def oracle_from_candidates(
    source_hash: str, candidates: tuple[CandidateRecord, ...]
) -> ExhaustiveBenchmarkResult:
    """Build an oracle record from a campaign that evaluated every exact topology.

    Explicit proposal counts remain separate; this normalizes candidate statuses
    solely for exhaustive Pareto/feasibility analysis.
    """

    normalized = tuple(
        candidate.model_copy(
            update={
                "status": (
                    CandidateStatus.FEASIBLE
                    if all(
                        (not constraint.critical) or constraint.status != VerificationStatus.FAIL
                        for constraint in candidate.constraints
                    )
                    else CandidateStatus.SCREENED_INFEASIBLE
                ),
                "verification_status": VerificationStatus.UNKNOWN,
            }
        )
        for candidate in candidates
    )
    archive = ParetoArchive.build(normalized)
    normalized = tuple(
        candidate.model_copy(
            update={
                "status": (
                    CandidateStatus.PARETO
                    if candidate.candidate_id in archive.candidate_ids
                    else CandidateStatus.DOMINATED
                    if candidate.candidate_id in archive.dominated_ids
                    else candidate.status
                )
            }
        )
        for candidate in normalized
    )
    feasible = tuple(
        candidate
        for candidate in normalized
        if candidate.status in (CandidateStatus.PARETO, CandidateStatus.DOMINATED)
    )
    pareto = tuple(
        candidate for candidate in normalized if candidate.candidate_id in archive.candidate_ids
    )
    return ExhaustiveBenchmarkResult(
        source_hash=source_hash,
        enumerated_topologies=len(normalized),
        feasible_candidates=len(feasible),
        infeasible_candidates=len(normalized) - len(feasible),
        pareto_candidate_ids=archive.candidate_ids,
        candidates=normalized,
        normalized_hypervolume=normalized_hypervolume(pareto, reference_candidates=feasible),
    )


def hypervolume_recovery(
    search_candidates: tuple[CandidateRecord, ...], oracle: ExhaustiveBenchmarkResult
) -> float:
    oracle_feasible = tuple(
        candidate
        for candidate in oracle.candidates
        if candidate.status in (CandidateStatus.PARETO, CandidateStatus.DOMINATED)
    )
    oracle_pareto = tuple(
        candidate
        for candidate in oracle.candidates
        if candidate.candidate_id in oracle.pareto_candidate_ids
    )
    search_archive = ParetoArchive.build(search_candidates)
    search_pareto = tuple(
        candidate
        for candidate in search_candidates
        if candidate.candidate_id in search_archive.candidate_ids
    )
    denominator = normalized_hypervolume(oracle_pareto, reference_candidates=oracle_feasible)
    if denominator <= 0:
        return 1.0 if not search_pareto else 0.0
    numerator = normalized_hypervolume(search_pareto, reference_candidates=oracle_feasible)
    return numerator / denominator


def validate_against_oracle(
    search_candidates: tuple[CandidateRecord, ...],
    oracle: ExhaustiveBenchmarkResult,
    *,
    target: float = 0.95,
    explicit_proposals: int | None = None,
    fidelity_1_evaluations: int | None = None,
    output_path: Path | None = None,
) -> BenchmarkValidation:
    oracle_feasible = tuple(
        candidate
        for candidate in oracle.candidates
        if candidate.status in (CandidateStatus.PARETO, CandidateStatus.DOMINATED)
    )
    search_archive = ParetoArchive.build(search_candidates)
    search_pareto = tuple(
        candidate
        for candidate in search_candidates
        if candidate.candidate_id in search_archive.candidate_ids
    )
    search_hv = normalized_hypervolume(search_pareto, reference_candidates=oracle_feasible)
    recovery = (
        search_hv / oracle.normalized_hypervolume
        if oracle.normalized_hypervolume > 0
        else 1.0
        if not search_pareto
        else 0.0
    )
    validation = BenchmarkValidation(
        source_hash=oracle.source_hash,
        oracle_enumerated_topologies=oracle.enumerated_topologies,
        oracle_feasible_candidates=oracle.feasible_candidates,
        oracle_infeasible_candidates=oracle.infeasible_candidates,
        oracle_pareto_candidates=len(oracle.pareto_candidate_ids),
        oracle_normalized_hypervolume=oracle.normalized_hypervolume,
        search_candidate_count=len(search_candidates),
        search_explicit_proposals=(
            len(search_candidates) if explicit_proposals is None else explicit_proposals
        ),
        search_fidelity_1_evaluations=(
            len(search_candidates) if fidelity_1_evaluations is None else fidelity_1_evaluations
        ),
        search_normalized_hypervolume=search_hv,
        hypervolume_recovery=recovery,
        target_recovery=target,
        passed=recovery >= target,
        hypervolume_method=oracle.hypervolume_method,
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(
                validation.model_dump(mode="json"),
                sort_keys=True,
                separators=(",", ":"),
            ),
            encoding="utf-8",
        )
    return validation
