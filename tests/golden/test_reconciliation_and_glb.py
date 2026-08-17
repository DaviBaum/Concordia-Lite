from __future__ import annotations

import json
from pathlib import Path

import pytest

from concordia.ingest.acquisition import write_json_atomic
from concordia.ingest.baseline_freeze import (
    build_normalized_baseline,
    content_hash,
    write_frozen_baseline,
)
from concordia.ingest.contracts import HERO_IFC_FILES
from concordia.ingest.geometry_extraction import MeshLayer, _write_glb, validate_glb_header
from concordia.ingest.ifc_reader import IfcAudit, StoreyRecord
from concordia.ingest.level_reconciliation import cluster_values, reconcile_levels
from concordia.ingest.workflow import (
    _baseline_geometry_observation,
    refresh_service_spine_parameters,
)
from concordia.optimization.campaign import _load_parameters


def _audit(discipline: str, z_m: float, source_hash: str) -> IfcAudit:
    return IfcAudit(
        path=f"{discipline}.ifc",
        filename=f"{discipline}.ifc",
        discipline=discipline,
        phase="building_permit",
        byte_size=1,
        sha256=source_hash,
        parser="test",
        parser_version="1",
        parse_status="pass",
        schema="IFC4",
        header={},
        length_unit_scale_to_m=1.0,
        entity_count=1,
        entity_counts={"IfcBuildingStorey": 1},
        storeys=[
            StoreyRecord(
                source_entity_id=1,
                guid=f"guid-{discipline}",
                name="Level 01",
                elevation_m=z_m,
                placement_z_m=z_m,
                stable_id=f"storey-{discipline}",
            )
        ],
        systems=[],
        placement_samples=[],
        placement_sample_counts={},
        placement_bbox_m=None,
        placement_errors=0,
        geometry_coverage={"status": "not_evaluated"},
    )


def test_level_reconciliation_is_bounded_and_deterministic() -> None:
    audits = [_audit("architecture", 3.5, "a" * 64), _audit("electrical", 3.54, "b" * 64)]
    first = reconcile_levels(audits, tolerance_m=0.1)
    second = reconcile_levels(list(reversed(audits)), tolerance_m=0.1)
    assert first == second
    assert len(first["canonical_levels"]) == 1
    assert first["canonical_levels"][0]["confidence"] == "high"
    assert cluster_values([2.0, 0.0, 0.05], 0.1) == [[0.0, 0.05], [2.0]]


def test_binary_gltf_contains_real_mesh_buffers(tmp_path: Path) -> None:
    layer = MeshLayer(
        discipline="structure",
        source_path="fixture.ifc",
        source_sha256="a" * 64,
        positions=[0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0],
        indices=[0, 1, 2],
        candidate_products=4,
        scheduled_products=2,
        attempted_products=1,
        successful_products=1,
        triangle_budget=10,
        product_budget=2,
        truncated=True,
        stop_reason="product_budget_reached",
    )
    path = tmp_path / "baseline_geometry.glb"
    summary, sidecars = _write_glb([layer], path)
    write_json_atomic(
        tmp_path / "baseline_geometry.semantic.json",
        {
            "geometry_sha256": summary["sha256"],
            "layers": sidecars,
            "coverage_note": "Budgeted visualization coverage.",
        },
    )
    observation = _baseline_geometry_observation(tmp_path)
    assert validate_glb_header(path)
    assert summary["triangle_count"] == 1
    assert sidecars[0]["discipline"] == "structure"
    assert sidecars[0]["attempted_products"] == 1
    assert sidecars[0]["scheduled_without_result"] == 1
    assert sidecars[0]["unscheduled_products"] == 2
    assert sidecars[0]["stop_reason"] == "product_budget_reached"
    assert observation["capability"] == "visualized_only"
    assert observation["geometry"]["sha256"] == summary["sha256"]
    assert observation["layers"][0]["truncated"] is True


def test_frozen_baseline_refuses_different_content(tmp_path: Path) -> None:
    audit = {
        "records": [
            {
                "discipline": spec.discipline,
                "schema": "IFC4",
                "parse_status": "pass",
                "parser": "test",
                "parser_version": "1",
                "systems": [],
            }
            for spec in HERO_IFC_FILES
        ],
        "level_reconciliation": {
            "method": "test",
            "tolerance_m": 0.1,
            "canonical_levels": [],
            "source_mappings": [],
            "unresolved_storeys": [],
        },
        "service_spine_source_parameters": {
            "method": "test",
            "eligibility_status": "unknown",
        },
        "federation_alignment": {"status": "unknown"},
        "source_limitations": [],
    }
    state = build_normalized_baseline(
        audit,
        source_manifest=None,
        source_manifest_sha256=None,
        derived_artifacts=[],
    )
    path = tmp_path / "baseline.json"
    assert write_frozen_baseline(path, state) == state["state_sha256"]
    assert (
        content_hash({key: value for key, value in state.items() if key != "state_sha256"})
        == state["state_sha256"]
    )
    changed = json.loads(json.dumps(state))
    changed["source_status"] = "changed"
    changed["state_sha256"] = content_hash(
        {key: value for key, value in changed.items() if key != "state_sha256"}
    )
    with pytest.raises(FileExistsError):
        write_frozen_baseline(path, changed)


def test_service_spine_refresh_is_directly_loadable_and_preserves_baseline(
    tmp_path: Path,
) -> None:
    source_hashes = [character * 64 for character in "abcde"]
    state: dict[str, object] = {
        "schema_version": "1.0.0",
        "source_federation": [
            {
                "discipline": discipline,
                "filename": f"{discipline}.ifc",
                "sha256": source_hash,
            }
            for discipline, source_hash in zip(
                (
                    "architecture",
                    "site",
                    "structure",
                    "hvac_plumbing_sprinkler",
                    "electrical",
                ),
                source_hashes,
                strict=True,
            )
        ],
        "service_spine_source_parameters": {
            "eligibility_status": "unknown_pending_architectural_intent_review",
            "systems": {
                system: {
                    "qualification": "source_placement_evidence",
                    "source_placement_count": 10,
                    "retained_sample_count": 5,
                    "observed_route_elevation_bands": [{"elevation_m": 3.0}],
                    "observed_vertical_stack_candidates": [],
                    "source_hashes": [source_hashes[3]],
                }
                for system in ("ventilation", "hydronic_plumbing", "electrical")
            },
            "eligible_service_shaft_cells": [],
        },
        "architectural_intent_seed": {
            "status": "requires_human_review_before_optimization",
            "hard_lock_families": ["exterior_envelope", "floor_elevations"],
            "eligible_geometry": [],
        },
        "source_limitations": ["Research design; not construction-ready."],
    }
    state["state_sha256"] = content_hash(state)
    baseline_path = tmp_path / "normalized_baseline.json"
    baseline_path.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
    before = baseline_path.read_bytes()

    result = refresh_service_spine_parameters(tmp_path)
    parameters = _load_parameters(tmp_path / "service_spine_parameters.json")

    assert baseline_path.read_bytes() == before
    assert parameters.optimization_qualification == "unqualified"
    assert parameters.building_name == "Nordic BIM4LCA Timber Office - Building Permit phase"
    assert parameters.source_hash.startswith("sha256:")
    assert parameters.source_observations["eligibility_status"].startswith("unknown")
    assert Path(result["service_spine_parameters"]).name == "service_spine_parameters.json"
