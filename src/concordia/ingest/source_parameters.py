"""Observed route bands and vertical stacks derived from source placements."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from concordia.ingest.ifc_reader import IfcAudit, PlacementSample
from concordia.ingest.level_reconciliation import cluster_values

ROUTE_SYSTEM_CLASSES: dict[str, frozenset[str]] = {
    "ventilation": frozenset({"IfcDuctSegment", "IfcDuctFitting"}),
    "hydronic_plumbing": frozenset({"IfcPipeSegment", "IfcPipeFitting"}),
    "electrical": frozenset(
        {"IfcCableCarrierSegment", "IfcCableCarrierFitting", "IfcCableSegment"}
    ),
}


def _system_for_sample(sample: PlacementSample) -> str | None:
    for system, classes in ROUTE_SYSTEM_CLASSES.items():
        if sample.ifc_class in classes:
            return system
    return None


def derive_service_spine_parameters(
    audits: list[IfcAudit],
    *,
    elevation_tolerance_m: float = 0.20,
    xy_stack_tolerance_m: float = 0.75,
) -> dict[str, Any]:
    grouped: dict[str, list[PlacementSample]] = defaultdict(list)
    source_counts: dict[str, int] = defaultdict(int)
    source_hashes: dict[str, set[str]] = defaultdict(set)
    for audit in audits:
        for ifc_class, count in audit.placement_sample_counts.items():
            for system, classes in ROUTE_SYSTEM_CLASSES.items():
                if ifc_class in classes:
                    source_counts[system] += count
                    source_hashes[system].add(audit.sha256)
        for sample in audit.placement_samples:
            sample_system = _system_for_sample(sample)
            if sample_system is not None:
                grouped[sample_system].append(sample)

    systems: dict[str, Any] = {}
    for system in sorted(ROUTE_SYSTEM_CLASSES):
        samples = sorted(grouped.get(system, []), key=lambda item: item.stable_id)
        z_clusters = cluster_values([item.z_m for item in samples], elevation_tolerance_m)
        bands = [
            {
                "elevation_m": round(sum(values) / len(values), 4),
                "spread_m": round(max(values) - min(values), 4),
                "sample_count": len(values),
            }
            for values in z_clusters
        ]
        stack_bins: dict[tuple[int, int], list[PlacementSample]] = defaultdict(list)
        for sample in samples:
            key = (
                round(sample.x_m / xy_stack_tolerance_m),
                round(sample.y_m / xy_stack_tolerance_m),
            )
            stack_bins[key].append(sample)
        stack_candidates: list[dict[str, Any]] = []
        for points in stack_bins.values():
            level_bands = cluster_values([item.z_m for item in points], elevation_tolerance_m)
            if len(level_bands) < 2:
                continue
            x_center = sum(item.x_m for item in points) / len(points)
            y_center = sum(item.y_m for item in points) / len(points)
            stack_candidates.append(
                {
                    "x_m": round(x_center, 3),
                    "y_m": round(y_center, 3),
                    "z_min_m": round(min(item.z_m for item in points), 3),
                    "z_max_m": round(max(item.z_m for item in points), 3),
                    "distinct_elevation_bands": len(level_bands),
                    "sample_count": len(points),
                    "confidence": "medium" if len(level_bands) >= 3 else "low",
                    "evidence_ids": [item.stable_id for item in points[:20]],
                }
            )
        stack_candidates.sort(
            key=lambda item: (
                -int(item["distinct_elevation_bands"]),
                float(item["x_m"]),
                float(item["y_m"]),
            )
        )
        systems[system] = {
            "source_placement_count": source_counts.get(system, 0),
            "retained_sample_count": len(samples),
            "source_hashes": sorted(source_hashes.get(system, set())),
            "observed_route_elevation_bands": bands,
            "observed_vertical_stack_candidates": stack_candidates[:100],
            "qualification": (
                "source_placement_evidence" if samples else "not_qualified_no_source_placements"
            ),
            "limitations": [
                "Placement clusters are observations, not automatically eligible shaft cells.",
                "Vertical-stack classification requires triangulated geometry before optimization.",
            ],
        }
    return {
        "method": "source_object_placement_clustering",
        "elevation_tolerance_m": elevation_tolerance_m,
        "xy_stack_tolerance_m": xy_stack_tolerance_m,
        "systems": systems,
        "eligible_service_shaft_cells": [],
        "eligibility_status": "unknown_pending_architectural_intent_review",
    }
