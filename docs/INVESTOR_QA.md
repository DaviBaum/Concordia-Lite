# Oma investor Q&A — concise, high-conviction answers

## What did the prototype actually prove?

It proved a machine could search a bounded, coupled physical-building design space rather than generate one guess. Oma Lite evaluated 704 configurations in about 6.4 minutes, found 608 feasible designs, rejected 96 infeasible states, repaired 52 broken configurations, and surfaced 39 Pareto-optimal alternatives. It also demonstrated automated routing, service organization, constraint rejection, repair, and multi-objective tradeoff discovery.

It did **not** prove complete autonomous building design or permit-ready output.

## Were all the best percentages achieved by one design?

No. Different candidate profiles won different objectives. That is the point of a Pareto frontier. The investor page says “best observed across distinct candidates” and never presents one fictional super-configuration.

## Why were the direct annual energy savings small in euros?

The exact POC optimized one narrow conceptual service-spine problem, not an entire building. The energy candidate saved about 86.14 kWh/year, which was about €6.44/year at the referenced electricity price. That number is honest but strategically unimportant. The proof was that even a crude system could autonomously search, reject, repair, route, reorganize, and compare physical configurations. Oma expands the decision domain from one tiny subsystem to the whole project.

## Why should whole-building value be much larger?

Because a complete building exposes orders of magnitude more decisions and larger cost pools:

- architectural layout and usable area;
- structure and penetrations;
- HVAC, plumbing, electrical, controls, and communications;
- equipment selection and placement;
- routing and shared service zones;
- fabrication standardization;
- construction sequence and coordination;
- energy, cost, carbon, reliability, and lifecycle;
- commissioning, maintenance, retrofit, and regional infrastructure.

This is the engineering thesis being built, not a result already claimed by the prototype.

## Is Oma just generative design?

No. Narrow generative design varies a handful of parameters and scores the outputs. Oma is being built as a closed-loop system that combines frontier-model reasoning, a domain MCP, a semantic 3D building representation, whole-project mathematical optimization, physical autorouting, automatic repair, independent verification, and proof-carrying release semantics.

## Is Oma just a Claude wrapper?

No. Claude is the reasoning and orchestration layer. Oma is model-flexible by design. The proprietary system is underneath the model: the MCP, Spatial IR, ANANKE, autorouter, checkers, repair loop, project memory, and the corpus of solved, rejected, and repaired building states.

## Why Claude?

Claude is currently strong at long-context reasoning, tool use, and code-oriented orchestration. Oma should be able to replace or combine frontier models as the market changes. The moat should not disappear when a better model launches.

## What is the Spatial IR or “3D netlist”?

It is a semantic physical graph of the building. Spaces, equipment, structural members, ports, zones, and interfaces are typed objects. Routes, flows, dependencies, constraints, and required connections link them. Geometry binds the graph to actual 3D space. It lets the system reason about what connects to what, what can move, what cannot intersect, what requires access, and what changes when one decision changes.

## What is ANANKE?

ANANKE is the mathematical and assurance layer for treating the project as one coupled system. It is intended to search alternatives, preserve multiple objectives, carry assumptions and uncertainty, check compatibility across engineering layers, and prevent weak evidence or incompatible local solutions from being silently promoted into one final building claim.

## What does the Oma Router do?

It routes physical building networks through shared 3D space — HVAC, plumbing, electrical, communications, and other services — while accounting for obstacles, service zones, penetrations, access, construction organization, assembly logic, and engineering consequences. Those consequences feed back into ANANKE and the frontier model for another iteration.

## Why can’t Autodesk or another incumbent copy this?

They can copy a landing page or add a chatbot to an existing product. The hard part is the co-evolved closed loop:

- architecture-specific MCP;
- semantic building IR;
- multi-system autorouter;
- whole-project optimizer;
- verification and repair infrastructure;
- project/version/evidence semantics;
- corpus of successful and failed physical configurations;
- integration across the full building workflow.

Incumbents also carry fragmented product architectures and business incentives built around disconnected tools. Oma is designed around the integrated loop from day one.

## What is the immediate wedge?

The current codebase most directly supports a wedge around MEP/service routing and coordination:

- generate and compare routing alternatives;
- reject infeasible configurations;
- automatically repair some failures;
- reduce penetrations and assembly variety;
- expose Pareto tradeoffs;
- produce an auditable before/after model.

That wedge can deliver value before the entire ANANKE vision is complete.

## Who is the first customer?

The most defensible initial customers are organizations with expensive coordination problems and repeatable building types: MEP contractors, design-build firms, large engineering consultancies, prefab/service-rack manufacturers, and owners developing repeated portfolios. The product should enter where routing conflicts, coordination labor, rework, and assembly variety have direct economic value.

## Is Oma replacing architects and engineers?

The investor answer:

> Oma moves architecture and engineering from fragmented manual coordination toward computational synthesis. Humans retain intent, authority, judgment, and approval while the machine handles a much larger amount of search, routing, coordination, and verification.

The long-run ambition is much larger than a productivity plugin, but the product should first win by making difficult teams materially more capable.

## How do you know outputs are not hallucinations?

The architecture separates proposal from verification. Claude or another model may propose an action, but the result must pass independent geometry, constraint, routing, model, and evidence checks. The prototype already rejected infeasible states and repaired some failures rather than trusting every generated candidate.

## What is the business model?

Likely layers:

- enterprise platform license;
- project or compute usage;
- premium routing/optimization modules;
- integrations and deployment;
- portfolio-scale project memory and benchmarking;
- eventually, outcome-linked pricing where evidence is strong enough.

Do not lock the company into one pricing model before interviewing the first design-build and contractor customers.

## What is the moat in one sentence?

> The moat is the closed loop: Oma’s architecture MCP, spatial building IR, ANANKE mathematics, autorouter, verification and repair system, and the growing corpus of solved and rejected buildings. The model can change. The system underneath it compounds.
