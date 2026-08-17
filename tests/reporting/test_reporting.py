from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from reportlab.platypus import Table

from concordia.evidence.bundle import _demo_bundle
from concordia.kernel.hashing import canonical_hash as identity_hash
from concordia.optimization.campaign import RunContext, run_coupled_service_bay
from concordia.reporting import (
    ReportDataError,
    ReportIntegrityError,
    ascii_text,
    generate_reports,
    render_html,
    validate_bundle,
)
from concordia.reporting.common import (
    alternative_section_labels,
    campaign_mechanism_label,
    canonical_hash,
    claim_display_statement,
    first_metric_keys,
    format_number,
    technical_evidence_sections,
    verification_failure_count,
)
from concordia.reporting.generator import _claim_ledger_claims
from concordia.reporting.pdf import (
    PDF_EVIDENCE_RECORD_LIMIT,
    PDF_TECHNICAL_SECTION_LINE_LIMIT,
    _binding_preview,
    _evidence_index_story,
    _page_footer_stamp,
    _pdf_evidence_selection,
    _styles,
    _technical_appendix_story,
)

FIXTURE = Path(__file__).parents[2] / "frontend" / "e2e" / "fixtures" / "recorded-run.json"


def load_fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


_PORTABLE_HASHED_SECTIONS = (
    "manifest",
    "source",
    "layers",
    "candidates",
    "events",
    "failures",
    "counterfactual_effects",
    "causal_chains",
    "evidence",
    "claims",
    "verification_reports",
    "adversarial_scenarios",
    "benchmark_validation",
    "reproduction",
)


def reseal_portable_projection(bundle: dict) -> None:
    bundle["causal_payload_hash"] = identity_hash(
        {
            "counterfactual_effects": bundle.get("counterfactual_effects"),
            "causal_chains": bundle.get("causal_chains"),
        },
        prefix="causal-payload",
    )
    bundle["portable_section_hashes"] = {
        section: identity_hash(bundle.get(section), prefix="portable-section")
        for section in _PORTABLE_HASHED_SECTIONS
    }


def test_pdf_footer_stamps_report_set_hash_not_canonical_input_hash() -> None:
    report_set_hash = "report-set-0123456789abcdef"
    assert _page_footer_stamp(7, report_set_hash) == ("PAGE 7 | REPORT SET SHA256 report-set-01234")
    assert "INPUT SHA256" not in _page_footer_stamp(7, report_set_hash)


def test_fresh_ci_demo_bundle_json_roundtrip_validates_without_report_generation() -> None:
    result = run_coupled_service_bay(
        profile="ci",
        seed=20260816,
        output_root=None,
        run_context=RunContext(
            run_id="run_reporting_fresh_roundtrip",
            created_at=datetime(2026, 8, 16, tzinfo=UTC),
            code_commit="test",
            dirty=False,
        ),
    )
    portable = json.loads(json.dumps(_demo_bundle(result)))

    validated = validate_bundle(portable)

    assert len(validated["candidates"]) == len(result.candidates)
    assert len(validated["events"]) == len(result.events)
    assert validated["claims"]


def coherent_failure_bundle() -> dict:
    bundle = load_fixture()
    failed, repaired = bundle["candidates"]
    failed["engineering_feasible"] = False
    failed["status"] = "screened_infeasible"
    failed["failure_reasons"] = ["route congestion"]
    failed["constraints"] = [
        {
            "key": "route_congestion",
            "status": "fail",
            "margin": {"value": -0.22, "unit": "1"},
            "message": "Stored congestion exceeded the bound.",
            "evaluator": "constraint-kernel",
            "evidence_id": "ev-cost-base",
            "critical": True,
        }
    ]
    evidence = next(item for item in bundle["evidence"] if item["evidence_id"] == "ev-cost-base")
    evidence["bindings"] = [
        {
            "candidate_id": failed["candidate_id"],
            "kind": "metric",
            "key": "modeled_cost",
            "unit": "EUR",
            "status": "unknown",
        },
        {
            "candidate_id": failed["candidate_id"],
            "kind": "constraint",
            "key": "route_congestion",
            "unit": "1",
            "status": "fail",
        },
    ]
    repaired["transformations"] = [
        {
            "transformation_id": "repair-1",
            "name": "route_reassignment",
            "repair_of": failed["candidate_id"],
        }
    ]
    bundle["manifest"]["actual_counts"].update(
        {
            "feasible_candidates": 1,
            "engineering_feasible_candidates": 1,
            "infeasible_candidates": 1,
            "engineering_infeasible_candidates": 1,
            "repaired_candidates": 1,
        }
    )
    bundle["failures"] = [
        {
            "candidate_id": failed["candidate_id"],
            "parent_id": None,
            "status": "screened_infeasible",
            "reasons": ["route congestion"],
            "transformation_ids": [],
            "evidence_ids": ["ev-cost-base"],
            "violations": [
                {
                    "key": "route_congestion",
                    "status": "fail",
                    "margin": {"value": -0.22, "unit": "1"},
                    "message": "Stored congestion exceeded the bound.",
                    "evaluator": "constraint-kernel",
                    "evidence_id": "ev-cost-base",
                }
            ],
            "repair_attempts": [
                {
                    "failed_parent_id": failed["candidate_id"],
                    "repaired_child_id": repaired["candidate_id"],
                    "repair_transformation_id": "repair-1",
                    "repair_operator": "route_reassignment",
                    "outcome": "engineering_feasible_child",
                    "remaining_failure_reasons": [],
                    "metric_deltas": {
                        "modeled_cost": {"value": -70000, "unit": "EUR"},
                        "embodied_carbon": {"value": -40000, "unit": "kgCO2e"},
                    },
                }
            ],
        }
    ]
    reseal_portable_projection(bundle)
    return bundle


def reseal_events(bundle: dict) -> None:
    for sequence, event in enumerate(bundle["events"]):
        event["sequence"] = sequence
        event["event_id"] = identity_hash(
            {
                "sequence": sequence,
                "type": event["type"],
                "timestamp": datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")),
                "candidate_id": event.get("candidate_id"),
                "payload": event["payload"],
            },
            prefix="event",
        )
    reseal_portable_projection(bundle)


def coherent_duplicate_failure_bundle() -> dict:
    bundle = coherent_failure_bundle()
    attempt = bundle["failures"][0]["repair_attempts"][0]
    attempt["outcome"] = "duplicate_existing_candidate"
    attempt["metric_deltas"] = {}
    bundle["candidates"][1]["transformations"] = []
    bundle["manifest"]["actual_counts"]["repaired_candidates"] = 0
    bundle["events"].insert(
        -1,
        {
            "sequence": 0,
            "type": "candidate_duplicate",
            "timestamp": "2026-08-16T12:19:30Z",
            "candidate_id": attempt["repaired_child_id"],
            "payload": {
                "repair_of": attempt["failed_parent_id"],
                "repair_operator": attempt["repair_operator"],
                "repair_transformation_id": attempt["repair_transformation_id"],
            },
        },
    )
    reseal_events(bundle)
    return bundle


def test_html_report_uses_stored_values_and_is_self_contained() -> None:
    bundle = validate_bundle(load_fixture())
    output = render_html(bundle, canonical_hash(bundle), "2026-08-16T12:30:00Z")
    assert "930,000 EUR" in output
    assert "Modeled scope installed cost: baseline" in output
    assert "comparison 930,000 EUR; absolute delta -70,000 EUR" in output
    assert "Modeled-scope installed cost changed in the UI fixture." not in output
    assert "Coupled multidisciplinary search evidence (mechanism: coupled)" in output
    assert "No qualifying verified cross-domain discovery was found in this run." in output
    assert "F1 engineering-feasible rows" in output
    assert ">2</strong>" in output
    assert "<style>" in output
    assert "http://" not in output
    assert "https://" not in output


def test_ablation_cover_uses_validated_stored_campaign_mechanism() -> None:
    bundle = load_fixture()
    bundle["manifest"]["mechanism"] = "structural_only"
    reseal_portable_projection(bundle)
    validated = validate_bundle(bundle)

    assert campaign_mechanism_label(validated["manifest"]) == (
        "Structural-only ablation evidence (mechanism: structural_only)"
    )
    rendered = render_html(validated, "input-hash", "2026-08-16T12:30:00Z")
    assert "Structural-only ablation evidence (mechanism: structural_only)" in rendered
    assert "coupled search evidence" not in rendered.lower()


def test_report_rejects_unknown_campaign_mechanism() -> None:
    bundle = load_fixture()
    bundle["manifest"]["mechanism"] = "presentation_only_unknown"
    reseal_portable_projection(bundle)
    with pytest.raises(ReportDataError, match="manifest.mechanism must be one of"):
        validate_bundle(bundle)


def test_report_validation_rejects_missing_metric_payload() -> None:
    bundle = load_fixture()
    bundle["candidates"][0]["metrics"] = {}
    with pytest.raises(ReportDataError, match="has no stored metrics"):
        validate_bundle(bundle)


def test_ascii_pdf_text_normalizes_all_dash_variants() -> None:
    value = ascii_text("before\u2011after \u2013 range \u2014 note \u2212 3")
    assert value == "before-after - range - note - 3"
    assert all(ord(character) < 128 for character in value)


def test_quantity_model_dump_is_rendered_as_a_stored_number() -> None:
    assert format_number({"value": -70000, "unit": "EUR"}) == "-70,000"


def test_evidence_bindings_cannot_contradict_metric_rows() -> None:
    bundle = load_fixture()
    bundle["evidence"][0]["unit"] = "kg"
    with pytest.raises(ReportDataError, match="unit contradicts the metric row"):
        validate_bundle(bundle)


def test_report_preserves_every_explicit_evidence_binding_without_inference() -> None:
    bundle = load_fixture()
    shared = bundle["evidence"][0]
    shared["bindings"] = [
        {
            "candidate_id": "candidate-baseline",
            "kind": "metric",
            "key": "modeled_cost",
            "unit": "EUR",
            "status": "unknown",
        },
        {
            "candidate_id": "candidate-verified",
            "kind": "calculation",
            "key": "cost_rollup",
            "unit": "not_applicable",
            "status": "pass",
        },
    ]
    reseal_portable_projection(bundle)
    rendered = render_html(validate_bundle(bundle), "input-hash", "2026-08-16T12:30:00Z")
    assert "metric / modeled_cost" in rendered
    assert "calculation / cost_rollup" in rendered
    assert "not_applicable" in rendered


def test_source_copy_is_fixture_specific_and_not_blanket_authorization() -> None:
    bundle = validate_bundle(load_fixture())
    rendered = render_html(bundle, canonical_hash(bundle), "2026-08-16T12:30:00Z")
    assert "Synthetic validation fixture" in rendered
    assert "not evidence of engineering authorization" in rendered
    assert "professionally authored" not in rendered
    assert "allowed to reorganize" not in rendered


def test_report_renders_structured_violation_and_repair_payloads() -> None:
    bundle = coherent_failure_bundle()
    validated = validate_bundle(bundle)
    rendered = render_html(validated, canonical_hash(validated), "2026-08-16T12:30:00Z")
    assert "route_congestion" in rendered
    assert "constraint-kernel" in rendered
    assert "route_reassignment" in rendered
    assert "engineering_feasible_child" in rendered
    assert "-70,000 EUR" in rendered


def test_proxy_axes_are_deprioritized_and_failure_count_is_unique() -> None:
    bundle = load_fixture()
    for candidate in bundle["candidates"]:
        candidate["metrics"]["modeled_cost"]["model_scope"] = "prototype unsupported search proxy"
    assert first_metric_keys(bundle) == ["embodied_carbon", "modeled_cost"]
    failed_id = bundle["candidates"][0]["candidate_id"]
    bundle["candidates"][0]["status"] = "verification_failed"
    bundle["events"].append(
        {"event_id": "failed", "type": "verification_failed", "candidate_id": failed_id}
    )
    assert verification_failure_count(bundle) == 1


def test_report_requires_sealed_identity_and_resolved_pass_claims() -> None:
    unsealed = load_fixture()
    unsealed["manifest"]["state"] = "running"
    with pytest.raises(ReportDataError, match="state must be completed"):
        validate_bundle(unsealed)
    broken_claim = load_fixture()
    broken_claim["claims"][0]["verification_status"] = "unknown"
    broken_claim["claims"][0]["artifacts"] = ["missing-artifact"]
    broken_claim["candidates"][0]["verification_status"] = "unknown"
    with pytest.raises(ReportDataError, match="artifact missing-artifact does not resolve"):
        validate_bundle(broken_claim)
    with pytest.raises(ReportDataError, match="baseline candidate must have pass verification"):
        validate_bundle(broken_claim)


def test_report_rejects_stripped_source_provenance_and_incomplete_bim4lca_license() -> None:
    stripped = load_fixture()
    del stripped["source"]["source_kind"]
    with pytest.raises(ReportDataError, match="source.source_kind is required"):
        validate_bundle(stripped)
    bim = load_fixture()
    bim["source"].update(
        {
            "source_kind": "bim4lca_source_parameterized_unqualified_proxy",
            "optimization_qualification": "unqualified",
            "license": {"spdx": "unknown"},
            "source_urls": {},
            "modifications": [],
        }
    )
    with pytest.raises(ReportDataError, match="BIM4LCA source.license.spdx"):
        validate_bundle(bim)


def test_report_validates_counterfactual_graph_identity_and_edges() -> None:
    duplicate = load_fixture()
    duplicate["counterfactual_effects"].append(dict(duplicate["counterfactual_effects"][0]))
    with pytest.raises(ReportDataError, match="duplicate counterfactual effect_id"):
        validate_bundle(duplicate)
    unresolved = load_fixture()
    unresolved["causal_chains"][0]["counterfactual_effect_id"] = "missing-effect"
    with pytest.raises(
        ReportDataError, match="counterfactual effect missing-effect does not resolve"
    ):
        validate_bundle(unresolved)
    broken_edge = load_fixture()
    effect_hash = broken_edge["counterfactual_effects"][0]["evidence_hash"]
    broken_edge["causal_chains"][0]["nodes"] = [
        {"id": "source", "label": "Source", "evidence_hash": effect_hash}
    ]
    broken_edge["causal_chains"][0]["edges"] = [
        {
            "source": "source",
            "target": "missing-node",
            "type": "deterministic_dependency",
            "evidence_hash": effect_hash,
        }
    ]
    with pytest.raises(ReportDataError, match="does not resolve to stored nodes"):
        validate_bundle(broken_edge)


def test_pass_claim_requires_metric_verifier_design_and_source_inputs() -> None:
    bundle = load_fixture()
    bundle["claims"][0]["artifacts"] = ["ev-cost-final", "verifier-hash-final"]
    bundle["claims"][0]["source_inputs"] = ["design-hash-final"]
    with pytest.raises(ReportDataError, match="baseline metric evidence_id"):
        validate_bundle(bundle)
    with pytest.raises(ReportDataError, match="baseline candidate verification artifact hash"):
        validate_bundle(bundle)
    with pytest.raises(ReportDataError, match="baseline candidate design_hash"):
        validate_bundle(bundle)
    with pytest.raises(ReportDataError, match="source.source_hash"):
        validate_bundle(bundle)


def test_report_requires_manifest_and_source_hash_parity() -> None:
    bundle = load_fixture()
    bundle["manifest"]["source_hash"] = "different-source-hash"
    with pytest.raises(ReportDataError, match="manifest.source_hash must equal source.source_hash"):
        validate_bundle(bundle)


def test_pass_claim_deltas_must_match_stored_candidate_metrics() -> None:
    bundle = load_fixture()
    bundle["claims"][0]["relative_value"] = {"value": -0.07, "unit": "1"}
    reseal_portable_projection(bundle)
    assert validate_bundle(bundle)["claims"][0]["absolute_value"] == -70000

    wrong_absolute = load_fixture()
    wrong_absolute["claims"][0]["relative_value"] = -0.07
    wrong_absolute["claims"][0]["absolute_value"] = -69999
    with pytest.raises(
        ReportDataError,
        match="absolute_value must equal the comparison metric minus the baseline metric",
    ):
        validate_bundle(wrong_absolute)

    wrong_relative = load_fixture()
    wrong_relative["claims"][0]["relative_value"] = -0.08
    with pytest.raises(
        ReportDataError,
        match="relative_value must equal the absolute delta divided by the baseline metric",
    ):
        validate_bundle(wrong_relative)


def test_pass_claim_relative_delta_uses_dimensionless_units_and_handles_zero_baseline() -> None:
    wrong_unit = load_fixture()
    wrong_unit["claims"][0]["relative_value"] = {"value": -0.07, "unit": "%"}
    with pytest.raises(ReportDataError, match="relative_value unit must be 1"):
        validate_bundle(wrong_unit)

    zero_baseline = load_fixture()
    zero_baseline["candidates"][0]["metrics"]["modeled_cost"]["value"] = 0
    zero_baseline["claims"][0]["absolute_value"] = 930000
    zero_baseline["claims"][0]["relative_value"] = None
    reseal_portable_projection(zero_baseline)
    validate_bundle(zero_baseline)

    zero_baseline["claims"][0]["relative_value"] = 0
    with pytest.raises(ReportDataError, match="must be absent when the baseline metric is zero"):
        validate_bundle(zero_baseline)


def test_candidate_verification_projection_requires_exactly_one_report() -> None:
    missing_hash = load_fixture()
    del missing_hash["candidates"][0]["verification_artifact_hash"]
    with pytest.raises(ReportDataError, match="must have a verification_artifact_hash"):
        validate_bundle(missing_hash)

    missing_report = load_fixture()
    missing_report["verification_reports"] = missing_report["verification_reports"][1:]
    with pytest.raises(ReportDataError, match="must have exactly one verification report"):
        validate_bundle(missing_report)

    duplicate_report = load_fixture()
    duplicate_report["verification_reports"].append(
        dict(duplicate_report["verification_reports"][0])
    )
    with pytest.raises(ReportDataError, match="must have exactly one verification report"):
        validate_bundle(duplicate_report)


def test_selected_verified_finalist_must_remain_a_pareto_member() -> None:
    outside_pareto = load_fixture()
    selected_id = outside_pareto["selected_candidate_id"]
    outside_pareto["pareto_candidate_ids"] = []
    outside_pareto["manifest"]["actual_counts"]["pareto_candidates"] = 0
    selected = next(
        candidate
        for candidate in outside_pareto["candidates"]
        if candidate["candidate_id"] == selected_id
    )
    selected["pareto_member"] = False
    with pytest.raises(
        ReportDataError, match="selected_candidate_id must belong to pareto_candidate_ids"
    ):
        validate_bundle(outside_pareto)
    with pytest.raises(ReportDataError, match="selected candidate must have pareto_member true"):
        validate_bundle(outside_pareto)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("artifact_hash", "contradictory-hash", "hash contradicts candidate"),
        ("status", "fail", "status contradicts candidate"),
    ],
)
def test_candidate_verification_report_must_agree_with_projection(
    field: str, value: str, message: str
) -> None:
    bundle = load_fixture()
    bundle["verification_reports"][1][field] = value
    with pytest.raises(ReportDataError, match=message):
        validate_bundle(bundle)


def test_selected_verified_finalist_must_have_pass_verification() -> None:
    bundle = load_fixture()
    bundle["candidates"][1]["verification_status"] = "fail"
    bundle["verification_reports"][1]["status"] = "fail"
    with pytest.raises(ReportDataError, match="selected verified finalist must have pass"):
        validate_bundle(bundle)


def test_selected_candidate_is_distinct_verified_finalist() -> None:
    baseline_selected = load_fixture()
    baseline_selected["selected_candidate_id"] = baseline_selected["baseline_candidate_id"]
    with pytest.raises(ReportDataError, match="must differ from baseline_candidate_id"):
        validate_bundle(baseline_selected)

    wrong_status = load_fixture()
    wrong_status["candidates"][1]["status"] = "feasible"
    with pytest.raises(ReportDataError, match="selected candidate must have status"):
        validate_bundle(wrong_status)

    eligible_unselected = load_fixture()
    eligible_unselected["selected_candidate_id"] = None
    with pytest.raises(ReportDataError, match="required when an eligible verified finalist"):
        validate_bundle(eligible_unselected)


def test_unqualified_run_without_eligible_finalist_may_store_null_selection() -> None:
    bundle = load_fixture()
    bundle["source"]["optimization_qualification"] = "unqualified"
    bundle["selected_candidate_id"] = None
    bundle["candidates"][1]["status"] = "verification_failed"
    bundle["candidates"][1]["verification_status"] = "fail"
    bundle["verification_reports"][1]["status"] = "fail"
    bundle["claims"] = []
    bundle["manifest"]["actual_counts"].update(
        {
            "release_pass_candidates": 1,
            "release_fail_candidates": 1,
            "verified_finalists": 0,
        }
    )
    reseal_portable_projection(bundle)
    validated = validate_bundle(bundle)
    assert validated["selected_candidate_id"] is None
    assert alternative_section_labels(validated) == (
        "Pareto universe; no selected finalist",
        "Baseline values; no selected comparison",
        "No selected comparison",
    )
    rendered = render_html(validated, "input-hash", "2026-08-16T12:30:00Z")
    assert "Pareto universe; no selected finalist" in rendered
    assert "Baseline values; no selected comparison" in rendered
    assert "<th>No selected comparison</th>" in rendered
    assert "Pareto universe and selected alternative" not in rendered


@pytest.mark.parametrize("invalid_count", [-1, 1.5, True])
def test_manifest_actual_counts_must_be_nonnegative_integers(
    invalid_count: object,
) -> None:
    bundle = load_fixture()
    bundle["manifest"]["actual_counts"]["explicit_proposals"] = invalid_count
    with pytest.raises(ReportDataError, match="explicit_proposals must be a nonnegative integer"):
        validate_bundle(bundle)


def test_manifest_counts_reconcile_candidate_booleans_and_events() -> None:
    missing_projection = load_fixture()
    del missing_projection["candidates"][0]["engineering_feasible"]
    with pytest.raises(ReportDataError, match="engineering_feasible must be boolean"):
        validate_bundle(missing_projection)

    candidate_mismatch = load_fixture()
    candidate_mismatch["candidates"][0]["engineering_feasible"] = False
    with pytest.raises(ReportDataError, match="engineering_feasible_candidates must equal"):
        validate_bundle(candidate_mismatch)

    event_mismatch = load_fixture()
    event_mismatch["events"].append(
        {"event_id": "extra-proposal", "type": "candidate_proposed", "payload": {}}
    )
    with pytest.raises(ReportDataError, match="explicit_proposals must equal"):
        validate_bundle(event_mismatch)


def test_manifest_counts_reconcile_verification_and_candidate_rows() -> None:
    verification_mismatch = load_fixture()
    verification_mismatch["manifest"]["actual_counts"]["release_pass_candidates"] -= 1
    with pytest.raises(ReportDataError, match="release_pass_candidates must equal"):
        validate_bundle(verification_mismatch)

    finalist_mismatch = load_fixture()
    finalist_mismatch["manifest"]["actual_counts"]["verified_finalists"] = 0
    with pytest.raises(ReportDataError, match="verified_finalists must equal"):
        validate_bundle(finalist_mismatch)

    repaired_mismatch = load_fixture()
    repaired_mismatch["candidates"][1]["transformations"].append(
        {"transformation_id": "repair-1", "repair_of": "candidate-baseline"}
    )
    with pytest.raises(ReportDataError, match="repaired_candidates must equal"):
        validate_bundle(repaired_mismatch)


def test_pareto_count_uses_unique_resolved_top_level_candidate_ids() -> None:
    duplicate = load_fixture()
    duplicate["pareto_candidate_ids"].append(duplicate["pareto_candidate_ids"][0])
    with pytest.raises(ReportDataError, match="duplicate pareto_candidate_id"):
        validate_bundle(duplicate)

    unresolved = load_fixture()
    unresolved["pareto_candidate_ids"] = ["missing-candidate"]
    with pytest.raises(ReportDataError, match="candidate missing-candidate does not resolve"):
        validate_bundle(unresolved)


def test_nonbaseline_pass_projection_must_be_a_verified_finalist() -> None:
    bundle = load_fixture()
    bundle["candidates"][1]["status"] = "feasible"
    with pytest.raises(
        ReportDataError, match="with pass verification must have status verified_finalist"
    ):
        validate_bundle(bundle)


def test_metric_units_are_consistent_across_all_candidate_rows() -> None:
    bundle = load_fixture()
    bundle["candidates"][1]["metrics"]["embodied_carbon"]["unit"] = "tCO2e"
    with pytest.raises(ReportDataError, match="inconsistent units across candidate rows"):
        validate_bundle(bundle)


def test_pareto_membership_projection_matches_top_level_ids() -> None:
    bundle = load_fixture()
    bundle["candidates"][1]["pareto_member"] = False
    with pytest.raises(ReportDataError, match="pareto_member contradicts"):
        validate_bundle(bundle)


@pytest.mark.parametrize(
    "unsafe_value",
    [
        "C:/private/input.ifc",
        "C:\\private\\input.ifc",
        "\\\\server\\share\\input.ifc",
        "/private/input.ifc",
        "file:///private/input.ifc",
        "safe/../private/input.ifc",
        "Imported from C:/private/input.ifc before sealing",
        "Evidence lives at /private/input.ifc in the source system",
        "Copied from \\\\server\\share\\input.ifc",
    ],
)
def test_portable_bundle_rejects_unsafe_paths_recursively(unsafe_value: str) -> None:
    bundle = load_fixture()
    bundle["source"]["observations"] = {"nested": [{"path": unsafe_value}]}
    with pytest.raises(ReportDataError, match="non-portable or unsafe path string"):
        validate_bundle(bundle)


@pytest.mark.parametrize(
    "unsafe_key",
    [
        "C:/private/input.ifc",
        "C:\\private\\input.ifc",
        "\\\\server\\share\\input.ifc",
        "/private/input.ifc",
        "file:///private/input.ifc",
        "safe/../private/input.ifc",
    ],
)
def test_portable_bundle_rejects_unsafe_mapping_keys(unsafe_key: str) -> None:
    bundle = load_fixture()
    bundle["source"]["observations"] = {unsafe_key: "value"}
    with pytest.raises(ReportDataError, match=r"observations\.<key>.*unsafe path"):
        validate_bundle(bundle)


def test_portable_bundle_allows_https_source_urls() -> None:
    bundle = load_fixture()
    bundle["source"]["source_urls"] = {"source": "https://example.test/a/../b"}
    reseal_portable_projection(bundle)
    validate_bundle(bundle)


@pytest.mark.parametrize(
    "safe_formula",
    [")/positive_weight_sum", "1+/-configured", "impact/benefit"],
)
def test_portable_guard_does_not_treat_formula_slashes_as_paths(safe_formula: str) -> None:
    bundle = load_fixture()
    bundle["evidence"][0]["formula"] = safe_formula
    reseal_portable_projection(bundle)
    validate_bundle(bundle)


@pytest.mark.parametrize(
    "unsafe_value",
    [
        "https://example.test/source,C:\\private\\input.ifc",
        "https://example.test/source;/home/user/input.ifc",
        "https://example.test/source,\\\\server\\share\\input.ifc",
    ],
)
def test_portable_guard_checks_local_tokens_adjacent_to_https_urls(
    unsafe_value: str,
) -> None:
    bundle = load_fixture()
    bundle["source"]["observations"] = {"value": unsafe_value}
    with pytest.raises(ReportDataError, match="non-portable or unsafe path string"):
        validate_bundle(bundle)


def test_event_ledger_rejects_identity_lifecycle_and_type_tampering() -> None:
    payload_tamper = load_fixture()
    payload_tamper["events"][1]["payload"]["edited"] = True
    with pytest.raises(ReportDataError, match="event_id does not match canonical content"):
        validate_bundle(payload_tamper)

    lifecycle_tamper = load_fixture()
    lifecycle_tamper["events"][0]["type"] = "cache_miss"
    with pytest.raises(ReportDataError, match="must begin with exactly one run_initialized"):
        validate_bundle(lifecycle_tamper)

    arbitrary_type = load_fixture()
    arbitrary_type["events"][1]["type"] = "made_up_event"
    with pytest.raises(ReportDataError, match="made_up_event is unsupported"):
        validate_bundle(arbitrary_type)


def test_event_ledger_requires_contiguous_ordered_candidate_events() -> None:
    bad_sequence = load_fixture()
    bad_sequence["events"][1]["sequence"] = 4
    with pytest.raises(ReportDataError, match="unique, contiguous, and stored in order"):
        validate_bundle(bad_sequence)

    bad_timestamp = load_fixture()
    bad_timestamp["events"][2]["timestamp"] = "2025-01-01T00:00:00Z"
    with pytest.raises(ReportDataError, match="timestamps must be ordered"):
        validate_bundle(bad_timestamp)

    naive_timestamp = load_fixture()
    naive_timestamp["events"][1]["timestamp"] = "2026-08-16T12:10:00"
    with pytest.raises(ReportDataError, match="timestamp must include a timezone"):
        validate_bundle(naive_timestamp)

    missing_candidate = load_fixture()
    del missing_candidate["events"][3]["candidate_id"]
    with pytest.raises(ReportDataError, match="candidate_id is required for verification_passed"):
        validate_bundle(missing_candidate)


def test_structured_failure_graph_and_metric_deltas_are_validated() -> None:
    bundle = coherent_failure_bundle()
    validate_bundle(bundle)

    broken_evidence = coherent_failure_bundle()
    broken_evidence["failures"][0]["violations"][0]["evidence_id"] = "missing"
    with pytest.raises(ReportDataError, match="violation.*evidence does not resolve"):
        validate_bundle(broken_evidence)

    broken_delta = coherent_failure_bundle()
    broken_delta["failures"][0]["repair_attempts"][0]["metric_deltas"]["modeled_cost"]["value"] = -1
    with pytest.raises(ReportDataError, match="metric_deltas.modeled_cost is incoherent"):
        validate_bundle(broken_delta)

    broken_child = coherent_failure_bundle()
    broken_child["failures"][0]["repair_attempts"][0]["repaired_child_id"] = "missing"
    with pytest.raises(ReportDataError, match="repaired_child_id does not resolve"):
        validate_bundle(broken_child)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("key", "fabricated_key"),
        ("message", "Fabricated message."),
        ("evaluator", "fabricated-evaluator"),
    ],
)
def test_failure_violations_exactly_match_candidate_constraints(field: str, value: str) -> None:
    bundle = coherent_failure_bundle()
    bundle["failures"][0]["violations"][0][field] = value
    with pytest.raises(ReportDataError, match="violations must exactly match"):
        validate_bundle(bundle)


@pytest.mark.parametrize(("field", "value"), [("value", -0.21), ("unit", "m")])
def test_failure_violation_margin_exactly_matches_candidate_constraint(
    field: str, value: object
) -> None:
    bundle = coherent_failure_bundle()
    bundle["failures"][0]["violations"][0]["margin"][field] = value
    with pytest.raises(ReportDataError, match="violations must exactly match"):
        validate_bundle(bundle)


def test_failure_reasons_and_violation_membership_are_canonical() -> None:
    wrong_reason = coherent_failure_bundle()
    wrong_reason["failures"][0]["reasons"] = ["fabricated reason"]
    with pytest.raises(ReportDataError, match="reasons must exactly match"):
        validate_bundle(wrong_reason)

    missing = coherent_failure_bundle()
    missing["failures"][0]["violations"] = []
    with pytest.raises(ReportDataError, match="violations must be a non-empty array"):
        validate_bundle(missing)

    extraneous = coherent_failure_bundle()
    extraneous["failures"][0]["violations"] *= 2
    with pytest.raises(ReportDataError, match="violations must exactly match"):
        validate_bundle(extraneous)


def test_failure_evidence_must_bind_explicitly_to_failed_candidate() -> None:
    failure_level = coherent_failure_bundle()
    failure_level["failures"][0]["evidence_ids"].append("ev-cost-final")
    with pytest.raises(
        ReportDataError,
        match="evidence ev-cost-final has no explicit binding to the failed candidate",
    ):
        validate_bundle(failure_level)

    violation_level = coherent_failure_bundle()
    violation_level["failures"][0]["evidence_ids"].append("ev-cost-final")
    violation_level["failures"][0]["violations"][0]["evidence_id"] = "ev-cost-final"
    with pytest.raises(
        ReportDataError,
        match=r"violations\[0\] evidence has no explicit binding to the failed candidate",
    ):
        validate_bundle(violation_level)


def test_repair_operator_matches_repaired_child_transformation_name() -> None:
    bundle = coherent_failure_bundle()
    bundle["failures"][0]["repair_attempts"][0]["repair_operator"] = "wrong_operator"
    with pytest.raises(
        ReportDataError,
        match="repair_operator must equal the repaired child transformation name",
    ):
        validate_bundle(bundle)


def test_duplicate_repair_requires_a_matching_candidate_duplicate_event() -> None:
    bundle = coherent_duplicate_failure_bundle()
    validate_bundle(bundle)

    bundle["events"] = [
        event for event in bundle["events"] if event["type"] != "candidate_duplicate"
    ]
    reseal_events(bundle)
    with pytest.raises(
        ReportDataError,
        match="must have a matching candidate_duplicate event",
    ):
        validate_bundle(bundle)


@pytest.mark.parametrize(
    ("location", "field", "value"),
    [
        ("event", "candidate_id", "candidate-baseline"),
        ("payload", "repair_of", "candidate-verified"),
        ("payload", "repair_transformation_id", "other-repair"),
        ("payload", "repair_operator", "other_operator"),
    ],
)
def test_duplicate_repair_rejects_incoherent_event_identity_or_payload(
    location: str, field: str, value: str
) -> None:
    bundle = coherent_duplicate_failure_bundle()
    event = next(event for event in bundle["events"] if event["type"] == "candidate_duplicate")
    target = event if location == "event" else event["payload"]
    target[field] = value
    reseal_events(bundle)

    with pytest.raises(
        ReportDataError,
        match="must have a matching candidate_duplicate event",
    ):
        validate_bundle(bundle)


def test_claim_ledger_statement_is_canonical_and_not_raw_claim_copy() -> None:
    bundle = validate_bundle(load_fixture())
    bundle["claims"][0]["statement"] = "FABRICATED NON-AUTHORITATIVE CLAIM"

    ledger_claims = _claim_ledger_claims(bundle)

    assert ledger_claims[0]["statement"] == claim_display_statement(bundle, bundle["claims"][0])
    assert "FABRICATED NON-AUTHORITATIVE CLAIM" not in json.dumps(ledger_claims)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("model_scope", "forged scope", "must equal the comparison metric model_scope"),
        ("fidelity", "F0", "must equal the comparison metric fidelity"),
        ("uncertainty", None, "must equal the comparison metric uncertainty"),
        ("evaluator", "forged-evaluator", "bound evidence evaluator"),
    ],
)
def test_claim_contract_matches_comparison_metric_and_bound_evidence(
    field: str, value: object, message: str
) -> None:
    bundle = load_fixture()
    bundle["claims"][0][field] = value
    with pytest.raises(ReportDataError, match=message):
        validate_bundle(bundle)


def test_claim_scope_requires_a_compatible_baseline_and_display_uses_metric_scope() -> None:
    incompatible = load_fixture()
    incompatible["candidates"][0]["metrics"]["modeled_cost"]["model_scope"] = "other scope"
    with pytest.raises(ReportDataError, match="model_scope values are incompatible"):
        validate_bundle(incompatible)

    bundle = load_fixture()
    bundle["claims"][0]["model_scope"] = "forged scope"
    statement = claim_display_statement(bundle, bundle["claims"][0])
    assert "UI test fixture" in statement
    assert "forged scope" not in statement


def test_report_claim_copy_is_derived_from_validated_metric_rows() -> None:
    bundle = validate_bundle(load_fixture())
    bundle["claims"][0]["statement"] = "FABRICATED AUTHORITATIVE CLAIM"
    rendered = render_html(bundle, canonical_hash(bundle), "2026-08-16T12:30:00Z")
    assert "FABRICATED AUTHORITATIVE CLAIM" not in rendered
    assert "absolute delta -70,000 EUR; relative delta -0.07" in rendered


def test_technical_appendix_covers_stored_evidence_and_explicit_absence() -> None:
    bundle = load_fixture()
    bundle["manifest"].update(
        {
            "profile": "ci",
            "fidelity_budget": {"fidelity_1": 2},
            "selection_rule": {"method": "pbi_reference_direction_v1"},
            "search_capabilities": {
                "fidelity_3_validation": {
                    "supported": False,
                    "description": "No external F3 validation.",
                }
            },
        }
    )
    bundle["source"]["observations"] = {
        "architectural_intent_status": "locked",
        "semantic_reconstruction": {"status": "stored"},
    }
    bundle["verification_reports"][1].update(
        {
            "verification_class": "isolated_duplicate_recomputation",
            "verifier_version": "1.2.0",
            "obligations": [
                {
                    "key": "airflow_conservation",
                    "status": "pass",
                    "message": "residual stored",
                },
                {
                    "key": "metric_reconciliation:modeled_cost",
                    "status": "pass",
                    "message": "difference stored",
                },
            ],
            "relative_differences": {"modeled_cost": 0.0},
            "limitations": ["Same-fidelity numerical check."],
        }
    )
    bundle["adversarial_scenarios"] = {
        "candidate-verified": {"scenario_count": 4, "feasible_fraction": 1.0}
    }
    bundle["benchmark_validation"] = {"passed": True, "hypervolume_recovery": 0.97}
    bundle["reproduction"] = {"verify_selected": "uv run concordia verify --run fixture"}

    sections = dict(technical_evidence_sections(bundle))
    assert "semantic_reconstruction" in " ".join(
        sections["Source manifest, import, provenance, and semantic reconstruction"]
    )
    assert "airflow_conservation" in " ".join(sections["Verification obligations and residuals"])
    assert (
        "Ablation results: Unavailable - not stored in this run."
        in sections["Benchmark and ablation evidence"]
    )

    rendered = render_html(bundle, "input-hash", "2026-08-16T12:30:00Z")
    for heading in sections:
        assert heading in rendered
    assert "pbi_reference_direction_v1" in rendered
    assert "hypervolume_recovery" in rendered
    assert "uv run concordia verify --run fixture" in rendered

    pdf_story = _technical_appendix_story(bundle, _styles())
    pdf_text = " ".join(
        flowable.getPlainText() for flowable in pdf_story if hasattr(flowable, "getPlainText")
    )
    assert "Verification obligations and residuals" in pdf_text
    assert "airflow_conservation" in pdf_text
    assert "Ablation results: Unavailable - not stored in this run." in pdf_text


def test_large_evidence_pdf_projection_is_deterministic_prioritized_and_bounded() -> None:
    evidence = []
    for index in range(1_700):
        bindings = [
            {
                "candidate_id": f"candidate:{index:064x}",
                "kind": "metric" if index % 2 else "constraint",
                "key": f"stored_key_{index % 11}",
                "unit": "1",
                "status": "pass",
            }
        ]
        if index == 0:
            bindings = [
                {
                    "candidate_id": f"candidate:{binding_index:064x}",
                    "kind": "metric",
                    "key": "large_binding_set",
                    "unit": "1",
                    "status": "pass",
                }
                for binding_index in range(100)
            ]
        if index == 1_695:
            bindings[0]["candidate_id"] = "candidate:verified"
        if index == 1_693:
            bindings[0]["candidate_id"] = "candidate:causal"
        evidence.append(
            {
                "evidence_id": f"evidence:{index:064x}",
                "artifact_hash": f"evidence-artifact:{index:064x}",
                "evaluator": f"evaluator-{index % 7}",
                "solver_version": "1.0",
                "fidelity": f"fidelity_{index % 2}",
                "bindings": bindings,
            }
        )

    def evidence_id(index: int) -> str:
        return evidence[index]["evidence_id"]

    def artifact_hash(index: int) -> str:
        return evidence[index]["artifact_hash"]

    bundle = {
        "manifest": {"run_id": "large-evidence-run", "code_commit": "fixture"},
        "evidence": evidence,
        "claims": [{"artifacts": [evidence_id(0), evidence_id(1_699)]}],
        "verification_reports": [
            {
                "candidate_id": "candidate:verified",
                "obligations": [{"evidence_id": evidence_id(1_698)}],
            }
        ],
        "failures": [{"evidence_ids": [evidence_id(1_697)]}],
        "counterfactual_effects": [
            {
                "compared_candidate_id": "candidate:causal",
                "evidence_hash": artifact_hash(1_696),
            }
        ],
        "causal_chains": [{"nodes": [{"evidence_hash": evidence_id(1_694)}]}],
    }
    selection = _pdf_evidence_selection(bundle)
    reversed_selection = _pdf_evidence_selection({**bundle, "evidence": list(reversed(evidence))})
    selected_ids = [item["evidence_id"] for item in selection.records]

    assert selection.total_count == 1_700
    assert len(selection.records) == PDF_EVIDENCE_RECORD_LIMIT == 72
    assert selection.omitted_count == 1_628
    assert selected_ids == [item["evidence_id"] for item in reversed_selection.records]
    assert {
        evidence_id(0),
        evidence_id(1_693),
        evidence_id(1_694),
        evidence_id(1_695),
        evidence_id(1_696),
        evidence_id(1_697),
        evidence_id(1_698),
        evidence_id(1_699),
    }.issubset(selected_ids)
    assert "+98 bindings in demo_bundle.json" in _binding_preview(evidence[0])

    styles = _styles()
    index_story = _evidence_index_story(
        bundle,
        styles,
        "canonical-input-hash",
        "2026-08-16T12:30:00Z",
        "report-set-hash",
        "renderer-config-hash",
        selection,
    )
    index_tables = [flowable for flowable in index_story if isinstance(flowable, Table)]
    assert len(index_story) == 10
    assert len(index_tables) == 1
    assert len(index_tables[0]._cellvalues) == PDF_EVIDENCE_RECORD_LIMIT + 1
    index_text = " ".join(
        flowable.getPlainText() for flowable in index_story if hasattr(flowable, "getPlainText")
    )
    assert "72 of 1700 complete records" in index_text
    assert "1628 are omitted" in index_text
    assert "sealed portable demo_bundle.json" in index_text

    appendix_story = _technical_appendix_story(bundle, styles, selection)
    section_count = len(technical_evidence_sections({**bundle, "evidence": []}))
    assert len(appendix_story) <= section_count * (PDF_TECHNICAL_SECTION_LINE_LIMIT + 3)


def test_report_set_is_hash_validated_and_refuses_tampered_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_pdf(*args: object, **kwargs: object) -> None:
        output_path = args[1]
        assert isinstance(output_path, Path)
        output_path.write_bytes(b"mocked renderer output")

    monkeypatch.setattr("concordia.reporting.generator.render_pdf", fake_pdf)
    output_dir = tmp_path / "reports"
    first = generate_reports(load_fixture(), output_dir)
    manifest = json.loads(first.manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "concordia-lite.report-set.v1"
    assert manifest["report_set_sha256"] == first.report_hash
    assert set(manifest["artifacts"]) == {"html", "pdf", "claim_ledger"}
    assert all(item["size_bytes"] > 0 for item in manifest["artifacts"].values())
    reused = generate_reports(load_fixture(), output_dir)
    assert reused.report_hash == first.report_hash
    assert reused.html_path == first.html_path
    assert first.reused is False
    assert reused.reused is True

    extra = output_dir / "unindexed.txt"
    extra.write_text("not in report_artifacts.json", encoding="utf-8")
    with pytest.raises(ReportIntegrityError, match="unindexed extra entries"):
        generate_reports(load_fixture(), output_dir)
    extra.unlink()

    first.html_path.write_text("tampered", encoding="utf-8")
    with pytest.raises(ReportIntegrityError, match="(size|hash) does not match"):
        generate_reports(load_fixture(), output_dir)
