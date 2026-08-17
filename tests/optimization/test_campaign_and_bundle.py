from __future__ import annotations

import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from concordia.api.store import RunBundleStore
from concordia.causal import CounterfactualEffect, HeroSelectionRule, select_hero_discovery
from concordia.evidence.bundle import write_run_bundle
from concordia.kernel.hashing import canonical_hash
from concordia.kernel.models import CandidateStatus, VerificationStatus
from concordia.kernel.units import q
from concordia.optimization.ablations import (
    ABLATION_CAPABILITIES,
    BOOTSTRAP_SAMPLES,
    BOOTSTRAP_SEED,
    IMPLEMENTED_MECHANISMS,
    run_mechanism_ablations,
    summarize_mechanism_ablations,
)
from concordia.optimization.benchmark import hypervolume_recovery, run_exhaustive_benchmark
from concordia.optimization.campaign import (
    LiveChallengeContract,
    RunContext,
    _apply_live_challenge,
    _presentation_metadata,
    _write_checkpoint,
    run_coupled_service_bay,
    run_service_spine_campaign,
)
from concordia.optimization.capabilities import SEARCH_CAPABILITIES
from concordia.optimization.pareto import BalancedSelectionRule, rank_pareto_for_verification
from concordia.optimization.profiles import get_profile
from concordia.optimization.topology import generate_topologies
from concordia.representation import coupled_service_bay_parameters
from concordia.verification import verify_bundle_candidate


def _small_parameters():
    parameters = coupled_service_bay_parameters()
    return parameters.model_copy(
        update={
            "grid_step": q(2.0, "m"),
            "equipment_options": (parameters.equipment_options[0],),
        }
    )


def test_topology_generation_is_seed_deterministic_and_exactly_pruned() -> None:
    parameters = _small_parameters()
    first = generate_topologies(parameters, seed=11, budget=30, force_fallback=True)
    second = generate_topologies(parameters, seed=11, budget=30, force_fallback=True)
    assert first.choices == second.choices
    assert first.solver_backend == "deterministic_exhaustive"
    assert first.total_cartesian == first.exact_feasible + first.implicitly_pruned
    assert len(first.choices) == 30


@pytest.fixture(scope="module")
def completed_campaign(tmp_path_factory: pytest.TempPathFactory):
    output = tmp_path_factory.mktemp("campaign")
    parameter_path = output / "parameters.json"
    parameter_path.write_text(_small_parameters().model_dump_json(), encoding="utf-8")
    result = run_service_spine_campaign(
        parameter_path,
        profile="ci",
        seed=19,
        output_root=output,
        run_context=RunContext(
            run_id="run_test_engineering",
            created_at=datetime(2026, 8, 16, tzinfo=UTC),
            code_commit="unborn",
            dirty=True,
        ),
    )
    return output, result


def test_campaign_preserves_negative_candidates_and_verifies_fail_closed(
    completed_campaign,
) -> None:
    _, result = completed_campaign
    assert result.manifest.actual_counts["explicit_proposals"] > 0
    assert result.manifest.actual_counts["implicit_pruning"] > 0
    assert result.failures
    candidates_by_id = {candidate.candidate_id: candidate for candidate in result.candidates}
    assert all(
        failure["candidate_id"] in candidates_by_id
        and failure["parent_id"] == candidates_by_id[failure["candidate_id"]].parent_id
        and failure["transformation_ids"]
        == tuple(
            item.transformation_id
            for item in candidates_by_id[failure["candidate_id"]].transformations
        )
        for failure in result.failures
    )
    assert all(failure["violations"] for failure in result.failures)
    repair_attempts = [
        attempt for failure in result.failures for attempt in failure["repair_attempts"]
    ]
    assert len(repair_attempts) == result.manifest.actual_counts["repair_attempts"]
    assert result.manifest.actual_counts["repair_successes"] == sum(
        attempt["outcome"] == "engineering_feasible_child" for attempt in repair_attempts
    )
    for failure in result.failures:
        for attempt in failure["repair_attempts"]:
            assert attempt["failed_parent_id"] == failure["candidate_id"]
            repaired = candidates_by_id[attempt["repaired_child_id"]]
            if attempt["outcome"] != "duplicate_existing_candidate":
                assert repaired.parent_id == failure["candidate_id"]
                assert attempt["repair_transformation_id"] in {
                    item.transformation_id for item in repaired.transformations
                }
    assert [event.sequence for event in result.events] == list(range(len(result.events)))
    assert all(event.timestamp.tzinfo is not None for event in result.events)
    assert result.events[0].timestamp != result.manifest.created_at
    assert any(
        candidate.status == CandidateStatus.SCREENED_INFEASIBLE for candidate in result.candidates
    )
    assert result.selected_candidate_id is not None
    selected = next(
        candidate
        for candidate in result.candidates
        if candidate.candidate_id == result.selected_candidate_id
    )
    assert selected.verification_status.value == "pass"
    baseline_report = next(
        report
        for report in result.verification_reports
        if report.candidate_id == result.baseline_candidate_id
    )
    promoted = [event for event in result.events if event.type == "candidate_promoted"]
    assert promoted
    assert [event.payload["promotion_rank"] for event in promoted] == list(
        range(1, len(promoted) + 1)
    )
    assert all(event.candidate_id in result.adversarial_summaries for event in promoted)
    preverification_candidates = tuple(
        candidate.model_copy(
            update={
                "verification_status": (
                    baseline_report.status
                    if candidate.candidate_id == result.baseline_candidate_id
                    else VerificationStatus.UNKNOWN
                )
            }
        )
        for candidate in result.candidates
    )
    expected_promotions = tuple(
        candidate_id
        for candidate_id in rank_pareto_for_verification(
            preverification_candidates,
            result.pareto_candidate_ids,
            rule=BalancedSelectionRule(),
        )
        if candidate_id != result.baseline_candidate_id
    )[: get_profile("ci").max_verification_candidates]
    assert tuple(event.candidate_id for event in promoted) == expected_promotions
    finalist_reports = {
        report.candidate_id: report
        for report in result.verification_reports
        if report.candidate_id != result.baseline_candidate_id
    }
    assert all(
        any(item.key == "adversarial_scenario_release_gate" for item in report.obligations)
        for report in finalist_reports.values()
    )
    assert all(
        claim.metric not in {"modeled_cost", "modeled_carbon_a1_a3"} for claim in result.claims
    )
    selected_report = next(
        report
        for report in result.verification_reports
        if report.candidate_id == result.selected_candidate_id
    )
    assert result.baseline_candidate_id in result.adversarial_summaries
    assert any(
        item.key == "adversarial_scenario_release_gate" for item in baseline_report.obligations
    )
    assert all(
        claim.metric in {"annual_distribution_energy", "usable_area", "unique_assembly_families"}
        and baseline_report.status.value == "pass"
        and baseline_report.artifact_hash in claim.artifacts
        and selected_report.artifact_hash in claim.artifacts
        for claim in result.claims
    )
    assert all(" 1 to " not in claim.statement for claim in result.claims)
    baseline = candidates_by_id[result.baseline_candidate_id]
    baseline_metrics = {metric.key: metric for metric in baseline.metrics}
    selected_metrics = {metric.key: metric for metric in selected.metrics}
    assert all(
        baseline.design_hash in claim.source_inputs
        and selected.design_hash in claim.source_inputs
        and result.parameters.source_hash in claim.source_inputs
        and baseline_metrics[claim.metric].evidence_id in claim.artifacts
        and selected_metrics[claim.metric].evidence_id in claim.artifacts
        for claim in result.claims
    )
    assert result.manifest.actual_counts["fidelity_3_calls"] == 0
    assert result.manifest.actual_counts["isolated_duplicate_recomputation_calls"] == len(
        result.verification_reports
    )
    assert result.manifest.hero_selection_rule["formula"]
    assert result.manifest.hero_selection_rule["interaction_method"] == "not_modeled"
    assert result.manifest.hero_selection_rule["interaction_weight"] == 0.0
    assert result.manifest.search_capabilities["fidelity_3_validation"]["supported"] is False
    for name in (
        "runtime_compute_profiles_py",
        "runtime_pareto_rule_py",
        "runtime_hero_rule_py",
        "reproducibility_uv_lock",
        "frontend_package_lock",
        "mirror_compute_profiles_yaml",
        "mirror_objectives_yaml",
        "mirror_verification_yaml",
        "mirror_hero_selection_yaml",
        "experiment_plan_yaml",
    ):
        assert result.manifest.source_hashes[name].startswith("sha256:")
    repository_root = Path(__file__).resolve().parents[2]
    reproducibility_sources = {
        "reproducibility_uv_lock": repository_root / "uv.lock",
        "frontend_package_lock": repository_root / "frontend" / "package-lock.json",
        "mirror_compute_profiles_yaml": repository_root / "configs" / "compute_profiles.yaml",
        "mirror_objectives_yaml": repository_root / "configs" / "objectives.yaml",
        "mirror_verification_yaml": repository_root / "configs" / "verification.yaml",
        "mirror_hero_selection_yaml": repository_root / "configs" / "hero_selection.yaml",
        "experiment_plan_yaml": repository_root / "configs" / "experiment_plan.yaml",
    }
    assert all(
        result.manifest.source_hashes[name]
        == f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"
        for name, path in reproducibility_sources.items()
    )
    assert all(effect.reproducible for effect in result.counterfactuals)
    assert all(
        effect.benefit_value_semantics == "dimensionless_relative_endpoint_change"
        for effect in result.counterfactuals
    )


def test_portable_and_frontend_bundles_are_self_contained(completed_campaign) -> None:
    output, result = completed_campaign
    run_directory = output / result.manifest.run_id
    latest = json.loads((output / "demo_bundle.json").read_text(encoding="utf-8"))
    embedded = json.loads((run_directory / "demo_bundle.json").read_text(encoding="utf-8"))
    canonical_candidates = json.loads(
        (run_directory / "candidates.json").read_text(encoding="utf-8")
    )
    assert latest == embedded
    assert embedded["candidates"] == canonical_candidates
    assert latest["manifest"]["run_id"] == result.manifest.run_id
    assert latest["baseline_candidate_id"] == result.baseline_candidate_id
    assert latest["pareto_candidate_ids"] == list(result.pareto_candidate_ids)
    assert all(candidate["metrics"] for candidate in latest["candidates"])
    assert (
        sum(candidate["engineering_feasible"] for candidate in latest["candidates"])
        == (result.manifest.actual_counts["engineering_feasible_candidates"])
    )
    assert latest["source"]["license"]["spdx"] == "Apache-2.0"
    assert latest["source"]["source_boundary"].startswith("Project-authored synthetic")
    assert "search_capabilities" in latest["manifest"]
    assert latest["adversarial_scenarios"]
    assert latest["reproduction"]["rerun_campaign"].startswith("uv run concordia benchmark")
    source_manifest = json.loads(
        (run_directory / "source_manifest.json").read_text(encoding="utf-8")
    )
    assert all(latest["source"][key] == value for key, value in source_manifest.items())
    assert source_manifest["packaged_artifacts"]["license_text"]["path"] == ("source/LICENSE.txt")
    assert (run_directory / "source" / "LICENSE.txt").is_file()
    assert (run_directory / "source" / "NOTICE.txt").is_file()
    effect_ids = {item["effect_id"] for item in latest["counterfactual_effects"]}
    assert all(
        chain["counterfactual_effect_id"] in effect_ids
        for chain in latest["causal_chains"]
        if chain["counterfactual_effect_id"] is not None
    )
    assert latest["causal_payload_hash"] == canonical_hash(
        {
            "counterfactual_effects": latest["counterfactual_effects"],
            "causal_chains": latest["causal_chains"],
        },
        prefix="causal-payload",
    )
    assert all(
        candidate["geometry"]["status"] == "not_available" for candidate in latest["candidates"]
    )
    assert (run_directory / "baseline" / "geometry_status.json").exists()
    assert (run_directory / "events.jsonl").exists()
    selected_directory = (
        run_directory / "candidates" / result.selected_candidate_id.replace(":", "_")
    )
    assert (selected_directory / "candidate.json").exists()
    repaired = next(
        candidate
        for candidate in result.candidates
        if candidate.parent_id is not None
        and any(record.repair_of == candidate.parent_id for record in candidate.transformations)
    )
    repaired_diff = json.loads(
        (
            run_directory / "candidates" / repaired.candidate_id.replace(":", "_") / "diff.json"
        ).read_text(encoding="utf-8")
    )
    assert {item["transformation_id"] for item in repaired_diff["transformations"]} == {
        record.transformation_id
        for record in repaired.transformations
        if record.repair_of == repaired.parent_id
    }
    assert len(repaired_diff["lineage_transformations"]) >= len(repaired_diff["transformations"])
    assert result.manifest.code_commit == "unborn"
    assert result.manifest.dirty is True
    assert result.manifest.dependency_versions["python"]
    assert latest["manifest"]["presentation_mode"] == "recorded"
    assert latest["manifest"]["replay_speed"] == 1.0
    with pytest.raises(FileExistsError, match="immutable completed"):
        write_run_bundle(result, output)


@pytest.mark.parametrize(
    ("unsafe_path", "message"),
    [
        (r"C:\\Users\\developer\\secret.json", "non-portable absolute path"),
        (r"\\\\server\\share\\secret.json", "non-portable absolute path"),
        ("/home/developer/secret.json", "non-portable absolute path"),
        ("loaded from C:/Users/developer/secret.json", "non-portable absolute path"),
        (r"UNC at \\server\share\secret.json", "non-portable absolute path"),
        ("loaded from /home/developer/secret.json", "non-portable absolute path"),
        ("see file:///home/developer/secret.json", "non-portable absolute path"),
        (
            "source https://example.test,C:/Users/developer/secret.json",
            "non-portable absolute path",
        ),
        (
            "source https://example.test/ok;/home/developer/secret.json",
            "non-portable absolute path",
        ),
        (
            r"source https://example.test/ok,\\server\share\secret.json",
            "non-portable absolute path",
        ),
        ("../outside/secret.json", "non-portable path traversal"),
    ],
)
def test_bundle_seal_rejects_machine_local_source_paths(
    completed_campaign, tmp_path: Path, unsafe_path: str, message: str
) -> None:
    _, result = completed_campaign
    poisoned_parameters = result.parameters.model_copy(
        update={
            "source_observations": {
                **result.parameters.source_observations,
                "developer_only_path": unsafe_path,
            }
        }
    )
    poisoned_result = result.model_copy(update={"parameters": poisoned_parameters})
    output = tmp_path / "portable-path-rejection"

    with pytest.raises(ValueError, match=message):
        write_run_bundle(poisoned_result, output)

    assert not output.exists()


@pytest.mark.parametrize(
    "portable_text",
    [
        "https://example.test/path/to/source?ratio=1/2",
        "max(0, numerator/positive_weight_sum)",
        "quantity * (1+/-configured uncertainty)",
    ],
)
def test_bundle_seal_accepts_urls_and_mathematical_division(
    completed_campaign, tmp_path: Path, portable_text: str
) -> None:
    _, result = completed_campaign
    parameters = result.parameters.model_copy(
        update={
            "source_observations": {
                **result.parameters.source_observations,
                "portable_note": portable_text,
            }
        }
    )
    portable_result = result.model_copy(update={"parameters": parameters})
    paths = write_run_bundle(portable_result, tmp_path / "portable-text")
    assert paths.manifest.is_file()


@pytest.mark.parametrize(
    "unsafe_key",
    [
        r"C:\Users\developer\secret.json",
        r"\\server\share\secret.json",
        "/home/a/b",
        "safe/../secret",
    ],
)
def test_bundle_seal_rejects_machine_local_mapping_keys(
    completed_campaign, tmp_path: Path, unsafe_key: str
) -> None:
    _, result = completed_campaign
    parameters = result.parameters.model_copy(
        update={
            "source_observations": {
                **result.parameters.source_observations,
                unsafe_key: "innocent value",
            }
        }
    )
    poisoned_result = result.model_copy(update={"parameters": parameters})
    output = tmp_path / "unsafe-key"
    with pytest.raises(ValueError, match="non-portable"):
        write_run_bundle(poisoned_result, output)
    assert not output.exists()


def test_atomic_bundle_inventory_rejects_post_seal_tampering(completed_campaign, tmp_path) -> None:
    output, result = completed_campaign
    run_directory = output / result.manifest.run_id
    manifest = json.loads((run_directory / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["artifact_inventory_count"] > 0
    assert manifest["candidate_count"] == len(result.candidates)
    assert len(manifest["artifact_inventory_sha256"]) == 64
    RunBundleStore(output).load_bundle(result.manifest.run_id)

    copied_root = tmp_path / "sealed-runs"
    copied_root.mkdir()
    copied_run = copied_root / result.manifest.run_id
    shutil.copytree(run_directory, copied_run)
    portable = copied_run / "demo_bundle.json"
    portable.write_bytes(portable.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="byte size changed"):
        RunBundleStore(copied_root).load_bundle(result.manifest.run_id)


def test_frozen_bundle_candidate_is_reloaded_and_verified(completed_campaign) -> None:
    output, result = completed_campaign
    assert result.selected_candidate_id is not None
    detail = RunBundleStore(output).candidate(result.manifest.run_id, result.selected_candidate_id)
    expected_candidate = next(
        candidate
        for candidate in result.candidates
        if candidate.candidate_id == result.selected_candidate_id
    )
    assert detail["candidate_id"] == result.selected_candidate_id
    assert detail["design_hash"] == expected_candidate.design_hash
    assert detail["design"] == expected_candidate.design
    report_path = (
        output
        / result.manifest.run_id
        / "candidates"
        / result.selected_candidate_id.replace(":", "_")
        / "verification.json"
    )
    original_report_bytes = report_path.read_bytes()
    report = verify_bundle_candidate(output, result.manifest.run_id, result.selected_candidate_id)
    assert report.status.value == "pass"
    assert report_path.read_bytes() == original_report_bytes
    with pytest.raises(ValueError, match="unsafe"):
        verify_bundle_candidate(output, "../escape", result.selected_candidate_id)


def test_frozen_bundle_verifier_rejects_tampered_and_malformed_candidate(
    completed_campaign, tmp_path
) -> None:
    output, result = completed_campaign
    assert result.selected_candidate_id is not None
    copied_root = tmp_path / "runs"
    copied_root.mkdir()
    copied_run = copied_root / result.manifest.run_id
    shutil.copytree(output / result.manifest.run_id, copied_run)
    candidate_directory = copied_run / "candidates" / result.selected_candidate_id.replace(":", "_")
    candidate_path = candidate_directory / "candidate.json"
    payload = json.loads(candidate_path.read_text(encoding="utf-8"))
    energy = next(
        metric for metric in payload["metrics"] if metric["key"] == "annual_distribution_energy"
    )
    energy["value"]["value"] *= 1.25
    candidate_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="sealed artifact"):
        verify_bundle_candidate(copied_root, result.manifest.run_id, result.selected_candidate_id)

    candidate_path.write_text("{malformed", encoding="utf-8")
    with pytest.raises(ValueError, match="sealed artifact"):
        verify_bundle_candidate(copied_root, result.manifest.run_id, result.selected_candidate_id)


def test_frozen_bundle_verifier_requires_exact_inventory_coverage(
    completed_campaign, tmp_path
) -> None:
    output, result = completed_campaign
    assert result.selected_candidate_id is not None
    copied_root = tmp_path / "inventory-runs"
    copied_root.mkdir()
    copied_run = copied_root / result.manifest.run_id
    shutil.copytree(output / result.manifest.run_id, copied_run)
    inventory_path = copied_run / "artifact_inventory.json"
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    candidate_path = (
        "candidates/" + result.selected_candidate_id.replace(":", "_") + "/candidate.json"
    )
    inventory["artifacts"] = [
        row for row in inventory["artifacts"] if row["path"] != candidate_path
    ]
    inventory_path.write_text(
        json.dumps(inventory, sort_keys=True, separators=(",", ":")), encoding="utf-8"
    )
    manifest_path = copied_run / "run_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifact_inventory_count"] = len(inventory["artifacts"])
    manifest["artifact_inventory_sha256"] = hashlib.sha256(inventory_path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="exactly cover"):
        verify_bundle_candidate(copied_root, result.manifest.run_id, result.selected_candidate_id)


def test_live_challenge_contracts_are_bounded_and_change_real_domains() -> None:
    parameters = coupled_service_bay_parameters()
    locked, lock = _apply_live_challenge(parameters, "lock_original_shaft")
    assert locked == parameters.model_copy(
        update={
            "source_observations": {"live_challenge": lock.model_dump(mode="json")},
            "qualification_evidence": ("live_challenge:lock_original_shaft",),
        }
    )
    prohibited, equipment = _apply_live_challenge(parameters, "prohibit_equipment")
    assert equipment.prohibited_equipment_id
    assert len(prohibited.equipment_options) == len(parameters.equipment_options) - 1
    clearance, contract = _apply_live_challenge(parameters, "additional_clearance:0.2")
    assert clearance.maintenance_clearance.to("m").value == pytest.approx(0.3)
    assert contract.additional_clearance_m == pytest.approx(0.2)
    catalog, catalog_contract = _apply_live_challenge(parameters, "prohibit_catalog")
    assert catalog_contract.prohibited_catalog_id == "D700x500"
    assert len(catalog.catalogs.ducts) == len(parameters.catalogs.ducts) - 1
    with pytest.raises(ValueError, match="requires supported cost/carbon factors"):
        _apply_live_challenge(parameters, "carbon_direction")
    supported_parameters = parameters.model_copy(
        update={"factors": parameters.factors.model_copy(update={"supported": True})}
    )
    _, carbon = _apply_live_challenge(supported_parameters, "carbon_direction")
    assert carbon.selection_direction == "carbon"
    with pytest.raises(ValueError, match="bounded range"):
        _apply_live_challenge(parameters, "additional_clearance:2")


def test_smoke_profile_can_evaluate_repairs_without_truncating_500_proposals() -> None:
    profile = get_profile("smoke")
    assert profile.max_explicit_proposals >= 500
    assert profile.max_fidelity_1 >= 2 * profile.max_explicit_proposals


def test_presentation_mode_matches_actual_execution_path() -> None:
    challenge = LiveChallengeContract(
        name="lock_original_shaft",
        description="test challenge",
        locked_shaft_id="shaft_west",
    )
    assert _presentation_metadata(challenge, cache_reused=False) == ("live", None)
    assert _presentation_metadata(None, cache_reused=True) == ("cache_hit", 1.0)
    assert _presentation_metadata(None, cache_reused=False) == ("recorded", 1.0)


def test_completed_checkpoint_is_terminal_and_uses_opaque_identifier(
    completed_campaign,
) -> None:
    output, result = completed_campaign
    assert result.checkpoint_path is not None
    assert result.checkpoint_path == Path(result.checkpoint_path).name
    assert all("checkpoint_path" not in event.payload for event in result.events)
    with pytest.raises(ValueError, match="terminal/completed"):
        run_service_spine_campaign(
            output / "parameters.json",
            profile="ci",
            seed=19,
            output_root=output,
            resume=True,
        )


def test_running_checkpoint_resumes_after_simulated_interruption(
    completed_campaign, tmp_path
) -> None:
    _, completed = completed_campaign
    checkpoint_event_index = next(
        index for index, event in enumerate(completed.events) if event.type == "run_checkpointed"
    )
    checkpoint_events = list(completed.events[: checkpoint_event_index + 1])
    evaluated_ids = {
        event.candidate_id
        for event in checkpoint_events
        if event.type == "fidelity_evaluation_completed" and event.candidate_id is not None
    }
    checkpoint_candidates = []
    for candidate in completed.candidates:
        if candidate.candidate_id not in evaluated_ids:
            continue
        engineering_feasible = all(
            not constraint.critical or constraint.status != VerificationStatus.FAIL
            for constraint in candidate.constraints
        )
        status = (
            CandidateStatus.REPAIRED
            if engineering_feasible
            and any(record.repair_of is not None for record in candidate.transformations)
            else CandidateStatus.FEASIBLE
            if engineering_feasible
            else CandidateStatus.SCREENED_INFEASIBLE
        )
        checkpoint_candidates.append(
            candidate.model_copy(
                update={"status": status, "verification_status": VerificationStatus.UNKNOWN}
            )
        )
    output = tmp_path / "resumed"
    output.mkdir()
    parameter_path = output / "parameters.json"
    parameter_path.write_text(_small_parameters().model_dump_json(), encoding="utf-8")
    checkpoint_path = (
        output / "checkpoints" / f"{completed.manifest.configuration_hash.replace(':', '_')}.json"
    )
    checkpoint_path.parent.mkdir()
    _write_checkpoint(
        checkpoint_path,
        next_index=int(checkpoint_events[-1].payload["next_proposal_index"]),
        candidates=checkpoint_candidates,
        events=checkpoint_events,
        run_id=completed.manifest.run_id,
        run_context=RunContext(
            run_id=completed.manifest.run_id,
            created_at=completed.manifest.created_at,
            code_commit=completed.manifest.code_commit,
            dirty=completed.manifest.dirty,
        ),
        elapsed_wall_time_s=1.25,
        state="running",
    )
    resumed = run_service_spine_campaign(
        parameter_path,
        profile="ci",
        seed=19,
        output_root=output,
        resume=True,
    )
    assert resumed.manifest.cache_state == "hit"
    assert resumed.manifest.created_at == completed.manifest.created_at
    assert resumed.manifest.code_commit == completed.manifest.code_commit
    assert resumed.manifest.dirty == completed.manifest.dirty
    assert resumed.manifest.recorded_wall_time_s >= 1.25
    cache_hit = next(event for event in resumed.events if event.type == "cache_hit")
    assert cache_hit.payload == {"checkpoint_id": checkpoint_path.name}
    assert resumed.manifest.actual_counts["explicit_proposals"] >= 48
    assert resumed.bundle_path is not None


def test_noop_ablations_are_explicitly_unsupported() -> None:
    assert "restricted_sequential_proxy" in IMPLEMENTED_MECHANISMS
    for name in ("fixed_fidelity", "no_motif_cache", "no_shadow_price"):
        assert ABLATION_CAPABILITIES[name]["supported"] is False
        assert name not in IMPLEMENTED_MECHANISMS
    with pytest.raises(ValueError, match="unsupported ablation"):
        run_mechanism_ablations(_small_parameters(), mechanisms=("fixed_fidelity",), seeds=(1,))
    for name in (
        "batched_fidelity_0",
        "fidelity_2_analysis",
        "fidelity_3_validation",
        "continuous_refinement",
        "value_of_information_promotion",
        "asynchronous_parallel_outer_search",
        "repeated_motif_lifting_or_cache",
        "spatial_shadow_prices",
        "true_staged_sequential_baseline",
    ):
        assert SEARCH_CAPABILITIES[name]["supported"] is False


def test_ablation_summary_is_matched_deterministic_and_descriptive_only(
    completed_campaign, tmp_path
) -> None:
    _, result = completed_campaign
    output_path = tmp_path / "ablation_summary.json"
    restricted_result = result.model_copy(
        update={
            "manifest": result.manifest.model_copy(
                update={"mechanism": "restricted_sequential_proxy"}
            )
        }
    )
    inputs = {
        "coupled": [result],
        "restricted_sequential_proxy": [restricted_result],
    }
    summary = summarize_mechanism_ablations(
        inputs,
        profile="ci",
        seeds=(19,),
        output_path=output_path,
    )
    repeated = summarize_mechanism_ablations(inputs, profile="ci", seeds=(19,))
    assert summary == repeated
    assert json.loads(output_path.read_text(encoding="utf-8")) == summary.model_dump(mode="json")
    assert summary.bootstrap_samples == BOOTSTRAP_SAMPLES == 10_000
    assert summary.bootstrap_seed == BOOTSTRAP_SEED == 20_260_816
    assert summary.matched_basis["same_seed_set"] is True
    assert summary.matched_basis["same_parameters"] is True
    assert "cpu_time_s" in summary.missing_metrics
    assert summary.mechanism_capabilities["fixed_fidelity"]["supported"] is False
    by_mechanism = {item.mechanism: item for item in summary.mechanisms}
    restricted = by_mechanism["restricted_sequential_proxy"]
    assert restricted.causal_uplift_claim is None
    assert "cannot support a causal coupled-uplift claim" in restricted.interpretation
    for mechanism in summary.mechanisms:
        row = mechanism.runs[0]
        assert row.profile == "ci"
        assert row.seed == 19
        assert row.actual_counts == result.manifest.actual_counts
        assert row.pareto_candidates == len(result.pareto_candidate_ids)
        assert row.released_finalists == result.manifest.actual_counts["verified_finalists"]
        assert row.topology_diversity > 0
        assert row.source_qualification == result.parameters.optimization_qualification
        for interval in mechanism.bootstrap_95.values():
            assert interval.lower_95 == pytest.approx(interval.estimate)
            assert interval.upper_95 == pytest.approx(interval.estimate)


def test_ablation_runner_writes_summary_when_output_root_is_given(
    completed_campaign, tmp_path, monkeypatch
) -> None:
    _, result = completed_campaign

    def fake_campaign(*args, **kwargs):
        assert kwargs["profile"] == "ci"
        assert kwargs["seed"] == 19
        assert kwargs["mechanism"] == "coupled"
        return result

    monkeypatch.setattr(
        "concordia.optimization.ablations.run_service_spine_campaign", fake_campaign
    )
    output = tmp_path / "ablations"
    runs = run_mechanism_ablations(
        _small_parameters(),
        profile="ci",
        seeds=(19,),
        output_root=output,
        mechanisms=("coupled",),
    )
    assert list(runs) == ["coupled"]
    summary_path = output / "ablation_summary.json"
    assert summary_path.is_file()
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    assert payload["profile"] == "ci"
    assert payload["seeds"] == [19]


def test_hero_selection_rule_is_dimensionless_configured_and_parallel(
    completed_campaign,
) -> None:
    _, result = completed_campaign
    assert result.selected_candidate_id is not None
    selected = next(
        candidate
        for candidate in result.candidates
        if candidate.candidate_id == result.selected_candidate_id
    )
    energy = next(
        metric.value for metric in selected.metrics if metric.key == "annual_distribution_energy"
    )
    effect = CounterfactualEffect(
        effect_id="counterfactual:test",
        transformation_group="shaft_id",
        compared_candidate_id=selected.candidate_id,
        counterfactual_design_hash="sha256:counterfactual",
        counterfactual_evaluation_hash="sha256:evaluation",
        counterfactual_feasible=True,
        reproducible=True,
        affected_domains=("spatial", "structure", "ventilation"),
        metric_deltas={"annual_distribution_energy": q(-0.5 * energy.value, energy.unit)},
        benefit_values={"annual_distribution_energy": 0.5},
        tradeoffs=(),
        evidence_hash="sha256:evidence",
    )
    rule = HeroSelectionRule()
    unavailable = select_hero_discovery(selected, (effect,), rule=rule)
    assert unavailable.qualifies is False
    assert unavailable.counterfactual_effect_id is None
    chain = select_hero_discovery(
        selected,
        (effect,),
        rule=rule,
        candidate_geometry_artifact_hash="sha256:" + "a" * 64,
    )
    assert chain.qualifies is True
    assert chain.candidate_geometry_artifact_hash == "sha256:" + "a" * 64
    assert chain.rule_config == rule.model_dump(mode="json")
    assert chain.score_components["dimensionless_score"] == pytest.approx(chain.score)
    assert chain.score_components["interaction_strength"] == 0.0
    assert 0.0 <= chain.score <= 1.0
    components = chain.score_components
    expected_score = max(
        0.0,
        (
            rule.impact_weight * components["normalized_impact"]
            + rule.breadth_weight * components["cross_domain_breadth"]
            + rule.interaction_weight * components["interaction_strength"]
            + rule.evidence_weight * components["evidence_grade"]
            + rule.visual_weight * components["visual_comprehensibility"]
            - rule.uncertainty_penalty * components["normalized_uncertainty"]
        )
        / components["positive_weight_sum"],
    )
    assert chain.score == pytest.approx(expected_score)
    domain_ids = {str(node["id"]) for node in chain.nodes if str(node["id"]).startswith("domain_")}
    assert {
        str(edge["target"]) for edge in chain.edges if edge["source"] == "transformation"
    } == domain_ids
    assert {
        str(edge["source"]) for edge in chain.edges if edge["target"] == "integrated_metrics"
    } == domain_ids
    assert len(chain.edges) == 2 * len(domain_ids)


def test_hero_selection_rule_rejects_invalid_scoring_configuration() -> None:
    with pytest.raises(ValidationError, match="hero selection weights"):
        HeroSelectionRule(impact_weight=-1.0)
    with pytest.raises(ValidationError, match="interaction weight must be zero"):
        HeroSelectionRule(interaction_weight=0.1)


def test_hero_yaml_is_an_exact_mirror_of_runtime_authority() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    payload = yaml.safe_load(
        (repository_root / "configs" / "hero_selection.yaml").read_text(encoding="utf-8")
    )
    rule = HeroSelectionRule()
    assert payload["runtime_authority"] == "src/concordia/causal/attribution.py"
    assert str(payload["version"]) == rule.version
    assert payload["formula"] == rule.formula
    assert payload["benefit_normalization"] == rule.benefit_normalization
    assert payload["interaction_method"] == rule.interaction_method
    assert payload["qualification"]["minimum_modeled_domains"] == rule.minimum_domains
    assert payload["weights"] == {
        "normalized_impact": rule.impact_weight,
        "cross_domain_breadth": rule.breadth_weight,
        "interaction_strength": rule.interaction_weight,
        "evidence_grade": rule.evidence_weight,
        "visual_comprehensibility": rule.visual_weight,
        "uncertainty_penalty": rule.uncertainty_penalty,
    }
    assert payload["uncertainty_penalty_semantics"] == "subtracted"


def test_exhaustive_oracle_recovers_its_own_hypervolume() -> None:
    parameters = _small_parameters()
    parameters = parameters.model_copy(
        update={
            "lanes": parameters.lanes[:2],
            "catalogs": parameters.catalogs.model_copy(
                update={"structural": parameters.catalogs.structural[:1]}
            ),
        }
    )
    oracle = run_exhaustive_benchmark(parameters)
    assert oracle.enumerated_topologies > 1
    assert oracle.pareto_candidate_ids
    assert hypervolume_recovery(oracle.candidates, oracle) == pytest.approx(1.0)


@pytest.mark.slow
def test_full_benchmark_uses_separately_enumerated_exact_oracle() -> None:
    result = run_coupled_service_bay(profile="benchmark", seed=20260816, output_root=None)
    assert result.benchmark_validation is not None
    validation = result.benchmark_validation
    assert validation["oracle_enumerated_topologies"] == 704
    assert validation["oracle_feasible_candidates"] == 608
    assert validation["oracle_infeasible_candidates"] == 96
    assert validation["oracle_pareto_candidates"] == 39
    assert validation["oracle_normalized_hypervolume"] == pytest.approx(0.456298828125)
    assert (
        validation["search_explicit_proposals"]
        == result.manifest.actual_counts["explicit_proposals"]
    )
    assert (
        validation["search_fidelity_1_evaluations"]
        == result.manifest.actual_counts["fidelity_1_evaluations"]
    )
    assert validation["explicit_proposals_are_oracle_count"] is False
    assert validation["target_recovery"] == pytest.approx(0.95)
    assert validation["passed"] is True
