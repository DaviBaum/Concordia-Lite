"""Machine-readable truth labels for the implemented search vertical slice."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

SEARCH_CAPABILITIES_VERSION = "1.0.0"

# This inventory is intentionally conservative. It is embedded in each run manifest so
# reports and adapters can describe what actually ran without inferring capabilities
# from aspirational architecture documentation.
SEARCH_CAPABILITIES: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {
        "discrete_topology_generation": {
            "supported": True,
            "scope": "limited",
            "description": (
                "CP-SAT feasible-topology enumeration when OR-Tools is installed, with a "
                "deterministic exhaustive feasibility-enumeration fallback; proposal budgets "
                "may truncate the returned choices."
            ),
        },
        "deterministic_routing_and_sizing": {
            "supported": True,
            "scope": "conceptual_analytical",
            "description": "Deterministic rectilinear routing and catalog-based sizing at F1.",
        },
        "evaluated_set_pareto_archive": {
            "supported": True,
            "scope": "limited",
            "description": (
                "Exact nondominance over stored engineering-feasible F1 candidates only; "
                "not an asynchronous, epsilon, or uncertainty-aware global archive."
            ),
        },
        "benchmark_exhaustive_oracle": {
            "supported": True,
            "scope": "synthetic_fixture_only",
            "description": (
                "Complete enumeration is available only for the Coupled Service-Bay fixture."
            ),
        },
        "deterministic_repair": {
            "supported": True,
            "scope": "limited_one_step",
            "description": (
                "A recorded one-step catalog/lane repair is attempted for supported failure keys; "
                "repair success is not guaranteed."
            ),
        },
        "checkpoint_resume": {
            "supported": True,
            "scope": "single_process",
            "description": (
                "Candidate/event checkpoints support deterministic single-process resume."
            ),
        },
        "promotion": {
            "supported": True,
            "scope": "deterministic_pbi_proxy",
            "description": (
                "Pareto candidates are deterministically ranked by a preregistered PBI rule; "
                "this is not value-of-information or multifidelity promotion."
            ),
        },
        "adversarial_release_gate": {
            "supported": True,
            "scope": "bounded_scenarios",
            "description": (
                "Recorded bounded perturbation scenarios gate promoted-candidate release."
            ),
        },
        "isolated_duplicate_recomputation": {
            "supported": True,
            "scope": "same_fidelity_numerical_check",
            "description": (
                "Frozen candidates are recomputed in an isolated process using a separately "
                "implemented route/network reconstruction; this is not Fidelity-3 validation."
            ),
        },
        "batched_fidelity_0": {
            "supported": False,
            "scope": "not_implemented",
            "description": "The current campaign evaluates explicit proposals directly at F1.",
        },
        "fidelity_2_analysis": {
            "supported": False,
            "scope": "not_implemented",
            "description": "No F2 solver adapter is implemented in this vertical slice.",
        },
        "fidelity_3_validation": {
            "supported": False,
            "scope": "not_implemented",
            "description": "No measured or external high-fidelity F3 validation is performed.",
        },
        "continuous_refinement": {
            "supported": False,
            "scope": "not_implemented",
            "description": "No continuous catalog-projection refinement stage is implemented.",
        },
        "value_of_information_promotion": {
            "supported": False,
            "scope": "not_implemented",
            "description": (
                "Promotion does not estimate rank-reversal probability or value of information."
            ),
        },
        "asynchronous_parallel_outer_search": {
            "supported": False,
            "scope": "not_implemented",
            "description": "The campaign loop is deterministic and single-process.",
        },
        "repeated_motif_lifting_or_cache": {
            "supported": False,
            "scope": "not_implemented",
            "description": (
                "No repeated-motif lifting, symmetry reuse, or motif cache is implemented."
            ),
        },
        "spatial_shadow_prices": {
            "supported": False,
            "scope": "not_implemented",
            "description": (
                "No dual or approximate finite-difference spatial value field is implemented."
            ),
        },
        "true_staged_sequential_baseline": {
            "supported": False,
            "scope": "not_implemented",
            "description": (
                "The available restricted_sequential_proxy is a choice filter, not a staged "
                "sequential workflow."
            ),
        },
    }
)


def serialized_search_capabilities() -> dict[str, dict[str, Any]]:
    """Return a detached JSON-compatible capability inventory."""

    return {name: dict(record) for name, record in SEARCH_CAPABILITIES.items()}


__all__ = [
    "SEARCH_CAPABILITIES",
    "SEARCH_CAPABILITIES_VERSION",
    "serialized_search_capabilities",
]
