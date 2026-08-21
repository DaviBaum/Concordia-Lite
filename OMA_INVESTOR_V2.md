# Oma investor v2 — port and overlay

This branch ports the pinned investor experience from `michaelbaum12/Oma` onto the directly related `DaviBaum/Concordia-Lite` codebase, then applies a stronger investor narrative and a fail-closed results exporter.

The branch bootstrap deliberately uses the exact reference commit whose parent is the current Concordia-Lite main commit:

- Concordia-Lite base: `85507f8588685ec9913de9f65a7a34cb9ce8f5e0`
- Oma reference: `a3831ef3d10ac67663528281dadf6ea7a4eb2692`

The source building, sealed run, 3D federation GLB, route geometry, Pareto points, candidate analyses, and evidence remain those already stored in `DaviBaum/Concordia-Lite`. The investor overlay changes presentation, candidate framing, the approved public results summary, and the pitch—not the underlying raw engineering artifacts.

## Materialized investor experience

The branch now contains the actual investor application, not merely a design specification or mockup:

- the real stored federation GLB with exterior, X-ray, systems, and section modes;
- stored baseline and candidate route geometry with a smooth before/after transition;
- the complete 39-member Pareto visualization;
- the stronger Oma category pitch and closed-loop moat;
- presenter mode, investor script, Q&A, claims ledger, and meeting runbook;
- the original technical evidence instrument at `#instrument`.

## Validated public results

The v2 exporter read the complete sealed run and validated the public results before emitting the frontend data pack. The generated pack records the exact winning candidate, raw baseline and candidate values, model scope, candidate status, and Pareto membership for every headline.

Validated conservative public claims include:

- 704 configurations searched;
- 608 feasible designs;
- 96 infeasible designs rejected;
- 52 broken states automatically repaired;
- 39 Pareto-optimal alternatives;
- approximately 6.4 minutes recorded wall time;
- up to 5.6% lower modeled distribution energy;
- up to 15.1% lower modeled fan energy;
- up to 5.4% lower modeled feeder losses;
- 50% fewer structural penetrations;
- 40% fewer service-rack / assembly variants;
- 0.44 m² of modeled usable area recovered;
- approximately 6.4% lower conceptual structural utilization;
- up to approximately 8.9% lower modeled cost proxy;
- up to approximately 3.5% lower embodied-carbon proxy.

Different candidates won different objectives. The application never combines those results into a fictional super-candidate.

## Automated validation

The materialization workflow successfully:

1. applied the pinned Oma reference layer;
2. applied the investor v2 overlay;
3. rebuilt the JSON evidence pack and public GLB from this repository’s sealed run;
4. replayed the fail-closed result checks;
5. ran all frontend unit tests;
6. built the production Vite application;
7. uploaded the validated production build as a workflow artifact;
8. committed the fully materialized, deterministically formatted output to this branch.

The generated Python source is normalized before it is committed. The full E2E suite keeps the real federation and route scenes instead of replacing them with visual mocks; CI serializes the WebGL tests and gives the complete investor-page render enough time to load the real model and 39-point frontier. This human-authored update retriggers the repository’s full CI suite against the final materialized branch.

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

The page is intentionally bold about the category and planned architecture. Achieved prototype results remain labeled modeled, conceptual, or proxy. The exporter fails closed when the sealed candidate archive no longer supports an approved public number.