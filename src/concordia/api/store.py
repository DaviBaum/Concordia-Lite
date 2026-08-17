"""Filesystem-backed access to portable run bundles.

The store performs no engineering calculations. It only returns authoritative
records written by the campaign and verifier.
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any, cast

from concordia.kernel.hashing import canonical_hash


class BundleNotFoundError(FileNotFoundError):
    """Raised when a requested sealed run bundle is unavailable."""


_PORTABLE_HASHED_SECTIONS = (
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


class RunBundleStore:
    def __init__(self, root: Path, *, selected_run: str | None = None) -> None:
        self.root = root.resolve()
        self.selected_run = selected_run
        self._validation_cache: dict[Path, tuple[int, int, int, int, str, int]] = {}
        self._inventory_cache: dict[Path, dict[str, dict[str, Any]]] = {}
        self._candidate_count_cache: dict[Path, tuple[int, int, str, int]] = {}
        self._cache_lock = threading.RLock()

    def _run_dir(self, run_id: str) -> Path:
        if not run_id or any(part in run_id for part in ("/", "\\", "..")):
            raise BundleNotFoundError(run_id)
        if self.selected_run is not None and run_id != self.selected_run:
            raise BundleNotFoundError(run_id)
        direct = self.root / run_id
        prefixed = self.root / f"run_{run_id}"
        path = direct if direct.is_dir() else prefixed
        if not path.is_dir() or self.root not in path.resolve().parents:
            raise BundleNotFoundError(run_id)
        return path

    def run_directory(self, run_id: str, *, force_validation: bool = False) -> Path:
        """Return a traversal-checked, completed, inventory-valid run directory."""

        directory = self._run_dir(run_id)
        manifest = self._read_json(directory / "run_manifest.json")
        self._validate_run_identity(directory, manifest)
        self._validate_artifact_inventory(directory, manifest, force=force_validation)
        return directory

    def list_runs(self) -> list[dict[str, Any]]:
        if not self.root.exists():
            return []
        runs: list[dict[str, Any]] = []
        for directory in sorted(self.root.iterdir()):
            if not directory.is_dir():
                continue
            manifest_path = directory / "run_manifest.json"
            if not manifest_path.exists():
                continue
            try:
                manifest = self._read_json(manifest_path)
                self._validate_run_identity(directory, manifest)
                self._validate_artifact_inventory(directory, manifest)
                if not (directory / "demo_bundle.json").is_file():
                    raise ValueError("sealed run is missing its portable projection")
                self._validate_requested_artifact(directory, "demo_bundle.json")
            except (BundleNotFoundError, KeyError, TypeError, ValueError, json.JSONDecodeError):
                # Catalogs are release views: partial, legacy, or tampered directories are omitted.
                continue
            if self.selected_run is not None and manifest.get("run_id") != self.selected_run:
                continue
            candidate_count = manifest.get("candidate_count")
            if (
                not isinstance(candidate_count, int)
                or isinstance(candidate_count, bool)
                or candidate_count < 1
            ):
                continue
            try:
                if candidate_count != self._validated_candidate_count(directory):
                    continue
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            manifest["candidate_count"] = candidate_count
            manifest["bundle_url"] = f"/api/runs/{manifest['run_id']}"
            manifest["portable_bundle_url"] = f"/api/runs/{manifest['run_id']}/bundle"
            manifest["archive_url"] = f"/api/runs/{manifest['run_id']}/archive"
            runs.append(manifest)
        return sorted(runs, key=lambda item: str(item.get("created_at", "")), reverse=True)

    def load_bundle(self, run_id: str) -> dict[str, Any]:
        directory = self._run_dir(run_id)
        manifest = self._read_json(directory / "run_manifest.json")
        self._validate_run_identity(directory, manifest)
        self._validate_artifact_inventory(directory, manifest)
        bundle_path = directory / "demo_bundle.json"
        if not bundle_path.is_file():
            raise ValueError("sealed run is missing its portable projection")
        self._validate_requested_artifact(directory, "demo_bundle.json")
        bundle = self._read_json(bundle_path)
        self._validate_bundle_identity(bundle, manifest)
        section_hashes = bundle.get("portable_section_hashes")
        if not isinstance(section_hashes, dict):
            raise ValueError("portable projection section hashes are absent")
        for section in _PORTABLE_HASHED_SECTIONS:
            expected = canonical_hash(bundle.get(section), prefix="portable-section")
            if section_hashes.get(section) != expected:
                raise ValueError(f"portable projection section hash differs: {section}")
        causal_payload_hash = canonical_hash(
            {
                "counterfactual_effects": bundle.get("counterfactual_effects"),
                "causal_chains": bundle.get("causal_chains"),
            },
            prefix="causal-payload",
        )
        if bundle.get("causal_payload_hash") != causal_payload_hash:
            raise ValueError("portable projection causal payload hash differs")
        canonical_candidates_path = self.artifact(run_id, "candidates.json")
        canonical_candidates = json.loads(canonical_candidates_path.read_text(encoding="utf-8"))
        if not isinstance(canonical_candidates, list):
            raise ValueError("sealed candidates.json must contain an array")
        if canonical_candidates != bundle.get("candidates"):
            raise ValueError("portable projection candidates differ from sealed candidates.json")
        if manifest.get("candidate_count") != len(canonical_candidates):
            raise ValueError("sealed candidate count differs from canonical candidate rows")
        source_manifest = self._read_json(self.artifact(run_id, "source_manifest.json"))
        embedded_source = bundle.get("source")
        if not isinstance(embedded_source, dict):
            raise ValueError("portable projection source is malformed")
        for key, value in source_manifest.items():
            if embedded_source.get(key) != value:
                raise ValueError(f"portable projection source field differs: {key}")
        embedded_events = bundle.get("events")
        if embedded_events != self.read_events(run_id):
            raise ValueError("portable projection events differ from sealed events.jsonl")
        pareto_path = self.artifact(run_id, "pareto.json")
        pareto = self._read_json(pareto_path).get("candidate_ids")
        if pareto != bundle.get("pareto_candidate_ids"):
            raise ValueError("portable projection Pareto IDs differ from sealed pareto.json")
        return bundle

    def read_events(self, run_id: str) -> list[dict[str, Any]]:
        directory = self._run_dir(run_id)
        manifest = self._read_json(directory / "run_manifest.json")
        self._validate_run_identity(directory, manifest)
        self._validate_artifact_inventory(directory, manifest)
        path = directory / "events.jsonl"
        if not path.exists():
            return []
        self._validate_requested_artifact(directory, "events.jsonl")
        events: list[dict[str, Any]] = []
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid event at {path}:{line_number}") from exc
        return events

    def candidate(self, run_id: str, candidate_id: str) -> dict[str, Any]:
        bundle = self.load_bundle(run_id)
        projection = next(
            (
                candidate
                for candidate in bundle.get("candidates", [])
                if candidate.get("candidate_id") == candidate_id
            ),
            None,
        )
        if isinstance(projection, dict):
            safe_candidate = candidate_id.replace(":", "_").replace("/", "_").replace("\\", "_")
            record_path = self.artifact(run_id, f"candidates/{safe_candidate}/candidate.json")
            record = self._read_json(record_path)
            if record.get("candidate_id") != candidate_id:
                raise ValueError("candidate detail artifact identity does not match the request")
            embedded_manifest = bundle.get("manifest")
            source_hash = (
                embedded_manifest.get("source_hash")
                if isinstance(embedded_manifest, dict)
                else None
            )
            if not isinstance(source_hash, str) or not source_hash:
                raise ValueError("portable projection source identity is malformed")
            self._validate_candidate_projection(record, projection, source_hash=source_hash)
            verification_path = self.artifact(
                run_id, f"candidates/{safe_candidate}/verification.json"
            )
            verification = self._read_json(verification_path)
            if verification.get("candidate_id") not in {None, candidate_id}:
                raise ValueError("candidate verification artifact identity does not match")
            if verification.get("status") != projection.get("verification_status"):
                raise ValueError("candidate verification status differs from its projection")
            projected_verifier_hash = projection.get("verification_artifact_hash")
            if projected_verifier_hash is not None and (
                verification.get("artifact_hash") != projected_verifier_hash
            ):
                raise ValueError("candidate verification hash differs from its projection")
            return {
                **projection,
                "design": record.get("design"),
                "constraints": record.get("constraints", []),
                "evidence": record.get("evidence", []),
                "failure_reasons": record.get("failure_reasons", []),
                "authoritative_record_path": (f"candidates/{safe_candidate}/candidate.json"),
            }
        raise BundleNotFoundError(candidate_id)

    @staticmethod
    def _validate_candidate_projection(
        record: dict[str, Any], projection: dict[str, Any], *, source_hash: str
    ) -> None:
        design = record.get("design")
        if not isinstance(design, dict):
            raise ValueError("candidate detail design is malformed")
        computed_design_hash = canonical_hash(design, prefix="design")
        if record.get("design_hash") != computed_design_hash:
            raise ValueError("candidate detail design hash does not match its stored design")
        parameters = design.get("parameters")
        design_source_hash = parameters.get("source_hash") if isinstance(parameters, dict) else None
        if design_source_hash != source_hash:
            raise ValueError("candidate detail source hash differs from the run manifest")
        computed_candidate_id = canonical_hash(
            {"design_hash": computed_design_hash, "source_hash": source_hash},
            prefix="candidate",
        )
        if record.get("candidate_id") != computed_candidate_id:
            raise ValueError("candidate detail content-hash ID does not match its stored design")
        for field in (
            "candidate_id",
            "design_hash",
            "status",
            "fidelity",
            "topology_family",
            "verification_status",
            "parent_id",
            "transformations",
            "constraints",
            "failure_reasons",
        ):
            if record.get(field) != projection.get(field):
                raise ValueError(f"candidate detail {field} differs from its projection")

        metrics = record.get("metrics")
        if not isinstance(metrics, list):
            raise ValueError("candidate detail metrics are malformed")
        projected_metrics: dict[str, dict[str, Any]] = {}
        for metric in metrics:
            if not isinstance(metric, dict):
                raise ValueError("candidate detail metric is malformed")
            key = metric.get("key")
            quantity = metric.get("value")
            if not isinstance(key, str) or not isinstance(quantity, dict):
                raise ValueError("candidate detail metric identity is malformed")
            if key in projected_metrics:
                raise ValueError(f"candidate detail contains duplicate metric {key}")
            item: dict[str, Any] = {
                "value": quantity.get("value"),
                "unit": quantity.get("unit"),
                "label": metric.get("label"),
                "fidelity": metric.get("fidelity"),
                "evidence_id": metric.get("evidence_id"),
                "model_scope": metric.get("model_scope"),
            }
            if metric.get("uncertainty") is not None:
                item["uncertainty"] = metric.get("uncertainty")
            projected_metrics[key] = item
        if projected_metrics != projection.get("metrics"):
            raise ValueError("candidate detail metrics differ from its projection")

    def evidence(self, run_id: str, evidence_id: str) -> dict[str, Any]:
        bundle = self.load_bundle(run_id)
        for record in bundle.get("evidence", []):
            if isinstance(record, dict) and record.get("evidence_id") == evidence_id:
                return cast(dict[str, Any], record)
        raise BundleNotFoundError(evidence_id)

    def artifact(self, run_id: str, relative_path: str) -> Path:
        directory = self._run_dir(run_id).resolve()
        manifest = self._read_json(directory / "run_manifest.json")
        self._validate_run_identity(directory, manifest)
        self._validate_artifact_inventory(directory, manifest)
        path = (directory / relative_path).resolve()
        if directory not in path.parents or not path.is_file():
            raise BundleNotFoundError(relative_path)
        normalized = path.relative_to(directory).as_posix()
        if not normalized.startswith(("reports/", "screenshots/", "logs/")):
            self._validate_requested_artifact(directory, normalized)
        return path

    def _validate_requested_artifact(self, directory: Path, relative_path: str) -> None:
        """Validate one requested core file after the run inventory has been accepted."""

        with self._cache_lock:
            record = self._inventory_cache.get(directory.resolve(), {}).get(relative_path)
        if record is None:
            raise ValueError(f"requested core artifact is not inventoried: {relative_path}")
        artifact = (directory / relative_path).resolve()
        if directory.resolve() not in artifact.parents or not artifact.is_file():
            raise ValueError(f"sealed artifact is missing or unsafe: {relative_path}")
        if artifact.stat().st_size != record["byte_size"]:
            raise ValueError(f"sealed artifact byte size changed: {relative_path}")
        digest = hashlib.sha256()
        with artifact.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        if digest.hexdigest() != record["sha256"]:
            raise ValueError(f"sealed artifact hash changed: {relative_path}")

    def _validated_candidate_count(self, directory: Path) -> int:
        """Return the parsed canonical candidate-row count, cached by immutable file identity."""

        relative = "candidates.json"
        self._validate_requested_artifact(directory, relative)
        path = directory / relative
        stat = path.stat()
        with self._cache_lock:
            record = self._inventory_cache.get(directory.resolve(), {}).get(relative)
        if record is None:
            raise ValueError("sealed candidates artifact is not inventoried")
        cache_key = (
            stat.st_size,
            stat.st_mtime_ns,
            str(record["sha256"]),
            int(record["byte_size"]),
        )
        with self._cache_lock:
            cached = self._candidate_count_cache.get(directory.resolve())
            if cached is not None and cached[:3] == cache_key[:3]:
                return cached[3]
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or not rows:
            raise ValueError("sealed candidates artifact must be a nonempty array")
        count = len(rows)
        with self._cache_lock:
            self._candidate_count_cache[directory.resolve()] = (*cache_key[:3], count)
        return count

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        if not path.exists():
            raise BundleNotFoundError(str(path))
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"expected JSON object: {path}")
        return cast(dict[str, Any], loaded)

    @staticmethod
    def _validate_bundle_identity(bundle: dict[str, Any], manifest: dict[str, Any]) -> None:
        embedded = bundle.get("manifest", {})
        if not isinstance(embedded, dict):
            raise ValueError("portable projection manifest is malformed")
        for key, value in embedded.items():
            if key in manifest and manifest[key] != value:
                raise ValueError(f"portable projection manifest field differs: {key}")
        required = {"run_id", "state", "code_commit", "source_hash", "configuration_hash"}
        if not required.issubset(embedded):
            raise ValueError("portable projection omits required run identity fields")

    @staticmethod
    def _validate_run_identity(directory: Path, manifest: dict[str, Any]) -> None:
        if manifest.get("state") != "completed":
            raise ValueError("run catalog requires completed bundles")
        if manifest.get("run_id") != directory.name:
            raise ValueError("sealed manifest run ID does not match its directory")

    def _validate_artifact_inventory(
        self, directory: Path, manifest: dict[str, Any], *, force: bool = False
    ) -> None:
        expected_hash = manifest.get("artifact_inventory_sha256")
        if not isinstance(expected_hash, str) or len(expected_hash) != 64:
            raise ValueError("sealed artifact inventory hash is absent or malformed")
        if any(character not in "0123456789abcdef" for character in expected_hash):
            raise ValueError("sealed artifact inventory hash is not lowercase hexadecimal")
        inventory_path = directory / "artifact_inventory.json"
        if not inventory_path.is_file():
            raise ValueError("sealed artifact inventory is missing")
        manifest_path = directory / "run_manifest.json"
        manifest_stat = manifest_path.stat()
        inventory_stat = inventory_path.stat()
        expected_count = manifest.get("artifact_inventory_count")
        if not isinstance(expected_count, int) or expected_count < 1:
            raise ValueError("sealed artifact inventory count is absent or malformed")
        cache_key = (
            manifest_stat.st_size,
            manifest_stat.st_mtime_ns,
            inventory_stat.st_size,
            inventory_stat.st_mtime_ns,
            expected_hash,
            expected_count,
        )
        resolved_directory = directory.resolve()
        with self._cache_lock:
            if not force and self._validation_cache.get(resolved_directory) == cache_key:
                return
        encoded = inventory_path.read_bytes()
        if hashlib.sha256(encoded).hexdigest() != expected_hash:
            raise ValueError("sealed artifact inventory hash does not match the manifest")
        inventory = json.loads(encoded)
        records = inventory.get("artifacts") if isinstance(inventory, dict) else None
        if not isinstance(records, list):
            raise ValueError("sealed artifact inventory records are malformed")
        if expected_count != len(records):
            raise ValueError("sealed artifact inventory count does not match the manifest")
        seen_paths: set[str] = set()
        record_index: dict[str, dict[str, Any]] = {}
        for record in records:
            if not isinstance(record, dict):
                raise ValueError("sealed artifact inventory record is not an object")
            relative = record.get("path")
            byte_size = record.get("byte_size")
            sha256 = record.get("sha256")
            if not isinstance(relative, str) or not isinstance(byte_size, int):
                raise ValueError("sealed artifact inventory identity is malformed")
            if not isinstance(sha256, str) or len(sha256) != 64:
                raise ValueError("sealed artifact inventory digest is malformed")
            if any(character not in "0123456789abcdef" for character in sha256):
                raise ValueError("sealed artifact digest is not lowercase hexadecimal")
            normalized = Path(relative).as_posix()
            if normalized != relative or relative in seen_paths:
                raise ValueError("sealed artifact path is noncanonical or duplicated")
            seen_paths.add(relative)
            record_index[relative] = record
            artifact = (directory / relative).resolve()
            if directory.resolve() not in artifact.parents or not artifact.is_file():
                raise ValueError(f"sealed artifact is missing or unsafe: {relative}")
            if artifact.stat().st_size != byte_size:
                raise ValueError(f"sealed artifact byte size changed: {relative}")
            digest = hashlib.sha256()
            with artifact.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
            if digest.hexdigest() != sha256:
                raise ValueError(f"sealed artifact hash changed: {relative}")
        actual_paths = {
            path.relative_to(directory).as_posix()
            for path in directory.rglob("*")
            if path.is_file()
            and path.relative_to(directory).as_posix()
            not in {"artifact_inventory.json", "run_manifest.json"}
            and not path.relative_to(directory)
            .as_posix()
            .startswith(("reports/", "screenshots/", "logs/"))
        }
        if seen_paths != actual_paths:
            raise ValueError("sealed artifact inventory does not exactly cover core artifacts")
        with self._cache_lock:
            self._validation_cache[resolved_directory] = cache_key
            self._inventory_cache[resolved_directory] = record_index
