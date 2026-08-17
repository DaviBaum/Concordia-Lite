"""Mechanism and workflow ablation runner with matched profile/seed inputs."""

from __future__ import annotations

import json
import random
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import Field

from concordia.kernel.hashing import canonical_hash
from concordia.kernel.models import FrozenModel, VerificationStatus
from concordia.representation.service_bay import ServiceBayParameters

from .campaign import CampaignResult, run_service_spine_campaign
from .capabilities import serialized_search_capabilities

ABLATION_CAPABILITIES: dict[str, dict[str, str | bool]] = {
    "coupled": {
        "supported": True,
        "kind": "reference",
        "reason": "Implemented coupled analytical vertical-slice campaign.",
    },
    "fixed_topology": {
        "supported": True,
        "kind": "limited_proxy",
        "reason": (
            "Locks shaft, service-lane, and equipment placement while retaining structural "
            "catalog and shared-rack choices; not a fully fixed-topology workflow."
        ),
    },
    "structural_only": {
        "supported": True,
        "kind": "ablation",
        "reason": "Varies only the structural catalog choice.",
    },
    "mep_only": {
        "supported": True,
        "kind": "ablation",
        "reason": "Varies MEP choices while locking shaft and structural member.",
    },
    "restricted_sequential_proxy": {
        "supported": True,
        "kind": "proxy",
        "reason": (
            "Restrictive ventilation-first choice filter; not a staged sequential optimizer."
        ),
    },
    "no_semantic_repair": {
        "supported": True,
        "kind": "ablation",
        "reason": "Runs the same proposals with the repair operator disabled.",
    },
    "no_topology_rewrites": {
        "supported": False,
        "kind": "alias_only",
        "reason": "Would duplicate fixed_topology exactly; no separate result is issued.",
    },
    "no_cross_system_feedback": {
        "supported": False,
        "kind": "not_implemented",
        "reason": "A true staged no-feedback workflow is not implemented.",
    },
    "fixed_fidelity": {
        "supported": False,
        "kind": "not_applicable",
        "reason": "The prototype already evaluates every proposal at fixed analytical F1.",
    },
    "no_motif_cache": {
        "supported": False,
        "kind": "not_applicable",
        "reason": "No motif cache exists in the prototype.",
    },
    "no_shadow_price": {
        "supported": False,
        "kind": "not_applicable",
        "reason": "No shadow-price mechanism exists in the prototype.",
    },
}

IMPLEMENTED_MECHANISMS = tuple(
    name for name, capability in ABLATION_CAPABILITIES.items() if capability["supported"] is True
)
MECHANISMS = tuple(ABLATION_CAPABILITIES)

BOOTSTRAP_SAMPLES = 10_000
BOOTSTRAP_SEED = 20_260_816


class BootstrapInterval(FrozenModel):
    estimate: float
    lower_95: float
    upper_95: float
    unit: str
    samples: int = Field(default=BOOTSTRAP_SAMPLES, gt=0)


class AblationRunRow(FrozenModel):
    mechanism: str
    profile: str
    seed: int
    run_id: str
    actual_counts: dict[str, int]
    stored_candidates: int
    engineering_feasible_candidates: int
    feasible_rate: float = Field(ge=0.0, le=1.0)
    pareto_candidates: int
    released_finalists: int
    wall_time_s: float = Field(ge=0.0)
    topology_diversity: int
    repair_attempts: int
    repair_successes: int
    repair_success_rate: float | None
    source_qualification: str
    source_hash: str
    cost_carbon_headline_supported: bool


class MechanismAblationSummary(FrozenModel):
    mechanism: str
    capability: dict[str, str | bool]
    interpretation: str
    causal_uplift_claim: None = None
    runs: tuple[AblationRunRow, ...]
    bootstrap_95: dict[str, BootstrapInterval]
    missing_metrics: tuple[str, ...]


class AblationSummary(FrozenModel):
    schema_version: str = "concordia-lite.ablation-summary.v1"
    profile: str
    seeds: tuple[int, ...]
    matched_basis: dict[str, Any]
    bootstrap_samples: int = BOOTSTRAP_SAMPLES
    bootstrap_seed: int = BOOTSTRAP_SEED
    mechanism_capabilities: dict[str, dict[str, str | bool]]
    search_capabilities: dict[str, dict[str, Any]]
    mechanisms: tuple[MechanismAblationSummary, ...]
    missing_metrics: tuple[str, ...]
    limitations: tuple[str, ...]


_BOOTSTRAP_METRICS: dict[str, str] = {
    "explicit_proposals": "count",
    "fidelity_1_evaluations": "count",
    "feasible_rate": "fraction",
    "pareto_candidates": "count",
    "released_finalists": "count",
    "wall_time_s": "s",
    "topology_diversity": "count",
    "repair_success_rate": "fraction",
}


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    position = fraction * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _bootstrap_mean_interval(
    values: tuple[float, ...], *, rng: random.Random, unit: str
) -> BootstrapInterval:
    if not values:
        raise ValueError("bootstrap requires at least one observed value")
    estimate = sum(values) / len(values)
    means = []
    for _ in range(BOOTSTRAP_SAMPLES):
        means.append(sum(rng.choice(values) for _ in values) / len(values))
    return BootstrapInterval(
        estimate=estimate,
        lower_95=_percentile(means, 0.025),
        upper_95=_percentile(means, 0.975),
        unit=unit,
    )


def _engineering_feasible(candidate: Any) -> bool:
    return all(
        not constraint.critical or constraint.status != VerificationStatus.FAIL
        for constraint in candidate.constraints
    )


def _run_row(mechanism: str, result: CampaignResult) -> AblationRunRow:
    if result.manifest.mechanism != mechanism:
        raise ValueError(
            f"ablation result declares mechanism {result.manifest.mechanism!r}, not {mechanism!r}"
        )
    counts = dict(result.manifest.actual_counts)
    feasible = sum(_engineering_feasible(candidate) for candidate in result.candidates)
    attempts = counts.get("repair_attempts", 0)
    successes = counts.get("repair_successes", 0)
    topology_diversity = len(
        {
            candidate.topology_family
            for candidate in result.candidates
            if _engineering_feasible(candidate)
        }
    )
    return AblationRunRow(
        mechanism=mechanism,
        profile=result.manifest.profile,
        seed=result.manifest.seed,
        run_id=result.manifest.run_id,
        actual_counts=counts,
        stored_candidates=len(result.candidates),
        engineering_feasible_candidates=feasible,
        feasible_rate=feasible / max(1, len(result.candidates)),
        pareto_candidates=counts.get("pareto_candidates", len(result.pareto_candidate_ids)),
        released_finalists=counts.get("verified_finalists", 0),
        wall_time_s=result.manifest.recorded_wall_time_s,
        topology_diversity=topology_diversity,
        repair_attempts=attempts,
        repair_successes=successes,
        repair_success_rate=successes / attempts if attempts else None,
        source_qualification=result.parameters.optimization_qualification,
        source_hash=result.parameters.source_hash,
        cost_carbon_headline_supported=result.parameters.factors.supported,
    )


def _row_metric(row: AblationRunRow, key: str) -> float | None:
    if key in {"explicit_proposals", "fidelity_1_evaluations"}:
        return float(row.actual_counts.get(key, 0))
    value = getattr(row, key)
    return float(value) if value is not None else None


def summarize_mechanism_ablations(
    results: Mapping[str, Sequence[CampaignResult]],
    *,
    profile: str,
    seeds: Sequence[int],
    output_path: Path | None = None,
) -> AblationSummary:
    """Compile descriptive matched-run statistics without causal uplift claims."""

    expected_seeds = tuple(seeds)
    if not expected_seeds or len(expected_seeds) != len(set(expected_seeds)):
        raise ValueError("ablation summary seeds must be nonempty and unique")
    if not results:
        raise ValueError("ablation summary requires at least one mechanism result")
    all_results = [result for runs in results.values() for result in runs]
    parameter_hashes = {
        canonical_hash(result.parameters, prefix="parameters") for result in all_results
    }
    source_hashes = {result.parameters.source_hash for result in all_results}
    evaluator_versions = {
        canonical_hash(result.manifest.evaluator_versions, prefix="evaluators")
        for result in all_results
    }
    if len(parameter_hashes) != 1 or len(source_hashes) != 1 or len(evaluator_versions) != 1:
        raise ValueError("ablation results do not share parameters, source, and evaluator versions")

    rng = random.Random(BOOTSTRAP_SEED)
    mechanism_summaries = []
    for mechanism in sorted(results):
        if mechanism not in ABLATION_CAPABILITIES:
            raise ValueError(f"unknown ablation mechanism in results: {mechanism!r}")
        rows = tuple(
            sorted(
                (_run_row(mechanism, item) for item in results[mechanism]), key=lambda row: row.seed
            )
        )
        if tuple(row.seed for row in rows) != tuple(sorted(expected_seeds)):
            raise ValueError(f"ablation mechanism {mechanism!r} does not contain the matched seeds")
        if any(row.profile != profile for row in rows):
            raise ValueError(f"ablation mechanism {mechanism!r} does not match profile {profile!r}")
        intervals: dict[str, BootstrapInterval] = {}
        missing = []
        for metric, unit in _BOOTSTRAP_METRICS.items():
            observed = tuple(_row_metric(row, metric) for row in rows)
            if any(value is None for value in observed):
                missing.append(metric)
                continue
            intervals[metric] = _bootstrap_mean_interval(
                tuple(value for value in observed if value is not None), rng=rng, unit=unit
            )
        interpretation = (
            "Descriptive restricted-choice proxy only; it is not a staged sequential "
            "workflow and cannot support a causal coupled-uplift claim."
            if mechanism == "restricted_sequential_proxy"
            else "Descriptive matched-run mechanism comparison; no causal uplift is asserted."
        )
        mechanism_summaries.append(
            MechanismAblationSummary(
                mechanism=mechanism,
                capability=dict(ABLATION_CAPABILITIES[mechanism]),
                interpretation=interpretation,
                runs=rows,
                bootstrap_95=intervals,
                missing_metrics=tuple(sorted(missing)),
            )
        )

    globally_missing = (
        "cache_hit_rate",
        "cpu_time_s",
        "gpu_time_s",
        "high_fidelity_regret",
        "silent_violation_rate",
        "uncertainty_aggregate",
    )
    summary = AblationSummary(
        profile=profile,
        seeds=tuple(sorted(expected_seeds)),
        matched_basis={
            "parameter_hash": next(iter(parameter_hashes)),
            "source_hash": next(iter(source_hashes)),
            "evaluator_versions_hash": next(iter(evaluator_versions)),
            "same_profile": True,
            "same_seed_set": True,
            "same_parameters": True,
            "same_evaluator_versions": True,
        },
        mechanism_capabilities={
            name: dict(capability) for name, capability in ABLATION_CAPABILITIES.items()
        },
        search_capabilities=serialized_search_capabilities(),
        mechanisms=tuple(mechanism_summaries),
        missing_metrics=globally_missing,
        limitations=(
            "Intervals are deterministic nonparametric bootstrap intervals over recorded seeds; "
            "a singleton seed produces a degenerate interval.",
            "Wall time is descriptive and may include host load; CPU/GPU time is not measured.",
            "No mechanism row is presented as a causal uplift estimate.",
            "restricted_sequential_proxy is not a true staged sequential workflow.",
        ),
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = output_path.with_suffix(output_path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(summary.model_dump(mode="json"), sort_keys=True, separators=(",", ":")),
            encoding="utf-8",
        )
        temporary.replace(output_path)
    return summary


def run_mechanism_ablations(
    parameters: ServiceBayParameters | Mapping[str, Any] | Path,
    *,
    profile: str = "ci",
    seeds: Sequence[int] = (20260816,),
    output_root: Path | None = None,
    mechanisms: Sequence[str] | None = None,
) -> dict[str, list[CampaignResult]]:
    selected = tuple(mechanisms) if mechanisms is not None else IMPLEMENTED_MECHANISMS
    unknown = tuple(name for name in selected if name not in ABLATION_CAPABILITIES)
    if unknown:
        raise ValueError(f"unknown ablation mechanisms: {unknown}")
    unsupported = tuple(
        name for name in selected if ABLATION_CAPABILITIES[name]["supported"] is not True
    )
    if unsupported:
        reasons = {name: ABLATION_CAPABILITIES[name]["reason"] for name in unsupported}
        raise ValueError(f"unsupported ablation mechanisms requested: {reasons}")
    results: dict[str, list[CampaignResult]] = {}
    for mechanism in selected:
        results[mechanism] = [
            run_service_spine_campaign(
                parameters,
                profile=profile,
                seed=seed,
                output_root=(output_root / mechanism / str(seed)) if output_root else None,
                mechanism=mechanism,
            )
            for seed in seeds
        ]
    if output_root is not None:
        summarize_mechanism_ablations(
            results,
            profile=profile,
            seeds=seeds,
            output_path=output_root / "ablation_summary.json",
        )
    return results
