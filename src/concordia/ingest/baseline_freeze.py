"""Build and immutably write the normalized source-analysis baseline."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from concordia.ingest.acquisition import sha256_file
from concordia.ingest.contracts import HERO_IFC_FILES


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def content_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def build_normalized_baseline(
    audit: dict[str, Any],
    *,
    source_manifest: dict[str, Any] | None,
    source_manifest_sha256: str | None,
    derived_artifacts: list[dict[str, Any]],
) -> dict[str, Any]:
    sources = []
    for spec in sorted(HERO_IFC_FILES, key=lambda item: item.discipline):
        record = next(item for item in audit["records"] if item["discipline"] == spec.discipline)
        sources.append(
            {
                "discipline": spec.discipline,
                "phase": spec.phase,
                "source_member": spec.member,
                "filename": spec.filename,
                "byte_size": spec.size,
                "sha256": spec.sha256,
                "schema": record["schema"],
                "parse_status": record["parse_status"],
                "parser": record["parser"],
                "parser_version": record["parser_version"],
            }
        )
    inferences = [
        {
            "inference_id": "level_reconciliation_v1",
            "kind": "canonical_levels",
            "source_evidence": [item["sha256"] for item in sources],
            "rule": audit["level_reconciliation"]["method"],
            "confidence": "mixed_per_level",
            "uncertainty": {
                "tolerance_m": audit["level_reconciliation"]["tolerance_m"],
                "unresolved_storeys": len(audit["level_reconciliation"]["unresolved_storeys"]),
            },
            "changes_geometry": False,
            "necessary_for_optimization": True,
        },
        {
            "inference_id": "service_spine_observations_v1",
            "kind": "route_bands_and_vertical_stack_candidates",
            "source_evidence": [item["sha256"] for item in sources],
            "rule": audit["service_spine_source_parameters"]["method"],
            "confidence": "source_placement_evidence_only",
            "uncertainty": {
                "eligibility_status": audit["service_spine_source_parameters"]["eligibility_status"]
            },
            "changes_geometry": False,
            "necessary_for_optimization": True,
        },
    ]
    state: dict[str, Any] = {
        "schema_version": "1.0.0",
        "kind": "normalized_analysis_baseline",
        "source_status": "professionally authored multidisciplinary research design",
        "source_federation": sources,
        "source_manifest_sha256": source_manifest_sha256,
        "source_manifest_record_count": (
            len(source_manifest.get("records", [])) if source_manifest else None
        ),
        "levels": audit["level_reconciliation"],
        "source_relationships": {
            item["discipline"]: {
                "system_count": len(item["systems"]),
                "systems": item["systems"],
            }
            for item in audit["records"]
        },
        "service_spine_source_parameters": audit["service_spine_source_parameters"],
        "federation_alignment": audit["federation_alignment"],
        "inferences": inferences,
        "architectural_intent_seed": {
            "status": "requires_human_review_before_optimization",
            "hard_lock_families": [
                "site_and_terrain",
                "exterior_envelope",
                "floor_elevations",
                "stairs_and_elevators",
                "principal_life_safety_cores",
                "protected_public_program",
            ],
            "eligible_geometry": [],
            "note": "No source observation is silently converted into optimization eligibility.",
        },
        "capabilities": {
            "architecture": "checked",
            "structure": "checked",
            "ventilation": "checked",
            "hydronic_plumbing": "checked_where_qualified",
            "electrical": "checked_conceptual",
            "sprinklers": "visualized_only",
            "whole_building_energy": "not_modeled",
        },
        "derived_artifacts": derived_artifacts,
        "source_limitations": audit["source_limitations"],
        "freeze_contract": {
            "post_result_mutation_forbidden": True,
            "change_requires_new_hash_and_full_rerun": True,
        },
    }
    state["state_sha256"] = content_hash(state)
    return state


def write_frozen_baseline(path: Path, state: dict[str, Any]) -> str:
    """Write once; refuse a different state at an existing frozen path."""

    expected_hash = str(state["state_sha256"])
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        existing_hash = existing.get("state_sha256")
        if (
            existing_hash != expected_hash
            or content_hash(
                {key: value for key, value in existing.items() if key != "state_sha256"}
            )
            != existing_hash
        ):
            raise FileExistsError(
                f"refusing to overwrite frozen baseline {path}; create a new revision and rerun"
            )
        return expected_hash
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(state, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)
    if sha256_file(path) == "":  # pragma: no cover - defensive impossible branch
        raise OSError(f"failed to hash written baseline: {path}")
    return expected_hash
