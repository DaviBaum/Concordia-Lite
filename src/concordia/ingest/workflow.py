"""Public orchestration entrypoints for source acquisition consumers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from concordia.ingest.acquisition import portable_path, sha256_file, write_json_atomic
from concordia.ingest.baseline_freeze import (
    build_normalized_baseline,
    content_hash,
    write_frozen_baseline,
)
from concordia.ingest.contracts import (
    BIM4LCA_COPYRIGHT,
    BIM4LCA_LICENSE,
    BIM4LCA_LICENSE_URL,
    BIM4LCA_PUBLISHER,
    BIM4LCA_TITLE,
)
from concordia.ingest.geometry_extraction import (
    GeometryUnavailable,
    export_federation_glb,
    validate_glb_header,
)
from concordia.ingest.source_audit import (
    audit_sources,
    discover_hero_sources,
    refresh_audit_hash,
    write_audit_outputs,
)
from concordia.kernel.hashing import canonical_hash
from concordia.representation.service_bay import (
    ServiceBayParameters,
    coupled_service_bay_parameters,
)


def _baseline_geometry_observation(output_dir: Path) -> dict[str, Any]:
    geometry_path = output_dir / "baseline_geometry.glb"
    sidecar_path = output_dir / "baseline_geometry.semantic.json"
    if not geometry_path.exists() or not sidecar_path.exists():
        return {
            "capability": "not_modeled",
            "coverage_note": "No baseline visualization geometry artifact is present.",
        }
    if not validate_glb_header(geometry_path):
        raise ValueError(f"baseline geometry has an invalid GLB header: {geometry_path}")
    geometry_sha256 = sha256_file(geometry_path)
    sidecar_sha256 = sha256_file(sidecar_path)
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    if sidecar.get("geometry_sha256") != geometry_sha256:
        raise ValueError("baseline geometry sidecar does not identify the current GLB")
    return {
        "capability": "visualized_only",
        "geometry": {
            "path": portable_path(geometry_path),
            "byte_size": geometry_path.stat().st_size,
            "sha256": geometry_sha256,
            "glb_header_valid": True,
        },
        "semantic_sidecar": {
            "path": portable_path(sidecar_path),
            "byte_size": sidecar_path.stat().st_size,
            "sha256": sidecar_sha256,
        },
        "triangle_count": sum(int(layer["triangles"]) for layer in sidecar["layers"]),
        "layers": [
            {
                "discipline": layer["discipline"],
                "candidate_products": layer["candidate_products"],
                "scheduled_products": layer["scheduled_products"],
                "attempted_products": layer["attempted_products"],
                "successful_products": layer["successful_products"],
                "skipped_products": layer["skipped_products"],
                "scheduled_without_result": layer["scheduled_without_result"],
                "unscheduled_products": layer["unscheduled_products"],
                "triangles": layer["triangles"],
                "triangle_budget": layer["triangle_budget"],
                "product_budget": layer["product_budget"],
                "truncated": layer["truncated"],
                "stop_reason": layer["stop_reason"],
            }
            for layer in sidecar["layers"]
        ],
        "coverage_note": sidecar["coverage_note"],
        "qualification_note": (
            "Budgeted/truncated GLB coverage supports visualization and source correspondence "
            "only; it is not engineering-analysis geometry coverage."
        ),
    }


def _service_spine_parameter_payload(
    state: dict[str, Any],
    *,
    evidence_path: Path,
    evidence_sha256: str,
    baseline_geometry: dict[str, Any],
) -> dict[str, Any]:
    """Build a directly loadable, fail-closed analytical proxy parameter set."""

    template = coupled_service_bay_parameters()
    source_federation = state["source_federation"]
    source_observations = state["service_spine_source_parameters"]
    architectural_intent = state["architectural_intent_seed"]
    composite_source_hash = "sha256:" + content_hash(
        [
            {
                "discipline": item["discipline"],
                "filename": item["filename"],
                "sha256": item["sha256"],
            }
            for item in source_federation
        ]
    )
    system_summary: dict[str, Any] = {}
    qualification_evidence = [
        f"architectural_intent:{architectural_intent['status']}",
        f"service_spine_eligibility:{source_observations['eligibility_status']}",
    ]
    for system, record in sorted(source_observations["systems"].items()):
        summary = {
            "qualification": record["qualification"],
            "source_placement_count": record["source_placement_count"],
            "retained_sample_count": record["retained_sample_count"],
            "observed_route_elevation_band_count": len(record["observed_route_elevation_bands"]),
            "observed_vertical_stack_candidate_count": len(
                record["observed_vertical_stack_candidates"]
            ),
            "source_hashes": record["source_hashes"],
        }
        system_summary[system] = summary
        qualification_evidence.append(
            f"{system}:{record['qualification']};placements={record['source_placement_count']}"
        )
    payload = template.model_dump(mode="python")
    payload.update(
        {
            "source_kind": "bim4lca_source_parameterized_unqualified_proxy",
            "source_hash": composite_source_hash,
            "building_name": BIM4LCA_TITLE,
            "attribution": (
                f"{BIM4LCA_TITLE}; {BIM4LCA_COPYRIGHT}; publisher {BIM4LCA_PUBLISHER}; "
                f"licensed {BIM4LCA_LICENSE} ({BIM4LCA_LICENSE_URL})."
            ),
            "source_status": (
                "professionally authored multidisciplinary research design; service-spine "
                "optimization eligibility is unqualified pending architectural-intent review"
            ),
            "limitations": tuple(state["source_limitations"])
            + (
                "Observed route bands and stack candidates are evidence, not eligible geometry.",
                (
                    "Executable shafts, lanes, ports, obstacles, catalogs, loads, and physical "
                    "assumptions remain canonical analytical proxy defaults; they are not "
                    "BIM4LCA source facts."
                ),
                (
                    "This file may exercise the search pipeline, but its unqualified status "
                    "must prevent verified-finalist release."
                ),
            ),
            "optimization_qualification": "unqualified",
            "qualification_evidence": tuple(qualification_evidence),
            "source_observations": {
                "eligibility_status": source_observations["eligibility_status"],
                "architectural_intent_status": architectural_intent["status"],
                "systems": system_summary,
                "source_federation": [
                    {
                        "discipline": item["discipline"],
                        "filename": item["filename"],
                        "sha256": item["sha256"],
                    }
                    for item in source_federation
                ],
                "detailed_evidence": {
                    "path": portable_path(evidence_path),
                    "sha256": evidence_sha256,
                },
                "baseline_geometry": baseline_geometry,
            },
            "protected_contract_hash": canonical_hash(
                {
                    "baseline_state_sha256": state["state_sha256"],
                    "architectural_intent_seed": architectural_intent,
                },
                prefix="intent",
            ),
            "protected_architecture": tuple(architectural_intent["hard_lock_families"]),
        }
    )
    return ServiceBayParameters.model_validate(payload).model_dump(mode="json")


def _write_service_spine_artifacts(
    state: dict[str, Any],
    output_dir: Path,
) -> dict[str, str]:
    source_evidence_path = output_dir / "service_spine_source_evidence.json"
    write_json_atomic(
        source_evidence_path,
        {
            "schema_version": "1.0.0",
            "baseline_state_sha256": state["state_sha256"],
            "source_federation": state["source_federation"],
            "service_spine_source_observations": state["service_spine_source_parameters"],
            "architectural_intent_seed": state["architectural_intent_seed"],
            "qualification_note": (
                "Observed route bands are evidence, not optimization eligibility; eligible "
                "cells remain empty until the architectural-intent contract is reviewed."
            ),
        },
    )
    source_evidence_sha256 = sha256_file(source_evidence_path)
    baseline_geometry = _baseline_geometry_observation(output_dir)
    parameter_path = output_dir / "service_spine_parameters.json"
    write_json_atomic(
        parameter_path,
        _service_spine_parameter_payload(
            state,
            evidence_path=source_evidence_path,
            evidence_sha256=source_evidence_sha256,
            baseline_geometry=baseline_geometry,
        ),
    )
    return {
        "service_spine_parameters": portable_path(parameter_path),
        "service_spine_parameters_sha256": sha256_file(parameter_path),
        "service_spine_source_evidence": portable_path(source_evidence_path),
        "service_spine_source_evidence_sha256": source_evidence_sha256,
    }


def refresh_service_spine_parameters(output_dir: Path) -> dict[str, str]:
    """Refresh only executable service-spine artifacts from a verified frozen state."""

    baseline_path = output_dir / "normalized_baseline.json"
    state = json.loads(baseline_path.read_text(encoding="utf-8"))
    expected_state_hash = str(state.get("state_sha256", ""))
    observed_state_hash = content_hash(
        {key: value for key, value in state.items() if key != "state_sha256"}
    )
    if not expected_state_hash or observed_state_hash != expected_state_hash:
        raise ValueError(f"frozen baseline state hash failed validation: {baseline_path}")
    return _write_service_spine_artifacts(state, output_dir)


def audit_federation(
    source_root: Path,
    output_dir: Path,
    *,
    validate_ifcopenshell: bool = True,
) -> dict[str, Any]:
    """Hash, parse, inventory, align, and reconcile all five hero IFCs."""

    payload, _ = audit_sources(
        source_root,
        validate_ifcopenshell=validate_ifcopenshell,
    )
    write_audit_outputs(payload, output_dir)
    return payload


def freeze_normalized_baseline(
    source_root: Path,
    output_dir: Path,
    *,
    source_manifest_path: Path | None = None,
    emit_geometry: bool = True,
    max_triangles_per_layer: int = 150_000,
    max_products_per_layer: int = 2_500,
) -> dict[str, Any]:
    """Create a content-hashed baseline with explicit inference and artifact evidence."""

    output_dir.mkdir(parents=True, exist_ok=True)
    audit, _ = audit_sources(source_root, validate_ifcopenshell=True)
    sources = discover_hero_sources(source_root)
    derived_artifacts: list[dict[str, Any]] = []
    geometry_result: dict[str, Any]
    if emit_geometry:
        try:
            geometry_result = export_federation_glb(
                sources,
                output_dir / "baseline_geometry.glb",
                output_dir / "baseline_geometry.semantic.json",
                max_triangles_per_layer=max_triangles_per_layer,
                max_products_per_layer=max_products_per_layer,
            )
            geometry_result["status"] = "visualized_only"
            geometry_sidecar = json.loads(
                (output_dir / "baseline_geometry.semantic.json").read_text(encoding="utf-8")
            )
            coverage_by_discipline = {
                layer["discipline"]: {
                    "status": "partial_budgeted" if layer["truncated"] else "pass",
                    "candidate_products": layer["candidate_products"],
                    "scheduled_products": layer["scheduled_products"],
                    "attempted_products": layer["attempted_products"],
                    "successful_products": layer["successful_products"],
                    "skipped_products": layer["skipped_products"],
                    "scheduled_without_result": layer["scheduled_without_result"],
                    "unscheduled_products": layer["unscheduled_products"],
                    "triangle_count": layer["triangles"],
                    "triangle_budget": layer["triangle_budget"],
                    "product_budget": layer["product_budget"],
                    "stop_reason": layer["stop_reason"],
                    "artifact_sha256": geometry_result["sha256"],
                }
                for layer in geometry_sidecar["layers"]
            }
            for record in audit["records"]:
                if record["discipline"] in coverage_by_discipline:
                    record["geometry_coverage"] = coverage_by_discipline[record["discipline"]]
            audit["geometry_coverage_gate"] = (
                "pass"
                if all(item["status"] == "pass" for item in coverage_by_discipline.values())
                else "partial_budgeted"
            )
            derived_artifacts.extend(
                [
                    {
                        "role": "baseline_visualization_geometry",
                        "filename": "baseline_geometry.glb",
                        "sha256": geometry_result["sha256"],
                        "byte_size": geometry_result["byte_size"],
                        "capability": "visualized_only",
                    },
                    {
                        "role": "geometry_semantic_sidecar",
                        "filename": "baseline_geometry.semantic.json",
                        "sha256": geometry_result["semantic_sidecar_sha256"],
                        "capability": "evidence",
                    },
                ]
            )
        except GeometryUnavailable as error:
            geometry_result = {"status": "not_modeled", "reason": str(error)}
            audit["geometry_coverage_gate"] = "fail"
    else:
        geometry_result = {"status": "not_requested"}
        audit["geometry_coverage_gate"] = "not_requested"

    refresh_audit_hash(audit)
    write_audit_outputs(audit, output_dir / "audit")

    source_manifest: dict[str, Any] | None = None
    source_manifest_sha256: str | None = None
    if source_manifest_path is not None:
        source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
        source_manifest_sha256 = sha256_file(source_manifest_path)
    state = build_normalized_baseline(
        audit,
        source_manifest=source_manifest,
        source_manifest_sha256=source_manifest_sha256,
        derived_artifacts=derived_artifacts,
    )
    baseline_path = output_dir / "normalized_baseline.json"
    write_frozen_baseline(baseline_path, state)
    semantic_summary = {
        "schema_version": "1.0.0",
        "baseline_state_sha256": state["state_sha256"],
        "source_files": state["source_federation"],
        "levels": state["levels"]["canonical_levels"],
        "entity_counts": {
            record["discipline"]: record["entity_counts"] for record in audit["records"]
        },
        "source_vs_inferred": {
            "source_relationships": state["source_relationships"],
            "inferences": state["inferences"],
        },
    }
    semantic_path = output_dir / "baseline_semantics.json"
    write_json_atomic(semantic_path, semantic_summary)
    service_spine_artifacts = _write_service_spine_artifacts(state, output_dir)
    return {
        "baseline_path": portable_path(baseline_path),
        "baseline_state_sha256": state["state_sha256"],
        "baseline_file_sha256": sha256_file(baseline_path),
        "audit_path": portable_path(output_dir / "audit" / "baseline_audit.json"),
        "semantic_sidecar": portable_path(semantic_path),
        "semantic_sidecar_sha256": sha256_file(semantic_path),
        **service_spine_artifacts,
        "geometry": geometry_result,
        "parse_gate": audit["parse_gate"],
        "alignment_status": audit["federation_alignment"]["status"],
    }


__all__ = [
    "audit_federation",
    "discover_hero_sources",
    "export_federation_glb",
    "freeze_normalized_baseline",
    "refresh_service_spine_parameters",
]
