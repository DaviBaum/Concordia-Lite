# Concordia-Lite

> **Public branding note:** the company and platform are presented publicly as
> **Oma**; this prototype is referred to as **Oma Lite, originally developed as
> Concordia Lite**. The internal codebase retains the Concordia-Lite name to avoid
> breakage. The investor-facing frontend lives at `frontend/` (Oma experience at
> `/`, the original evidence instrument at `/#instrument`, presenter mode at
> `/?presenter=1`). See `docs/REPO_AUDIT.md`, `docs/INVESTOR_DEMO_SCRIPT.md`,
> `docs/INVESTOR_QA.md`, and `docs/CLAIMS_LEDGER.md`.
>
> To (re)stage the demo's static data pack from the sealed run:
> `uv run python scripts/export_oma_demo_data.py`, then
> `cd frontend && npm ci && npm run build && npx vite preview --port 4310`.
> The demo makes no external network calls at runtime.

Concordia-Lite is an executable research prototype for bounded, coupled analytical search of selected internal structure and building-service configurations. Its hero source is the permit-phase Nordic BIM4LCA Timber Office, a professionally authored multidisciplinary research design distributed under CC BY-SA 4.0. The current source observation does not establish that the modeled service-bay choices are eligible design freedoms, so source-linked searches are explicitly marked as unqualified analytical proxies.

The visible architecture is protected. The system may change only preregistered internal choices. It computes and stores every displayed metric; the browser does not invent engineering numbers. Results are described as the **best found under the recorded contract, budget, and model scope**, never as a global optimum or permit-ready design.

## Quick start

Requirements: Python 3.12, `uv`, Node 20+, npm, and about 6 GiB free disk for the official source snapshot and working artifacts.

```powershell
uv sync --extra dev --frozen
npm --prefix frontend ci
uv run python scripts/audit_dependency_licenses.py
uv run concordia doctor
uv run concordia fetch-data
uv run concordia audit-baseline
uv run concordia baseline
uv run concordia benchmark --seed 20260816
uv run concordia optimize --profile smoke --seed 20260816
uv run concordia verify --run <run_id> --candidate <candidate_id>
uv run concordia report --run <run_id>
npm --prefix frontend run build
uv run concordia demo --run <run_id>
```

The equivalent GNU Make targets are documented by `make help`. On Windows without `make`, the `uv run concordia ...` commands above are authoritative.

## Site prototype (unqualified extension)

`uv run concordia site --address "..."` geocodes an address via OpenStreetMap, loads a
GeoJSON parcel or synthesizes a road-oriented lot, applies user-declared zoning rules,
generates massing candidates, and evaluates one representative per-floor service bay per
massing through the frozen evaluator stack. Outputs land in `artifacts/site/<run_id>/`
(`report.html`, `site_run.json`, `hero_massing.glb`). Every result is an unqualified
conceptual proxy under the recorded seed and model scope — never a zoning determination,
code-compliance conclusion, or design. See the report's scope sheet and
`src/concordia/site/`.

## Scientific status

This repository distinguishes:

1. immutable IFC source files;
2. a hashed normalized analysis baseline with explicit inferences;
3. content-addressed candidates produced only by declared transformations or repairs;
4. an inventory-hashed computational run core, separate from post-run reports and screenshots.

Capability and verification state are explicit per discipline. `unknown` and `not_modeled` are valid outcomes. Source limitations and the exact model validity domain are recorded in [LIMITATIONS.md](LIMITATIONS.md).

Raw multi-gigabyte archives and derived runs are intentionally excluded from Git. Verified fetch manifests reconstruct them from the official publisher.

The current search implementation enumerates the tractable CP-SAT topology space, then evaluates a deterministic seeded subset under a recorded budget. It does not implement the proposed hierarchical/surrogate/F2/motif-cache/shadow-price mechanisms. See [LIMITATIONS.md](LIMITATIONS.md) and [docs/optimization_method.md](docs/optimization_method.md).

## Licenses

Source code is Apache-2.0. Downloaded BIM4LCA data and derived adaptations are CC BY-SA 4.0. Third-party components retain their own licenses; see [DATA_LICENSES.md](DATA_LICENSES.md) and [NOTICE](NOTICE).
