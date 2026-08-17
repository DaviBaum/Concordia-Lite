"""Confidence-labelled federation level reconciliation."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from concordia.ingest.ifc_reader import IfcAudit, StoreyRecord


@dataclass(slots=True)
class _Cluster:
    values: list[float] = field(default_factory=list)
    evidence: list[tuple[str, StoreyRecord]] = field(default_factory=list)

    @property
    def center(self) -> float:
        return sum(self.values) / len(self.values)


def cluster_values(values: list[float], tolerance_m: float) -> list[list[float]]:
    """Deterministically cluster sorted scalar observations by moving centroid."""

    if tolerance_m <= 0:
        raise ValueError("tolerance_m must be positive")
    groups: list[list[float]] = []
    for value in sorted(values):
        if not groups or abs(value - sum(groups[-1]) / len(groups[-1])) > tolerance_m:
            groups.append([value])
        else:
            groups[-1].append(value)
    return groups


def _storey_z(storey: StoreyRecord) -> float | None:
    return storey.placement_z_m if storey.placement_z_m is not None else storey.elevation_m


def _canonical_name(evidence: list[tuple[str, StoreyRecord]], index: int) -> str:
    priority = {"architecture": 0, "site": 1, "hvac_plumbing_sprinkler": 2, "electrical": 3}
    named = [
        (priority.get(discipline, 9), storey.name or "", storey.name)
        for discipline, storey in evidence
    ]
    named = [item for item in named if item[2]]
    if not named:
        return f"Level_{index:02d}"
    return min(named)[2] or f"Level_{index:02d}"


def reconcile_levels(
    audits: list[IfcAudit],
    *,
    tolerance_m: float = 0.15,
) -> dict[str, Any]:
    observations: list[tuple[float, str, StoreyRecord]] = []
    unresolved: list[dict[str, Any]] = []
    for audit in audits:
        for storey in audit.storeys:
            z_m = _storey_z(storey)
            if z_m is None:
                unresolved.append(
                    {
                        "discipline": audit.discipline,
                        "source_storey_id": storey.stable_id,
                        "name": storey.name,
                        "reason": "no elevation or resolvable placement",
                    }
                )
            else:
                observations.append((z_m, audit.discipline, storey))
    clusters: list[_Cluster] = []
    for z_m, discipline, storey in sorted(
        observations, key=lambda item: (item[0], item[1], item[2].stable_id)
    ):
        if not clusters or abs(z_m - clusters[-1].center) > tolerance_m:
            clusters.append(_Cluster())
        clusters[-1].values.append(z_m)
        clusters[-1].evidence.append((discipline, storey))

    canonical_levels = []
    mappings = []
    for index, cluster in enumerate(clusters):
        center = round(cluster.center, 6)
        disciplines = sorted({discipline for discipline, _ in cluster.evidence})
        name = _canonical_name(cluster.evidence, index)
        level_identity = f"{center:.6f}|{name}|{'|'.join(disciplines)}"
        level_id = f"level_{hashlib.sha256(level_identity.encode()).hexdigest()[:16]}"
        confidence = "high" if "architecture" in disciplines and len(disciplines) >= 2 else "medium"
        if len(disciplines) == 1 and disciplines[0] != "architecture":
            confidence = "low"
        canonical_levels.append(
            {
                "level_id": level_id,
                "name": name,
                "elevation_m": center,
                "spread_m": round(max(cluster.values) - min(cluster.values), 6),
                "disciplines": disciplines,
                "source_storey_count": len(cluster.evidence),
                "confidence": confidence,
            }
        )
        for discipline, storey in cluster.evidence:
            source_z = _storey_z(storey)
            mappings.append(
                {
                    "discipline": discipline,
                    "source_storey_id": storey.stable_id,
                    "source_name": storey.name,
                    "source_elevation_m": source_z,
                    "canonical_level_id": level_id,
                    "offset_m": round((source_z or 0.0) - center, 6),
                    "rule": "world-placement/elevation Z clustering",
                    "tolerance_m": tolerance_m,
                    "confidence": confidence,
                }
            )
    mappings.sort(
        key=lambda item: (
            item["canonical_level_id"],
            item["discipline"],
            item["source_storey_id"],
        )
    )
    return {
        "method": "bounded_world_z_clustering",
        "tolerance_m": tolerance_m,
        "qualification_status": "partial_source_storey_reconciliation",
        "evidence_used": [
            "IfcBuildingStorey world-placement Z",
            "IfcBuildingStorey Elevation when placement Z is unavailable",
            "architecture-priority naming",
            "cross-discipline bounded clustering",
        ],
        "evidence_not_integrated": [
            "slab and space geometry elevations",
            "source-grid geometry",
            "triangulated route and equipment centroids",
        ],
        "canonical_levels": canonical_levels,
        "source_mappings": mappings,
        "unresolved_storeys": unresolved,
    }
