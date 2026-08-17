"""Conservative federation placement-alignment screening."""

from __future__ import annotations

from typing import Any

from concordia.ingest.ifc_reader import IfcAudit


def _axis_overlap(reference: list[float], candidate: list[float], axis: int) -> float:
    lower = max(reference[axis], candidate[axis])
    upper = min(reference[axis + 3], candidate[axis + 3])
    reference_span = max(reference[axis + 3] - reference[axis], 1e-9)
    return max(0.0, upper - lower) / reference_span


def screen_federation_alignment(audits: list[IfcAudit]) -> dict[str, Any]:
    architecture = next((item for item in audits if item.discipline == "architecture"), None)
    if architecture is None or architecture.placement_bbox_m is None:
        return {
            "status": "unknown",
            "reason": "architecture placement bounds unavailable",
            "comparisons": [],
        }
    ref = architecture.placement_bbox_m["min"] + architecture.placement_bbox_m["max"]
    comparisons: list[dict[str, Any]] = []
    for audit in audits:
        if audit is architecture:
            continue
        if audit.placement_bbox_m is None:
            comparisons.append(
                {
                    "discipline": audit.discipline,
                    "status": "unknown",
                    "reason": "placement bounds unavailable",
                }
            )
            continue
        candidate = audit.placement_bbox_m["min"] + audit.placement_bbox_m["max"]
        overlaps = [_axis_overlap(ref, candidate, axis) for axis in range(3)]
        plausible = all(overlap > 0 for overlap in overlaps)
        comparisons.append(
            {
                "discipline": audit.discipline,
                "status": "plausible" if plausible else "investigate",
                "reference_axis_overlap_fraction": {
                    "x": round(overlaps[0], 4),
                    "y": round(overlaps[1], 4),
                    "z": round(overlaps[2], 4),
                },
                "candidate_placement_bbox_m": audit.placement_bbox_m,
            }
        )
    status = (
        "plausible" if all(item["status"] == "plausible" for item in comparisons) else "investigate"
    )
    return {
        "status": status,
        "basis": (
            "nonzero X/Y/Z overlap of tracked object world-placement translation bounds; "
            "not full geometry bounding boxes"
        ),
        "reference_discipline": "architecture",
        "reference_placement_bbox_m": architecture.placement_bbox_m,
        "comparisons": comparisons,
    }
