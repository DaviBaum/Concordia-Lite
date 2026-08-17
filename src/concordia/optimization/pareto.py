"""Deterministic five-objective archive and preregistered balanced selection."""

from __future__ import annotations

import math

from pydantic import Field

from concordia.kernel.models import (
    CandidateRecord,
    CandidateStatus,
    FrozenModel,
    VerificationStatus,
)

PRIMARY_OBJECTIVES = (
    "modeled_cost",
    "modeled_carbon_a1_a3",
    "annual_distribution_energy",
    "usable_area",
    "unique_assembly_families",
)
MINIMIZE = (True, True, True, False, True)


def objective_vector(candidate: CandidateRecord) -> tuple[float, ...]:
    metrics = {metric.key: metric.value.si_value for metric in candidate.metrics}
    return tuple(
        metrics[key] if minimize else -metrics[key]
        for key, minimize in zip(PRIMARY_OBJECTIVES, MINIMIZE, strict=True)
    )


def dominates(left: CandidateRecord, right: CandidateRecord, epsilon: float = 1e-12) -> bool:
    a, b = objective_vector(left), objective_vector(right)
    no_worse = all(x <= y + epsilon for x, y in zip(a, b, strict=True))
    better = any(x < y - epsilon for x, y in zip(a, b, strict=True))
    return no_worse and better


class ParetoArchive(FrozenModel):
    candidate_ids: tuple[str, ...]
    dominated_ids: tuple[str, ...]

    @classmethod
    def build(cls, candidates: tuple[CandidateRecord, ...]) -> ParetoArchive:
        feasible = [
            candidate
            for candidate in candidates
            if candidate.metrics
            and all(
                not constraint.critical or constraint.status != VerificationStatus.FAIL
                for constraint in candidate.constraints
            )
        ]
        pareto = []
        dominated_ids = []
        for candidate in sorted(feasible, key=lambda item: item.candidate_id):
            if any(
                dominates(other, candidate)
                for other in feasible
                if other.candidate_id != candidate.candidate_id
            ):
                dominated_ids.append(candidate.candidate_id)
            else:
                pareto.append(candidate.candidate_id)
        return cls(candidate_ids=tuple(pareto), dominated_ids=tuple(sorted(dominated_ids)))


class BalancedSelectionRule(FrozenModel):
    method: str = "pbi_reference_direction_v1"
    preference_factors: tuple[float, float, float, float, float] = (1, 1, 1, 1, 1)
    perpendicular_penalty: float = Field(default=5.0, gt=0.0)


def _rank_pool(pool: list[CandidateRecord], rule: BalancedSelectionRule) -> tuple[str, ...]:
    if not pool:
        return ()
    vectors = [objective_vector(candidate) for candidate in pool]
    ideal = [min(vector[index] for vector in vectors) for index in range(5)]
    nadir = [max(vector[index] for vector in vectors) for index in range(5)]
    normalized = [
        tuple(
            0.0
            if abs(nadir[index] - ideal[index]) < 1e-15
            else (vector[index] - ideal[index]) / (nadir[index] - ideal[index])
            for index in range(5)
        )
        for vector in vectors
    ]
    raw_direction = tuple(1.0 / factor for factor in rule.preference_factors)
    norm = math.sqrt(sum(value * value for value in raw_direction))
    direction = tuple(value / norm for value in raw_direction)
    scored: list[tuple[float, int, str]] = []
    for candidate, vector in zip(pool, normalized, strict=True):
        projection = sum(value * axis for value, axis in zip(vector, direction, strict=True))
        perpendicular = math.sqrt(
            sum(
                (value - projection * axis) ** 2
                for value, axis in zip(vector, direction, strict=True)
            )
        )
        score = projection + rule.perpendicular_penalty * perpendicular
        confidence_rank = 0 if candidate.verification_status == VerificationStatus.PASS else 1
        scored.append((score, confidence_rank, candidate.candidate_id))
    return tuple(item[2] for item in sorted(scored))


def rank_pareto_for_verification(
    candidates: tuple[CandidateRecord, ...],
    pareto_candidate_ids: tuple[str, ...],
    *,
    rule: BalancedSelectionRule | None = None,
) -> tuple[str, ...]:
    """Rank the frozen Pareto archive by the preregistered selection scalarization."""

    candidate_ids = set(pareto_candidate_ids)
    pool = [candidate for candidate in candidates if candidate.candidate_id in candidate_ids]
    return _rank_pool(pool, rule or BalancedSelectionRule())


def select_balanced_finalist(
    candidates: tuple[CandidateRecord, ...],
    *,
    rule: BalancedSelectionRule | None = None,
    require_verified: bool = True,
) -> str | None:
    selected_rule = rule or BalancedSelectionRule()
    pool = [
        candidate
        for candidate in candidates
        if candidate.status in (CandidateStatus.PARETO, CandidateStatus.VERIFIED_FINALIST)
        and (not require_verified or candidate.verification_status == VerificationStatus.PASS)
    ]
    ranked = _rank_pool(pool, selected_rule)
    return ranked[0] if ranked else None
