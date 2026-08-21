"""Coherent command surface for acquisition, computation, and replay."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, cast

import psutil  # type: ignore[import-untyped]
import typer

for _thread_variable in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ.setdefault(_thread_variable, "1")

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)
ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "raw" / "extracted"
DEFAULT_DERIVED_ROOT = ROOT / "data" / "derived" / "bim4lca"
DEFAULT_RUNS_ROOT = ROOT / "artifacts" / "runs"


def _print(payload: Any) -> None:
    typer.echo(json.dumps(payload, indent=2, default=str, sort_keys=True))


def _run(command: list[str], *, cwd: Path = ROOT) -> None:
    typer.echo(json.dumps({"event": "command_started", "command": command, "cwd": str(cwd)}))
    completed = subprocess.run(command, cwd=cwd, check=False)
    if completed.returncode:
        raise typer.Exit(completed.returncode)


@app.command()
def doctor() -> None:
    """Inspect required and optional execution capabilities without changing them."""
    import importlib.metadata

    gpu: dict[str, Any] = {"available": False}
    if shutil.which("nvidia-smi"):
        query = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,driver_version",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if query.returncode == 0:
            values = [value.strip() for value in query.stdout.strip().split(",")]
            gpu = {
                "available": True,
                "name": values[0],
                "memory_mib": int(values[1]),
                "driver": values[2],
            }
    packages: dict[str, str | None] = {}
    for name in ("ifcopenshell", "ortools", "pydantic", "pint", "numpy", "scipy"):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    disk = psutil.disk_usage(ROOT.anchor)
    docker_daemon = False
    if shutil.which("docker"):
        docker_daemon = (
            subprocess.run(
                ["docker", "info"], capture_output=True, text=True, check=False, timeout=10
            ).returncode
            == 0
        )
    payload = {
        "status": "pass" if all(packages.values()) else "fail",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "cpu": {"logical": psutil.cpu_count(), "physical": psutil.cpu_count(logical=False)},
        "memory_gib": round(psutil.virtual_memory().total / 2**30, 2),
        "disk_free_gib": round(disk.free / 2**30, 2),
        "gpu": gpu,
        "tools": {
            name: shutil.which(name)
            for name in (
                "uv",
                "node",
                "npm",
                "pnpm",
                "make",
                "docker",
                "nvcc",
                "IfcConvert",
                "EnergyPlus",
            )
        },
        "docker_daemon": docker_daemon,
        "packages": packages,
        "numerics": {
            "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS"),
            "OPENBLAS_NUM_THREADS": os.environ.get("OPENBLAS_NUM_THREADS"),
        },
    }
    _print(payload)
    if payload["status"] != "pass":
        raise typer.Exit(1)


@app.command("fetch-data")
def fetch_data(action: str = typer.Option("all", help="fetch, verify, extract, or all")) -> None:
    """Reconstruct the official source snapshot with strict hash enforcement."""
    script = ROOT / "scripts" / "fetch_data.py"
    if not script.exists():
        typer.echo(json.dumps({"status": "fail", "reason": "fetcher_missing", "path": str(script)}))
        raise typer.Exit(2)
    _run([sys.executable, str(script), action])


@app.command("audit-baseline")
def audit_baseline(
    source_root: Path = typer.Option(DEFAULT_SOURCE_ROOT),
    output_dir: Path = typer.Option(DEFAULT_DERIVED_ROOT / "audit"),
) -> None:
    """Parse and audit all five verified IFC source files."""
    from concordia.ingest.workflow import audit_federation

    result = audit_federation(source_root, output_dir, validate_ifcopenshell=True)
    status = "pass" if result.get("parse_gate") == "pass" else "fail"
    _print({"status": status, "artifacts": result})
    if status != "pass":
        raise typer.Exit(1)


@app.command()
def baseline(
    source_root: Path = typer.Option(DEFAULT_SOURCE_ROOT),
    output_dir: Path = typer.Option(DEFAULT_DERIVED_ROOT / "baseline"),
) -> None:
    """Freeze a deterministic normalized analysis baseline."""
    from concordia.ingest.workflow import freeze_normalized_baseline

    result = freeze_normalized_baseline(source_root, output_dir)
    gates = {
        "parse_gate": result.get("parse_gate"),
        "alignment_status": result.get("alignment_status"),
    }
    status = (
        "pass"
        if gates["parse_gate"] == "pass" and gates["alignment_status"] == "plausible"
        else "fail"
    )
    _print({"status": status, "gates": gates, "artifacts": result})
    if status != "pass":
        raise typer.Exit(1)


@app.command()
def benchmark(
    seed: int = typer.Option(20260816),
    profile: str = typer.Option("benchmark"),
    output_root: Path = typer.Option(DEFAULT_RUNS_ROOT),
) -> None:
    """Exhaustively validate the enumeratable Coupled Service-Bay Benchmark."""
    from concordia.optimization.campaign import run_coupled_service_bay

    result = run_coupled_service_bay(profile=profile, seed=seed, output_root=output_root)
    _print(_campaign_summary(result))


@app.command()
def optimize(
    profile: str = typer.Option("smoke"),
    seed: int = typer.Option(20260816),
    parameters: Path = typer.Option(
        DEFAULT_DERIVED_ROOT / "baseline" / "service_spine_parameters.json"
    ),
    output_root: Path = typer.Option(DEFAULT_RUNS_ROOT),
    resume: bool = typer.Option(False),
    mechanism: str = typer.Option("coupled"),
) -> None:
    """Execute a real source-parameterized campaign; cache/resume use is logged."""
    from concordia.optimization.campaign import run_service_spine_campaign

    if not parameters.exists():
        typer.echo(
            json.dumps(
                {
                    "status": "fail",
                    "reason": "normalized_baseline_parameters_missing",
                    "path": str(parameters),
                    "next": "run `concordia baseline`",
                }
            )
        )
        raise typer.Exit(2)
    result = run_service_spine_campaign(
        parameters,
        profile=profile,
        seed=seed,
        output_root=output_root,
        resume=resume,
        mechanism=mechanism,
    )
    _print(_campaign_summary(result))


@app.command()
def verify(
    run: str = typer.Option(..., help="Run ID or run directory name"),
    candidate: str = typer.Option(..., help="Content-hash candidate ID"),
    runs_root: Path = typer.Option(DEFAULT_RUNS_ROOT),
) -> None:
    """Independently reload and verify one frozen candidate exchange."""
    from concordia.verification.independent import verify_bundle_candidate

    report = verify_bundle_candidate(runs_root, run, candidate)
    _print(report.model_dump(mode="json") if hasattr(report, "model_dump") else report)
    status = getattr(report, "status", None)
    if str(getattr(status, "value", status)) != "pass":
        raise typer.Exit(3)


@app.command()
def ablations(
    profile: str = typer.Option("benchmark"),
    seed: list[int] = typer.Option([20260816]),
    parameters: Path = typer.Option(
        DEFAULT_DERIVED_ROOT / "baseline" / "service_spine_parameters.json"
    ),
    output_root: Path = typer.Option(DEFAULT_RUNS_ROOT / "ablations"),
) -> None:
    """Run equal-contract mechanism ablations and retain adverse results."""
    from concordia.optimization.ablations import run_mechanism_ablations

    if not parameters.exists():
        raise typer.BadParameter(f"missing baseline parameters: {parameters}")
    result = run_mechanism_ablations(
        parameters, profile=profile, seeds=tuple(seed), output_root=output_root
    )
    _print({name: [_campaign_summary(item) for item in runs] for name, runs in result.items()})


@app.command()
def report(
    run: str = typer.Option(...),
    runs_root: Path = typer.Option(DEFAULT_RUNS_ROOT),
) -> None:
    """Generate synchronized HTML/PDF reports from sealed run data."""
    from concordia.api.store import RunBundleStore
    from concordia.reporting import generate_reports

    store = RunBundleStore(runs_root)
    bundle = store.load_bundle(run)
    run_dir = store.run_directory(run)
    artifacts = generate_reports(bundle, run_dir / "reports")
    _print(
        {
            "status": "pass",
            "artifacts": {
                "html": artifacts.html_path,
                "pdf": artifacts.pdf_path,
                "claim_ledger": artifacts.claim_ledger_path,
                "report_hash": artifacts.report_hash,
            },
        }
    )


@app.command()
def site(
    address: str = typer.Option(..., help="Street address to geocode (OpenStreetMap Nominatim)"),
    parcel_geojson: Path | None = typer.Option(
        None, help="Authoritative parcel polygon (GeoJSON, WGS84); otherwise a lot is assumed"
    ),
    lot_frontage: float = typer.Option(40.0, help="Assumed lot frontage in meters"),
    lot_depth: float = typer.Option(32.0, help="Assumed lot depth in meters"),
    front_setback: float = typer.Option(5.0),
    side_setback: float = typer.Option(3.0),
    rear_setback: float = typer.Option(5.0),
    max_height: float = typer.Option(24.0, help="Declared height limit in meters"),
    max_far: float = typer.Option(3.0, help="Declared floor-area ratio limit"),
    max_coverage: float = typer.Option(0.6, help="Declared maximum site coverage (0-1)"),
    seed: int = typer.Option(20260816),
    topology_budget: int = typer.Option(32, help="Service topologies evaluated per massing"),
    output_root: Path = typer.Option(ROOT / "artifacts" / "site"),
) -> None:
    """Generate and evaluate building massings for a located parcel (unqualified prototype)."""
    from concordia.site.geodata import fetch_site_context, geocode_address
    from concordia.site.massing import generate_massings
    from concordia.site.parcel import load_parcel_geojson, synthesize_parcel
    from concordia.site.report import SiteRunBundle, bundle_run_id, now_iso, write_bundle
    from concordia.site.services import evaluate_building, pareto_front, select_hero
    from concordia.site.zoning import ZoningRules, buildable_envelope

    started = time.perf_counter()
    cache_root = ROOT / "data" / "derived" / "site_context"
    geocode = geocode_address(address, cache_root)
    context = fetch_site_context(geocode, cache_root)
    if parcel_geojson is not None:
        parcel = load_parcel_geojson(parcel_geojson, context)
    else:
        parcel = synthesize_parcel(context, frontage_m=lot_frontage, depth_m=lot_depth)
    rules = ZoningRules(
        front_setback_m=front_setback,
        side_setback_m=side_setback,
        rear_setback_m=rear_setback,
        max_height_m=max_height,
        max_far=max_far,
        max_coverage=max_coverage,
    )
    envelope = buildable_envelope(parcel, rules)
    massings = generate_massings(parcel, envelope, rules)
    if not massings:
        typer.echo(json.dumps({"status": "fail", "reason": "no_massing_fits_envelope"}))
        raise typer.Exit(2)
    buildings = tuple(
        evaluate_building(massing, parcel, rules, seed=seed, topology_budget=topology_budget)
        for massing in massings
    )
    front = pareto_front(buildings)
    hero = select_hero(buildings, front)
    bundle = SiteRunBundle(
        run_id=bundle_run_id(address, seed),
        seed=seed,
        address=address,
        created_at=now_iso(),
        wall_time_s=round(time.perf_counter() - started, 3),
        context=context,
        parcel=parcel,
        rules=rules,
        envelope=envelope,
        buildings=buildings,
        pareto_ids=front,
        hero_id=hero.candidate_id if hero else None,
    )
    out_dir = write_bundle(bundle, output_root)
    _print(
        {
            "status": "pass",
            "run_id": bundle.run_id,
            "address": geocode.display_name,
            "parcel_provenance": parcel.provenance,
            "massings": len(buildings),
            "feasible": sum(1 for item in buildings if item.feasible),
            "pareto": len(front),
            "hero": hero.massing.name if hero else None,
            "report": str(out_dir / "report.html"),
            "wall_time_s": bundle.wall_time_s,
        }
    )


@app.command()
def demo(
    run: str = typer.Option(...),
    host: str = typer.Option("127.0.0.1"),
    port: int = typer.Option(8000),
    runs_root: Path = typer.Option(DEFAULT_RUNS_ROOT),
) -> None:
    """Serve the investor app against an actual completed portable run bundle."""
    import uvicorn

    from concordia.api.app import create_app
    from concordia.api.store import BundleNotFoundError, RunBundleStore

    store = RunBundleStore(runs_root)
    try:
        bundle = store.load_bundle(run)
    except BundleNotFoundError:
        typer.echo(json.dumps({"status": "fail", "reason": "run_not_found", "run": run}))
        raise typer.Exit(2) from None
    if bundle.get("manifest", {}).get("state") != "completed":
        typer.echo(json.dumps({"status": "fail", "reason": "run_not_completed", "run": run}))
        raise typer.Exit(2)
    frontend_dist = ROOT / "frontend" / "dist"
    if not (frontend_dist / "index.html").is_file():
        typer.echo(
            json.dumps(
                {
                    "status": "fail",
                    "reason": "frontend_build_missing",
                    "next": "run `make frontend-build` or use `make demo RUN=<run_id>`",
                }
            )
        )
        raise typer.Exit(2)
    typer.echo(json.dumps({"status": "serving", "run": run, "url": f"http://{host}:{port}"}))
    uvicorn.run(
        create_app(
            runs_root=runs_root,
            frontend_dist=frontend_dist,
            selected_run=run,
        ),
        host=host,
        port=port,
    )


@app.command("live-challenge")
def live_challenge(
    seed: int = typer.Option(20260816),
    challenge: str = typer.Option("lock_original_shaft"),
    parameters: Path = typer.Option(
        DEFAULT_DERIVED_ROOT / "baseline" / "service_spine_parameters.json"
    ),
    output_root: Path = typer.Option(DEFAULT_RUNS_ROOT),
) -> None:
    """Execute a bounded new campaign under one observer-selected contract change."""
    from concordia.optimization.campaign import run_live_challenge

    result = run_live_challenge(parameters, challenge=challenge, seed=seed, output_root=output_root)
    _print(_campaign_summary(result))


@app.command("clean-room-test")
def clean_room_test() -> None:
    """Run the portable CI path without raw hero data or optimizer cache."""
    commands = [
        ["uv", "sync", "--extra", "dev", "--frozen"],
        ["npm", "--prefix", "frontend", "ci"],
        ["uv", "run", "ruff", "format", "--check", "."],
        ["uv", "run", "ruff", "check", "."],
        ["uv", "run", "mypy", "src/concordia"],
        ["uv", "run", "python", "scripts/audit_dependency_licenses.py"],
        [
            "uvx",
            "--from",
            "cffconvert==2.0.0",
            "cffconvert",
            "--validate",
            "-i",
            "CITATION.cff",
        ],
        ["uv", "run", "pytest", "-m", "not golden and not slow"],
        ["uv", "run", "concordia", "benchmark", "--profile", "ci", "--seed", "20260816"],
        ["npm", "--prefix", "frontend", "test"],
        ["npm", "--prefix", "frontend", "run", "build"],
        ["npm", "--prefix", "frontend", "exec", "--", "playwright", "install", "chromium"],
        ["npm", "--prefix", "frontend", "run", "test:e2e"],
    ]
    for command in commands:
        _run(command)
    _print(
        {
            "status": "pass",
            "scope": (
                "cache-independent synthetic CI reproduction; not the full source acquisition, "
                "explicit frozen-candidate reload, report, or real-GLB replay path documented in "
                "docs/reproduction.md, and not a separate operating-system image"
            ),
        }
    )


def _campaign_summary(result: Any) -> dict[str, Any]:
    manifest = getattr(result, "manifest", None)
    if manifest is not None:
        manifest_data = (
            manifest.model_dump(mode="json") if hasattr(manifest, "model_dump") else dict(manifest)
        )
        reports = getattr(result, "verification_reports", ())
        return {
            "status": manifest_data.get("state"),
            "run_id": manifest_data.get("run_id"),
            "profile": manifest_data.get("profile"),
            "seed": manifest_data.get("seed"),
            "wall_time_s": manifest_data.get("recorded_wall_time_s"),
            "solver_backend": manifest_data.get("solver_backend"),
            "source_hash": manifest_data.get("source_hash"),
            "actual_counts": manifest_data.get("actual_counts", {}),
            "baseline_candidate_id": getattr(result, "baseline_candidate_id", None),
            "selected_candidate_id": getattr(result, "selected_candidate_id", None),
            "pareto_candidate_ids": list(getattr(result, "pareto_candidate_ids", ())),
            "verification": [
                {
                    "candidate_id": getattr(report, "candidate_id", None),
                    "status": getattr(getattr(report, "status", None), "value", None),
                }
                for report in reports
            ],
            "bundle_path": getattr(result, "bundle_path", None),
            "checkpoint_path": getattr(result, "checkpoint_path", None),
        }
    if hasattr(result, "summary"):
        summary = result.summary()
        if hasattr(summary, "model_dump"):
            return cast(dict[str, Any], summary.model_dump(mode="json"))
        if isinstance(summary, dict):
            return cast(dict[str, Any], summary)
    if hasattr(result, "model_dump"):
        return cast(dict[str, Any], result.model_dump(mode="json"))
    if isinstance(result, dict):
        return cast(dict[str, Any], result)
    return {"status": "completed", "result": str(result)}


if __name__ == "__main__":
    app()
