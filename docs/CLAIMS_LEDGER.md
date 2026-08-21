# Oma investor claims ledger

This ledger separates prototype evidence from the future Oma architecture. It is intentionally aggressive about the category and disciplined about achieved results.

## A. Prototype claims approved for the investor demo

Use these phrases:

- The prototype searched **704 configurations**.
- It found **608 feasible designs**.
- It rejected **96 infeasible designs**.
- It successfully repaired **52 broken configurations** during the search.
- It surfaced **39 Pareto-optimal alternatives**.
- The recorded full search took **approximately 6.4 minutes**.
- Across distinct candidate profiles, best observed results included:
  - **up to 5.6% lower modeled distribution energy**;
  - **up to 15.1% lower modeled fan energy**;
  - **up to 5.4% lower modeled feeder losses**;
  - **50% fewer conceptual structural penetrations**;
  - **up to 40% fewer unique service-rack/assembly variants**;
  - **0.44 m² of modeled usable area recovered**;
  - **approximately 6.4% lower conceptual structural utilization in one alternative**;
  - **up to approximately 8.9% lower modeled cost** under the prototype economic model;
  - **up to approximately 3.5% lower embodied-carbon proxy**.
- The energy-oriented result changed annual modeled distribution energy from **1,530.85 to 1,444.71 kWh/year**, approximately **86.14 kWh/year** or **5.6%**.
- The POC demonstrated autonomous search, constraint rejection, automatic repair, routing, infrastructure organization, and Pareto discovery on a narrow conceptual service-spine problem.

Required language around these claims:

- modeled;
- conceptual;
- proxy;
- prototype;
- best observed;
- up to;
- across distinct candidates.

## B. Important non-conflation rule

Do not say or imply that one design achieved every best number.

Approved phrasing:

> “Across the prototype search and its 39-design Pareto frontier, different candidate profiles achieved up to…”

The frontend must display:

> “No single configuration combines every headline result.”

## C. Future Oma claims

Use future or active-development language:

- Oma **is building** an architecture compiler.
- Oma **is being built to** connect Claude, an architecture MCP, a spatial semantic building graph, ANANKE, the Oma Router, and independent verification.
- Oma **is intended to** coordinate architecture, structure, MEP, routing, cost, constructability, carbon, reliability, and lifecycle in one loop.
- Oma’s goal is to turn building design from disconnected handoffs into computational synthesis.
- The planned system is model-flexible; Claude is the current reasoning/orchestration layer, not the complete moat.
- The proprietary moat is the integrated stack and the compounding project corpus.

## D. Claims that must not be used

Do not say:

- “Oma has autonomously designed complete production buildings.”
- “Oma has solved architecture.”
- “The prototype delivered realized customer savings.”
- “One candidate improved every metric.”
- “The system guarantees code compliance.”
- “The prototype generated permit-ready output.”
- “The prototype saved a customer millions.”
- “The 39 alternatives were globally optimal.”
- “Oma already replaces architects and engineers.”
- “The prototype achieved 15.1% whole-building energy savings.”
- “The prototype proved complete autonomous building design.”

## E. How to oversell without lying

Oversell:

- the size of the category;
- the brokenness of the current workflow;
- the ambition of the closed-loop architecture;
- the defensibility of the integrated stack;
- the strategic value of the Spatial IR;
- the compounding value of failure and repair data;
- the long-run platform opportunity;
- the difference between a drawing copilot and a building compiler.

Do not oversell:

- achieved commercial deployment;
- realized customer ROI;
- whole-building autonomy;
- code or regulatory compliance;
- verification status;
- whether every metric came from the same candidate.

The strongest accurate positioning is:

> “Oma Lite proved that even a crude system could search, reject, repair, route, and expose a physical building-design frontier. Oma is now being built to scale that mechanism into a complete architecture compiler.”

## F. Machine-enforced public-claim gate

`scripts/export_oma_demo_data.py` rebuilds the investor data pack from the sealed run and independently searches the stored candidate archive for a witness equal to or better than every approved headline. The exporter aborts if any headline is no longer supported. The generated `public_claims` record stores:

- the conservative approved public value;
- the best value recomputed from the sealed archive;
- the witness candidate ID;
- baseline and candidate values;
- unit and model scope;
- candidate status and Pareto membership;
- an explicit `verified_against_sealed_archive` flag.

This is designed to prevent a copy edit, stale data pack, or candidate-selection mistake from putting an unsupported number on the investor page.
