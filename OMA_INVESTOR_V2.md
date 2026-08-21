# Oma investor v2 — port and overlay

This branch ports the pinned investor experience from `michaelbaum12/Oma` onto the directly related `DaviBaum/Concordia-Lite` codebase, then applies a stronger investor narrative and a fail-closed results exporter.

The branch bootstrap deliberately uses the exact reference commit whose parent is the current Concordia-Lite main commit:

- Concordia-Lite base: `85507f8588685ec9913de9f65a7a34cb9ce8f5e0`
- Oma reference: `a3831ef3d10ac67663528281dadf6ea7a4eb2692`

The source building, sealed run, 3D federation GLB, route geometry, Pareto points, candidate analyses, and evidence remain those already stored in `DaviBaum/Concordia-Lite`. The investor overlay changes presentation, candidate framing, the approved public results summary, and the pitch—not the underlying raw engineering artifacts.

## What the automated branch workflow does

1. Fetches and applies the pinned Oma reference commit without trusting a moving branch.
2. Decodes the versioned, text-only investor overlay stored under `scripts/oma_overlay/`.
3. Rebuilds the static investor JSON and 3D asset from this repository’s sealed run.
4. Re-validates every public result against the full stored candidate archive.
5. Runs frontend unit tests and a production build.
6. Commits the fully materialized result back to `oma-investor-v2`.

## Local use

```bash
python scripts/bootstrap_oma_investor_v2.py
python scripts/export_oma_demo_data.py
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend exec -- vite preview --host 127.0.0.1 --port 4310
```

Open:

- investor experience: `http://127.0.0.1:4310/`
- presenter mode: `http://127.0.0.1:4310/?presenter=1`
- technical evidence instrument: `http://127.0.0.1:4310/#instrument`

## Claim discipline

The page is intentionally bold about the category and planned architecture. Achieved prototype results remain labeled modeled, conceptual, or proxy. Different candidates won different objectives; no fictional “super-candidate” is created. The exporter fails closed when the sealed candidate archive no longer supports an approved public number.