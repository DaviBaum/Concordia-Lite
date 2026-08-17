"""Public report generation and report-set integrity orchestration."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from .common import (
    as_mapping,
    as_sequence,
    canonical_hash,
    claim_display_statement,
    validate_bundle,
)
from .html import render_html
from .pdf import render_pdf

REPORT_SET_SCHEMA_VERSION = "concordia-lite.report-set.v1"
CLAIM_LEDGER_SCHEMA_VERSION = "concordia-lite.claim-ledger.v2"
REPORT_RENDERER_CONFIG: dict[str, Any] = {
    "renderer_version": "concordia-lite.reporting.2026-08-16.1",
    "html": {
        "filename": "investor_report.html",
        "self_contained": True,
    },
    "pdf": {
        "filename": "technical_evidence.pdf",
        "page_size": "A4",
        "ascii_text": True,
        "header_footer_page_numbers": True,
    },
    "claim_ledger": {
        "filename": "claim_ledger.json",
        "schema_version": CLAIM_LEDGER_SCHEMA_VERSION,
    },
    "publication": "staged-directory-rename",
}
REPORT_FILENAMES = {
    "html": "investor_report.html",
    "pdf": "technical_evidence.pdf",
    "claim_ledger": "claim_ledger.json",
}
REPORT_MANIFEST_FILENAME = "report_artifacts.json"
REPORT_RENDERER_MODULES = ("common.py", "html.py", "pdf.py", "generator.py")


class ReportIntegrityError(RuntimeError):
    """Raised when an existing report set is partial, stale, or tampered with."""


@dataclass(frozen=True)
class ReportArtifacts:
    html_path: Path
    pdf_path: Path
    claim_ledger_path: Path
    manifest_path: Path
    report_hash: str
    canonical_input_hash: str
    renderer_config_hash: str
    reused: bool


def _load_bundle(bundle: Mapping[str, Any] | str | Path) -> Mapping[str, Any]:
    if isinstance(bundle, Mapping):
        return bundle
    path = Path(bundle)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read portable JSON bundle {path}: {error}") from error
    if not isinstance(value, Mapping):
        raise ValueError("Portable report bundle root must be a JSON object")
    return value


def _renderer_config_hash() -> str:
    return canonical_hash(
        {
            "config": REPORT_RENDERER_CONFIG,
            "source_sha256": _renderer_source_hashes(),
        }
    )


def _renderer_source_hashes() -> dict[str, str]:
    source_root = Path(__file__).parent
    return {module: _sha256_file(source_root / module) for module in REPORT_RENDERER_MODULES}


def _report_set_hash(canonical_input_hash: str, renderer_config_hash: str) -> str:
    return canonical_hash(
        {
            "schema_version": REPORT_SET_SCHEMA_VERSION,
            "canonical_input_sha256": canonical_input_hash,
            "renderer_config_sha256": renderer_config_hash,
        }
    )


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact_metadata(path: Path) -> dict[str, Any]:
    return {
        "filename": path.name,
        "sha256": _sha256_file(path),
        "size_bytes": path.stat().st_size,
    }


def _claim_ledger_claims(validated: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Project authoritative claim prose from validated metric rows."""

    claims: list[dict[str, Any]] = []
    for raw_claim in as_sequence(validated.get("claims")):
        claim = as_mapping(raw_claim)
        ledger_claim = dict(claim)
        ledger_claim["statement"] = claim_display_statement(validated, claim)
        claims.append(ledger_claim)
    return claims


def _read_json_object(path: Path, label: str) -> Mapping[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ReportIntegrityError(f"Could not read {label} {path}: {error}") from error
    if not isinstance(value, Mapping):
        raise ReportIntegrityError(f"{label} must be a JSON object: {path}")
    return value


def _paths(target: Path) -> dict[str, Path]:
    return {name: target / filename for name, filename in REPORT_FILENAMES.items()}


def _validate_report_set_from_bundle(
    validated: Mapping[str, Any], target: Path, *, reused: bool = True
) -> ReportArtifacts:
    paths = _paths(target)
    manifest_path = target / REPORT_MANIFEST_FILENAME
    missing = [path.name for path in [*paths.values(), manifest_path] if not path.is_file()]
    if missing:
        raise ReportIntegrityError(
            "Partial report artifact set exists; refusing reuse. Missing: " + ", ".join(missing)
        )
    expected_entries = {path.name for path in paths.values()} | {manifest_path.name}
    actual_entries = {path.name for path in target.iterdir()}
    if actual_entries != expected_entries:
        unexpected = sorted(actual_entries - expected_entries)
        raise ReportIntegrityError(
            "Report directory contains unindexed extra entries: " + ", ".join(unexpected)
        )

    manifest = _read_json_object(manifest_path, "report artifact manifest")
    canonical_input_hash = canonical_hash(validated)
    renderer_config_hash = _renderer_config_hash()
    report_hash = _report_set_hash(canonical_input_hash, renderer_config_hash)
    expected_identity = {
        "schema_version": REPORT_SET_SCHEMA_VERSION,
        "canonical_input_sha256": canonical_input_hash,
        "renderer_config_sha256": renderer_config_hash,
        "report_set_sha256": report_hash,
    }
    for field, expected in expected_identity.items():
        if manifest.get(field) != expected:
            raise ReportIntegrityError(
                f"Report artifact manifest {field} does not match the requested bundle/renderer"
            )
    if manifest.get("renderer_source_sha256") != _renderer_source_hashes():
        raise ReportIntegrityError(
            "Report artifact manifest renderer source hashes do not match this installation"
        )

    artifact_manifest = manifest.get("artifacts")
    if not isinstance(artifact_manifest, Mapping):
        raise ReportIntegrityError("Report artifact manifest.artifacts must be an object")
    for name, path in paths.items():
        metadata = artifact_manifest.get(name)
        if not isinstance(metadata, Mapping):
            raise ReportIntegrityError(f"Report artifact manifest is missing {name}")
        if metadata.get("filename") != path.name:
            raise ReportIntegrityError(f"Report artifact manifest has an invalid {name} filename")
        if metadata.get("size_bytes") != path.stat().st_size:
            raise ReportIntegrityError(f"Report artifact {name} size does not match its manifest")
        if metadata.get("sha256") != _sha256_file(path):
            raise ReportIntegrityError(f"Report artifact {name} hash does not match its manifest")

    ledger = _read_json_object(paths["claim_ledger"], "claim ledger")
    ledger_identity = {
        "schema_version": CLAIM_LEDGER_SCHEMA_VERSION,
        "canonical_input_sha256": canonical_input_hash,
        "evidence_bundle_sha256": canonical_input_hash,
        "renderer_config_sha256": renderer_config_hash,
        "report_set_sha256": report_hash,
    }
    for field, expected in ledger_identity.items():
        if ledger.get(field) != expected:
            raise ReportIntegrityError(f"Claim ledger {field} does not match its report set")

    return ReportArtifacts(
        html_path=paths["html"],
        pdf_path=paths["pdf"],
        claim_ledger_path=paths["claim_ledger"],
        manifest_path=manifest_path,
        report_hash=report_hash,
        canonical_input_hash=canonical_input_hash,
        renderer_config_hash=renderer_config_hash,
        reused=reused,
    )


def validate_report_set(
    bundle: Mapping[str, Any] | str | Path,
    output_dir: str | Path,
) -> ReportArtifacts:
    """Hash-validate an already-published report set against its input and renderer."""

    validated = validate_bundle(_load_bundle(bundle))
    return _validate_report_set_from_bundle(validated, Path(output_dir))


def generate_reports(
    bundle: Mapping[str, Any] | str | Path,
    output_dir: str | Path,
) -> ReportArtifacts:
    """Create or validate a synchronized, content-addressed report set.

    Renderers consume only stored metrics, claims, events, evidence, and provenance.
    A complete existing set is reused only after every size and SHA-256 validates.
    Partial, stale, or tampered sets are never overwritten.
    """

    validated = validate_bundle(_load_bundle(bundle))
    canonical_input_hash = canonical_hash(validated)
    renderer_config_hash = _renderer_config_hash()
    report_hash = _report_set_hash(canonical_input_hash, renderer_config_hash)
    generated_at = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    target = Path(output_dir)
    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    excluded_work_dir = parent / "logs"
    work_dir = excluded_work_dir if excluded_work_dir.is_dir() else parent
    lock_path = work_dir / f".{target.name}.report-set.lock"
    try:
        lock_handle = lock_path.open("x", encoding="utf-8", newline="\n")
    except FileExistsError as error:
        raise ReportIntegrityError(
            f"Report generation lock exists; refusing concurrent publication: {lock_path}"
        ) from error

    stage: Path | None = None
    try:
        with lock_handle:
            lock_handle.write(f"pid={os.getpid()}\nstarted_at={generated_at}\n")
        if target.exists():
            if not target.is_dir():
                raise ReportIntegrityError(f"Report output path is not a directory: {target}")
            expected_paths = [*_paths(target).values(), target / REPORT_MANIFEST_FILENAME]
            if all(path.is_file() for path in expected_paths):
                return _validate_report_set_from_bundle(validated, target)
            if any(target.iterdir()):
                raise ReportIntegrityError(
                    "Partial report artifact set exists; refusing to overwrite it"
                )
            target.rmdir()

        stage = Path(tempfile.mkdtemp(prefix=f".{target.name}.staging-", dir=work_dir))
        stage_paths = _paths(stage)
        stage_paths["html"].write_text(
            render_html(
                validated,
                canonical_input_hash,
                generated_at,
                report_set_hash=report_hash,
                renderer_config_hash=renderer_config_hash,
            ),
            encoding="utf-8",
            newline="\n",
        )
        ledger = {
            "schema_version": CLAIM_LEDGER_SCHEMA_VERSION,
            "run_id": validated["manifest"].get("run_id"),
            "candidate_id": validated.get("selected_candidate_id"),
            "canonical_input_sha256": canonical_input_hash,
            # Compatibility name retained for older API clients.
            "evidence_bundle_sha256": canonical_input_hash,
            "renderer_config_sha256": renderer_config_hash,
            "renderer_source_sha256": _renderer_source_hashes(),
            "report_set_sha256": report_hash,
            "generated_at": generated_at,
            "claims": _claim_ledger_claims(validated),
        }
        stage_paths["claim_ledger"].write_text(
            json.dumps(ledger, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        render_pdf(
            validated,
            stage_paths["pdf"],
            canonical_input_hash,
            generated_at,
            report_set_hash=report_hash,
            renderer_config_hash=renderer_config_hash,
        )
        artifact_manifest = {
            "schema_version": REPORT_SET_SCHEMA_VERSION,
            "run_id": validated["manifest"].get("run_id"),
            "candidate_id": validated.get("selected_candidate_id"),
            "generated_at": generated_at,
            "canonical_input_sha256": canonical_input_hash,
            "renderer_config_sha256": renderer_config_hash,
            "renderer_source_sha256": _renderer_source_hashes(),
            "report_set_sha256": report_hash,
            "publication": {
                "method": "staged-directory-rename",
                "commit_marker": REPORT_MANIFEST_FILENAME,
            },
            "artifacts": {name: _artifact_metadata(path) for name, path in stage_paths.items()},
        }
        (stage / REPORT_MANIFEST_FILENAME).write_text(
            json.dumps(artifact_manifest, sort_keys=True, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        os.replace(stage, target)
        stage = None
        return _validate_report_set_from_bundle(validated, target, reused=False)
    finally:
        if stage is not None and stage.exists():
            resolved_stage = stage.resolve()
            if resolved_stage.parent != work_dir.resolve() or not resolved_stage.name.startswith(
                f".{target.name}.staging-"
            ):
                raise ReportIntegrityError(
                    f"Refusing to clean unexpected report staging path: {resolved_stage}"
                )
            shutil.rmtree(resolved_stage)
        lock_path.unlink(missing_ok=True)
