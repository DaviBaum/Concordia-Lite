"""Fail-closed isolated duplicate recomputation from a frozen candidate exchange."""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from concordia.geometry.primitives import polyline_length_m, route_edges
from concordia.kernel.hashing import canonical_hash
from concordia.kernel.models import (
    CandidateRecord,
    ConstraintResult,
    EvidenceItem,
    FrozenModel,
    MetricValue,
    VerificationStatus,
)
from concordia.kernel.units import Quantity, q
from concordia.representation.service_bay import ServiceSpineDesign

from .network import IndependentRoute, rebuild_routes


class VerificationTolerance(FrozenModel):
    relative_metric: float = Field(default=1e-9, gt=0.0)
    absolute_metric: float = Field(default=1e-9, gt=0.0)
    conservation: float = Field(default=1e-6, gt=0.0)
    geometry: float = Field(default=1e-9, gt=0.0)


class VerificationReport(FrozenModel):
    candidate_id: str
    candidate_hash: str
    status: VerificationStatus
    obligations: tuple[ConstraintResult, ...]
    recomputed_metrics: dict[str, Quantity]
    relative_differences: dict[str, float]
    verification_class: Literal["isolated_duplicate_recomputation"] = (
        "isolated_duplicate_recomputation"
    )
    verifier_version: str
    exchange_hash: str
    artifact_hash: str
    limitations: tuple[str, ...]


def _friction_factor(reynolds: float, relative_roughness: float) -> float:
    if reynolds < 2300.0:
        return 64.0 / reynolds
    return 0.25 / math.log10(relative_roughness / 3.7 + 5.74 / reynolds**0.9) ** 2


def _network_balance_residual(route: IndependentRoute, flow: float) -> float:
    if len(route.points) < 2 or route.status != VerificationStatus.PASS:
        return math.inf
    keys = [tuple(round(value, 9) for value in point.meters()) for point in route.points]
    balances: dict[tuple[float, ...], float] = {}
    for left, right in zip(keys, keys[1:], strict=False):
        changed_axes = sum(abs(a - b) > 1e-12 for a, b in zip(left, right, strict=True))
        if changed_axes != 1:
            return math.inf
        balances[left] = balances.get(left, 0.0) - flow
        balances[right] = balances.get(right, 0.0) + flow
    expected = {keys[0]: -flow, keys[-1]: flow}
    return max(abs(value - expected.get(node, 0.0)) for node, value in balances.items())


def _independent_metrics(
    design: ServiceSpineDesign,
) -> tuple[dict[str, Quantity], list[tuple[str, bool, str]]]:
    p = design.parameters
    flow_air = p.ventilation_flow.to("m3/s").value
    ducts = sorted(p.catalogs.ducts, key=lambda d: d.width.to("m").value * d.height.to("m").value)
    duct = ducts[-1]
    for duct_candidate in ducts:
        area = duct_candidate.width.to("m").value * duct_candidate.height.to("m").value
        if flow_air / area <= duct_candidate.maximum_velocity.to("m/s").value:
            duct = duct_candidate
            break
    flow_water = p.hydronic_flow.to("m3/s").value
    pipes = sorted(p.catalogs.pipes, key=lambda item: item.inside_diameter.to("m").value)
    pipe = pipes[-1]
    for pipe_candidate in pipes:
        diameter = pipe_candidate.inside_diameter.to("m").value
        if (
            flow_water / (math.pi * diameter**2 / 4.0)
            <= pipe_candidate.maximum_velocity.to("m/s").value
        ):
            pipe = pipe_candidate
            break
    routes = rebuild_routes(
        design,
        duct_half_extent_m=max(duct.width.to("m").value, duct.height.to("m").value) / 2.0,
        pipe_radius_m=pipe.inside_diameter.to("m").value / 2.0,
        tray_half_extent_m=p.electrical_tray_half_extent.to("m").value,
    )
    ventilation_route, hydronic_route, electrical_route = routes
    lengths = {route.system: polyline_length_m(route.points) for route in routes}
    airflow_residual = _network_balance_residual(ventilation_route, flow_air)
    hydronic_residual = _network_balance_residual(hydronic_route, flow_water)

    width, height = duct.width.to("m").value, duct.height.to("m").value
    duct_area = width * height
    duct_velocity = flow_air / duct_area
    hydraulic_diameter = 2.0 * width * height / (width + height)
    air_density = p.air_density.to("kg/m3").value
    air_viscosity = p.air_viscosity.to("Pa*s").value
    air_re = air_density * duct_velocity * hydraulic_diameter / air_viscosity
    f_air = _friction_factor(air_re, p.duct_roughness.to("m").value / hydraulic_diameter)
    air_k = 0.25 * ventilation_route.bends + 0.40 * len(ventilation_route.penetration_ids)
    air_dp = (
        (f_air * lengths["ventilation"] / hydraulic_diameter + air_k)
        * air_density
        * duct_velocity**2
        / 2.0
    )
    fan_power = flow_air * air_dp / p.fan_efficiency.si_value

    diameter = pipe.inside_diameter.to("m").value
    pipe_velocity = flow_water / (math.pi * diameter**2 / 4.0)
    water_density = p.water_density.to("kg/m3").value
    water_viscosity = p.water_viscosity.to("Pa*s").value
    water_re = water_density * pipe_velocity * diameter / water_viscosity
    f_water = _friction_factor(water_re, 1.5e-6 / diameter)
    water_k = 0.30 * hydronic_route.bends + 0.50 * len(hydronic_route.penetration_ids)
    water_dp = (
        (f_water * lengths["hydronic"] / diameter + water_k)
        * water_density
        * pipe_velocity**2
        / 2.0
    )
    pump_power = flow_water * water_dp / p.pump_efficiency.si_value

    current = (p.electrical_load.to("W").value * p.electrical_diversity_factor.si_value) / (
        math.sqrt(3.0) * p.line_voltage.to("V").value * p.power_factor.si_value
    )
    conductors = sorted(p.catalogs.conductors, key=lambda item: item.area.to("m2").value)
    conductor = conductors[-1]
    for conductor_candidate in conductors:
        resistance = (
            conductor_candidate.resistance_per_length.to("ohm/m").value * lengths["electrical"]
        )
        drop = math.sqrt(3.0) * current * resistance * p.power_factor.si_value
        if (
            current <= conductor_candidate.ampacity.to("A").value
            and drop / p.line_voltage.to("V").value <= p.maximum_voltage_drop.si_value
        ):
            conductor = conductor_candidate
            break
    resistance = conductor.resistance_per_length.to("ohm/m").value * lengths["electrical"]
    drop = math.sqrt(3.0) * current * resistance * p.power_factor.si_value
    feeder_power = 3.0 * current**2 * resistance
    tray_fill = 3.0 * conductor.area.to("m2").value / p.electrical_tray_usable_area.to("m2").value
    hours = p.annual_operating_hours.to("h").value
    energy = (fan_power + pump_power + feeder_power) * hours / 1000.0

    penetration_count = sum(len(route.penetration_ids) for route in routes)
    member = next(
        item
        for item in p.catalogs.structural
        if item.catalog_id == design.choice.structural_catalog_id
    )
    span = p.structural_span.to("m").value
    line_load = p.imposed_line_load.to("N/m").value
    demand = line_load * span**2 / 8.0
    capacity = member.moment_capacity.to("N*m").value * max(
        0.1, 1.0 - penetration_count * p.penetration_capacity_penalty.si_value
    )
    utilization = demand / capacity
    deflection = (
        5.0
        * line_load
        * span**4
        / (
            384.0
            * member.elastic_modulus.to("Pa_modulus").value
            * member.second_moment.to("m4").value
        )
    )
    member_volume = member.cross_section_area.to("m2").value * span

    shaft = next(item for item in p.shafts if item.option_id == design.choice.shaft_id)
    usable = p.gross_usable_area.to("m2").value - shaft.area_m2
    duct_surface = (
        2.0 * (width + height) * lengths["ventilation"] * (1.0 + 0.03 * ventilation_route.bends)
    )
    counts: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = {}
    if design.choice.shared_rack:
        for route in routes:
            for edge in route_edges(route.points):
                counts[edge] = counts.get(edge, 0) + 1
    rack_length = sum(math.dist(edge[0], edge[1]) for edge, count in counts.items() if count >= 2)
    lanes = {
        design.choice.ventilation_lane_id,
        design.choice.hydronic_lane_id,
        design.choice.electrical_lane_id,
    }
    unique_families = (
        (len(lanes) if design.choice.shared_rack else 3) + 1 + (1 if penetration_count else 0)
    )
    factors = p.factors
    cost = (
        duct_surface * factors.duct_cost.value
        + lengths["hydronic"] * factors.pipe_cost.value
        + lengths["electrical"] * factors.tray_cost.value
        + member_volume * factors.structure_cost.value
        + shaft.area_m2 * factors.shaft_cost.value
        + penetration_count * factors.penetration_cost.value
        + rack_length * factors.rack_cost.value
    )
    carbon = (
        duct_surface * factors.duct_carbon.value
        + lengths["hydronic"] * factors.pipe_carbon.value
        + lengths["electrical"] * factors.tray_carbon.value
        + member_volume * factors.structure_carbon.value
        + shaft.area_m2 * factors.shaft_carbon.value
        + penetration_count * factors.penetration_carbon.value
        + rack_length * factors.rack_carbon.value
    )
    checks = [
        (
            "route_continuity",
            all(route.status == VerificationStatus.PASS for route in routes),
            "All routes regenerate and remain continuous.",
        ),
        (
            "structural_utilization",
            utilization <= 1.0,
            f"Independent utilization={utilization:.6g}.",
        ),
        (
            "structural_deflection",
            deflection <= span / p.deflection_limit_ratio,
            f"Independent deflection={deflection:.6g} m.",
        ),
        (
            "airflow_conservation",
            airflow_residual <= 1e-9,
            f"Independent rebuilt-network airflow residual={airflow_residual:.6g} m3/s.",
        ),
        (
            "ventilation_velocity",
            duct_velocity <= duct.maximum_velocity.to("m/s").value,
            f"Independent duct velocity={duct_velocity:.6g} m/s.",
        ),
        (
            "hydronic_conservation",
            hydronic_residual <= 1e-9,
            f"Independent rebuilt-network hydronic residual={hydronic_residual:.6g} m3/s.",
        ),
        (
            "hydronic_velocity",
            pipe_velocity <= pipe.maximum_velocity.to("m/s").value,
            f"Independent pipe velocity={pipe_velocity:.6g} m/s.",
        ),
        (
            "electrical_ampacity",
            current <= conductor.ampacity.to("A").value,
            f"Independent current={current:.6g} A.",
        ),
        (
            "electrical_voltage_drop",
            drop / p.line_voltage.to("V").value <= p.maximum_voltage_drop.si_value,
            f"Independent voltage-drop ratio={drop / p.line_voltage.to('V').value:.6g}.",
        ),
        (
            "electrical_tray_fill",
            tray_fill <= p.maximum_tray_fill.si_value,
            f"Independent tray-fill ratio={tray_fill:.6g}.",
        ),
        (
            "factor_coverage",
            factors.supported,
            "All configured fixture factor categories are supported.",
        ),
    ]
    return {
        "modeled_cost": q(cost, "EUR"),
        "modeled_carbon_a1_a3": q(carbon, "kgCO2e"),
        "annual_distribution_energy": q(energy, "kWh"),
        "usable_area": q(usable, "m2"),
        "unique_assembly_families": q(float(unique_families), "1"),
    }, checks


def verify_candidate(
    design: ServiceSpineDesign,
    candidate: CandidateRecord,
    *,
    tolerance: VerificationTolerance | None = None,
) -> VerificationReport:
    """Verify without consuming cached optimizer analysis result objects."""

    tol = tolerance or VerificationTolerance()
    obligations: list[ConstraintResult] = []

    def obligation(
        key: str,
        passed: bool,
        message: str,
        margin: float = 1.0,
        *,
        critical: bool = True,
        unknown: bool = False,
    ) -> None:
        obligations.append(
            ConstraintResult(
                key=key,
                status=(
                    VerificationStatus.UNKNOWN
                    if unknown
                    else VerificationStatus.PASS
                    if passed
                    else VerificationStatus.FAIL
                ),
                margin=q(margin if passed else -abs(margin), "1"),
                message=message,
                evaluator="verification.independent",
                evidence_id=canonical_hash(
                    {"key": key, "candidate": candidate.candidate_id, "message": message},
                    prefix="verification-evidence",
                ),
                critical=critical,
            )
        )

    obligation(
        "canonical_design_hash",
        design.design_hash == candidate.design_hash,
        "Frozen design hash matches candidate record.",
    )
    obligation(
        "candidate_identity",
        design.candidate_id == candidate.candidate_id,
        "Content-hash candidate identity matches.",
    )
    obligation(
        "architectural_lock",
        design.protected_contract_hash == design.parameters.protected_contract_hash,
        "Protected architectural contract matches frozen baseline.",
    )
    evidence_ids = {item.evidence_id for item in candidate.evidence}
    evidence_hashes_valid = bool(candidate.evidence) and all(
        item.evidence_id == item.artifact_hash
        and item.artifact_hash
        == canonical_hash(
            {
                "kind": item.kind,
                "formula": item.formula,
                "inputs": item.inputs,
                "assumptions": item.assumptions,
                "validity_domain": item.validity_domain,
                "fidelity": item.fidelity,
                "evaluator": item.evaluator,
                "evaluator_version": item.evaluator_version,
            },
            prefix="evidence",
        )
        for item in candidate.evidence
    )
    obligation(
        "evidence_artifact_hashes",
        evidence_hashes_valid,
        "Every frozen evidence record has a matching canonical artifact hash.",
    )
    referenced_evidence = {item.evidence_id for item in candidate.metrics}
    referenced_evidence.update(item.evidence_id for item in candidate.constraints)
    obligation(
        "evidence_references_complete",
        referenced_evidence <= evidence_ids,
        "Every metric and constraint references a frozen evidence artifact.",
    )
    critical_unknown = any(
        item.critical
        and item.status in (VerificationStatus.UNKNOWN, VerificationStatus.NOT_MODELED)
        for item in candidate.constraints
    )
    obligation(
        "critical_evidence_complete",
        not critical_unknown,
        (
            "No modeled critical obligation is unknown."
            if not critical_unknown
            else "At least one modeled critical obligation is unknown or not modeled."
        ),
        unknown=critical_unknown,
    )

    recomputed, independent_checks = _independent_metrics(design)
    for key, passed, message in independent_checks:
        if key == "factor_coverage" and not passed:
            obligation(
                key,
                False,
                "Cost/carbon factors are unsupported; proxy objectives are excluded from "
                "headline claims.",
                critical=False,
                unknown=True,
            )
        else:
            obligation(key, passed, message)
    stored = {metric.key: metric.value for metric in candidate.metrics}
    differences: dict[str, float] = {}
    for key, actual in recomputed.items():
        if key not in stored or stored[key].dimension != actual.dimension:
            differences[key] = math.inf
            obligation(
                f"metric_reconciliation:{key}",
                False,
                f"Stored metric {key} is missing or dimensionally incompatible.",
            )
            continue
        expected = stored[key].si_value
        difference = abs(actual.si_value - expected) / max(abs(expected), tol.absolute_metric)
        differences[key] = difference
        passed = (
            difference <= tol.relative_metric
            or abs(actual.si_value - expected) <= tol.absolute_metric
        )
        obligation(
            f"metric_reconciliation:{key}",
            passed,
            f"Independent relative difference for {key} is {difference:.3e}.",
            max(tol.relative_metric - difference, tol.absolute_metric),
        )
    critical_statuses = {item.status for item in obligations if item.critical}
    if VerificationStatus.FAIL in critical_statuses:
        status = VerificationStatus.FAIL
    elif VerificationStatus.UNKNOWN in critical_statuses:
        status = VerificationStatus.UNKNOWN
    elif VerificationStatus.NOT_MODELED in critical_statuses:
        status = VerificationStatus.NOT_MODELED
    else:
        status = VerificationStatus.PASS
    exchange_hash = canonical_hash(
        {"design": design, "candidate_id": candidate.candidate_id}, prefix="exchange"
    )
    payload: dict[str, Any] = {
        "candidate_id": candidate.candidate_id,
        "candidate_hash": candidate.design_hash,
        "status": status,
        "obligations": obligations,
        "recomputed_metrics": recomputed,
        "relative_differences": differences,
        "verification_class": "isolated_duplicate_recomputation",
        "verifier_version": "1.2.0",
        "exchange_hash": exchange_hash,
        "limitations": (
            "Numerical implementation verification for a conceptual analytical model.",
            "Isolated duplicate recomputation at the same analytical fidelity; not F3 validation.",
            "No measured-building physical validation or code-compliance conclusion.",
        ),
    }
    return VerificationReport(
        candidate_id=candidate.candidate_id,
        candidate_hash=candidate.design_hash,
        status=status,
        obligations=tuple(obligations),
        recomputed_metrics=recomputed,
        relative_differences=differences,
        verification_class="isolated_duplicate_recomputation",
        verifier_version="1.2.0",
        exchange_hash=exchange_hash,
        artifact_hash=canonical_hash(payload, prefix="verification"),
        limitations=(
            "Numerical implementation verification for a conceptual analytical model.",
            "Isolated duplicate recomputation at the same analytical fidelity; not F3 validation.",
            "No measured-building physical validation or code-compliance conclusion.",
        ),
    )


def verify_frozen_candidate_exchange(
    design: ServiceSpineDesign,
    candidate: CandidateRecord,
    *,
    timeout_s: float = 120.0,
) -> VerificationReport:
    """Round-trip a frozen exchange through an isolated verifier process."""

    with tempfile.TemporaryDirectory(prefix="concordia-verification-") as temporary:
        exchange_directory = Path(temporary)
        design_path = exchange_directory / "design.json"
        candidate_path = exchange_directory / "candidate.json"
        report_path = exchange_directory / "report.json"
        design_path.write_text(
            json.dumps(design.model_dump(mode="json"), sort_keys=True, separators=(",", ":")),
            encoding="utf-8",
        )
        candidate_path.write_text(
            json.dumps(candidate.model_dump(mode="json"), sort_keys=True, separators=(",", ":")),
            encoding="utf-8",
        )
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "concordia.verification.worker",
                str(design_path),
                str(candidate_path),
                str(report_path),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip() or "no worker output"
            raise RuntimeError(f"isolated verifier process failed: {detail}")
        report = VerificationReport.model_validate(_read_json(report_path))
        if report.candidate_id != candidate.candidate_id:
            raise RuntimeError("isolated verifier returned a report for a different candidate")
        return report


def _safe_identifier(identifier: str, *, label: str) -> str:
    if not identifier or identifier in {".", ".."}:
        raise ValueError(f"{label} cannot be empty or relative")
    if any(token in identifier for token in ("/", "\\", "..")):
        raise ValueError(f"unsafe {label}: {identifier!r}")
    return identifier


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"required frozen verification artifact is missing: {path}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in frozen verification artifact: {path}") from exc


def _resolve_run_directory(runs_root: Path, run: str) -> Path:
    root = Path(runs_root).resolve()
    safe_run = _safe_identifier(run, label="run ID")
    direct = (root / safe_run).resolve()
    prefixed = (root / f"run_{safe_run}").resolve()
    directory = direct if direct.is_dir() else prefixed
    if not directory.is_dir() or root not in directory.parents:
        raise FileNotFoundError(f"sealed run does not exist below {root}: {run!r}")
    return directory


def _verify_artifact_inventory(directory: Path, manifest: dict[str, Any]) -> frozenset[str]:
    expected_hash = manifest.get("artifact_inventory_sha256")
    expected_count = manifest.get("artifact_inventory_count")
    if not isinstance(expected_hash, str) or len(expected_hash) != 64:
        raise ValueError("sealed artifact inventory hash is absent or malformed")
    if any(character not in "0123456789abcdef" for character in expected_hash):
        raise ValueError("sealed artifact inventory hash is not lowercase hexadecimal")
    inventory_path = directory / "artifact_inventory.json"
    if not inventory_path.is_file():
        raise ValueError("sealed artifact inventory is missing")
    encoded = inventory_path.read_bytes()
    if hashlib.sha256(encoded).hexdigest() != expected_hash:
        raise ValueError("sealed artifact inventory hash does not match the manifest")
    try:
        inventory = json.loads(encoded)
    except json.JSONDecodeError as exc:
        raise ValueError("sealed artifact inventory is invalid JSON") from exc
    records = inventory.get("artifacts") if isinstance(inventory, dict) else None
    if not isinstance(records, list) or expected_count != len(records):
        raise ValueError("sealed artifact inventory records/count are malformed")
    root = directory.resolve()
    seen_paths: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("sealed artifact inventory record is not an object")
        relative = record.get("path")
        byte_size = record.get("byte_size")
        expected_artifact_hash = record.get("sha256")
        if not isinstance(relative, str) or not isinstance(byte_size, int):
            raise ValueError("sealed artifact inventory identity is malformed")
        if not isinstance(expected_artifact_hash, str) or len(expected_artifact_hash) != 64:
            raise ValueError("sealed artifact inventory digest is malformed")
        if any(character not in "0123456789abcdef" for character in expected_artifact_hash):
            raise ValueError("sealed artifact digest is not lowercase hexadecimal")
        normalized = Path(relative).as_posix()
        if normalized != relative or relative in seen_paths:
            raise ValueError("sealed artifact path is noncanonical or duplicated")
        seen_paths.add(relative)
        artifact = (root / relative).resolve()
        if root not in artifact.parents or not artifact.is_file():
            raise ValueError(f"sealed artifact is missing or unsafe: {relative}")
        if artifact.stat().st_size != byte_size:
            raise ValueError(f"sealed artifact byte size changed: {relative}")
        digest = hashlib.sha256()
        with artifact.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        if digest.hexdigest() != expected_artifact_hash:
            raise ValueError(f"sealed artifact hash changed: {relative}")
    actual_paths = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
        and path.relative_to(root).as_posix()
        not in {"artifact_inventory.json", "run_manifest.json"}
        and not path.relative_to(root).as_posix().startswith(("reports/", "screenshots/", "logs/"))
    }
    if seen_paths != actual_paths:
        raise ValueError("sealed artifact inventory does not exactly cover core artifacts")
    return frozenset(seen_paths)


def _reconstruct_candidate(
    projection: dict[str, Any], directory: Path, design: ServiceSpineDesign
) -> CandidateRecord:
    metrics_payload = _read_json(directory / "metrics.json")
    constraints_payload = _read_json(directory / "constraints.json")
    evidence_payload = _read_json(directory / "evidence.json")
    diff_payload = _read_json(directory / "diff.json")
    if not isinstance(metrics_payload, dict):
        raise ValueError("frozen candidate metrics must be a JSON object")
    evidence = tuple(EvidenceItem.model_validate(item) for item in evidence_payload)
    evidence_by_id = {item.evidence_id: item for item in evidence}
    metrics: list[MetricValue] = []
    for key, item in metrics_payload.items():
        if not isinstance(item, dict):
            raise ValueError(f"frozen metric {key!r} must be a JSON object")
        evidence_item = evidence_by_id.get(str(item.get("evidence_id")))
        metrics.append(
            MetricValue.model_validate(
                {
                    "key": key,
                    "value": {"value": item["value"], "unit": item["unit"]},
                    "label": item["label"],
                    "fidelity": item["fidelity"],
                    "evaluator": (
                        evidence_item.evaluator if evidence_item else "frozen_bundle_projection"
                    ),
                    "evaluator_version": (
                        evidence_item.evaluator_version if evidence_item else "unknown"
                    ),
                    "evidence_id": item["evidence_id"],
                    "uncertainty": item.get("uncertainty"),
                    "model_scope": item.get("model_scope", "frozen bundle projection"),
                }
            )
        )
    return CandidateRecord.model_validate(
        {
            "candidate_id": projection["candidate_id"],
            "parent_id": projection.get("parent_id"),
            "design_hash": design.design_hash,
            "status": projection["status"],
            "fidelity": projection["fidelity"],
            "topology_family": projection["topology_family"],
            "verification_status": projection["verification_status"],
            "transformations": diff_payload.get("transformations", []),
            "metrics": metrics,
            "constraints": constraints_payload,
            "evidence": evidence,
            "failure_reasons": (),
            "design": design.model_dump(mode="json"),
        }
    )


def verify_bundle_candidate(runs_root: Path, run: str, candidate: str) -> VerificationReport:
    """Reload one candidate solely from a completed portable run and verify it.

    Both identifiers are treated as opaque path components and traversal is rejected.
    A sealed bundle is never mutated; callers may persist the returned report elsewhere.
    """

    directory = _resolve_run_directory(runs_root, run)
    candidate_id = _safe_identifier(candidate, label="candidate ID")
    manifest = _read_json(directory / "run_manifest.json")
    if not isinstance(manifest, dict) or manifest.get("state") != "completed":
        raise ValueError("bundle verification requires a completed sealed run")
    if manifest.get("run_id") != directory.name:
        raise ValueError("sealed manifest run ID does not match its directory")
    inventoried_paths = _verify_artifact_inventory(directory, manifest)

    projections = _read_json(directory / "candidates.json")
    if not isinstance(projections, list):
        raise ValueError("frozen candidates index must be a JSON array")
    matches = [item for item in projections if item.get("candidate_id") == candidate_id]
    if len(matches) != 1:
        raise FileNotFoundError(f"candidate {candidate_id!r} is not unique in run {run!r}")
    candidate_directory = (directory / "candidates" / candidate_id.replace(":", "_")).resolve()
    if directory not in candidate_directory.parents or not candidate_directory.is_dir():
        raise FileNotFoundError(f"frozen candidate directory is missing: {candidate_id!r}")

    candidate_prefix = candidate_directory.relative_to(directory).as_posix()
    required_candidate_artifacts = {
        f"{candidate_prefix}/{name}"
        for name in (
            "candidate.json",
            "constraints.json",
            "design.json",
            "diff.json",
            "evidence.json",
            "metrics.json",
        )
    }
    missing_inventory_entries = required_candidate_artifacts - inventoried_paths
    if missing_inventory_entries:
        raise ValueError(
            "sealed artifact inventory omits required frozen candidate artifacts: "
            f"{sorted(missing_inventory_entries)}"
        )

    design_payload = _read_json(candidate_directory / "design.json")
    design = ServiceSpineDesign.model_validate(design_payload)
    if design.parameters.source_hash != manifest.get("source_hash"):
        raise ValueError("candidate source hash does not match the sealed run manifest")
    full_candidate_path = candidate_directory / "candidate.json"
    frozen_candidate = CandidateRecord.model_validate(_read_json(full_candidate_path))
    if frozen_candidate.candidate_id != candidate_id:
        raise ValueError("frozen candidate payload does not match the requested candidate ID")
    embedded_design = ServiceSpineDesign.model_validate(frozen_candidate.design)
    if embedded_design.design_hash != design.design_hash:
        raise ValueError("candidate.json design does not match the frozen design.json")

    return verify_candidate(design, frozen_candidate)
