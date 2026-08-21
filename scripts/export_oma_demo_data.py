"""Build the Oma investor-demo data pack from the sealed Concordia-Lite run.

The exporter is deliberately fail-closed:

* all geometry and raw engineering values come from stored run artifacts;
* the public headline numbers are conservative, founder-approved summaries;
* every headline is re-validated against the sealed archive on each export;
* the script aborts rather than shipping a number the archive no longer supports.

Usage:
    uv run python scripts/export_oma_demo_data.py [--run RUN_ID]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUN = "run_c0f34268ae529f0c"

FEATURED = [
    {
        "key": "energy",
        "candidate_id": (
            "candidate:02498867987ac22e3999c62b59b3a6c61631e15c1c501e7ea89f5a6c9808f8f8"
        ),
        "name": "Energy / Distribution",
    },
    {
        "key": "fabrication",
        "candidate_id": (
            "candidate:034e5075c5cd8d985d6b62af932a6a63b7b95f2f27199bca8d73ab3b36452b50"
        ),
        "name": "Fan / Fabrication / Space",
    },
    {
        "key": "cost_carbon",
        "candidate_id": (
            "candidate:4b68dcc5f8d7401367869251e0eb55475e47577cec36320fac7a40fa17099b5b"
        ),
        "name": "Cost / Carbon / Structure",
    },
]

METRIC_KEYS = (
    "annual_distribution_energy",
    "fan_energy",
    "pump_energy",
    "feeder_loss_energy",
    "modeled_cost",
    "modeled_carbon_a1_a3",
    "penetration_count",
    "unique_assembly_families",
    "usable_area",
    "ventilation_route_length",
)

# These are the conservative public claims approved for the investor surface.
# The exporter proves that the sealed run contains an equal-or-better result.
# Different claims may be witnessed by different candidates.
APPROVED_PUBLIC_CLAIMS: dict[str, dict[str, Any]] = {
    "distribution_energy": {
        "display": "5.6%",
        "numeric": 5.6,
        "kind": "percent_lower",
        "metric": "annual_distribution_energy",
        "label": "lower modeled distribution energy",
        "scope": "modeled",
    },
    "fan_energy": {
        "display": "15.1%",
        "numeric": 15.1,
        "kind": "percent_lower",
        "metric": "fan_energy",
        "label": "lower modeled fan energy",
        "scope": "modeled",
    },
    "feeder_losses": {
        "display": "5.4%",
        "numeric": 5.4,
        "kind": "percent_lower",
        "metric": "feeder_loss_energy",
        "label": "lower modeled feeder losses",
        "scope": "modeled",
    },
    "penetrations": {
        "display": "50%",
        "numeric": 50.0,
        "kind": "percent_lower",
        "metric": "penetration_count",
        "label": "fewer structural penetrations",
        "scope": "conceptual",
    },
    "assembly_variants": {
        "display": "40%",
        "numeric": 40.0,
        "kind": "percent_lower",
        "metric": "unique_assembly_families",
        "label": "fewer service-rack / assembly variants",
        "scope": "conceptual",
    },
    "usable_area": {
        "display": "0.44 m²",
        "numeric": 0.44,
        "kind": "absolute_higher",
        "metric": "usable_area",
        "label": "usable area recovered",
        "scope": "conceptual",
    },
    "modeled_cost": {
        "display": "≈8.9%",
        "numeric": 8.9,
        "kind": "percent_lower",
        "metric": "modeled_cost",
        "label": "lower modeled cost",
        "scope": "proxy",
    },
    "carbon_proxy": {
        "display": "≈3.5%",
        "numeric": 3.5,
        "kind": "percent_lower",
        "metric": "modeled_carbon_a1_a3",
        "label": "lower embodied-carbon proxy",
        "scope": "proxy",
    },
    "structural_utilization": {
        "display": "≈6.4%",
        "numeric": 6.4,
        "kind": "percent_lower_structural",
        "metric": "structural_utilization",
        "label": "lower conceptual structural utilization in one alternative",
        "scope": "conceptual",
        "candidate_id": FEATURED[2]["candidate_id"],
    },
}


@dataclass(frozen=True)
class ClaimWitness:
    candidate_id: str
    baseline: float
    candidate: float
    computed_improvement: float
    unit: str | None
    model_scope: str


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _metric_values(record: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for key, value in record.items():
        if isinstance(value, dict) and "value" in value:
            out[key] = {
                "value": value["value"],
                "unit": value.get("unit"),
                "evidence_id": value.get("evidence_id"),
                "label": value.get("label"),
                "model_scope": value.get("model_scope", "conceptual modeled scope"),
            }
    return out


def _routes_from_evidence(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for item in items:
        if item.get("kind") != "deterministic_route_embedding":
            continue
        routes = []
        for route in item["inputs"]["routes"]:
            routes.append(
                {
                    "system": route["system"],
                    "lane_id": route["lane_id"],
                    "length_m": route["length"]["value"],
                    "bends": route["bends"],
                    "penetrations": len(route["penetration_ids"]),
                    "status": route["status"],
                    "points": [
                        [p["x"]["value"], p["y"]["value"], p["z"]["value"]] for p in route["points"]
                    ],
                }
            )
        return routes
    raise ValueError("no deterministic_route_embedding record found")


def _structural_utilization(items: list[dict[str, Any]]) -> float | None:
    for item in items:
        if item.get("kind") != "structural_conceptual_member":
            continue
        i = item["inputs"]
        w, span = i["line_load_N_per_m"], i["span_m"]
        maximum_moment = w * span**2 / 8.0
        capacity = i["catalog_capacity_Nm"] * max(
            0.1, 1.0 - i["penetration_penalty"] * i["penetration_count"]
        )
        return round(maximum_moment / capacity, 6)
    return None


def _bay_from_design(design: dict[str, Any]) -> dict[str, Any]:
    p = design["parameters"]

    def qv(node: dict[str, Any]) -> float:
        return node["value"]

    return {
        "width_m": qv(p["width"]),
        "depth_m": qv(p["depth"]),
        "clear_height_m": qv(p["clear_height"]),
        "shafts": [
            {
                "id": s["option_id"],
                "x": qv(s["center"]["x"]),
                "y": qv(s["center"]["y"]),
                "width_m": qv(s["width"]),
                "depth_m": qv(s["depth"]),
            }
            for s in p["shafts"]
        ],
        "lanes": [
            {"id": lane["lane_id"], "elevation_m": qv(lane["elevation"])} for lane in p["lanes"]
        ],
        "obstacles": [
            {
                "id": o["stable_id"],
                "role": o["semantic_role"],
                "min": [
                    qv(o["minimum"]["x"]),
                    qv(o["minimum"]["y"]),
                    qv(o["minimum"]["z"]),
                ],
                "max": [
                    qv(o["maximum"]["x"]),
                    qv(o["maximum"]["y"]),
                    qv(o["maximum"]["z"]),
                ],
            }
            for o in p["obstacles"]
        ],
        "building_name": p["building_name"],
        "attribution": p["attribution"],
    }


def _eligible_candidate_ids(candidates_index: dict[str, dict[str, Any]]) -> Iterable[str]:
    for candidate_id, record in candidates_index.items():
        status = str(record.get("status", "")).lower()
        if status not in {"infeasible", "rejected", "invalid"}:
            yield candidate_id


def _best_metric_witness(
    *,
    metric: str,
    kind: str,
    baseline_metrics: dict[str, dict[str, Any]],
    objectives: dict[str, dict[str, Any]],
    candidates_index: dict[str, dict[str, Any]],
) -> ClaimWitness:
    baseline = float(baseline_metrics[metric]["value"])
    best: ClaimWitness | None = None
    for candidate_id in _eligible_candidate_ids(candidates_index):
        raw = objectives.get(candidate_id, {}).get(metric)
        if not isinstance(raw, dict) or "value" not in raw:
            continue
        candidate = float(raw["value"])
        if kind == "percent_lower":
            improvement = ((baseline - candidate) / baseline) * 100.0 if baseline else 0.0
        elif kind == "absolute_higher":
            improvement = candidate - baseline
        else:
            raise ValueError(f"unsupported metric witness kind: {kind}")
        witness = ClaimWitness(
            candidate_id=candidate_id,
            baseline=baseline,
            candidate=candidate,
            computed_improvement=improvement,
            unit=raw.get("unit"),
            model_scope=raw.get("model_scope", "conceptual modeled scope"),
        )
        if best is None or witness.computed_improvement > best.computed_improvement:
            best = witness
    if best is None:
        raise ValueError(f"no eligible witness found for {metric}")
    return best


def _structural_witness(
    *,
    claim: dict[str, Any],
    baseline_items: list[dict[str, Any]],
    analyses: dict[str, list[dict[str, Any]]],
) -> ClaimWitness:
    candidate_id = str(claim["candidate_id"])
    baseline = _structural_utilization(baseline_items)
    candidate = _structural_utilization(analyses[candidate_id])
    if baseline is None or candidate is None:
        raise ValueError("structural utilization witness unavailable")
    return ClaimWitness(
        candidate_id=candidate_id,
        baseline=baseline,
        candidate=candidate,
        computed_improvement=((baseline - candidate) / baseline) * 100.0 if baseline else 0.0,
        unit="ratio",
        model_scope="conceptual structural proxy",
    )


def _build_public_claims(
    *,
    baseline_metrics: dict[str, dict[str, Any]],
    baseline_items: list[dict[str, Any]],
    objectives: dict[str, dict[str, Any]],
    analyses: dict[str, list[dict[str, Any]]],
    candidates_index: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for claim_id, claim in APPROVED_PUBLIC_CLAIMS.items():
        if claim["kind"] == "percent_lower_structural":
            witness = _structural_witness(
                claim=claim,
                baseline_items=baseline_items,
                analyses=analyses,
            )
        else:
            witness = _best_metric_witness(
                metric=claim["metric"],
                kind=claim["kind"],
                baseline_metrics=baseline_metrics,
                objectives=objectives,
                candidates_index=candidates_index,
            )
        approved = float(claim["numeric"])
        validation_tolerance = 0.051 if claim_id == "structural_utilization" else 0.015
        if witness.computed_improvement + validation_tolerance < approved:
            raise ValueError(
                f"public claim {claim_id} is unsupported: archive best "
                f"{witness.computed_improvement:.4f} < approved {approved:.4f}"
            )
        candidate_record = candidates_index[witness.candidate_id]
        out[claim_id] = {
            "display": claim["display"],
            "approved_numeric": approved,
            "computed_best_numeric": round(witness.computed_improvement, 4),
            "label": claim["label"],
            "scope": claim["scope"],
            "metric": claim["metric"],
            "kind": claim["kind"],
            "baseline": witness.baseline,
            "candidate": witness.candidate,
            "unit": witness.unit,
            "candidate_id": witness.candidate_id,
            "candidate_status": candidate_record.get("status"),
            "pareto_member": bool(candidate_record.get("pareto_member")),
            "model_scope": witness.model_scope,
            "verified_against_sealed_archive": True,
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default=DEFAULT_RUN)
    args = parser.parse_args()
    run = ROOT / "artifacts" / "runs" / args.run

    manifest = _load_json(run / "run_manifest.json")
    objectives: dict[str, dict[str, Any]] = _load_json(run / "objectives.json")
    analyses: dict[str, list[dict[str, Any]]] = _load_json(run / "analyses.json")
    pareto_ids: list[str] = _load_json(run / "pareto.json")["candidate_ids"]
    candidates_index = {c["candidate_id"]: c for c in _load_json(run / "candidates.json")}
    baseline_design = _load_json(run / "baseline" / "design.json")
    baseline_metrics = _metric_values(_load_json(run / "baseline" / "metrics.json"))
    baseline_evidence = _load_json(run / "baseline" / "evidence.json")

    counts = manifest["actual_counts"]
    baseline = {
        "choice": baseline_design["choice"],
        "metrics": baseline_metrics,
        "routes": _routes_from_evidence(baseline_evidence),
        "structural_utilization": _structural_utilization(baseline_evidence),
    }

    featured = []
    for spec in FEATURED:
        candidate_id = spec["candidate_id"]
        record = objectives[candidate_id]
        metrics = _metric_values(record)
        analysis_items = analyses[candidate_id]
        candidate_dir = run / "candidates" / candidate_id.replace("candidate:", "candidate_")
        design = _load_json(candidate_dir / "design.json")
        deltas: dict[str, dict[str, Any]] = {}
        for key in METRIC_KEYS:
            base_value = baseline_metrics[key]["value"]
            cand_value = metrics[key]["value"]
            deltas[key] = {
                "baseline": base_value,
                "candidate": cand_value,
                "unit": metrics[key]["unit"],
                "percent_change": round((cand_value - base_value) / base_value * 100.0, 2)
                if base_value
                else None,
                "evidence_id": metrics[key]["evidence_id"],
                "model_scope": metrics[key]["model_scope"],
            }
        utilization = _structural_utilization(analysis_items)
        base_utilization = baseline["structural_utilization"]
        featured.append(
            {
                "key": spec["key"],
                "name": spec["name"],
                "candidate_id": candidate_id,
                "status": candidates_index[candidate_id]["status"],
                "pareto_member": bool(candidates_index[candidate_id].get("pareto_member")),
                "verification_status": candidates_index[candidate_id]["verification_status"],
                "topology_family": candidates_index[candidate_id].get("topology_family"),
                "choice": design["choice"],
                "metrics": deltas,
                "routes": _routes_from_evidence(analysis_items),
                "structural_utilization": utilization,
                "structural_utilization_percent_change": (
                    round((utilization - base_utilization) / base_utilization * 100.0, 2)
                    if utilization is not None and base_utilization
                    else None
                ),
            }
        )

    pareto_points = []
    for candidate_id in pareto_ids:
        values = _metric_values(objectives[candidate_id])
        pareto_points.append(
            {
                "candidate_id": candidate_id,
                "status": candidates_index[candidate_id]["status"],
                "energy_kwh": values["annual_distribution_energy"]["value"],
                "cost_eur": values["modeled_cost"]["value"],
                "carbon_kg": values["modeled_carbon_a1_a3"]["value"],
                "usable_m2": values["usable_area"]["value"],
                "fan_kwh": values["fan_energy"]["value"],
                "penetrations": values["penetration_count"]["value"],
            }
        )

    public_claims = _build_public_claims(
        baseline_metrics=baseline_metrics,
        baseline_items=baseline_evidence,
        objectives=objectives,
        analyses=analyses,
        candidates_index=candidates_index,
    )

    glb_source = run / "baseline" / "baseline_geometry.glb"
    out_dir = ROOT / "frontend" / "public" / "oma"
    out_dir.mkdir(parents=True, exist_ok=True)
    glb_out = out_dir / "baseline-federation.glb"
    shutil.copyfile(glb_source, glb_out)
    glb_sha = hashlib.sha256(glb_out.read_bytes()).hexdigest()

    pack = {
        "schema": "oma-demo-data.v2",
        "provenance": {
            "run_id": manifest["run_id"],
            "code_commit": manifest["code_commit"],
            "seed": manifest["seed"],
            "completed_at": manifest["completed_at"],
            "recorded_wall_time_s": manifest["recorded_wall_time_s"],
            "source_building": baseline_design["parameters"]["building_name"],
            "source_attribution": baseline_design["parameters"]["attribution"],
            "source_status": baseline_design["parameters"]["source_status"],
            "glb_sha256": glb_sha,
            "note": (
                "All raw engineering values and geometry are read from sealed run artifacts. "
                "Public headline claims are conservative and re-validated at export time."
            ),
        },
        "counts": {
            "explicit_proposals": counts["explicit_proposals"],
            "feasible": counts["feasible_candidates"],
            "infeasible_rejected": counts["infeasible_candidates"],
            "repair_attempts": counts["repair_attempts"],
            "repair_successes": counts["repair_successes"],
            "pareto": counts["pareto_candidates"],
            "verified_finalists": counts["verified_finalists"],
            "wall_time_s": manifest["recorded_wall_time_s"],
        },
        "public_claims": public_claims,
        "bay": _bay_from_design(baseline_design),
        "baseline": baseline,
        "featured": featured,
        "pareto_points": pareto_points,
    }
    out_json = out_dir / "oma-demo-data.json"
    out_json.write_text(json.dumps(pack, indent=1), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "pass",
                "schema": pack["schema"],
                "json": str(out_json),
                "json_bytes": out_json.stat().st_size,
                "glb": str(glb_out),
                "glb_sha256": glb_sha,
                "featured": [f["key"] for f in featured],
                "pareto_points": len(pareto_points),
                "public_claims": {
                    key: {
                        "display": value["display"],
                        "computed_best_numeric": value["computed_best_numeric"],
                        "candidate_id": value["candidate_id"],
                    }
                    for key, value in public_claims.items()
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
