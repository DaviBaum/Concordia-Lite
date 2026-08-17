"""Portable immutable run bundle and frozen frontend projection."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING, Any

from concordia.kernel.hashing import canonical_hash
from concordia.kernel.models import CandidateRecord, FrozenModel

if TYPE_CHECKING:
    from concordia.optimization.campaign import CampaignResult


_HTTP_URL = re.compile(r"https?://[^\s<>\"',;]+", re.IGNORECASE)
_WINDOWS_DRIVE_PATH = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]")
_WINDOWS_UNC_PATH = re.compile(r"\\\\[^\\/\s]+[\\/][^\\/\s]+")
_POSIX_PATH_TOKEN = re.compile(r"(?<![\w:/])/(?:[^/\s]+/)+[^/\s]+")


class RunBundlePaths(FrozenModel):
    run_directory: Path
    demo_bundle: Path
    manifest: Path
    events: Path
    parquet_available: bool


def _jsonable(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=False)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(item) for item in value]
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(_jsonable(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False),
        encoding="utf-8",
    )
    temporary.replace(path)


def _safe_id(identifier: str) -> str:
    return identifier.replace(":", "_").replace("/", "_").replace("\\", "_")


def _assert_portable_data(value: Any, *, location: str = "bundle") -> None:
    """Reject machine-local or traversing paths before any run bytes are written."""

    if isinstance(value, Mapping):
        for key, item in value.items():
            _assert_portable_data(str(key), location=f"{location}.<key>")
            _assert_portable_data(item, location=f"{location}.{key}")
        return
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for index, item in enumerate(value):
            _assert_portable_data(item, location=f"{location}[{index}]")
        return
    if not isinstance(value, str):
        return

    candidate = value.strip()
    if not candidate:
        return
    without_http_urls = _HTTP_URL.sub("", candidate).strip()
    normalized = without_http_urls.replace("\\", "/")
    if ".." in normalized.split("/"):
        raise ValueError(f"non-portable path traversal at {location}")
    if (
        "file://" in without_http_urls.lower()
        or without_http_urls.startswith("\\")
        or PureWindowsPath(without_http_urls).is_absolute()
        or PurePosixPath(without_http_urls).is_absolute()
        or _WINDOWS_DRIVE_PATH.search(without_http_urls)
        or _WINDOWS_UNC_PATH.search(without_http_urls)
        or _POSIX_PATH_TOKEN.search(without_http_urls)
    ):
        raise ValueError(f"non-portable absolute path at {location}")


def _direct_parent_transformations(candidate: CandidateRecord) -> tuple[Any, ...]:
    """Return only the delta from the declared parent, retaining full lineage elsewhere."""

    if candidate.parent_id is None:
        return ()
    repairs = tuple(
        record for record in candidate.transformations if record.repair_of == candidate.parent_id
    )
    return repairs if repairs else candidate.transformations


def _build_artifact_inventory(run_directory: Path) -> tuple[dict[str, Any], str]:
    excluded = {"artifact_inventory.json", "run_manifest.json"}
    records = []
    for path in sorted(item for item in run_directory.rglob("*") if item.is_file()):
        relative = path.relative_to(run_directory).as_posix()
        if relative in excluded or relative.startswith(("reports/", "screenshots/", "logs/")):
            continue
        records.append(
            {
                "path": relative,
                "byte_size": path.stat().st_size,
                "sha256": _sha256_file(path),
            }
        )
    payload = {
        "schema_version": "concordia-lite.artifact-inventory.v1",
        "scope": (
            "Immutable computational artifacts, including the portable projection. The manifest, "
            "inventory itself, and post-run reports/screenshots/logs are excluded to avoid "
            "circular hashes."
        ),
        "artifacts": records,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    return payload, hashlib.sha256(encoded).hexdigest()


def _candidate_metrics(candidate: CandidateRecord) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for metric in candidate.metrics:
        item: dict[str, Any] = {
            "value": metric.value.value,
            "unit": metric.value.unit,
            "label": metric.label,
            "fidelity": metric.fidelity.value,
            "evidence_id": metric.evidence_id,
            "model_scope": metric.model_scope,
        }
        if metric.uncertainty is not None:
            item["uncertainty"] = metric.uncertainty.model_dump(mode="json")
        result[metric.key] = item
    return result


def _candidate_projection(
    candidate: CandidateRecord,
    *,
    baseline_geometry_available: bool = False,
    verification_artifact_hash: str | None = None,
    pareto_member: bool = False,
) -> dict[str, Any]:
    engineering_feasible = all(
        not constraint.critical or constraint.status.value != "fail"
        for constraint in candidate.constraints
    )
    geometry = (
        {
            "status": "available",
            "capability": "source baseline visualization only",
            "path": "baseline/baseline_geometry.glb",
            "semantic_sidecar": "baseline/baseline_geometry.semantic.json",
        }
        if baseline_geometry_available
        else {
            "status": "not_available",
            "reason": (
                "No source-derived GLB was supplied to the engineering campaign; "
                "no placeholder geometry is fabricated."
            ),
        }
    )
    payload: dict[str, Any] = {
        "candidate_id": candidate.candidate_id,
        "design_hash": candidate.design_hash,
        "engineering_feasible": engineering_feasible,
        "pareto_member": pareto_member,
        "status": candidate.status.value,
        "fidelity": candidate.fidelity.value,
        "topology_family": candidate.topology_family,
        "verification_status": candidate.verification_status.value,
        "verification_artifact_hash": verification_artifact_hash,
        "metrics": _candidate_metrics(candidate),
        "constraints": [item.model_dump(mode="json") for item in candidate.constraints],
        "failure_reasons": list(candidate.failure_reasons),
        "geometry": geometry,
        "parent_id": candidate.parent_id,
        "transformations": [item.model_dump(mode="json") for item in candidate.transformations],
    }
    return payload


def _write_parquet_tables(run_directory: Path, result: CampaignResult) -> bool:
    try:
        import pyarrow as pa  # type: ignore[import-untyped]
        import pyarrow.parquet as pq  # type: ignore[import-untyped]
    except (ImportError, ModuleNotFoundError):
        _write_json(
            run_directory / "parquet_unavailable.json",
            {
                "status": "not_written",
                "reason": "PyArrow is unavailable in this environment.",
                "json_fallbacks": [
                    "candidates.json",
                    "objectives.json",
                    "constraints.json",
                    "pareto.json",
                    "analyses.json",
                ],
            },
        )
        return False
    candidate_rows = [
        {
            "candidate_id": item.candidate_id,
            "parent_id": item.parent_id,
            "status": item.status.value,
            "fidelity": item.fidelity.value,
            "topology_family": item.topology_family,
            "verification_status": item.verification_status.value,
            "design_hash": item.design_hash,
        }
        for item in result.candidates
    ]
    objective_rows = [
        {
            "candidate_id": candidate.candidate_id,
            "metric": metric.key,
            "value": metric.value.value,
            "unit": metric.value.unit,
            "fidelity": metric.fidelity.value,
            "evidence_id": metric.evidence_id,
        }
        for candidate in result.candidates
        for metric in candidate.metrics
    ]
    constraint_rows = [
        {
            "candidate_id": candidate.candidate_id,
            "constraint": constraint.key,
            "status": constraint.status.value,
            "margin_value": constraint.margin.value if constraint.margin else None,
            "margin_unit": constraint.margin.unit if constraint.margin else None,
            "critical": constraint.critical,
            "evidence_id": constraint.evidence_id,
        }
        for candidate in result.candidates
        for constraint in candidate.constraints
    ]
    pareto_rows = [
        {"candidate_id": candidate_id, "pareto": True}
        for candidate_id in result.pareto_candidate_ids
    ]
    analysis_rows = [
        {
            "candidate_id": candidate.candidate_id,
            "evaluator": evidence.evaluator,
            "evaluator_version": evidence.evaluator_version,
            "fidelity": evidence.fidelity.value,
            "evidence_id": evidence.evidence_id,
            "artifact_hash": evidence.artifact_hash,
        }
        for candidate in result.candidates
        for evidence in candidate.evidence
    ]
    for filename, rows in (
        ("candidates.parquet", candidate_rows),
        ("objectives.parquet", objective_rows),
        ("constraints.parquet", constraint_rows),
        ("pareto.parquet", pareto_rows),
        ("analyses.parquet", analysis_rows),
    ):
        table = pa.Table.from_pylist(rows)
        pq.write_table(table, run_directory / filename)
    return True


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_provenance_payload(
    result: CampaignResult,
    *,
    packaged_artifacts: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the portable licensing and source-identity record for a run.

    The BIM4LCA record is intentionally explicit instead of relying on prose in the
    parameter attribution. Synthetic fixtures carry a separate Apache-2.0 boundary.
    """

    observations = result.parameters.source_observations
    is_bim4lca = "bim4lca" in result.parameters.source_kind.lower()
    common: dict[str, Any] = {
        "schema_version": "concordia-lite.source-provenance.v1",
        "source_hash": result.parameters.source_hash,
        "source_kind": result.parameters.source_kind,
        "building_name": result.parameters.building_name,
        "attribution": result.parameters.attribution,
        "status": result.parameters.source_status,
        "optimization_qualification": result.parameters.optimization_qualification,
        "limitations": list(result.parameters.limitations),
        "source_federation": _jsonable(observations.get("source_federation", [])),
        "detailed_evidence": _jsonable(observations.get("detailed_evidence")),
        "packaged_artifacts": packaged_artifacts or {},
    }
    if is_bim4lca:
        common.update(
            {
                "source_boundary": "CC-BY-SA-4.0 BIM4LCA source and derived adaptations",
                "publisher": "Nordic Innovation",
                "copyright_holder": "Nordic Innovation",
                "copyright_year": 2024,
                "model_authors_from_official_appendix": {
                    "architectural_ifc_and_site": [
                        "Joona Lukka",
                        "Elli Wendelin",
                        "Pekka Tuominen",
                    ],
                    "structural_ifc": ["Minna Salonsaari"],
                    "hvac_and_electrical_ifc": [
                        "Johanna Härkönen",
                        "Sofia Öhman",
                        "Marko Mielty",
                        "Markus Järvenpää",
                    ],
                },
                "access_date": "2026-08-16",
                "license": {
                    "spdx": "CC-BY-SA-4.0",
                    "name": "Creative Commons Attribution-ShareAlike 4.0 International",
                    "url": "https://creativecommons.org/licenses/by-sa/4.0/",
                    "legal_code_url": (
                        "https://creativecommons.org/licenses/by-sa/4.0/legalcode.txt"
                    ),
                },
                "source_urls": {
                    "landing_page": (
                        "https://www.nordicsustainableconstruction.com/knowledge/2024/"
                        "august/bim4lca-files"
                    ),
                    "report_chapter": (
                        "https://pub.norden.org/us2024-439/"
                        "8-bim-models-supporting-the-bim-based-building-lca.html"
                    ),
                    "official_appendix": "https://pub.norden.org/us2024-439/appendix.html",
                    "architecture_archive": (
                        "https://www.nordicsustainableconstruction.com/Media/"
                        "638593249820446520/ARCH.zip"
                    ),
                    "structural_archive": (
                        "https://www.nordicsustainableconstruction.com/Media/"
                        "638615141390369983/STRUCTURAL.zip"
                    ),
                    "hvac_archive": (
                        "https://www.nordicsustainableconstruction.com/Media/"
                        "638596535832776143/HVAC.zip"
                    ),
                },
                "modifications": [
                    "Exact permit-phase source members were selectively extracted.",
                    (
                        "The normalized analytical baseline and semantic sidecars are "
                        "derived adaptations."
                    ),
                    (
                        "The packaged GLB is a budget-truncated visualization only and is not "
                        "engineering geometry coverage."
                    ),
                    (
                        "Service-spine parameters not observed in BIM4LCA are explicitly "
                        "unqualified analytical proxy assumptions."
                    ),
                ],
            }
        )
    else:
        common.update(
            {
                "source_boundary": (
                    "Project-authored synthetic analytical fixture; no BIM4LCA geometry copied"
                ),
                "publisher": "Concordia-Lite contributors",
                "copyright_holder": "Concordia-Lite contributors",
                "copyright_year": 2026,
                "access_date": None,
                "license": {
                    "spdx": "Apache-2.0",
                    "name": "Apache License 2.0",
                    "url": "https://www.apache.org/licenses/LICENSE-2.0",
                },
                "source_urls": {},
                "modifications": [],
            }
        )
    return common


def _copy_portable_source_support(
    result: CampaignResult, run_directory: Path
) -> dict[str, dict[str, Any]]:
    """Copy license/evidence support into the sealed, hash-inventoried run."""

    repository_root = Path(__file__).resolve().parents[3]
    source_directory = run_directory / "source"
    source_directory.mkdir()
    is_bim4lca = "bim4lca" in result.parameters.source_kind.lower()
    license_source = (
        repository_root / "data" / "licenses" / "CC-BY-SA-4.0.txt"
        if is_bim4lca
        else repository_root / "LICENSE"
    )
    if not license_source.is_file():
        raise ValueError(f"portable source license file is missing: {license_source.name}")
    license_target = source_directory / "LICENSE.txt"
    shutil.copyfile(license_source, license_target)
    packaged: dict[str, dict[str, Any]] = {
        "license_text": {
            "path": "source/LICENSE.txt",
            "byte_size": license_target.stat().st_size,
            "sha256": _sha256_file(license_target),
        }
    }
    detailed = result.parameters.source_observations.get("detailed_evidence")
    if is_bim4lca and isinstance(detailed, dict):
        source_value = detailed.get("path")
        expected_hash = detailed.get("sha256")
        if not isinstance(source_value, str) or not isinstance(expected_hash, str):
            raise ValueError("BIM4LCA detailed evidence requires a portable path and sha256")
        evidence_source = (repository_root / source_value).resolve()
        if repository_root not in evidence_source.parents or not evidence_source.is_file():
            raise ValueError("BIM4LCA detailed evidence path is missing or escapes the repository")
        if _sha256_file(evidence_source) != expected_hash:
            raise ValueError("BIM4LCA detailed evidence hash differs from frozen metadata")
        evidence_target = source_directory / "service_spine_source_evidence.json"
        shutil.copyfile(evidence_source, evidence_target)
        packaged["detailed_evidence"] = {
            "path": "source/service_spine_source_evidence.json",
            "byte_size": evidence_target.stat().st_size,
            "sha256": _sha256_file(evidence_target),
        }
        provenance_source = repository_root / "data" / "provenance" / "bim4lca.yaml"
        if not provenance_source.is_file():
            raise ValueError("canonical BIM4LCA provenance YAML is missing")
        provenance_target = source_directory / "bim4lca.provenance.yaml"
        shutil.copyfile(provenance_source, provenance_target)
        packaged["canonical_provenance"] = {
            "path": "source/bim4lca.provenance.yaml",
            "byte_size": provenance_target.stat().st_size,
            "sha256": _sha256_file(provenance_target),
        }
    notice = _source_provenance_payload(result, packaged_artifacts=packaged)
    notice_lines = [
        str(notice["building_name"]),
        str(notice["attribution"]),
        f"Source boundary: {notice['source_boundary']}",
        f"License: {notice['license']['spdx']} ({notice['license']['url']})",
    ]
    if is_bim4lca:
        notice_lines.extend(
            [
                "Copyright: © 2024 Nordic Innovation",
                f"Access date: {notice['access_date']}",
                "Modifications and limitations:",
                *(f"- {item}" for item in notice["modifications"]),
            ]
        )
    notice_target = source_directory / "NOTICE.txt"
    notice_target.write_text("\n".join(notice_lines) + "\n", encoding="utf-8")
    packaged["notice"] = {
        "path": "source/NOTICE.txt",
        "byte_size": notice_target.stat().st_size,
        "sha256": _sha256_file(notice_target),
    }
    return packaged


def _verified_source_artifact(
    metadata: dict[str, Any], *, label: str, repository_root: Path
) -> Path:
    path_value = metadata.get("path")
    expected_hash = metadata.get("sha256")
    expected_size = metadata.get("byte_size")
    if not isinstance(path_value, str) or not isinstance(expected_hash, str):
        raise ValueError(f"baseline {label} metadata requires path and sha256")
    valid_hash = len(expected_hash) == 64 and all(
        char in "0123456789abcdef" for char in expected_hash
    )
    if not valid_hash:
        raise ValueError(f"baseline {label} sha256 must be 64 lowercase hexadecimal characters")
    source = (repository_root / Path(path_value)).resolve()
    if repository_root not in source.parents or not source.is_file():
        raise ValueError(f"baseline {label} path escapes the repository or is missing")
    actual_size = source.stat().st_size
    if not isinstance(expected_size, int) or actual_size != expected_size:
        raise ValueError(
            f"baseline {label} byte size mismatch: expected {expected_size}, got {actual_size}"
        )
    actual_hash = _sha256_file(source)
    if actual_hash != expected_hash:
        raise ValueError(
            f"baseline {label} hash mismatch: expected {expected_hash}, got {actual_hash}"
        )
    return source


def _package_baseline_geometry(result: CampaignResult, baseline_directory: Path) -> bool:
    metadata = result.parameters.source_observations.get("baseline_geometry")
    status_path = baseline_directory / "geometry_status.json"
    if not isinstance(metadata, dict) or metadata.get("capability") != "visualized_only":
        coverage_note = (
            metadata.get("coverage_note")
            if isinstance(metadata, dict)
            else "No source-derived baseline GLB was supplied to this campaign."
        )
        _write_json(
            status_path,
            {
                "status": "not_available",
                "reason": coverage_note,
                "capability": "engineering results only",
            },
        )
        return False
    geometry = metadata.get("geometry")
    sidecar = metadata.get("semantic_sidecar")
    if not isinstance(geometry, dict) or not isinstance(sidecar, dict):
        raise ValueError(
            "visualized baseline geometry requires hashed geometry and sidecar records"
        )
    repository_root = Path(__file__).resolve().parents[3]
    geometry_source = _verified_source_artifact(
        geometry, label="geometry", repository_root=repository_root
    )
    sidecar_source = _verified_source_artifact(
        sidecar, label="semantic sidecar", repository_root=repository_root
    )
    if geometry.get("glb_header_valid") is not True:
        raise ValueError("baseline geometry metadata does not certify a valid GLB header")
    with geometry_source.open("rb") as handle:
        if handle.read(4) != b"glTF":
            raise ValueError("baseline geometry bytes do not contain a GLB header")
    try:
        json.loads(sidecar_source.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("baseline semantic sidecar is not valid UTF-8 JSON") from exc
    geometry_target = baseline_directory / "baseline_geometry.glb"
    sidecar_target = baseline_directory / "baseline_geometry.semantic.json"
    shutil.copyfile(geometry_source, geometry_target)
    shutil.copyfile(sidecar_source, sidecar_target)
    if _sha256_file(geometry_target) != geometry["sha256"]:
        raise ValueError("packaged baseline geometry failed post-copy hash verification")
    if _sha256_file(sidecar_target) != sidecar["sha256"]:
        raise ValueError("packaged baseline sidecar failed post-copy hash verification")
    _write_json(
        status_path,
        {
            **metadata,
            "status": "available",
            "capability": "source baseline visualization only",
            "geometry": {**geometry, "path": "baseline_geometry.glb"},
            "semantic_sidecar": {
                **sidecar,
                "path": "baseline_geometry.semantic.json",
            },
        },
    )
    return True


def _demo_bundle(
    result: CampaignResult,
    *,
    baseline_geometry_available: bool = False,
    source_provenance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    verification_by_candidate = {
        report.candidate_id: report for report in result.verification_reports
    }
    evidence: dict[str, dict[str, Any]] = {}
    bindings: dict[str, list[dict[str, Any]]] = {}
    reconciliation_status: dict[tuple[str, str], str] = {}
    for report in result.verification_reports:
        for obligation in report.obligations:
            prefix = "metric_reconciliation:"
            if obligation.key.startswith(prefix):
                reconciliation_status[
                    (report.candidate_id, obligation.key.removeprefix(prefix))
                ] = obligation.status.value
    for candidate in result.candidates:
        for item in candidate.evidence:
            evidence_payload = item.model_dump(mode="json")
            existing = evidence.setdefault(item.evidence_id, evidence_payload)
            if existing.get("artifact_hash") != evidence_payload.get("artifact_hash"):
                raise ValueError(
                    f"evidence ID collision with different payload: {item.evidence_id}"
                )
            bindings.setdefault(item.evidence_id, [])
        referenced: set[str] = set()
        for metric in candidate.metrics:
            referenced.add(metric.evidence_id)
            bindings.setdefault(metric.evidence_id, []).append(
                {
                    "candidate_id": candidate.candidate_id,
                    "kind": "metric",
                    "key": metric.key,
                    "unit": metric.value.unit,
                    "status": reconciliation_status.get(
                        (candidate.candidate_id, metric.key), "unknown"
                    ),
                }
            )
        for constraint in candidate.constraints:
            referenced.add(constraint.evidence_id)
            bindings.setdefault(constraint.evidence_id, []).append(
                {
                    "candidate_id": candidate.candidate_id,
                    "kind": "constraint",
                    "key": constraint.key,
                    "unit": (
                        constraint.margin.unit
                        if constraint.margin is not None
                        else "not_applicable"
                    ),
                    "status": constraint.status.value,
                }
            )
        for item in candidate.evidence:
            if item.evidence_id not in referenced:
                bindings[item.evidence_id].append(
                    {
                        "candidate_id": candidate.candidate_id,
                        "kind": "calculation",
                        "key": item.kind,
                        "unit": "not_applicable",
                        "status": "unknown",
                    }
                )
    missing_evidence = sorted(set(bindings) - set(evidence))
    if missing_evidence:
        raise ValueError(f"candidate references missing evidence payloads: {missing_evidence}")
    claims_by_artifact: dict[str, list[str]] = {}
    for claim in result.claims:
        for artifact in claim.artifacts:
            claims_by_artifact.setdefault(artifact, []).append(claim.claim_id)
    status_rank = {"fail": 0, "unknown": 1, "not_modeled": 1, "pass": 2}
    for evidence_id, payload in evidence.items():
        rows = sorted(
            bindings.get(evidence_id, []),
            key=lambda row: (row["candidate_id"], row["kind"], row["key"]),
        )
        candidate_ids = sorted({str(row["candidate_id"]) for row in rows})
        metric_keys = sorted({str(row["key"]) for row in rows if row.get("kind") == "metric"})
        units = sorted({str(row["unit"]) for row in rows if row.get("unit") is not None})
        statuses = [str(row["status"]) for row in rows]
        aggregate_status = (
            min(statuses, key=lambda status: status_rank.get(status, 1)) if statuses else "unknown"
        )
        payload.update(
            {
                "bindings": rows,
                "candidate_id": candidate_ids[0] if len(candidate_ids) == 1 else None,
                "metric_key": metric_keys[0] if len(metric_keys) == 1 else None,
                "unit": units[0] if len(units) == 1 else "mixed" if units else None,
                "source": result.parameters.source_hash,
                "solver_version": payload.get("evaluator_version"),
                "status": aggregate_status,
                "claim_ids": sorted(claims_by_artifact.get(evidence_id, [])),
            }
        )
    source_qualified = result.parameters.optimization_qualification == "qualified"
    factors_supported = result.parameters.factors.supported
    hydronic_label = (
        "conceptual hydronic distribution"
        if source_qualified
        else "analytical hydronic proxy; source eligibility evidence unqualified"
    )
    structure_label = (
        "conceptual timber structure"
        if source_qualified
        else "analytical timber-structure proxy; not source-member optimization"
    )
    ventilation_label = (
        "ventilation distribution"
        if source_qualified
        else "analytical ventilation proxy; source routes visualized only"
    )
    electrical_label = (
        "conceptual major electrical distribution"
        if source_qualified
        else "analytical electrical proxy; source routes visualized only"
    )
    cost_carbon_label = (
        "modeled quantities with supported cost/carbon factors"
        if factors_supported
        else (
            "modeled quantities plus unsupported cost/carbon search proxies "
            "(0% supported factor coverage; excluded from headline claims)"
        )
    )
    physical_layer_capability = "Optimized" if source_qualified else "Visualized only"
    physical_layer_suffix = "" if source_qualified else " (source; proxy unqualified)"
    layers = [
        {
            "id": "architecture",
            "label": (
                "Protected architecture"
                if source_qualified
                else "Protected architecture (intent review pending)"
            ),
            "capability": "Checked",
            "color": "#d8dde5",
        },
        {
            "id": "structure",
            "label": f"Conceptual timber structure{physical_layer_suffix}",
            "capability": physical_layer_capability,
            "color": "#d7a86e",
        },
        {
            "id": "ventilation",
            "label": f"Ventilation{physical_layer_suffix}",
            "capability": physical_layer_capability,
            "color": "#5aa9e6",
        },
        {
            "id": "hydronic",
            "label": f"Hydronic{physical_layer_suffix}",
            "capability": physical_layer_capability,
            "color": "#ef6f6c",
        },
        {
            "id": "electrical",
            "label": f"Major electrical{physical_layer_suffix}",
            "capability": physical_layer_capability,
            "color": "#f4d35e",
        },
        {
            "id": "sprinkler",
            "label": "Sprinklers",
            "capability": "Not modeled",
            "color": "#9ca3af",
        },
    ]
    if not source_qualified:
        layers.append(
            {
                "id": "analytical_proxy",
                "label": "Bounded analytical service-spine proxy (not releasable)",
                "capability": "Optimized",
                "color": "#8b7cf6",
            }
        )
    provenance = source_provenance or _source_provenance_payload(result)
    counterfactual_effects = [effect.model_dump(mode="json") for effect in result.counterfactuals]
    causal_chains = [chain.model_dump(mode="json") for chain in result.causal_chains]
    causal_payload_hash = canonical_hash(
        {
            "counterfactual_effects": counterfactual_effects,
            "causal_chains": causal_chains,
        },
        prefix="causal-payload",
    )
    effect_ids = {str(effect["effect_id"]) for effect in counterfactual_effects}
    unresolved_effects = sorted(
        chain.counterfactual_effect_id
        for chain in result.causal_chains
        if chain.counterfactual_effect_id is not None
        and chain.counterfactual_effect_id not in effect_ids
    )
    if unresolved_effects:
        raise ValueError(
            f"causal chains reference missing counterfactual effects: {unresolved_effects}"
        )
    bundle_payload: dict[str, Any] = {
        # Keep the complete typed reproducibility manifest in the portable projection. The
        # inventory hash itself lives only in run_manifest.json because demo_bundle.json is
        # one of the inventoried artifacts and embedding that hash would be circular.
        "manifest": result.manifest.model_dump(mode="json", exclude_none=False),
        "source": {
            **provenance,
            "observations": _jsonable(result.parameters.source_observations),
            "protected_architecture": list(result.parameters.protected_architecture),
            "modeled_disciplines": [
                "architecture/spatial intent",
                structure_label,
                ventilation_label,
                hydronic_label,
                electrical_label,
                "geometry/clearance",
                cost_carbon_label,
            ],
            "unmodeled_disciplines": [
                "whole-building EUI",
                "detailed structural connections/fire/vibration",
                "sprinkler hydraulics",
                "final electrical circuits and protection",
                "permit/code compliance",
            ],
        },
        "layers": layers,
        "candidates": [
            _candidate_projection(
                candidate,
                baseline_geometry_available=(
                    baseline_geometry_available
                    and candidate.candidate_id == result.baseline_candidate_id
                ),
                verification_artifact_hash=(
                    verification_by_candidate[candidate.candidate_id].artifact_hash
                    if candidate.candidate_id in verification_by_candidate
                    else None
                ),
                pareto_member=candidate.candidate_id in result.pareto_candidate_ids,
            )
            for candidate in result.candidates
        ],
        "baseline_candidate_id": result.baseline_candidate_id,
        "selected_candidate_id": result.selected_candidate_id,
        "pareto_candidate_ids": list(result.pareto_candidate_ids),
        "events": [event.model_dump(mode="json") for event in result.events],
        "failures": list(result.failures),
        "counterfactual_effects": counterfactual_effects,
        "causal_chains": causal_chains,
        "causal_payload_hash": causal_payload_hash,
        "evidence": list(evidence.values()),
        "claims": [claim.model_dump(mode="json") for claim in result.claims],
        "verification_reports": [
            {
                **report.model_dump(mode="json"),
                "path": f"candidates/{_safe_id(report.candidate_id)}/verification.json",
            }
            for report in result.verification_reports
        ],
        "adversarial_scenarios": _jsonable(result.adversarial_summaries),
        "benchmark_validation": result.benchmark_validation,
        "reproduction": {
            "verify_selected": (
                f"uv run concordia verify --run {result.manifest.run_id} "
                f"--candidate {result.selected_candidate_id}"
                if result.selected_candidate_id is not None
                else None
            ),
            "generate_reports": f"uv run concordia report --run {result.manifest.run_id}",
            "serve_demo": f"uv run concordia demo --run {result.manifest.run_id}",
            "rerun_campaign": (
                f"uv run concordia benchmark --profile {result.manifest.profile} "
                f"--seed {result.manifest.seed}"
                if "synthetic" in result.parameters.source_kind.lower()
                else (
                    f"uv run concordia optimize --profile {result.manifest.profile} "
                    f"--seed {result.manifest.seed}"
                )
            ),
            "frozen_identity": {
                "code_commit": result.manifest.code_commit,
                "configuration_hash": result.manifest.configuration_hash,
                "source_hash": result.manifest.source_hash,
            },
        },
    }
    hashed_sections = (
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
    bundle_payload["portable_section_hashes"] = {
        section: canonical_hash(bundle_payload.get(section), prefix="portable-section")
        for section in hashed_sections
    }
    return bundle_payload


def write_run_bundle(
    result: CampaignResult,
    output_root: Path,
    *,
    demo_bundle_path: Path | None = None,
) -> RunBundlePaths:
    output_root = Path(output_root)
    _assert_portable_data(
        result.model_dump(mode="json", exclude={"bundle_path", "checkpoint_path"}),
        location="campaign_result",
    )
    output_root.mkdir(parents=True, exist_ok=True)
    final_run_directory = output_root / result.manifest.run_id
    if final_run_directory.exists():
        raise FileExistsError(
            f"immutable completed or partial run already exists: {final_run_directory}"
        )
    run_directory = output_root / (f".{result.manifest.run_id}.staging-{uuid.uuid4().hex}")
    run_directory.mkdir(parents=True, exist_ok=False)
    for subdirectory_name in ("counterfactuals", "reports", "screenshots", "logs"):
        (run_directory / subdirectory_name).mkdir()
    packaged_source_artifacts = _copy_portable_source_support(result, run_directory)
    source_provenance = _source_provenance_payload(
        result, packaged_artifacts=packaged_source_artifacts
    )
    events_path = run_directory / "events.jsonl"
    events_path.write_text(
        "".join(
            json.dumps(event.model_dump(mode="json"), sort_keys=True, separators=(",", ":")) + "\n"
            for event in result.events
        ),
        encoding="utf-8",
    )
    _write_json(
        run_directory / "source_manifest.json",
        source_provenance,
    )
    verification_by_candidate = {
        report.candidate_id: report for report in result.verification_reports
    }
    _write_json(
        run_directory / "objectives.json",
        {item.candidate_id: _candidate_metrics(item) for item in result.candidates},
    )
    _write_json(
        run_directory / "constraints.json",
        {
            item.candidate_id: [
                constraint.model_dump(mode="json") for constraint in item.constraints
            ]
            for item in result.candidates
        },
    )
    _write_json(run_directory / "pareto.json", {"candidate_ids": result.pareto_candidate_ids})
    _write_json(
        run_directory / "analyses.json",
        {
            item.candidate_id: [evidence.model_dump(mode="json") for evidence in item.evidence]
            for item in result.candidates
        },
    )
    baseline = next(
        item for item in result.candidates if item.candidate_id == result.baseline_candidate_id
    )
    baseline_directory = run_directory / "baseline"
    baseline_directory.mkdir()
    (baseline_directory / "layers").mkdir()
    _write_json(baseline_directory / "design.json", baseline.design)
    _write_json(baseline_directory / "metrics.json", _candidate_metrics(baseline))
    _write_json(baseline_directory / "evidence.json", baseline.evidence)
    baseline_geometry_available = _package_baseline_geometry(result, baseline_directory)
    _write_json(
        run_directory / "candidates.json",
        [
            _candidate_projection(
                item,
                baseline_geometry_available=(
                    baseline_geometry_available
                    and item.candidate_id == result.baseline_candidate_id
                ),
                verification_artifact_hash=(
                    verification_by_candidate[item.candidate_id].artifact_hash
                    if item.candidate_id in verification_by_candidate
                    else None
                ),
                pareto_member=item.candidate_id in result.pareto_candidate_ids,
            )
            for item in result.candidates
        ],
    )
    for candidate in result.candidates:
        candidate_directory = run_directory / "candidates" / _safe_id(candidate.candidate_id)
        candidate_directory.mkdir(parents=True)
        (candidate_directory / "layers").mkdir()
        (candidate_directory / "solver_artifacts").mkdir()
        _write_json(candidate_directory / "candidate.json", candidate)
        _write_json(candidate_directory / "design.json", candidate.design)
        _write_json(
            candidate_directory / "diff.json",
            {
                "parent_id": candidate.parent_id,
                "transformations": _direct_parent_transformations(candidate),
                "lineage_transformations": candidate.transformations,
                "semantics": (
                    "transformations is the direct-parent delta; lineage_transformations "
                    "is the cumulative baseline lineage"
                ),
            },
        )
        _write_json(candidate_directory / "metrics.json", _candidate_metrics(candidate))
        _write_json(candidate_directory / "constraints.json", candidate.constraints)
        _write_json(candidate_directory / "evidence.json", candidate.evidence)
        _write_json(
            candidate_directory / "geometry_status.json",
            {
                "status": "not_available",
                "reason": (
                    "No candidate GLB compiler was supplied to the engineering campaign; "
                    "geometry is not fabricated."
                ),
                "capability": "engineering results only",
            },
        )
        _write_json(
            candidate_directory / "verification.json",
            verification_by_candidate.get(candidate.candidate_id, {"status": "unknown"}),
        )
    _write_json(run_directory / "counterfactuals" / "effects.json", result.counterfactuals)
    _write_json(run_directory / "counterfactuals" / "causal_chains.json", result.causal_chains)
    _write_json(run_directory / "claims.json", result.claims)
    _write_json(run_directory / "adversarial_scenarios.json", result.adversarial_summaries)
    if result.benchmark_validation is not None:
        _write_json(
            run_directory / "benchmark_validation.json",
            result.benchmark_validation,
        )
    parquet_available = _write_parquet_tables(run_directory, result)
    demo_payload = _demo_bundle(
        result,
        baseline_geometry_available=baseline_geometry_available,
        source_provenance=source_provenance,
    )
    _write_json(run_directory / "demo_bundle.json", demo_payload)
    inventory, inventory_hash = _build_artifact_inventory(run_directory)
    _write_json(run_directory / "artifact_inventory.json", inventory)
    if _sha256_file(run_directory / "artifact_inventory.json") != inventory_hash:
        raise ValueError("artifact inventory canonical hash mismatch")
    sealed_manifest = result.manifest.model_dump(mode="json")
    sealed_manifest.update(
        {
            "bundle_format_version": "concordia-lite.run-bundle.v1",
            "candidate_count": len(result.candidates),
            "artifact_inventory_sha256": inventory_hash,
            "artifact_inventory_count": len(inventory["artifacts"]),
            "artifact_inventory_scope": inventory["scope"],
        }
    )
    _write_json(run_directory / "run_manifest.json", sealed_manifest)
    run_directory.rename(final_run_directory)
    demo_path = demo_bundle_path or output_root / "demo_bundle.json"
    if demo_path.resolve() != (final_run_directory / "demo_bundle.json").resolve():
        _write_json(demo_path, demo_payload)
    return RunBundlePaths(
        run_directory=final_run_directory,
        demo_bundle=demo_path,
        manifest=final_run_directory / "run_manifest.json",
        events=final_run_directory / "events.jsonl",
        parquet_available=parquet_available,
    )
