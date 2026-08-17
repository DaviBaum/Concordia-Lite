"""Frozen cross-subsystem schemas.

These records deliberately carry evidence, provenance, fidelity, and status beside
numeric outputs so consumers cannot turn an unevaluated value into a green check.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .hashing import canonical_hash
from .units import Quantity


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class VerificationStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"
    NOT_MODELED = "not_modeled"


class CandidateStatus(StrEnum):
    PROPOSED = "proposed"
    DUPLICATE = "duplicate"
    SCREENED_INFEASIBLE = "screened_infeasible"
    SOLVER_FAILED = "solver_failed"
    REPAIRED = "repaired"
    FEASIBLE = "feasible"
    DOMINATED = "dominated"
    PARETO = "pareto"
    PROMOTED = "promoted"
    VERIFICATION_FAILED = "verification_failed"
    VERIFIED_FINALIST = "verified_finalist"


class Fidelity(StrEnum):
    F0 = "fidelity_0"
    F1 = "fidelity_1"
    F2 = "fidelity_2"
    F3 = "fidelity_3"


class UncertaintyInterval(FrozenModel):
    p10: Quantity
    p50: Quantity
    p90: Quantity

    @model_validator(mode="after")
    def _consistent(self) -> UncertaintyInterval:
        values = [self.p10, self.p50, self.p90]
        if len({v.dimension for v in values}) != 1:
            raise ValueError("uncertainty values must share a dimension")
        converted = [v.si_value for v in values]
        if converted != sorted(converted):
            raise ValueError("uncertainty interval must satisfy p10 <= p50 <= p90")
        return self


class MetricValue(FrozenModel):
    key: str
    value: Quantity
    label: str
    fidelity: Fidelity
    evaluator: str
    evaluator_version: str
    evidence_id: str
    uncertainty: UncertaintyInterval | None = None
    model_scope: str = "conceptual modeled scope"


class ConstraintResult(FrozenModel):
    key: str
    status: VerificationStatus
    margin: Quantity | None = None
    message: str
    evaluator: str
    evidence_id: str
    critical: bool = True


class EvidenceItem(FrozenModel):
    evidence_id: str
    kind: str
    formula: str
    inputs: dict[str, Any]
    assumptions: tuple[str, ...] = ()
    validity_domain: tuple[str, ...] = ()
    fidelity: Fidelity
    evaluator: str
    evaluator_version: str
    artifact_hash: str

    @classmethod
    def create(
        cls,
        *,
        kind: str,
        formula: str,
        inputs: dict[str, Any],
        assumptions: tuple[str, ...],
        validity_domain: tuple[str, ...],
        fidelity: Fidelity,
        evaluator: str,
        evaluator_version: str,
    ) -> EvidenceItem:
        payload: dict[str, Any] = {
            "kind": kind,
            "formula": formula,
            "inputs": inputs,
            "assumptions": assumptions,
            "validity_domain": validity_domain,
            "fidelity": fidelity,
            "evaluator": evaluator,
            "evaluator_version": evaluator_version,
        }
        artifact_hash = canonical_hash(payload, prefix="evidence")
        return cls(
            evidence_id=artifact_hash,
            kind=kind,
            formula=formula,
            inputs=inputs,
            assumptions=assumptions,
            validity_domain=validity_domain,
            fidelity=fidelity,
            evaluator=evaluator,
            evaluator_version=evaluator_version,
            artifact_hash=artifact_hash,
        )


class AnalysisResult(FrozenModel):
    evaluator: str
    evaluator_version: str
    fidelity: Fidelity
    input_hash: str
    validity_status: VerificationStatus
    metrics: tuple[MetricValue, ...]
    constraints: tuple[ConstraintResult, ...]
    evidence: tuple[EvidenceItem, ...]
    residuals: dict[str, Quantity] = Field(default_factory=dict)
    runtime_s: float = Field(ge=0.0)


class TransformationRecord(FrozenModel):
    transformation_id: str
    name: str
    version: str
    parameters: dict[str, Any]
    affected_stable_ids: tuple[str, ...]
    preserved_contracts: tuple[str, ...]
    invalidated_analyses: tuple[str, ...]
    parent_design_hash: str
    child_design_hash: str
    preconditions_passed: bool
    postconditions_passed: bool
    failure_reason: str | None = None
    repair_of: str | None = None


class CandidateRecord(FrozenModel):
    candidate_id: str
    parent_id: str | None
    design_hash: str
    status: CandidateStatus
    fidelity: Fidelity
    topology_family: str
    verification_status: VerificationStatus
    transformations: tuple[TransformationRecord, ...] = ()
    metrics: tuple[MetricValue, ...] = ()
    constraints: tuple[ConstraintResult, ...] = ()
    evidence: tuple[EvidenceItem, ...] = ()
    failure_reasons: tuple[str, ...] = ()
    design: dict[str, Any]


class EventRecord(FrozenModel):
    event_id: str
    sequence: int = Field(ge=0)
    type: str
    timestamp: datetime
    candidate_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        sequence: int,
        type: str,
        timestamp: datetime,
        candidate_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> EventRecord:
        data = {
            "sequence": sequence,
            "type": type,
            "timestamp": timestamp,
            "candidate_id": candidate_id,
            "payload": payload or {},
        }
        return cls(
            event_id=canonical_hash(data, prefix="event"),
            sequence=sequence,
            type=type,
            timestamp=timestamp,
            candidate_id=candidate_id,
            payload=payload or {},
        )


class RunManifest(FrozenModel):
    run_id: str
    created_at: datetime
    completed_at: datetime | None = None
    state: Literal["running", "completed", "aborted"]
    code_commit: str
    source_hash: str
    dirty: bool
    recorded_wall_time_s: float = Field(ge=0.0)
    profile: str
    seed: int
    mechanism: str = "coupled"
    solver_backend: str
    configuration_hash: str
    evaluator_versions: dict[str, str]
    actual_counts: dict[str, int]
    candidate_count: int = Field(gt=0)
    dependency_versions: dict[str, str] = Field(default_factory=dict)
    solver_versions: dict[str, str] = Field(default_factory=dict)
    hardware: dict[str, Any] = Field(default_factory=dict)
    source_hashes: dict[str, str] = Field(default_factory=dict)
    container_digest: str | None = None
    numerics_environment: dict[str, str] = Field(default_factory=dict)
    concurrency: dict[str, int] = Field(default_factory=dict)
    cache_state: Literal["hit", "miss", "disabled"] = "disabled"
    fidelity_budget: dict[str, int | float] = Field(default_factory=dict)
    selection_rule: dict[str, Any] = Field(default_factory=dict)
    hero_discovery_rule: str = "1.0.0"
    hero_selection_rule: dict[str, Any] = Field(default_factory=dict)
    search_capabilities: dict[str, dict[str, Any]] = Field(default_factory=dict)
    presentation_mode: Literal["recorded", "cache_hit", "live"] = "recorded"
    replay_speed: float | None = Field(default=1.0, gt=0.0)


class ClaimRecord(FrozenModel):
    claim_id: str
    statement: str
    baseline_candidate: str
    comparison_candidate: str
    metric: str
    absolute_value: Quantity
    relative_value: Quantity | None
    unit: str
    uncertainty: UncertaintyInterval | None
    model_scope: str
    fidelity: Fidelity
    evaluator: str
    source_inputs: tuple[str, ...]
    artifacts: tuple[str, ...]
    verification_status: VerificationStatus
    limitations: tuple[str, ...]
    report_ui_locations: tuple[str, ...]

    @classmethod
    def from_payload(cls, **payload: Any) -> ClaimRecord:
        return cls(claim_id=canonical_hash(payload, prefix="claim"), **payload)
