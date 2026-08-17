"""FastAPI application exposing sealed Concordia-Lite run artifacts."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import tempfile
import threading
import uuid
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, cast

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from .store import BundleNotFoundError, RunBundleStore


class LiveRunRequest(BaseModel):
    """Bounded observer-selected change; live execution never resumes a cache."""

    challenge: str = Field(default="lock_original_shaft", min_length=1, max_length=128)
    seed: int = 20260816
    disconnect_cache: Literal[True] = True


def create_app(
    runs_root: Path | None = None,
    frontend_dist: Path | None = None,
    parameters_path: Path | None = None,
    selected_run: str | None = None,
) -> FastAPI:
    root = runs_root or Path(os.environ.get("CONCORDIA_RUNS_ROOT", "artifacts/runs"))
    selected = selected_run or os.environ.get("CONCORDIA_SELECTED_RUN")
    store = RunBundleStore(root, selected_run=selected)
    live_parameters = parameters_path or Path(
        os.environ.get(
            "CONCORDIA_PARAMETERS_PATH",
            "data/derived/bim4lca/baseline/service_spine_parameters.json",
        )
    )
    app = FastAPI(title="Concordia-Lite", version="0.1.0")
    app.state.bundle_store = store
    app.state.live_jobs = {}
    app.state.live_jobs_lock = threading.Lock()

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "run_count": len(store.list_runs()),
            "bundle_policy": "completed_inventory_valid_only",
            "selected_run": selected,
        }

    @app.get("/api/runs")
    def list_runs() -> dict[str, Any]:
        return {"runs": store.list_runs()}

    @app.get("/api/runs/{run_id}")
    def run_bundle(run_id: str) -> dict[str, Any]:
        return _or_404(lambda: store.load_bundle(run_id))

    @app.get("/api/runs/{run_id}/bundle")
    def download_bundle(run_id: str) -> FileResponse:
        path = _or_404(lambda: store.artifact(run_id, "demo_bundle.json"))
        return FileResponse(
            path,
            media_type="application/json",
            filename=f"{run_id}_portable_bundle.json",
            headers={
                "X-Concordia-Bundle-Scope": (
                    "portable-projection-integrity-depends-on-outer-run-inventory"
                )
            },
        )

    @app.get("/api/runs/{run_id}/archive")
    def download_archive(run_id: str) -> FileResponse:
        """Return a deterministic point-in-time snapshot of the complete run directory.

        The manifest/inventory seal covers the computational core. Derived report, screenshot,
        and log namespaces are included as point-in-time bytes. Reports have a separate index;
        screenshots and logs are explicitly unverified.
        """

        directory = _or_404(lambda: store.run_directory(run_id, force_validation=True))
        report_directory = directory / "reports"
        if report_directory.is_dir() and any(report_directory.iterdir()):
            from concordia.reporting import (
                ReportDataError,
                ReportIntegrityError,
                validate_report_set,
            )

            try:
                validate_report_set(store.load_bundle(run_id), report_directory)
            except (ReportDataError, ReportIntegrityError) as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
        with tempfile.NamedTemporaryFile(
            prefix=f"{run_id}_", suffix=".zip", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
        try:
            with zipfile.ZipFile(
                temporary_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
            ) as archive:
                for path in sorted(item for item in directory.rglob("*") if item.is_file()):
                    if path.is_symlink():
                        raise HTTPException(
                            status_code=409, detail="run archive contains a symlink"
                        )
                    relative = path.relative_to(directory).as_posix()
                    info = zipfile.ZipInfo(f"{directory.name}/{relative}")
                    info.date_time = (1980, 1, 1, 0, 0, 0)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o100644 << 16
                    with path.open("rb") as source, archive.open(info, "w") as target:
                        shutil.copyfileobj(source, target, length=1024 * 1024)
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise
        return FileResponse(
            temporary_path,
            media_type="application/zip",
            filename=f"{run_id}_full_snapshot.zip",
            headers={
                "X-Concordia-Archive-Scope": "sealed-core-plus-derived-point-in-time",
                "X-Concordia-Derived-Integrity": (
                    "reports-separately-indexed-screenshots-and-logs-unverified"
                ),
            },
            background=BackgroundTask(temporary_path.unlink, missing_ok=True),
        )

    @app.get("/api/runs/{run_id}/events")
    def events(run_id: str) -> list[dict[str, Any]]:
        return _or_404(lambda: store.read_events(run_id))

    @app.get("/api/runs/{run_id}/events/stream")
    async def event_stream(run_id: str) -> StreamingResponse:
        records = _or_404(lambda: store.read_events(run_id))

        async def generate() -> Any:
            for record in records:
                yield f"data: {json.dumps(record, separators=(',', ':'))}\n\n"

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={"X-Concordia-Stream-Mode": "recorded-post-completion-replay"},
        )

    @app.get("/api/runs/{run_id}/candidates")
    def candidates(
        run_id: str,
        status: Annotated[list[str] | None, Query()] = None,
        fidelity: str | None = None,
    ) -> list[dict[str, Any]]:
        records = _record_list(
            _or_404(lambda: store.load_bundle(run_id)).get("candidates", []),
            "candidates",
        )
        if status:
            records = [item for item in records if item.get("status") in status]
        if fidelity:
            records = [item for item in records if item.get("fidelity") == fidelity]
        return records

    @app.get("/api/runs/{run_id}/pareto")
    def pareto(run_id: str) -> list[dict[str, Any]]:
        bundle = _or_404(lambda: store.load_bundle(run_id))
        records = _record_list(bundle.get("candidates", []), "candidates")
        identifiers = bundle.get("pareto_candidate_ids")
        if not isinstance(identifiers, list) or any(
            not isinstance(identifier, str) for identifier in identifiers
        ):
            raise HTTPException(status_code=409, detail="pareto_candidate_ids is malformed")
        selected = {str(identifier) for identifier in identifiers}
        return [item for item in records if item.get("candidate_id") in selected]

    @app.get("/api/runs/{run_id}/layers")
    def layers(run_id: str) -> list[dict[str, Any]]:
        return _record_list(
            _or_404(lambda: store.load_bundle(run_id)).get("layers", []),
            "layers",
        )

    @app.get("/api/runs/{run_id}/candidates/{candidate_id}")
    def candidate(run_id: str, candidate_id: str) -> dict[str, Any]:
        return _or_404(lambda: store.candidate(run_id, candidate_id))

    @app.get("/api/runs/{run_id}/compare")
    def compare(run_id: str, before: str, after: str) -> dict[str, Any]:
        return {
            "before": _or_404(lambda: store.candidate(run_id, before)),
            "after": _or_404(lambda: store.candidate(run_id, after)),
        }

    @app.get("/api/runs/{run_id}/evidence/{evidence_id}")
    def evidence(run_id: str, evidence_id: str) -> dict[str, Any]:
        return _or_404(lambda: store.evidence(run_id, evidence_id))

    @app.get("/api/runs/{run_id}/causal")
    def causal(run_id: str) -> list[dict[str, Any]]:
        return _record_list(
            _or_404(lambda: store.load_bundle(run_id)).get("causal_chains", []),
            "causal_chains",
        )

    @app.get("/api/runs/{run_id}/counterfactuals")
    def counterfactuals(run_id: str) -> list[dict[str, Any]]:
        return _record_list(
            _or_404(lambda: store.load_bundle(run_id)).get("counterfactual_effects", []),
            "counterfactual_effects",
        )

    @app.get("/api/runs/{run_id}/verification/{candidate_id}")
    def verification(run_id: str, candidate_id: str) -> dict[str, Any]:
        _or_404(lambda: store.candidate(run_id, candidate_id))
        safe_candidate = candidate_id.replace(":", "_").replace("/", "_").replace("\\", "_")
        path = f"candidates/{safe_candidate}/verification.json"
        file_path = _or_404(lambda: store.artifact(run_id, path))
        loaded = json.loads(file_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise HTTPException(status_code=409, detail="verification artifact is not an object")
        return cast(dict[str, Any], loaded)

    @app.post("/api/runs/{run_id}/recompute-random")
    def recompute_random_candidate(run_id: str) -> dict[str, Any]:
        """Freshly recompute one OS-random stored candidate through the isolated verifier."""

        from concordia.verification.independent import verify_bundle_candidate

        bundle = _or_404(lambda: store.load_bundle(run_id))
        candidates = _record_list(bundle.get("candidates", []), "candidates")
        candidate_ids = sorted(
            candidate_id
            for item in candidates
            if isinstance((candidate_id := item.get("candidate_id")), str) and candidate_id
        )
        if not candidate_ids:
            raise HTTPException(status_code=409, detail="run has no stored candidates")
        candidate_id = secrets.choice(candidate_ids)
        try:
            report = verify_bundle_candidate(store.root, run_id, candidate_id)
        except BundleNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {
            "run_id": run_id,
            "candidate_id": candidate_id,
            "selection_policy": "uniform_os_random_over_stored_candidate_ids",
            "recomputation_class": "fresh_isolated_duplicate_recomputation",
            "fidelity_3": False,
            "cache_use": "none",
            "persisted": False,
            "status": report.status.value,
            "report": report.model_dump(mode="json"),
        }

    @app.get("/api/runs/{run_id}/artifacts/{artifact_path:path}")
    def artifact(run_id: str, artifact_path: str) -> FileResponse:
        normalized = artifact_path.replace("\\", "/")
        if normalized.startswith("reports/"):
            from concordia.reporting import (
                ReportDataError,
                ReportIntegrityError,
                validate_report_set,
            )

            allowed = {
                "reports/investor_report.html",
                "reports/technical_evidence.pdf",
                "reports/claim_ledger.json",
                "reports/report_artifacts.json",
            }
            if normalized not in allowed:
                raise HTTPException(status_code=404, detail="report artifact is not indexed")
            bundle = _or_404(lambda: store.load_bundle(run_id))
            report_dir = _or_404(lambda: store.run_directory(run_id)) / "reports"
            try:
                validate_report_set(bundle, report_dir)
            except (ReportDataError, ReportIntegrityError) as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
        elif normalized.startswith(("screenshots/", "logs/")):
            raise HTTPException(
                status_code=409,
                detail="derived screenshot/log artifacts require a separate integrity index",
            )
        return FileResponse(_or_404(lambda: store.artifact(run_id, normalized)))

    @app.post("/api/runs/{run_id}/reports", status_code=201)
    def generate_run_report(run_id: str) -> dict[str, Any]:
        from concordia.reporting import ReportDataError, ReportIntegrityError, generate_reports

        bundle = _or_404(lambda: store.load_bundle(run_id))
        report_dir = _or_404(lambda: store.run_directory(run_id)) / "reports"
        try:
            artifacts = generate_reports(bundle, report_dir)
        except (ReportDataError, ReportIntegrityError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {
            "status": "existing" if artifacts.reused else "created",
            "report_hash": artifacts.report_hash,
            "canonical_input_hash": artifacts.canonical_input_hash,
            "renderer_config_hash": artifacts.renderer_config_hash,
            "artifacts": {
                "html": f"/api/runs/{run_id}/artifacts/reports/{artifacts.html_path.name}",
                "pdf": f"/api/runs/{run_id}/artifacts/reports/{artifacts.pdf_path.name}",
                "claim_ledger": (
                    f"/api/runs/{run_id}/artifacts/reports/{artifacts.claim_ledger_path.name}"
                ),
                "manifest": (
                    f"/api/runs/{run_id}/artifacts/reports/{artifacts.manifest_path.name}"
                ),
                "report_artifacts": (
                    f"/api/runs/{run_id}/artifacts/reports/{artifacts.manifest_path.name}"
                ),
            },
        }

    def execute_live_run(job_id: str, request: LiveRunRequest) -> None:
        from concordia.optimization.campaign import run_live_challenge

        with app.state.live_jobs_lock:
            app.state.live_jobs[job_id].update(
                {"state": "running", "started_at": datetime.now(UTC).isoformat()}
            )
        try:
            result = run_live_challenge(
                live_parameters,
                challenge=request.challenge,
                seed=request.seed,
                output_root=store.root,
            )
        except Exception as exc:  # surfaced as structured job evidence
            with app.state.live_jobs_lock:
                app.state.live_jobs[job_id].update(
                    {
                        "state": "failed",
                        "completed_at": datetime.now(UTC).isoformat(),
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
            return
        with app.state.live_jobs_lock:
            app.state.live_jobs[job_id].update(
                {
                    "state": "completed",
                    "completed_at": datetime.now(UTC).isoformat(),
                    "run_id": result.manifest.run_id,
                    "bundle_url": f"/api/runs/{result.manifest.run_id}",
                    "recorded_wall_time_s": result.manifest.recorded_wall_time_s,
                    "actual_counts": dict(result.manifest.actual_counts),
                }
            )

    @app.post("/api/live-runs", status_code=202)
    def create_live_run(
        request: LiveRunRequest, background_tasks: BackgroundTasks
    ) -> dict[str, Any]:
        from concordia.optimization.campaign import _apply_live_challenge, _load_parameters

        if not live_parameters.is_file():
            raise HTTPException(
                status_code=409,
                detail=f"live-run parameter artifact is unavailable: {live_parameters}",
            )
        try:
            _apply_live_challenge(_load_parameters(live_parameters), request.challenge)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        with app.state.live_jobs_lock:
            if any(
                job.get("state") in {"queued", "running"} for job in app.state.live_jobs.values()
            ):
                raise HTTPException(status_code=409, detail="a bounded live run is already active")
            job_id = f"live_{uuid.uuid4().hex[:16]}"
            app.state.live_jobs[job_id] = {
                "job_id": job_id,
                "state": "queued",
                "created_at": datetime.now(UTC).isoformat(),
                "challenge": request.challenge,
                "seed": request.seed,
                "cache_use": "none",
                "disconnect_cache": True,
                "execution_mode": "background_bounded_recomputation",
                "event_delivery": "post_completion_replay",
                "job_state_persistence": "process_memory_until_run_sealed",
            }
        background_tasks.add_task(execute_live_run, job_id, request)
        return dict(app.state.live_jobs[job_id])

    @app.get("/api/live-runs/{job_id}")
    def live_run_status(job_id: str) -> dict[str, Any]:
        with app.state.live_jobs_lock:
            job = app.state.live_jobs.get(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail="live run job not found")
            return dict(job)

    dist = frontend_dist or Path("frontend/dist")
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


def _record_list(value: Any, name: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise HTTPException(status_code=409, detail=f"{name} artifact is not an object list")
    return cast(list[dict[str, Any]], value)


def _or_404[T](operation: Callable[[], T]) -> T:
    try:
        return operation()
    except BundleNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


app = create_app()
