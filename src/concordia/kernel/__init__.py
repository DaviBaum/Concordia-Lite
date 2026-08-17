"""Authoritative, deterministic kernel types for Concordia-Lite."""

from .hashing import canonical_hash, canonical_json
from .models import (
    AnalysisResult,
    CandidateRecord,
    CandidateStatus,
    ClaimRecord,
    ConstraintResult,
    EventRecord,
    EvidenceItem,
    Fidelity,
    MetricValue,
    RunManifest,
    TransformationRecord,
    UncertaintyInterval,
    VerificationStatus,
)
from .units import Quantity, q

__all__ = [
    "AnalysisResult",
    "CandidateRecord",
    "CandidateStatus",
    "ClaimRecord",
    "ConstraintResult",
    "EvidenceItem",
    "EventRecord",
    "Fidelity",
    "MetricValue",
    "Quantity",
    "RunManifest",
    "TransformationRecord",
    "UncertaintyInterval",
    "VerificationStatus",
    "canonical_hash",
    "canonical_json",
    "q",
]
