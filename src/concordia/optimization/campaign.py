"""Executable service-spine campaign and Coupled Service-Bay benchmark."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import subprocess
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from concordia.causal.attribution import (
    CausalChain,
    CounterfactualEffect,
    HeroSelectionRule,
    build_counterfactuals,
    select_hero_discovery,
)
from concordia.disciplines import evaluate_design
from concordia.evidence.claims import build_claim_records
from concordia.kernel.hashing import canonical_hash
from concordia.kernel.models import (
    CandidateRecord,
    CandidateStatus,
    ClaimRecord,
    ConstraintResult,
    EventRecord,
    Fidelity,
    FrozenModel,
    RunManifest,
    TransformationRecord,
    VerificationStatus,
)
from concordia.kernel.units import q
from concordia.representation.service_bay import (
    ServiceBayParameters,
    ServiceSpineDesign,
    TopologyChoice,
    coupled_service_bay_parameters,
)
from concordia.transformations.service_spine import apply_choice_change
from concordia.uncertainty.scenarios import AdversarialSummary, run_adversarial_scenarios
from concordia.verification.independent import (
    VerificationReport,
    verify_frozen_candidate_exchange,
)

from .capabilities import SEARCH_CAPABILITIES_VERSION, serialized_search_capabilities
from .pareto import (
    BalancedSelectionRule,
    ParetoArchive,
    rank_pareto_for_verification,
    select_balanced_finalist,
)
from .profiles import CampaignProfile, get_profile
from .topology import TopologyGenerationResult, generate_topologies


def _detect_code_commit() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
        inside = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return "unborn" if inside.returncode == 0 else "no_git_repository"
    except (OSError, subprocess.SubprocessError):
        return "git_unavailable"


def _detect_dirty() -> bool:
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.returncode != 0 or bool(result.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return True


def _dependency_versions() -> dict[str, str]:
    versions: dict[str, str] = {"python": platform.python_version()}
    for package in (
        "pydantic",
        "numpy",
        "scipy",
        "networkx",
        "ortools",
        "pint",
        "duckdb",
        "pyarrow",
    ):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "not_installed"
    return versions


def _hardware_manifest() -> dict[str, Any]:
    result: dict[str, Any] = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "not_reported",
        "logical_cpu_count": os.cpu_count(),
        "python_implementation": platform.python_implementation(),
        "gpu": "not_detected_by_core_campaign",
    }
    try:
        import psutil  # type: ignore[import-untyped]

        result["physical_cpu_count"] = psutil.cpu_count(logical=False)
        result["ram_bytes"] = psutil.virtual_memory().total
    except (ImportError, ModuleNotFoundError):
        result["physical_cpu_count"] = None
        result["ram_bytes"] = None
    return result


def _numerics_environment() -> dict[str, str]:
    names = (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "PYTHONHASHSEED",
    )
    return {name: os.environ.get(name, "unset") for name in names}


def _runtime_rule_source_hashes() -> dict[str, str]:
    package_root = Path(__file__).resolve().parents[1]
    sources = {
        "runtime_campaign_py": Path(__file__).resolve(),
        "runtime_search_capabilities_py": Path(__file__).resolve().with_name("capabilities.py"),
        "runtime_compute_profiles_py": Path(__file__).resolve().with_name("profiles.py"),
        "runtime_pareto_rule_py": Path(__file__).resolve().with_name("pareto.py"),
        "runtime_hero_rule_py": package_root / "causal" / "attribution.py",
        "runtime_uncertainty_rule_py": package_root / "uncertainty" / "scenarios.py",
        "runtime_verification_rule_py": package_root / "verification" / "independent.py",
    }
    return {
        label: f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"
        for label, path in sources.items()
    }


def _reproducibility_source_hashes() -> dict[str, str]:
    repository_root = Path(__file__).resolve().parents[3]
    sources = {
        "reproducibility_uv_lock": repository_root / "uv.lock",
        "frontend_package_lock": repository_root / "frontend" / "package-lock.json",
        "mirror_compute_profiles_yaml": repository_root / "configs" / "compute_profiles.yaml",
        "mirror_objectives_yaml": repository_root / "configs" / "objectives.yaml",
        "mirror_verification_yaml": repository_root / "configs" / "verification.yaml",
        "mirror_hero_selection_yaml": repository_root / "configs" / "hero_selection.yaml",
        "experiment_plan_yaml": repository_root / "configs" / "experiment_plan.yaml",
    }
    missing = tuple(label for label, path in sources.items() if not path.is_file())
    if missing:
        raise FileNotFoundError(f"required reproducibility sources are missing: {missing}")
    return {
        label: f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"
        for label, path in sources.items()
    }


class RunContext(FrozenModel):
    run_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    code_commit: str = Field(default_factory=_detect_code_commit)
    dirty: bool = Field(default_factory=_detect_dirty)


class CampaignResult(FrozenModel):
    manifest: RunManifest
    parameters: ServiceBayParameters
    baseline_candidate_id: str
    selected_candidate_id: str | None
    pareto_candidate_ids: tuple[str, ...]
    candidates: tuple[CandidateRecord, ...]
    events: tuple[EventRecord, ...]
    failures: tuple[dict[str, Any], ...]
    verification_reports: tuple[VerificationReport, ...]
    adversarial_summaries: dict[str, AdversarialSummary]
    counterfactuals: tuple[CounterfactualEffect, ...]
    causal_chains: tuple[CausalChain, ...]
    claims: tuple[ClaimRecord, ...]
    topology_generation: TopologyGenerationResult
    checkpoint_path: str | None
    bundle_path: str | None = None
    benchmark_validation: dict[str, Any] | None = None


class LiveChallengeContract(FrozenModel):
    """A bounded, machine-readable contract applied to a fresh campaign."""

    name: str
    description: str
    locked_shaft_id: str | None = None
    prohibited_equipment_id: str | None = None
    prohibited_catalog_id: str | None = None
    additional_clearance_m: float | None = Field(default=None, gt=0.0, le=1.0)
    selection_direction: str = "balanced"


SUPPORTED_LIVE_CHALLENGES = (
    "lock_original_shaft",
    "prohibit_equipment[:option_id]",
    "additional_clearance[:metres]",
    "prohibit_catalog[:catalog_id]",
    "carbon_direction",
)


class _EventLog:
    def __init__(self, _start: datetime, existing: list[EventRecord] | None = None) -> None:
        self.events = existing or []

    def emit(
        self, type: str, *, candidate_id: str | None = None, payload: dict[str, Any] | None = None
    ) -> EventRecord:
        event = EventRecord.create(
            sequence=len(self.events),
            type=type,
            timestamp=datetime.now(UTC),
            candidate_id=candidate_id,
            payload=payload or {},
        )
        self.events.append(event)
        return event


def _verification_event_type(status: VerificationStatus) -> str:
    return {
        VerificationStatus.PASS: "verification_passed",
        VerificationStatus.FAIL: "verification_failed",
        VerificationStatus.UNKNOWN: "verification_unknown",
        VerificationStatus.NOT_MODELED: "verification_not_modeled",
    }[status]


def _presentation_metadata(
    challenge_contract: LiveChallengeContract | None, cache_reused: bool
) -> tuple[Literal["recorded", "cache_hit", "live"], float | None]:
    if challenge_contract is not None:
        return "live", None
    if cache_reused:
        return "cache_hit", 1.0
    return "recorded", 1.0


def _apply_adversarial_release_gate(
    report: VerificationReport, summary: AdversarialSummary
) -> VerificationReport:
    score = summary.worst_status_score.si_value
    feasible_fraction = summary.feasible_fraction.si_value
    if feasible_fraction < 1.0 - 1e-12 or score < 0.0:
        gate_status = VerificationStatus.FAIL
    elif score < 1.0 - 1e-12:
        gate_status = VerificationStatus.UNKNOWN
    else:
        gate_status = VerificationStatus.PASS
    gate = ConstraintResult(
        key="adversarial_scenario_release_gate",
        status=gate_status,
        margin=q(min(feasible_fraction - 1.0, score), "1"),
        message=(
            f"Bounded scenarios: feasible_fraction={feasible_fraction:.6g}, "
            f"worst_status_score={score:.6g}."
        ),
        evaluator="uncertainty.bounded_scenarios",
        evidence_id=canonical_hash(summary, prefix="adversarial-evidence"),
        critical=True,
    )
    statuses = {report.status, gate_status}
    if VerificationStatus.FAIL in statuses:
        release_status = VerificationStatus.FAIL
    elif VerificationStatus.UNKNOWN in statuses or VerificationStatus.NOT_MODELED in statuses:
        release_status = VerificationStatus.UNKNOWN
    else:
        release_status = VerificationStatus.PASS
    updated = report.model_copy(
        update={
            "status": release_status,
            "obligations": report.obligations + (gate,),
            "limitations": report.limitations
            + ("Release status includes the recorded bounded adversarial scenario gate.",),
            "artifact_hash": "pending",
        }
    )
    artifact_payload = updated.model_dump(mode="python", exclude={"artifact_hash"})
    return updated.model_copy(
        update={"artifact_hash": canonical_hash(artifact_payload, prefix="verification")}
    )


def _load_parameters(
    parameters: ServiceBayParameters | Mapping[str, Any] | Path,
) -> ServiceBayParameters:
    if isinstance(parameters, ServiceBayParameters):
        return parameters
    if isinstance(parameters, Path):
        payload = json.loads(parameters.read_text(encoding="utf-8"))
    else:
        payload = dict(parameters)
    if "source_kind" in payload:
        return ServiceBayParameters.model_validate(payload)
    executable = payload.get("executable_parameters")
    if isinstance(executable, dict):
        return ServiceBayParameters.model_validate(executable)
    if {
        "baseline_state_sha256",
        "source_federation",
        "parameters",
        "architectural_intent_seed",
    } <= payload.keys():
        observations = payload["parameters"]
        if not isinstance(observations, dict):
            raise ValueError("frozen source wrapper parameters must be an object")
        template = coupled_service_bay_parameters()
        baseline_hash = str(payload["baseline_state_sha256"])
        source_hash = (
            baseline_hash if baseline_hash.startswith("sha256:") else f"sha256:{baseline_hash}"
        )
        intent = payload["architectural_intent_seed"]
        intent = intent if isinstance(intent, dict) else {}
        eligibility = str(observations.get("eligibility_status", "unknown"))
        eligible_cells = observations.get("eligible_service_shaft_cells", [])
        reviewed = (
            eligibility == "qualified"
            and isinstance(eligible_cells, list)
            and len(eligible_cells) >= 2
            and intent.get("status") in {"reviewed", "approved", "qualified"}
        )
        systems = observations.get("systems", {})
        qualification_evidence = []
        if isinstance(systems, dict):
            for system, record in sorted(systems.items()):
                if isinstance(record, dict):
                    qualification_evidence.append(
                        f"{system}:{record.get('qualification', 'unknown')}"
                    )
        source_files = payload.get("source_federation", [])
        filenames = [
            str(item.get("filename", item.get("source_member", "unknown")))
            for item in source_files
            if isinstance(item, dict)
        ]
        limitations = template.limitations + (
            str(payload.get("qualification_note", "Source eligibility is not qualified.")),
            "Observed route bands are retained as evidence and are not silently promoted "
            "to eligible geometry.",
            "The executable geometry remains a canonical service-bay proxy until reviewed "
            "eligible cells are supplied.",
        )
        adapted = template.model_dump(mode="python")
        adapted.update(
            {
                "source_kind": "bim4lca_source_parameterized_unqualified_proxy",
                "source_hash": source_hash,
                "building_name": "Nordic BIM4LCA Timber Office",
                "attribution": (
                    "Nordic Sustainable Construction / Nordic Innovation; source federation: "
                    + ", ".join(filenames)
                ),
                "source_status": (
                    "professionally authored multidisciplinary research design; "
                    "service-spine eligibility pending architectural-intent review"
                ),
                "limitations": limitations,
                "optimization_qualification": "qualified" if reviewed else "unqualified",
                "qualification_evidence": tuple(qualification_evidence),
                "source_observations": observations,
                "protected_contract_hash": canonical_hash(
                    {
                        "baseline_state_sha256": baseline_hash,
                        "architectural_intent_seed": intent,
                    },
                    prefix="intent",
                ),
                "protected_architecture": tuple(
                    str(item) for item in intent.get("hard_lock_families", ())
                )
                or template.protected_architecture,
            }
        )
        return ServiceBayParameters.model_validate(adapted)
    raise ValueError(
        "parameter JSON is neither ServiceBayParameters nor a recognized frozen-baseline wrapper"
    )


def _baseline_design(parameters: ServiceBayParameters) -> ServiceSpineDesign:
    lanes = list(parameters.lanes)
    choice = TopologyChoice(
        shaft_id=parameters.shafts[0].option_id,
        ventilation_lane_id=lanes[min(1, len(lanes) - 1)].lane_id,
        hydronic_lane_id=lanes[0].lane_id,
        electrical_lane_id=lanes[min(2, len(lanes) - 1)].lane_id,
        structural_catalog_id=parameters.catalogs.structural[0].catalog_id,
        equipment_option_id=parameters.equipment_options[0].option_id,
        shared_rack=False,
    )
    return ServiceSpineDesign(
        parameters=parameters,
        choice=choice,
        protected_contract_hash=parameters.protected_contract_hash,
        inferred_relationships=(
            "Service ports and demands are source-parameterized; inferred relationships "
            "remain labelled.",
        ),
    )


def _materialize_choice(
    baseline: ServiceSpineDesign, choice: TopologyChoice
) -> tuple[ServiceSpineDesign, tuple[TransformationRecord, ...]]:
    design = baseline
    records: list[TransformationRecord] = []
    current = baseline.choice
    transformations = (
        (
            "MoveServiceShaft",
            {"shaft_id": choice.shaft_id} if choice.shaft_id != current.shaft_id else {},
        ),
        (
            "ChangeServiceLane",
            {
                key: getattr(choice, key)
                for key in ("ventilation_lane_id", "hydronic_lane_id", "electrical_lane_id")
                if getattr(choice, key) != getattr(current, key)
            },
        ),
        (
            "ResizeStructuralMember",
            {"structural_catalog_id": choice.structural_catalog_id}
            if choice.structural_catalog_id != current.structural_catalog_id
            else {},
        ),
        (
            "MoveEquipmentWithinEligibleRoom",
            {"equipment_option_id": choice.equipment_option_id}
            if choice.equipment_option_id != current.equipment_option_id
            else {},
        ),
        (
            "PackSharedServiceRack",
            {"shared_rack": choice.shared_rack}
            if choice.shared_rack != current.shared_rack
            else {},
        ),
    )
    for name, changes in transformations:
        if changes:
            design, record = apply_choice_change(design, name=name, changes=changes)
            records.append(record)
            current = design.choice
    if design.choice != choice:
        raise RuntimeError("lawful transformation sequence did not materialize topology choice")
    return design, tuple(records)


def _record_from_evaluation(
    design: ServiceSpineDesign,
    *,
    parent_id: str | None,
    transformations: tuple[TransformationRecord, ...],
    repaired: bool = False,
) -> CandidateRecord:
    evaluation = evaluate_design(design)
    status = (
        CandidateStatus.REPAIRED
        if repaired and evaluation.feasible
        else CandidateStatus.FEASIBLE
        if evaluation.feasible
        else CandidateStatus.SCREENED_INFEASIBLE
    )
    return CandidateRecord(
        candidate_id=design.candidate_id,
        parent_id=parent_id,
        design_hash=design.design_hash,
        status=status,
        fidelity=Fidelity.F1,
        topology_family=design.choice.topology_family,
        verification_status=VerificationStatus.UNKNOWN,
        transformations=transformations,
        metrics=evaluation.metrics,
        constraints=evaluation.constraints,
        evidence=evaluation.evidence,
        failure_reasons=evaluation.failure_reasons,
        design=design.model_dump(mode="json"),
    )


def _failure_payload(candidate: CandidateRecord) -> dict[str, Any]:
    violations = tuple(
        {
            "key": constraint.key,
            "status": constraint.status.value,
            "margin": (
                constraint.margin.model_dump(mode="json") if constraint.margin is not None else None
            ),
            "message": constraint.message,
            "evaluator": constraint.evaluator,
            "evidence_id": constraint.evidence_id,
        }
        for constraint in candidate.constraints
        if constraint.critical and constraint.status == VerificationStatus.FAIL
    )
    return {
        "candidate_id": candidate.candidate_id,
        "parent_id": candidate.parent_id,
        "status": candidate.status.value,
        "reasons": candidate.failure_reasons,
        "violations": violations,
        "transformation_ids": tuple(
            record.transformation_id for record in candidate.transformations
        ),
        "evidence_ids": tuple(item.evidence_id for item in candidate.evidence),
        "repair_attempts": (),
    }


def _repair_metric_deltas(
    failed: CandidateRecord, repaired: CandidateRecord
) -> dict[str, dict[str, Any]]:
    before = {metric.key: metric.value for metric in failed.metrics}
    after = {metric.key: metric.value for metric in repaired.metrics}
    deltas: dict[str, dict[str, Any]] = {}
    for key in sorted(before.keys() & after.keys()):
        converted = after[key].to(before[key].unit)
        delta = converted.value - before[key].value
        if abs(delta) > 1e-12:
            deltas[key] = q(delta, before[key].unit).model_dump(mode="json")
    return deltas


def _repair_attempt_payload(
    failed: CandidateRecord,
    repaired: CandidateRecord,
    repair: TransformationRecord,
) -> dict[str, Any]:
    engineering_feasible = all(
        not constraint.critical or constraint.status != VerificationStatus.FAIL
        for constraint in repaired.constraints
    )
    return {
        "failed_parent_id": failed.candidate_id,
        "repaired_child_id": repaired.candidate_id,
        "repair_transformation_id": repair.transformation_id,
        "repair_operator": repair.name,
        "outcome": "engineering_feasible_child" if engineering_feasible else "infeasible_child",
        "remaining_failure_reasons": repaired.failure_reasons,
        "metric_deltas": _repair_metric_deltas(failed, repaired),
    }


def _failure_records(
    candidates: tuple[CandidateRecord, ...], events: tuple[EventRecord, ...]
) -> tuple[dict[str, Any], ...]:
    failed = {
        candidate.candidate_id: candidate for candidate in candidates if candidate.failure_reasons
    }
    records = {
        candidate_id: _failure_payload(candidate) for candidate_id, candidate in failed.items()
    }
    attempts: dict[str, list[dict[str, Any]]] = {candidate_id: [] for candidate_id in failed}
    for repaired in candidates:
        if repaired.parent_id not in failed:
            continue
        repair_records = tuple(
            record for record in repaired.transformations if record.repair_of == repaired.parent_id
        )
        if not repair_records:
            continue
        repair = repair_records[-1]
        attempts[repaired.parent_id].append(
            _repair_attempt_payload(failed[repaired.parent_id], repaired, repair)
        )
    for event in events:
        repair_of = event.payload.get("repair_of")
        if event.type != "candidate_duplicate" or repair_of not in failed:
            continue
        if any(item["repaired_child_id"] == event.candidate_id for item in attempts[repair_of]):
            continue
        attempts[repair_of].append(
            {
                "failed_parent_id": repair_of,
                "repaired_child_id": event.candidate_id,
                "repair_transformation_id": event.payload.get("repair_transformation_id"),
                "repair_operator": event.payload.get("repair_operator"),
                "outcome": "duplicate_existing_candidate",
                "remaining_failure_reasons": (),
                "metric_deltas": {},
            }
        )
    for candidate_id, candidate_attempts in attempts.items():
        records[candidate_id]["repair_attempts"] = tuple(
            sorted(
                candidate_attempts,
                key=lambda item: (
                    str(item["repair_transformation_id"]),
                    str(item["repaired_child_id"]),
                ),
            )
        )
    return tuple(records[candidate_id] for candidate_id in sorted(records))


def _capacity_ok(parameters: ServiceBayParameters, choice: TopologyChoice) -> bool:
    loads = {lane.lane_id: 0 for lane in parameters.lanes}
    loads[choice.ventilation_lane_id] += parameters.lane_load_ventilation
    loads[choice.hydronic_lane_id] += parameters.lane_load_hydronic
    loads[choice.electrical_lane_id] += parameters.lane_load_electrical
    capacities = {lane.lane_id: lane.capacity_units for lane in parameters.lanes}
    return all(loads[key] <= capacities[key] for key in loads)


def _repair_candidate(
    design: ServiceSpineDesign, failed: CandidateRecord
) -> tuple[ServiceSpineDesign, TransformationRecord] | None:
    failure_keys = {
        constraint.key
        for constraint in failed.constraints
        if constraint.critical and constraint.status != VerificationStatus.PASS
    }
    changes: dict[str, Any] = {}
    lanes = sorted(
        design.parameters.lanes, key=lambda lane: (lane.elevation.si_value, lane.lane_id)
    )
    for system in ("ventilation", "hydronic", "electrical"):
        if f"{system}_maintenance_clearance" not in failure_keys:
            continue
        field = f"{system}_lane_id"
        for lane in lanes:
            proposed = design.choice.model_copy(update={field: lane.lane_id})
            if lane.lane_id != getattr(design.choice, field) and _capacity_ok(
                design.parameters, proposed
            ):
                changes[field] = lane.lane_id
                break
    if failure_keys.intersection({"structural_utilization", "structural_deflection"}):
        strongest = max(
            design.parameters.catalogs.structural,
            key=lambda member: member.moment_capacity.si_value,
        )
        if strongest.catalog_id != design.choice.structural_catalog_id:
            changes["structural_catalog_id"] = strongest.catalog_id
    if not changes:
        return None
    child, record = apply_choice_change(
        design,
        name="RepairCapacityViolation",
        changes=changes,
        repair_of=failed.candidate_id,
    )
    return child, record


def _mechanism_filter(
    choices: tuple[TopologyChoice, ...], baseline: TopologyChoice, mechanism: str
) -> tuple[TopologyChoice, ...]:
    if mechanism in (
        "coupled",
        "no_semantic_repair",
    ):
        return choices
    if mechanism == "fixed_topology":
        return tuple(
            choice
            for choice in choices
            if choice.shaft_id == baseline.shaft_id
            and choice.ventilation_lane_id == baseline.ventilation_lane_id
            and choice.hydronic_lane_id == baseline.hydronic_lane_id
            and choice.electrical_lane_id == baseline.electrical_lane_id
            and choice.equipment_option_id == baseline.equipment_option_id
        )
    if mechanism == "structural_only":
        return tuple(
            choice
            for choice in choices
            if choice.shaft_id == baseline.shaft_id
            and choice.ventilation_lane_id == baseline.ventilation_lane_id
            and choice.hydronic_lane_id == baseline.hydronic_lane_id
            and choice.electrical_lane_id == baseline.electrical_lane_id
            and choice.equipment_option_id == baseline.equipment_option_id
            and choice.shared_rack == baseline.shared_rack
        )
    if mechanism == "mep_only":
        return tuple(
            choice
            for choice in choices
            if choice.shaft_id == baseline.shaft_id
            and choice.structural_catalog_id == baseline.structural_catalog_id
        )
    if mechanism == "restricted_sequential_proxy":
        return tuple(
            choice
            for choice in choices
            if choice.shaft_id == baseline.shaft_id
            and choice.structural_catalog_id == baseline.structural_catalog_id
            and choice.hydronic_lane_id == baseline.hydronic_lane_id
            and choice.electrical_lane_id == baseline.electrical_lane_id
        )
    raise ValueError(f"unknown campaign mechanism {mechanism!r}")


def _checkpoint_path(output_root: Path | None, configuration_hash: str) -> Path | None:
    if output_root is None:
        return None
    directory = output_root / "checkpoints"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{configuration_hash.replace(':', '_')}.json"


def _write_checkpoint(
    path: Path | None,
    *,
    next_index: int,
    candidates: list[CandidateRecord],
    events: list[EventRecord],
    run_id: str,
    run_context: RunContext,
    elapsed_wall_time_s: float,
    state: Literal["running", "completed"] = "running",
) -> None:
    if path is None:
        return
    payload = {
        "next_index": next_index,
        "run_id": run_id,
        "run_context": run_context.model_dump(mode="json"),
        "elapsed_wall_time_s": elapsed_wall_time_s,
        "state": state,
        "candidates": [candidate.model_dump(mode="json") for candidate in candidates],
        "events": [event.model_dump(mode="json") for event in events],
    }
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(payload, sort_keys=True, separators=(",", ":")), encoding="utf-8"
    )
    temporary.replace(path)


def _load_checkpoint(
    path: Path | None,
) -> tuple[
    int,
    list[CandidateRecord],
    list[EventRecord],
    str | None,
    Literal["running", "completed"] | None,
    RunContext | None,
    float,
]:
    if path is None or not path.exists():
        return 0, [], [], None, None, None, 0.0
    payload = json.loads(path.read_text(encoding="utf-8"))
    event_payloads = []
    for sequence, item in enumerate(payload["events"]):
        record = dict(item)
        record.setdefault("sequence", sequence)
        event_payloads.append(record)
    state = payload.get("state")
    if state is None:
        state = (
            "completed"
            if any(item.get("type") == "run_completed" for item in event_payloads)
            else "running"
        )
    if state not in {"running", "completed"}:
        raise ValueError(f"checkpoint has invalid terminal state {state!r}")
    context_payload = payload.get("run_context")
    if context_payload is None:
        raise ValueError("checkpoint lacks frozen run provenance and cannot be resumed honestly")
    checkpoint_context = RunContext.model_validate(context_payload)
    elapsed_wall_time_s = float(payload.get("elapsed_wall_time_s", -1.0))
    if elapsed_wall_time_s < 0.0:
        raise ValueError("checkpoint lacks valid cumulative elapsed wall time")
    return (
        int(payload["next_index"]),
        [CandidateRecord.model_validate(item) for item in payload["candidates"]],
        [EventRecord.model_validate(item) for item in event_payloads],
        payload.get("run_id"),
        state,
        checkpoint_context,
        elapsed_wall_time_s,
    )


def run_service_spine_campaign(
    parameters: ServiceBayParameters | Mapping[str, Any] | Path,
    *,
    profile: str = "smoke",
    seed: int = 20260816,
    output_root: Path | None = None,
    run_context: RunContext | None = None,
    resume: bool = False,
    mechanism: str = "coupled",
    challenge_contract: LiveChallengeContract | None = None,
) -> CampaignResult:
    start_clock = time.perf_counter()
    p = _load_parameters(parameters)
    selected_profile: CampaignProfile = get_profile(profile)
    requested_context = run_context
    selection_rule = (
        BalancedSelectionRule(preference_factors=(1.0, 8.0, 1.0, 1.0, 1.0))
        if challenge_contract is not None and challenge_contract.selection_direction == "carbon"
        else BalancedSelectionRule()
    )
    hero_rule = HeroSelectionRule()
    search_capabilities = serialized_search_capabilities()
    runtime_rule_source_hashes = _runtime_rule_source_hashes()
    reproducibility_source_hashes = _reproducibility_source_hashes()
    configuration_hash = canonical_hash(
        {
            "parameters": p,
            "profile": selected_profile,
            "seed": seed,
            "mechanism": mechanism,
            "selection_rule": selection_rule,
            "challenge_contract": challenge_contract,
            "hero_rule": hero_rule,
            "search_capabilities_version": SEARCH_CAPABILITIES_VERSION,
            "search_capabilities": search_capabilities,
            "runtime_rule_source_hashes": runtime_rule_source_hashes,
            "reproducibility_source_hashes": reproducibility_source_hashes,
        },
        prefix="configuration",
    )
    checkpoint = _checkpoint_path(output_root, configuration_hash)
    checkpoint_available = checkpoint is not None and checkpoint.exists()
    (
        next_index,
        candidates,
        existing_events,
        checkpoint_run_id,
        checkpoint_state,
        checkpoint_context,
        checkpoint_elapsed_wall_time_s,
    ) = _load_checkpoint(checkpoint) if resume else (0, [], [], None, None, None, 0.0)
    if resume and checkpoint_state == "completed":
        raise ValueError(
            "checkpoint is terminal/completed; start a new run without resume instead of "
            "reusing its sealed run ID"
        )
    if resume and checkpoint_context is not None:
        if requested_context is not None and requested_context != checkpoint_context:
            raise ValueError("resume run context conflicts with frozen checkpoint provenance")
        context = checkpoint_context
    else:
        context = requested_context or RunContext()
    if (
        checkpoint_run_id is not None
        and context.run_id is not None
        and checkpoint_run_id != context.run_id
    ):
        raise ValueError("checkpoint run ID conflicts with frozen run provenance")
    run_id = (
        checkpoint_run_id
        or context.run_id
        or (
            "run_"
            + canonical_hash(
                {
                    "configuration": configuration_hash,
                    "created_at": context.created_at,
                    "code_commit": context.code_commit,
                }
            ).split(":", 1)[1][:16]
        )
    )
    log = _EventLog(context.created_at, existing_events)
    if existing_events:
        log.emit(
            "cache_hit",
            payload={"checkpoint_id": checkpoint.name if checkpoint is not None else None},
        )
    else:
        log.emit(
            "run_initialized",
            payload={
                "run_id": run_id,
                "profile": profile,
                "seed": seed,
                "mechanism": mechanism,
                "configuration_hash": configuration_hash,
                "cache_use": "checkpoint_reused" if resume and checkpoint_available else "none",
            },
        )
        if challenge_contract is not None:
            log.emit(
                "live_challenge_applied",
                payload=challenge_contract.model_dump(mode="json"),
            )
        log.emit(
            "cache_miss",
            payload={"checkpoint_available": checkpoint_available, "resume": resume},
        )
    baseline_design = _baseline_design(p)
    if not candidates:
        baseline_candidate = _record_from_evaluation(
            baseline_design, parent_id=None, transformations=()
        )
        candidates.append(baseline_candidate)
        log.emit(
            "fidelity_evaluation_completed",
            candidate_id=baseline_candidate.candidate_id,
            payload={
                "fidelity": Fidelity.F1.value,
                "baseline": True,
                "feasible": baseline_candidate.status == CandidateStatus.FEASIBLE,
            },
        )
    else:
        baseline_candidate = candidates[0]

    topology = generate_topologies(
        p,
        seed=seed,
        budget=selected_profile.max_explicit_proposals,
    )
    choices = _mechanism_filter(topology.choices, baseline_design.choice, mechanism)
    if challenge_contract is not None and challenge_contract.locked_shaft_id is not None:
        choices = tuple(
            choice for choice in choices if choice.shaft_id == challenge_contract.locked_shaft_id
        )
    existing_ids = {candidate.candidate_id for candidate in candidates}
    evaluation_count = max(0, len(candidates) - 1)
    disable_repair = mechanism == "no_semantic_repair"
    for index in range(next_index, len(choices)):
        if evaluation_count >= selected_profile.max_fidelity_1:
            break
        choice = choices[index]
        design, transformations = _materialize_choice(baseline_design, choice)
        log.emit(
            "candidate_proposed",
            candidate_id=design.candidate_id,
            payload={"topology_family": choice.topology_family, "proposal_index": index},
        )
        if design.candidate_id in existing_ids:
            log.emit(
                "candidate_duplicate",
                candidate_id=design.candidate_id,
                payload={"proposal_index": index},
            )
            _write_checkpoint(
                checkpoint,
                next_index=index + 1,
                candidates=candidates,
                events=log.events,
                run_id=run_id,
                run_context=context,
                elapsed_wall_time_s=(
                    checkpoint_elapsed_wall_time_s + time.perf_counter() - start_clock
                ),
            )
            continue
        log.emit(
            "fidelity_evaluation_started",
            candidate_id=design.candidate_id,
            payload={"fidelity": Fidelity.F1.value},
        )
        candidate = _record_from_evaluation(
            design,
            parent_id=baseline_candidate.candidate_id,
            transformations=transformations,
        )
        candidates.append(candidate)
        existing_ids.add(candidate.candidate_id)
        evaluation_count += 1
        log.emit(
            "fidelity_evaluation_completed",
            candidate_id=candidate.candidate_id,
            payload={
                "fidelity": Fidelity.F1.value,
                "feasible": candidate.status == CandidateStatus.FEASIBLE,
            },
        )
        if candidate.status == CandidateStatus.SCREENED_INFEASIBLE:
            failure = _failure_payload(candidate)
            log.emit(
                "candidate_screened_infeasible",
                candidate_id=candidate.candidate_id,
                payload=failure,
            )
            if not disable_repair and evaluation_count < selected_profile.max_fidelity_1:
                repair = _repair_candidate(design, candidate)
                if repair is not None:
                    repaired_design, repair_record = repair
                    if repaired_design.candidate_id in existing_ids:
                        log.emit(
                            "candidate_duplicate",
                            candidate_id=repaired_design.candidate_id,
                            payload={
                                "repair_of": candidate.candidate_id,
                                "repair_operator": repair_record.name,
                                "repair_transformation_id": repair_record.transformation_id,
                            },
                        )
                    else:
                        log.emit(
                            "fidelity_evaluation_started",
                            candidate_id=repaired_design.candidate_id,
                            payload={
                                "fidelity": Fidelity.F1.value,
                                "repair_of": candidate.candidate_id,
                            },
                        )
                        repaired_candidate = _record_from_evaluation(
                            repaired_design,
                            parent_id=candidate.candidate_id,
                            transformations=transformations + (repair_record,),
                            repaired=True,
                        )
                        candidates.append(repaired_candidate)
                        existing_ids.add(repaired_candidate.candidate_id)
                        evaluation_count += 1
                        log.emit(
                            "fidelity_evaluation_completed",
                            candidate_id=repaired_candidate.candidate_id,
                            payload={
                                "fidelity": Fidelity.F1.value,
                                "repair_of": candidate.candidate_id,
                                "feasible": repaired_candidate.status == CandidateStatus.REPAIRED,
                            },
                        )
                        if repaired_candidate.failure_reasons:
                            repaired_failure = _failure_payload(repaired_candidate)
                            log.emit(
                                "candidate_screened_infeasible",
                                candidate_id=repaired_candidate.candidate_id,
                                payload={
                                    **repaired_failure,
                                    "repair_of": candidate.candidate_id,
                                    "repair_transformation_id": repair_record.transformation_id,
                                },
                            )
                        else:
                            log.emit(
                                "candidate_repaired",
                                candidate_id=repaired_candidate.candidate_id,
                                payload=_repair_attempt_payload(
                                    candidate, repaired_candidate, repair_record
                                ),
                            )
        if (index + 1) % selected_profile.checkpoint_interval == 0:
            log.emit("run_checkpointed", payload={"next_proposal_index": index + 1})
            _write_checkpoint(
                checkpoint,
                next_index=index + 1,
                candidates=candidates,
                events=log.events,
                run_id=run_id,
                run_context=context,
                elapsed_wall_time_s=(
                    checkpoint_elapsed_wall_time_s + time.perf_counter() - start_clock
                ),
            )

    archive = ParetoArchive.build(tuple(candidates))
    updated = []
    for candidate in candidates:
        if candidate.candidate_id in archive.candidate_ids:
            candidate = candidate.model_copy(update={"status": CandidateStatus.PARETO})
            log.emit(
                "pareto_archive_changed",
                candidate_id=candidate.candidate_id,
                payload={"action": "added"},
            )
        elif candidate.candidate_id in archive.dominated_ids:
            candidate = candidate.model_copy(update={"status": CandidateStatus.DOMINATED})
            log.emit("candidate_dominated", candidate_id=candidate.candidate_id)
        updated.append(candidate)
    candidates = updated

    verification_reports: list[VerificationReport] = []
    adversarial: dict[str, AdversarialSummary] = {}
    scenario_count = 4 if profile == "ci" else 100 if profile in {"showcase", "research"} else 16
    baseline_index = next(
        i
        for i, item in enumerate(candidates)
        if item.candidate_id == baseline_candidate.candidate_id
    )
    log.emit(
        "verification_started",
        candidate_id=baseline_candidate.candidate_id,
        payload={"baseline": True, "exchange": "frozen_subprocess"},
    )
    baseline_report = verify_frozen_candidate_exchange(baseline_design, candidates[baseline_index])
    baseline_summary = run_adversarial_scenarios(
        baseline_design, scenario_count=scenario_count, seed=seed
    )
    adversarial[baseline_candidate.candidate_id] = baseline_summary
    baseline_report = _apply_adversarial_release_gate(baseline_report, baseline_summary)
    verification_reports.append(baseline_report)
    candidates[baseline_index] = candidates[baseline_index].model_copy(
        update={"verification_status": baseline_report.status}
    )
    log.emit(
        _verification_event_type(baseline_report.status),
        candidate_id=baseline_candidate.candidate_id,
        payload={
            "baseline": True,
            "artifact_hash": baseline_report.artifact_hash,
            "status": baseline_report.status.value,
        },
    )
    ranked_ids = tuple(
        candidate_id
        for candidate_id in rank_pareto_for_verification(
            tuple(candidates), archive.candidate_ids, rule=selection_rule
        )
        if candidate_id != baseline_candidate.candidate_id
    )[: selected_profile.max_verification_candidates]
    candidates_by_id = {candidate.candidate_id: candidate for candidate in candidates}
    pareto_to_verify = [candidates_by_id[candidate_id] for candidate_id in ranked_ids]
    for promotion_rank, candidate in enumerate(pareto_to_verify, start=1):
        log.emit(
            "candidate_promoted",
            candidate_id=candidate.candidate_id,
            payload={
                "promotion_rank": promotion_rank,
                "reason": "preregistered_pbi_reference_direction",
                "selection_rule": selection_rule.model_dump(mode="json"),
            },
        )
        log.emit(
            "verification_started",
            candidate_id=candidate.candidate_id,
            payload={"exchange": "frozen_subprocess"},
        )
        design = ServiceSpineDesign.model_validate(candidate.design)
        report = verify_frozen_candidate_exchange(design, candidate)
        summary = run_adversarial_scenarios(design, scenario_count=scenario_count, seed=seed)
        adversarial[candidate.candidate_id] = summary
        report = _apply_adversarial_release_gate(report, summary)
        verification_reports.append(report)
        candidate_index = next(
            i for i, item in enumerate(candidates) if item.candidate_id == candidate.candidate_id
        )
        if report.status == VerificationStatus.PASS:
            candidates[candidate_index] = candidate.model_copy(
                update={
                    "status": CandidateStatus.VERIFIED_FINALIST,
                    "verification_status": VerificationStatus.PASS,
                }
            )
            log.emit(
                "verification_passed",
                candidate_id=candidate.candidate_id,
                payload={"artifact_hash": report.artifact_hash},
            )
        elif report.status == VerificationStatus.FAIL:
            candidates[candidate_index] = candidate.model_copy(
                update={
                    "status": CandidateStatus.VERIFICATION_FAILED,
                    "verification_status": VerificationStatus.FAIL,
                }
            )
            log.emit(
                "verification_failed",
                candidate_id=candidate.candidate_id,
                payload={"artifact_hash": report.artifact_hash},
            )
        else:
            candidates[candidate_index] = candidate.model_copy(
                update={
                    "status": CandidateStatus.PROMOTED,
                    "verification_status": report.status,
                }
            )
            log.emit(
                _verification_event_type(report.status),
                candidate_id=candidate.candidate_id,
                payload={
                    "artifact_hash": report.artifact_hash,
                    "status": report.status.value,
                },
            )

    selected_id = select_balanced_finalist(
        tuple(candidates), rule=selection_rule, require_verified=True
    )
    counterfactuals: tuple[CounterfactualEffect, ...] = ()
    causal_chains: tuple[CausalChain, ...] = ()
    claims: tuple[ClaimRecord, ...] = ()
    if selected_id is not None:
        selected = next(item for item in candidates if item.candidate_id == selected_id)
        selected_design = ServiceSpineDesign.model_validate(selected.design)
        log.emit("counterfactual_started", candidate_id=selected_id)
        counterfactuals = build_counterfactuals(baseline_design, selected_design, selected)
        for effect in counterfactuals:
            log.emit(
                "counterfactual_completed",
                candidate_id=selected_id,
                payload={"effect_id": effect.effect_id},
            )
        causal_chains = (select_hero_discovery(selected, counterfactuals, rule=hero_rule),)
        baseline_final = next(
            item for item in candidates if item.candidate_id == baseline_candidate.candidate_id
        )
        selected_verification = next(
            report for report in verification_reports if report.candidate_id == selected_id
        )
        claims = build_claim_records(
            baseline_final,
            selected,
            baseline_verification_status=baseline_report.status,
            baseline_verification_artifact_hash=baseline_report.artifact_hash,
            verification_artifact_hash=selected_verification.artifact_hash,
        )

    elapsed = checkpoint_elapsed_wall_time_s + time.perf_counter() - start_clock
    completed_at = datetime.now(UTC)
    failures = _failure_records(tuple(candidates), tuple(log.events))
    repair_attempts = tuple(
        attempt for failure in failures for attempt in failure["repair_attempts"]
    )
    engineering_feasible = sum(
        all(
            not constraint.critical or constraint.status != VerificationStatus.FAIL
            for constraint in candidate.constraints
        )
        for candidate in candidates
    )
    engineering_infeasible = len(candidates) - engineering_feasible
    counts = {
        "explicit_proposals": sum(event.type == "candidate_proposed" for event in log.events),
        "fidelity_1_evaluations": sum(
            event.type == "fidelity_evaluation_completed" for event in log.events
        ),
        "implicit_pruning": topology.implicitly_pruned,
        "feasible_candidates": engineering_feasible,
        "engineering_feasible_candidates": engineering_feasible,
        "infeasible_candidates": engineering_infeasible,
        "engineering_infeasible_candidates": engineering_infeasible,
        "verification_attempts": len(verification_reports),
        "release_pass_candidates": sum(
            report.status == VerificationStatus.PASS for report in verification_reports
        ),
        "release_fail_candidates": sum(
            report.status == VerificationStatus.FAIL for report in verification_reports
        ),
        "release_unknown_candidates": sum(
            report.status == VerificationStatus.UNKNOWN for report in verification_reports
        ),
        "release_not_modeled_candidates": sum(
            report.status == VerificationStatus.NOT_MODELED for report in verification_reports
        ),
        "release_not_evaluated_candidates": len(candidates)
        - len({report.candidate_id for report in verification_reports}),
        "verified_finalists": sum(
            candidate.verification_status == VerificationStatus.PASS
            for candidate in candidates
            if candidate.candidate_id != baseline_candidate.candidate_id
        ),
        "pareto_candidates": len(archive.candidate_ids),
        "repaired_candidates": sum(
            any(record.repair_of is not None for record in candidate.transformations)
            for candidate in candidates
        ),
        "repair_attempts": len(repair_attempts),
        "repair_successes": sum(
            attempt["outcome"] == "engineering_feasible_child" for attempt in repair_attempts
        ),
        "fidelity_2_calls": 0,
        "fidelity_3_calls": 0,
        "isolated_duplicate_recomputation_calls": len(verification_reports),
    }
    presentation_mode, replay_speed = _presentation_metadata(
        challenge_contract, resume and checkpoint_available
    )
    manifest = RunManifest(
        run_id=run_id,
        created_at=context.created_at,
        completed_at=completed_at,
        state="completed",
        code_commit=context.code_commit,
        source_hash=p.source_hash,
        dirty=context.dirty,
        recorded_wall_time_s=elapsed,
        profile=profile,
        seed=seed,
        mechanism=mechanism,
        solver_backend=topology.solver_backend,
        configuration_hash=configuration_hash,
        evaluator_versions={
            "integrated_service_spine": "1.0.0",
            "isolated_duplicate_recomputation_verifier": "1.2.0",
            "topology": topology.solver_backend,
        },
        actual_counts=counts,
        candidate_count=len(candidates),
        dependency_versions=_dependency_versions(),
        solver_versions={
            "topology_backend": topology.solver_backend,
            "ortools": _dependency_versions().get("ortools", "not_installed"),
            "isolated_duplicate_recomputation_verifier": "1.2.0",
        },
        hardware=_hardware_manifest(),
        source_hashes={
            "source": p.source_hash,
            "parameters": canonical_hash(p, prefix="parameters"),
            "configuration": configuration_hash,
            **runtime_rule_source_hashes,
            **reproducibility_source_hashes,
        },
        container_digest=os.environ.get("CONCORDIA_CONTAINER_DIGEST"),
        numerics_environment=_numerics_environment(),
        concurrency={"campaign_workers": 1, "topology_solver_workers": 1},
        cache_state=(
            "hit"
            if resume and checkpoint_available
            else "miss"
            if checkpoint is not None
            else "disabled"
        ),
        fidelity_budget={
            "max_explicit_proposals": selected_profile.max_explicit_proposals,
            "max_fidelity_1": selected_profile.max_fidelity_1,
            "max_verification_candidates": selected_profile.max_verification_candidates,
            "target_wall_time_s": selected_profile.target_wall_time_s,
        },
        selection_rule=selection_rule.model_dump(mode="json"),
        hero_discovery_rule=hero_rule.version,
        hero_selection_rule=hero_rule.model_dump(mode="json"),
        search_capabilities=search_capabilities,
        presentation_mode=presentation_mode,
        replay_speed=replay_speed,
    )
    log.emit("run_completed", payload={"actual_counts": counts, "recorded_wall_time_s": elapsed})
    result = CampaignResult(
        manifest=manifest,
        parameters=p,
        baseline_candidate_id=baseline_candidate.candidate_id,
        selected_candidate_id=selected_id,
        pareto_candidate_ids=archive.candidate_ids,
        candidates=tuple(candidates),
        events=tuple(log.events),
        failures=failures,
        verification_reports=tuple(verification_reports),
        adversarial_summaries=adversarial,
        counterfactuals=counterfactuals,
        causal_chains=causal_chains,
        claims=claims,
        topology_generation=topology,
        checkpoint_path=checkpoint.name if checkpoint else None,
    )
    if output_root is not None:
        from concordia.evidence.bundle import write_run_bundle

        paths = write_run_bundle(result, output_root)
        result = result.model_copy(update={"bundle_path": str(paths.run_directory)})
    _write_checkpoint(
        checkpoint,
        next_index=len(choices),
        candidates=[
            candidate.model_copy(
                update={
                    "status": (
                        CandidateStatus.FEASIBLE
                        if candidate.status
                        in (
                            CandidateStatus.PARETO,
                            CandidateStatus.DOMINATED,
                            CandidateStatus.VERIFIED_FINALIST,
                        )
                        else candidate.status
                    ),
                    "verification_status": VerificationStatus.UNKNOWN,
                }
            )
            for candidate in candidates
        ],
        events=log.events,
        run_id=run_id,
        run_context=context,
        elapsed_wall_time_s=elapsed,
        state="completed",
    )
    return result


def run_coupled_service_bay(
    *,
    profile: str = "ci",
    seed: int = 20260816,
    output_root: Path | None = None,
    run_context: RunContext | None = None,
    resume: bool = False,
) -> CampaignResult:
    defer_bundle = profile == "benchmark" and output_root is not None
    result = run_service_spine_campaign(
        coupled_service_bay_parameters(),
        profile=profile,
        seed=seed,
        output_root=None if defer_bundle else output_root,
        run_context=run_context,
        resume=resume,
        mechanism="coupled",
    )
    if profile == "benchmark":
        from concordia.optimization.benchmark import (
            run_exhaustive_benchmark,
            validate_against_oracle,
        )

        oracle = run_exhaustive_benchmark(result.parameters)
        validation = validate_against_oracle(
            result.candidates,
            oracle,
            explicit_proposals=result.manifest.actual_counts["explicit_proposals"],
            fidelity_1_evaluations=result.manifest.actual_counts["fidelity_1_evaluations"],
        )
        result = result.model_copy(
            update={"benchmark_validation": validation.model_dump(mode="json")}
        )
        if output_root is not None:
            from concordia.evidence.bundle import write_run_bundle

            paths = write_run_bundle(result, output_root)
            result = result.model_copy(update={"bundle_path": str(paths.run_directory)})
    return result


def _split_challenge(challenge: str) -> tuple[str, str | None]:
    raw_name, separator, raw_value = challenge.strip().partition(":")
    name = raw_name.lower().replace("-", "_").replace(" ", "_")
    value = raw_value.strip() if separator and raw_value.strip() else None
    return name, value


def _catalog_ids(parameters: ServiceBayParameters) -> dict[str, tuple[str, ...]]:
    return {
        "ducts": tuple(item.catalog_id for item in parameters.catalogs.ducts),
        "pipes": tuple(item.catalog_id for item in parameters.catalogs.pipes),
        "conductors": tuple(item.catalog_id for item in parameters.catalogs.conductors),
        "structural": tuple(item.catalog_id for item in parameters.catalogs.structural),
    }


def _apply_live_challenge(
    parameters: ServiceBayParameters, challenge: str
) -> tuple[ServiceBayParameters, LiveChallengeContract]:
    name, value = _split_challenge(challenge)
    baseline = _baseline_design(parameters)
    update: dict[str, Any] = {}

    if name == "lock_original_shaft":
        if value is not None and value != baseline.choice.shaft_id:
            raise ValueError(
                "lock_original_shaft cannot select a non-baseline shaft; "
                f"the original is {baseline.choice.shaft_id!r}"
            )
        contract = LiveChallengeContract(
            name=name,
            description="Lock every proposal to the original baseline service shaft.",
            locked_shaft_id=baseline.choice.shaft_id,
        )
    elif name == "prohibit_equipment":
        target = value or parameters.equipment_options[-1].option_id
        remaining = tuple(item for item in parameters.equipment_options if item.option_id != target)
        if len(remaining) == len(parameters.equipment_options):
            raise ValueError(f"unknown equipment option {target!r}")
        if not remaining:
            raise ValueError("a live challenge cannot prohibit the only equipment option")
        update["equipment_options"] = remaining
        contract = LiveChallengeContract(
            name=name,
            description=f"Remove equipment option {target!r} from the choice domain.",
            prohibited_equipment_id=target,
        )
    elif name == "additional_clearance":
        increment = float(value) if value is not None else 0.15
        if not 0.0 < increment <= 1.0:
            raise ValueError("additional clearance must be in the bounded range (0, 1] metres")
        original = parameters.maintenance_clearance.to("m").value
        update["maintenance_clearance"] = q(original + increment, "m")
        contract = LiveChallengeContract(
            name=name,
            description=f"Increase required service clearance by {increment:g} m.",
            additional_clearance_m=increment,
        )
    elif name == "prohibit_catalog":
        ids = _catalog_ids(parameters)
        default = "D700x500" if "D700x500" in ids["ducts"] else ids["ducts"][-1]
        target = value or default
        catalog_update: dict[str, Any] = {}
        matched = False
        for field in ("ducts", "pipes", "conductors", "structural"):
            entries = getattr(parameters.catalogs, field)
            remaining = tuple(item for item in entries if item.catalog_id != target)
            if len(remaining) != len(entries):
                matched = True
                if not remaining:
                    raise ValueError(f"a live challenge cannot empty the {field} catalog")
                catalog_update[field] = remaining
        if not matched:
            available = sorted(item for values in ids.values() for item in values)
            raise ValueError(f"unknown catalog ID {target!r}; choose one of {available}")
        update["catalogs"] = parameters.catalogs.model_copy(update=catalog_update)
        contract = LiveChallengeContract(
            name=name,
            description=f"Remove catalog size {target!r} from every applicable choice domain.",
            prohibited_catalog_id=target,
        )
    elif name == "carbon_direction":
        if value is not None:
            raise ValueError("carbon_direction does not accept a value")
        if not parameters.factors.supported:
            raise ValueError(
                "carbon_direction requires supported cost/carbon factors; the current proxy "
                "factors have 0% headline coverage"
            )
        contract = LiveChallengeContract(
            name=name,
            description="Use the preregistered carbon-oriented Pareto reference direction.",
            selection_direction="carbon",
        )
    else:
        raise ValueError(
            f"unsupported live challenge {challenge!r}; choose {SUPPORTED_LIVE_CHALLENGES}"
        )

    observations = dict(parameters.source_observations)
    observations["live_challenge"] = contract.model_dump(mode="json")
    update["source_observations"] = observations
    update["qualification_evidence"] = parameters.qualification_evidence + (
        f"live_challenge:{contract.name}",
    )
    return parameters.model_copy(update=update), contract


def run_live_challenge(
    parameters: ServiceBayParameters | Mapping[str, Any] | Path,
    challenge: str,
    seed: int,
    output_root: Path | None,
) -> CampaignResult:
    """Run a fresh smoke campaign under one bounded observer-selected change.

    Parameterized forms use ``name:value``. Clearance values are metres; equipment
    and catalog values are exact option IDs. This entrypoint never resumes a cache.
    """

    loaded = _load_parameters(parameters)
    challenged, contract = _apply_live_challenge(loaded, challenge)
    return run_service_spine_campaign(
        challenged,
        profile="smoke",
        seed=seed,
        output_root=output_root,
        run_context=RunContext(),
        resume=False,
        mechanism="coupled",
        challenge_contract=contract,
    )
