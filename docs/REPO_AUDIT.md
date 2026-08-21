# Repository audit — Oma investor frontend

Date: 2026-08-20 · Auditor: automated pass over the full tree (not just the README)

## What the system actually does

Concordia-Lite (publicly: **Oma Lite**) is a Python research prototype for bounded,
coupled analytical search over building service-spine configurations, run against a
real, professionally authored IFC federation model (the BIM4LCA Nordic Timber Office,
CC BY-SA 4.0). One sealed campaign is committed to the repository:

- Run `run_c0f34268ae529f0c`, sealed 2026-08-17, code commit `d368243d…`, seed 20260816.
- 704 explicit proposals → 608 engineering-feasible, 96 screened infeasible.
- All 96 infeasible candidates drew a repair attempt; **52 repairs succeeded** (repairs
  create new candidate states with full transformation lineage — `parent_id`,
  `repair_of`, pre/postconditions — recorded per candidate).
- **39 Pareto members** (statuses: 19 `pareto`, 10 `promoted`, 10 `verification_failed`).
- **0 verified finalists**: the fail-closed release gate promoted nothing — an honest
  recorded outcome, surfaced in the frontend rather than hidden.
- Recorded wall time 384.3 s ≈ **6.4 minutes**.

## Repository structure

| Area | Path | Notes |
|---|---|---|
| Engine | `src/concordia/{kernel,representation,routing,disciplines,optimization,transformations,verification,causal,uncertainty}` | Pydantic frozen models, CP-SAT topology enumeration (OR-Tools), deterministic A* routing, Darcy–Weisbach ventilation/hydronics, 3-phase radial feeder, conceptual timber member, cost/carbon fixture factors |
| Evidence | `src/concordia/evidence`, `kernel/hashing.py` | Content-addressed evidence items; canonical hashing; every metric carries `evidence_id` |
| API | `src/concordia/api` (FastAPI) | `/api/runs`, portable bundle projection, artifact serving; `concordia demo` serves `frontend/dist` |
| Reporting | `src/concordia/reporting` | investor_report.html + technical_evidence.pdf generators |
| CLI | `src/concordia/cli/main.py` (Typer) | doctor, fetch-data, baseline, optimize, verify, report, demo, site |
| Sealed run | `artifacts/runs/run_c0f34268ae529f0c/` | manifest, objectives/analyses/candidates/pareto JSON+parquet, per-candidate dirs, baseline GLB |
| Frontend | `frontend/` | React 19 + Vite 6 + three.js 0.180 + TypeScript strict + Vitest + Playwright |
| Site prototype | `src/concordia/site` | separate land-to-massing extension (unrelated to this audit) |

## Where the numbers come from (computed vs supplied)

Everything shown on the Oma page is **computed by the sealed run** and read from
stored artifacts — nothing is hand-supplied:

- Search counts → `run_manifest.json:actual_counts` (704/608/96/52/39, 0 finalists).
- Baseline metrics → `baseline/metrics.json` (distribution energy 1,530.85 kWh/yr, …).
- Candidate metrics → `objectives.json` (704 records, each metric with unit,
  uncertainty p10/p50/p90, evidence id, model scope).
- Pareto membership → `pareto.json` (39 ids) + `candidates.json` statuses.
- 3D routes → `analyses.json` `deterministic_route_embedding` records: full 3D
  polylines per system (ventilation/hydronic/electrical), lane, bends, penetrations
  — for **all 704 candidates**, and for the baseline in `baseline/evidence.json`.
- Structural utilization → recomputed from stored `structural_conceptual_member`
  inputs with the evaluator's own formula (U = M/(Mcap·(1−0.06·n_pen))).
- Federation 3D model → `baseline/baseline_geometry.glb` (11.3 MB, 5 discipline
  materials: architecture, electrical, hvac_plumbing_sprinkler, site, structure)
  with semantic sidecar; GLB SHA-256 matches the sidecar's recorded hash.

### Featured candidates (verified against the archive)

| Card | Candidate | Verified deltas vs baseline |
|---|---|---|
| Energy / Distribution | `candidate:02498867…` | −5.6% distribution energy (1,530.85→1,444.71), −5.4% feeder loss, −13.4% fan, −20% assemblies, −26.9% utilization; **worse:** +5.7% vent route, +13.3% carbon, +13.4% cost. Archive status `dominated`. |
| Fan / Fabrication / Space | `candidate:034e5075…` | −15.1% fan, −40% assemblies (5→3), +0.44 m² usable; **worse:** +19.2% pump, +0.9% distribution, +3.9% cost, +5.0% carbon, +1 penetration. Pareto member. |
| Cost / Carbon / Structure | `candidate:4b68dcc5…` | −13.5% cost, −4.0% carbon, −50% penetrations (2→1), −6.4% utilization, −15.1% fan, +0.44 m²; tradeoff is positional (leaves ~57 kWh/yr vs the energy minimum). Pareto member. |

**Discrepancies with the supplied result record** (data wins; see CLAIMS_LEDGER.md):
the supplied record attributed “50% fewer penetrations” to the energy candidate — in
the archive that candidate's penetrations are unchanged (2→2); the −50% belongs to the
cost/carbon candidate (and 159 others). The supplied “~8.9% cost / ~3.5% carbon”
ceilings are **understatements**: the stored Pareto front reaches −13.5% / −4.0%.
The frontend states the archive values.

## Frontend architecture selected

The existing stack was kept (no framework migration): React 19 + Vite + plain
three.js. Additions, all under `frontend/src/oma/`:

- `types.ts` / `copy.ts` — typed data schema and single-source investor copy
  (with a banned-phrase list enforced by tests).
- `spineScene.ts` — framework-free three.js scene: the run's analytical bay,
  both shaft options, service lanes, the penetrable beam, and **stored route
  polylines as tubes**; the before→after transition is a clipping-plane sweep
  (same camera, both states preloaded, eased, replayable); delta mode ghosts the
  baseline and highlights changed segments (computed by exact edge comparison).
- `FederationViewer.tsx` — the sealed GLB with Exterior / X-Ray / Systems modes
  (driven by the GLB's own discipline materials) plus a section cut.
- `SpineViewer.tsx`, `ParetoPlot.tsx`, `sections.tsx`, `OmaPage.tsx`, `OmaRoot.tsx`
  — candidate selector, synchronized metric panel with modality chips, the real
  39-point Pareto scatter, architecture diagram, moat, presenter mode.
- Data pack: `scripts/export_oma_demo_data.py` (repeatable export path) reads only
  sealed artifacts and writes `frontend/public/oma/oma-demo-data.json` + copies the
  GLB. The page makes **no external network calls**; fonts are system stacks.

Routing: `/` → Oma experience; `/#instrument` → the original evidence instrument
(fully preserved); `/?presenter=1` → presenter mode.

## Reused vs new

- Reused: the sealed run artifacts, the GLB + sidecar, the API/instrument app
  (untouched except entry routing), the test infrastructure.
- New: the `oma/` frontend module, the exporter script, docs, e2e spec.
- Not touched: optimization engine, evaluators, API — a thin, typed data adapter
  (the exporter) exposes existing outputs instead.

## Gaps and limitations

- Candidate-specific geometry exists only for the **service-spine domain** (routes,
  shafts, lanes) — there is no per-candidate whole-building GLB. The federation
  model is baseline-only and labeled as such in the UI; the spine diorama is
  labeled as the run's declared analytical domain.
- 39 Pareto members share only 14 distinct (energy, cost) positions — members
  differing in other objectives overlap exactly in the 2D scatter; the caption
  says so instead of jittering the truth.
- The Pareto front contains 10 `verification_failed` members; release gate
  promoted 0 finalists. Presented as honesty, not hidden.
- Playwright's bundled Chromium could not be downloaded on the audit machine
  (disk ~98% full). The suite runs against installed Chrome via
  `PLAYWRIGHT_CHANNEL=chrome npx playwright test` (config supports it; 6 passed,
  2 pre-existing conditional skips that need `CONCORDIA_BUNDLE_PATH`).
- The main JS chunk is ~1.1 MB minified (three.js statically imported by the spine
  scene). Acceptable for a local investor demo; code-splitting is a possible
  follow-up.
