from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from concordia.api.app import create_app
from concordia.api.store import RunBundleStore
from concordia.kernel.hashing import canonical_hash

FIXTURE_DESIGN = {
    "parameters": {"source_hash": "source"},
    "choice": {"shaft_id": "shaft-original"},
}
FIXTURE_DESIGN_HASH = canonical_hash(FIXTURE_DESIGN, prefix="design")
FIXTURE_CANDIDATE_ID = canonical_hash(
    {"design_hash": FIXTURE_DESIGN_HASH, "source_hash": "source"}, prefix="candidate"
)
FIXTURE_CANDIDATE_PATH = FIXTURE_CANDIDATE_ID.replace(":", "_")


def _seal_run(directory: Path, manifest: dict[str, object]) -> None:
    records = []
    for path in sorted(item for item in directory.rglob("*") if item.is_file()):
        relative = path.relative_to(directory).as_posix()
        if relative in {"artifact_inventory.json", "run_manifest.json"}:
            continue
        records.append(
            {
                "path": relative,
                "byte_size": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    inventory = {
        "schema_version": "concordia-lite.artifact-inventory.v1",
        "scope": "test fixture",
        "artifacts": records,
    }
    encoded = json.dumps(inventory, sort_keys=True, separators=(",", ":")).encode()
    (directory / "artifact_inventory.json").write_bytes(encoded)
    manifest["artifact_inventory_sha256"] = hashlib.sha256(encoded).hexdigest()
    manifest["artifact_inventory_count"] = len(records)
    (directory / "run_manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")), encoding="utf-8"
    )


def _write_run(root: Path, run_id: str = "run_test-run") -> str:
    directory = root / run_id
    directory.mkdir(parents=True)
    manifest = {
        "run_id": run_id,
        "created_at": "2026-08-16T00:00:00Z",
        "completed_at": "2026-08-16T00:00:01Z",
        "state": "completed",
        "code_commit": "test",
        "source_hash": "source",
        "dirty": False,
        "recorded_wall_time_s": 1.0,
        "configuration_hash": "configuration:test",
        "candidate_count": 1,
    }
    bundle = {
        "manifest": manifest,
        "source": {"building_name": "fixture"},
        "layers": [],
        "candidates": [
            {
                "candidate_id": FIXTURE_CANDIDATE_ID,
                "design_hash": FIXTURE_DESIGN_HASH,
                "status": "pareto",
                "fidelity": "fidelity_1",
                "topology_family": "fixture",
                "verification_status": "unknown",
                "verification_artifact_hash": None,
                "parent_id": None,
                "transformations": [],
                "constraints": [{"key": "clearance", "status": "pass"}],
                "failure_reasons": [],
                "metrics": {
                    "route_length_m": {
                        "value": 1.0,
                        "unit": "m",
                        "label": None,
                        "fidelity": None,
                        "evidence_id": "ev-1",
                        "model_scope": None,
                    }
                },
            }
        ],
        "baseline_candidate_id": FIXTURE_CANDIDATE_ID,
        "pareto_candidate_ids": [FIXTURE_CANDIDATE_ID],
        "events": [],
        "failures": [],
        "counterfactual_effects": [],
        "causal_chains": [],
        "evidence": [{"evidence_id": "ev-1", "status": "pass"}],
        "claims": [],
        "verification_reports": [],
        "adversarial_scenarios": {},
        "benchmark_validation": None,
        "reproduction": {},
    }
    bundle["causal_payload_hash"] = canonical_hash(
        {
            "counterfactual_effects": bundle["counterfactual_effects"],
            "causal_chains": bundle["causal_chains"],
        },
        prefix="causal-payload",
    )
    portable_sections = (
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
    bundle["portable_section_hashes"] = {
        section: canonical_hash(bundle.get(section), prefix="portable-section")
        for section in portable_sections
    }
    (directory / "demo_bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    (directory / "candidates.json").write_text(json.dumps(bundle["candidates"]), encoding="utf-8")
    (directory / "source_manifest.json").write_text(json.dumps(bundle["source"]), encoding="utf-8")
    (directory / "events.jsonl").write_text("", encoding="utf-8")
    (directory / "pareto.json").write_text(
        json.dumps({"candidate_ids": [FIXTURE_CANDIDATE_ID]}), encoding="utf-8"
    )
    candidate_directory = directory / "candidates" / FIXTURE_CANDIDATE_PATH
    candidate_directory.mkdir(parents=True)
    (candidate_directory / "candidate.json").write_text(
        json.dumps(
            {
                "candidate_id": FIXTURE_CANDIDATE_ID,
                "design_hash": bundle["candidates"][0]["design_hash"],
                "status": "pareto",
                "fidelity": "fidelity_1",
                "topology_family": "fixture",
                "verification_status": "unknown",
                "parent_id": None,
                "transformations": [],
                "metrics": [
                    {
                        "key": "route_length_m",
                        "value": {"value": 1.0, "unit": "m"},
                        "label": None,
                        "fidelity": None,
                        "evidence_id": "ev-1",
                        "model_scope": None,
                        "uncertainty": None,
                    }
                ],
                "design": FIXTURE_DESIGN,
                "constraints": [{"key": "clearance", "status": "pass"}],
                "evidence": [{"evidence_id": "ev-1"}],
                "failure_reasons": [],
            }
        ),
        encoding="utf-8",
    )
    (candidate_directory / "verification.json").write_text(
        json.dumps({"candidate_id": FIXTURE_CANDIDATE_ID, "status": "unknown"}),
        encoding="utf-8",
    )
    _seal_run(directory, manifest)
    return run_id


def test_bundle_endpoints_are_read_only_views(tmp_path: Path) -> None:
    run_id = _write_run(tmp_path)
    client = TestClient(create_app(runs_root=tmp_path, frontend_dist=tmp_path / "absent"))

    assert client.get("/api/runs").json()["runs"][0]["run_id"] == run_id
    assert client.get(f"/api/runs/{run_id}").json()["baseline_candidate_id"] == FIXTURE_CANDIDATE_ID
    assert (
        client.get(f"/api/runs/{run_id}/pareto").json()[0]["candidate_id"] == FIXTURE_CANDIDATE_ID
    )
    detail = client.get(f"/api/runs/{run_id}/candidates/{FIXTURE_CANDIDATE_ID}").json()
    assert detail["design"]["choice"]["shaft_id"] == "shaft-original"
    assert detail["constraints"][0]["key"] == "clearance"
    assert detail["authoritative_record_path"].endswith("candidate.json")
    assert client.get(f"/api/runs/{run_id}/evidence/ev-1").json()["status"] == "pass"
    assert (
        client.get(f"/api/runs/{run_id}/verification/{FIXTURE_CANDIDATE_ID}").json()["status"]
        == "unknown"
    )
    assert client.get(f"/api/runs/{run_id}/layers").json() == []
    assert client.get(f"/api/runs/{run_id}/counterfactuals").json() == []
    replay = client.get(f"/api/runs/{run_id}/events/stream")
    assert replay.status_code == 200
    assert replay.headers["x-concordia-stream-mode"] == "recorded-post-completion-replay"
    downloaded = client.get(f"/api/runs/{run_id}/bundle")
    assert downloaded.status_code == 200
    assert downloaded.json()["manifest"]["run_id"] == run_id
    assert "outer-run-inventory" in downloaded.headers["x-concordia-bundle-scope"]
    archive = client.get(f"/api/runs/{run_id}/archive")
    assert archive.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as payload:
        assert f"{run_id}/run_manifest.json" in payload.namelist()
        assert f"{run_id}/artifact_inventory.json" in payload.namelist()
        assert f"{run_id}/demo_bundle.json" in payload.namelist()


def test_catalog_skips_unsealed_runs_and_honors_selected_run(tmp_path: Path) -> None:
    selected = _write_run(tmp_path, "run_selected")
    _write_run(tmp_path, "run_other")
    partial = tmp_path / "run_partial"
    partial.mkdir()
    (partial / "run_manifest.json").write_text(
        json.dumps({"run_id": "run_partial", "state": "completed"}), encoding="utf-8"
    )
    client = TestClient(
        create_app(
            runs_root=tmp_path,
            frontend_dist=tmp_path / "absent",
            selected_run=selected,
        )
    )

    runs = client.get("/api/runs").json()["runs"]
    assert [item["run_id"] for item in runs] == [selected]
    assert client.get("/api/runs/run_other").status_code == 404
    assert client.get("/api/runs/run_other/bundle").status_code == 404
    health = client.get("/api/health").json()
    assert health["bundle_policy"] == "completed_inventory_valid_only"
    assert str(tmp_path.resolve()) not in json.dumps(health)


def test_catalog_rejects_manifest_candidate_count_that_differs_from_rows(tmp_path: Path) -> None:
    run_id = _write_run(tmp_path)
    directory = tmp_path / run_id
    manifest = json.loads((directory / "run_manifest.json").read_text(encoding="utf-8"))
    manifest["candidate_count"] = 7
    _seal_run(directory, manifest)

    client = TestClient(create_app(runs_root=tmp_path, frontend_dist=tmp_path / "absent"))
    assert client.get("/api/runs").json()["runs"] == []


def test_candidate_detail_rejects_record_projection_mismatch(tmp_path: Path) -> None:
    run_id = _write_run(tmp_path)
    directory = tmp_path / run_id
    record_path = directory / "candidates" / FIXTURE_CANDIDATE_PATH / "candidate.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["status"] = "verified_finalist"
    record_path.write_text(json.dumps(record), encoding="utf-8")
    manifest = json.loads((directory / "run_manifest.json").read_text(encoding="utf-8"))
    _seal_run(directory, manifest)

    client = TestClient(create_app(runs_root=tmp_path, frontend_dist=tmp_path / "absent"))
    response = client.get(f"/api/runs/{run_id}/candidates/{FIXTURE_CANDIDATE_ID}")
    assert response.status_code == 409
    assert "differs from its projection" in response.json()["detail"]


def test_tampered_or_uninventoried_core_artifact_is_rejected(tmp_path: Path) -> None:
    run_id = _write_run(tmp_path)
    directory = tmp_path / run_id
    (directory / "unsealed-extra.json").write_text("{}", encoding="utf-8")
    client = TestClient(create_app(runs_root=tmp_path, frontend_dist=tmp_path / "absent"))

    assert client.get("/api/runs").json()["runs"] == []
    assert client.get(f"/api/runs/{run_id}").status_code == 409


def test_cached_run_still_rehashes_the_requested_projection(tmp_path: Path) -> None:
    run_id = _write_run(tmp_path)
    client = TestClient(create_app(runs_root=tmp_path, frontend_dist=tmp_path / "absent"))
    assert client.get(f"/api/runs/{run_id}").status_code == 200
    projection = tmp_path / run_id / "demo_bundle.json"
    projection.write_bytes(projection.read_bytes() + b"\n")
    assert client.get(f"/api/runs/{run_id}").status_code == 409


def test_projection_events_and_pareto_must_match_sealed_canonical_files(
    tmp_path: Path,
) -> None:
    event_run = _write_run(tmp_path, "run_event_mismatch")
    event_directory = tmp_path / event_run
    event_bundle_path = event_directory / "demo_bundle.json"
    event_bundle = json.loads(event_bundle_path.read_text(encoding="utf-8"))
    event_bundle["events"] = [
        {
            "event_id": "fabricated",
            "sequence": 0,
            "type": "candidate_proposed",
            "timestamp": "2026-08-16T00:00:00Z",
            "payload": {},
        }
    ]
    event_bundle["portable_section_hashes"]["events"] = canonical_hash(
        event_bundle["events"], prefix="portable-section"
    )
    event_bundle_path.write_text(json.dumps(event_bundle), encoding="utf-8")
    event_manifest = json.loads((event_directory / "run_manifest.json").read_text(encoding="utf-8"))
    _seal_run(event_directory, event_manifest)
    client = TestClient(create_app(runs_root=tmp_path, frontend_dist=tmp_path / "absent"))
    response = client.get(f"/api/runs/{event_run}")
    assert response.status_code == 409
    assert "events differ" in response.json()["detail"]

    pareto_run = _write_run(tmp_path, "run_pareto_mismatch")
    pareto_directory = tmp_path / pareto_run
    pareto_bundle_path = pareto_directory / "demo_bundle.json"
    pareto_bundle = json.loads(pareto_bundle_path.read_text(encoding="utf-8"))
    pareto_bundle["pareto_candidate_ids"] = []
    pareto_bundle_path.write_text(json.dumps(pareto_bundle), encoding="utf-8")
    pareto_manifest = json.loads(
        (pareto_directory / "run_manifest.json").read_text(encoding="utf-8")
    )
    _seal_run(pareto_directory, pareto_manifest)
    response = client.get(f"/api/runs/{pareto_run}")
    assert response.status_code == 409
    assert "Pareto IDs differ" in response.json()["detail"]


def test_projection_candidates_and_source_must_match_canonical_files(tmp_path: Path) -> None:
    candidates_run = _write_run(tmp_path, "run_candidate_projection_mismatch")
    candidates_directory = tmp_path / candidates_run
    bundle_path = candidates_directory / "demo_bundle.json"
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    bundle["candidates"] = []
    bundle["portable_section_hashes"]["candidates"] = canonical_hash(
        bundle["candidates"], prefix="portable-section"
    )
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    manifest = json.loads((candidates_directory / "run_manifest.json").read_text(encoding="utf-8"))
    _seal_run(candidates_directory, manifest)
    client = TestClient(create_app(runs_root=tmp_path, frontend_dist=tmp_path / "absent"))
    response = client.get(f"/api/runs/{candidates_run}")
    assert response.status_code == 409
    assert "candidates differ" in response.json()["detail"]

    source_run = _write_run(tmp_path, "run_source_projection_mismatch")
    source_directory = tmp_path / source_run
    bundle_path = source_directory / "demo_bundle.json"
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    bundle["source"]["building_name"] = "fabricated source"
    bundle["portable_section_hashes"]["source"] = canonical_hash(
        bundle["source"], prefix="portable-section"
    )
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    manifest = json.loads((source_directory / "run_manifest.json").read_text(encoding="utf-8"))
    _seal_run(source_directory, manifest)
    response = client.get(f"/api/runs/{source_run}")
    assert response.status_code == 409
    assert "source field differs" in response.json()["detail"]


def test_candidate_content_hash_id_is_recomputed() -> None:
    record = {
        "candidate_id": "candidate:fabricated",
        "design_hash": FIXTURE_DESIGN_HASH,
        "design": FIXTURE_DESIGN,
    }
    projection = dict(record)
    with pytest.raises(ValueError, match="content-hash ID"):
        RunBundleStore._validate_candidate_projection(record, projection, source_hash="source")


def test_artifact_path_traversal_fails(tmp_path: Path) -> None:
    run_id = _write_run(tmp_path)
    client = TestClient(create_app(runs_root=tmp_path, frontend_dist=tmp_path / "absent"))
    response = client.get(f"/api/runs/{run_id}/artifacts/%2E%2E/run_manifest.json")
    assert response.status_code == 404


def test_report_route_always_uses_report_set_integrity_orchestrator(
    tmp_path: Path, monkeypatch
) -> None:
    run_id = _write_run(tmp_path)
    report_dir = tmp_path / run_id / "reports"
    report_dir.mkdir()
    for name in (
        "investor_report.html",
        "technical_evidence.pdf",
        "claim_ledger.json",
        "report_artifacts.json",
    ):
        (report_dir / name).write_text("existing", encoding="utf-8")
    calls: list[Path] = []

    def fake_generate_reports(bundle, output_dir):
        target = Path(output_dir)
        calls.append(target)
        return SimpleNamespace(
            html_path=target / "investor_report.html",
            pdf_path=target / "technical_evidence.pdf",
            claim_ledger_path=target / "claim_ledger.json",
            manifest_path=target / "report_artifacts.json",
            report_hash="sha256:report-set",
            canonical_input_hash="sha256:input",
            renderer_config_hash="sha256:renderer",
            reused=True,
        )

    monkeypatch.setattr("concordia.reporting.generate_reports", fake_generate_reports)
    client = TestClient(create_app(runs_root=tmp_path, frontend_dist=tmp_path / "absent"))
    response = client.post(f"/api/runs/{run_id}/reports")

    assert response.status_code == 201
    assert calls == [report_dir]
    assert response.json()["status"] == "existing"
    assert response.json()["report_hash"] == "sha256:report-set"
    assert response.json()["artifacts"]["manifest"].endswith("report_artifacts.json")
    assert response.json()["artifacts"]["report_artifacts"].endswith("report_artifacts.json")
    assert (
        client.get(f"/api/runs/{run_id}/artifacts/reports/investor_report.html").status_code == 409
    )
    assert client.get(f"/api/runs/{run_id}/artifacts/logs/unindexed.log").status_code == 409


def test_live_run_api_fails_closed_without_parameter_artifact(tmp_path: Path) -> None:
    client = TestClient(
        create_app(
            runs_root=tmp_path,
            frontend_dist=tmp_path / "absent",
            parameters_path=tmp_path / "missing-parameters.json",
        )
    )
    response = client.post(
        "/api/live-runs",
        json={"challenge": "lock_original_shaft", "seed": 20260816},
    )
    assert response.status_code == 409
    assert "parameter artifact is unavailable" in response.json()["detail"]
    assert client.get("/api/live-runs/not-a-job").status_code == 404


def test_random_candidate_recomputation_is_fresh_and_nonpersistent(
    tmp_path: Path, monkeypatch
) -> None:
    run_id = _write_run(tmp_path)

    def fake_verify(root, requested_run, candidate_id):
        assert Path(root) == tmp_path.resolve()
        assert requested_run == run_id
        assert candidate_id == FIXTURE_CANDIDATE_ID
        return SimpleNamespace(
            status=SimpleNamespace(value="pass"),
            model_dump=lambda mode: {
                "candidate_id": candidate_id,
                "status": "pass",
                "mode": mode,
            },
        )

    monkeypatch.setattr("concordia.verification.independent.verify_bundle_candidate", fake_verify)
    client = TestClient(create_app(runs_root=tmp_path, frontend_dist=tmp_path / "absent"))
    response = client.post(f"/api/runs/{run_id}/recompute-random")

    assert response.status_code == 200
    payload = response.json()
    assert payload["candidate_id"] == FIXTURE_CANDIDATE_ID
    assert payload["recomputation_class"] == "fresh_isolated_duplicate_recomputation"
    assert payload["fidelity_3"] is False
    assert payload["cache_use"] == "none"
    assert payload["persisted"] is False
