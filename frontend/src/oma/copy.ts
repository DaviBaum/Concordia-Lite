/**
 * Investor-facing language for Oma. The vision is deliberately bold; the
 * achieved prototype evidence remains scoped to modeled/conceptual results.
 */

export const BANNED_PHRASES = [
  "seamless",
  "democratizing",
  "AI-powered",
  "cutting-edge",
  "realized savings",
  "production deployment",
  "guarantees code compliance",
  "solved architecture",
];

export const hero = {
  wordmark: "Oma",
  eyebrow: "Computational architecture",
  headline: "Architecture has no compiler.",
  punch: "Oma is building it.",
  sub:
    "Oma converts design intent into a machine-readable 3D building system. Claude orchestrates the design; ANANKE and the Oma Router search, repair, route, optimize, and verify the project as one coupled engineering problem.",
  proofLine:
    "A crude first prototype already searched 704 configurations in about 6.4 minutes, rejected 96 infeasible designs, repaired 52 broken states, and surfaced 39 Pareto-optimal alternatives.",
  ctaPrimary: "Watch the building recompile",
  ctaSecondary: "See the proof",
  categoryTag: "Not another copilot. A closed-loop architecture machine.",
};

export const positioning = {
  short: "The model draws. Oma coordinates the physical system underneath the drawing.",
  category:
    "Today’s architecture AI mostly produces images, drawings, or isolated geometry. Oma is being built to compile intent into a coordinated, routed, optimized, and checked physical system.",
  architectureThesis:
    "The frontier model is the reasoning layer. Oma is the architecture operating system underneath it.",
  closing: "The future of architecture is not a better drawing tool. It is a compiler.",
};

export const proof = {
  eyebrow: "Oma Lite · first proof",
  headline: "The ugly prototype already behaved like the future.",
  lede:
    "It did not generate one attractive answer and stop. It explored a coupled design space, rejected infeasible states, repaired broken ones, and returned a frontier of engineering alternatives.",
  funnelNote:
    "All 96 infeasible configurations triggered an automated repair attempt. Fifty-two were successfully transformed into new feasible configurations during the search.",
  scope:
    "One narrow conceptual service-spine problem. Simplified models. A deliberately tiny decision domain. Still enough to prove the mechanism: autonomous search, routing, rejection, repair, and multi-objective discovery.",
};

export const viewer = {
  eyebrow: "The building, not a rendering",
  headline: "See the coordinated systems underneath the architecture.",
  federationNote:
    "Stored IFC federation model of the BIM4LCA Nordic timber office (CC BY-SA 4.0), rendered from the prototype’s sealed source artifact.",
  spineNote:
    "The transition replays stored baseline and candidate route geometry inside the prototype’s declared service-spine domain.",
  representativeLabel:
    "The 3D comparison shows the analytical service-spine domain used by the prototype: shafts, lanes, structure, routes, and penetrations.",
};

export const outcomes = {
  eyebrow: "Best observed prototype outcomes",
  headline: "A narrow search produced building-scale signals.",
  lede:
    "Across distinct candidate profiles, the prototype reorganized routing, energy, penetrations, assembly families, usable area, modeled cost, carbon proxy, and structural utilization.",
};

export const reveal = {
  eyebrow: "From prototype to platform",
  headline: "The prototype proved the loop. Oma scales the decision space.",
  body:
    "Oma Lite was narrow and underpowered. The system we are building now expands that proof into a complete architecture stack: Claude, the Oma MCP, a spatial semantic building graph, ANANKE, the Oma Router, and independent verification operating in one closed loop.",
};

export const architectureStages = [
  {
    id: "intent",
    name: "Design intent",
    blurb:
      "The project begins as goals, requirements, architecture, constraints, site conditions, and stakeholder decisions — not as a finished mesh.",
  },
  {
    id: "claude",
    name: "Claude",
    blurb:
      "The frontier model interprets intent, reasons across architecture and construction, and orchestrates the specialized toolchain.",
  },
  {
    id: "mcp",
    name: "Oma MCP",
    blurb:
      "The architecture-specific MCP exposes geometry, BIM, codes, costs, simulation, engineering actions, project memory, and verification tools.",
  },
  {
    id: "ir",
    name: "Spatial IR",
    blurb:
      "The building becomes a semantic 3D graph of spaces, components, ports, flows, constraints, dependencies, and prohibited regions.",
  },
  {
    id: "ananke",
    name: "ANANKE",
    blurb:
      "ANANKE treats the project as one coupled mathematical system, searches alternatives, preserves tradeoffs, and carries proof and uncertainty with every claim.",
  },
  {
    id: "router",
    name: "Oma Router",
    blurb:
      "The autorouter solves physical networks through shared 3D space and sends geometric, construction, energy, and cost consequences back into the loop.",
  },
  {
    id: "verify",
    name: "Verification",
    blurb:
      "Independent checkers reject infeasible outputs, expose conflicts, and turn failures into another design iteration rather than a downstream coordination surprise.",
  },
] as const;

export const moat = {
  eyebrow: "Defensibility",
  headline: "The model is rented. The system compounds.",
  statement:
    "Claude is the reasoning layer; it is not the moat. The moat is the closed loop underneath it — the architecture MCP, spatial building IR, ANANKE mathematics, autorouter, verification and repair machinery, and the corpus produced by every solved and rejected building state.",
  items: [
    {
      index: "01",
      name: "Architecture MCP",
      body:
        "A domain-specific operating environment for geometry, BIM, codes, cost, simulation, constraints, project memory, and engineering actions.",
    },
    {
      index: "02",
      name: "Spatial building IR",
      body:
        "A machine-readable physical netlist richer than a drawing or mesh: spaces, equipment, ports, flows, dependencies, interfaces, and constraints.",
    },
    {
      index: "03",
      name: "ANANKE",
      body:
        "Whole-project optimization and proof-carrying reasoning across physics, cost, schedule, reliability, lifecycle, environment, and release semantics.",
    },
    {
      index: "04",
      name: "Oma Router",
      body:
        "Multi-system routing through real shared space, with obstacles, access, penetrations, assembly logic, construction organization, and feedback into design.",
    },
    {
      index: "05",
      name: "Verification + repair",
      body:
        "The system does not trust an output because a model generated it. Infeasible states are rejected, explained, and — where possible — repaired automatically.",
    },
    {
      index: "06",
      name: "Compounding corpus",
      body:
        "Every project produces solved states, rejected states, repair traces, routing patterns, constructability lessons, constraints, and proof artifacts that improve the next project.",
    },
  ],
  flywheel: [
    "More projects",
    "More physical constraints",
    "More rejected states",
    "More repair knowledge",
    "Stronger checkers + priors",
    "Faster, better next project",
  ],
  kicker:
    "A competitor can copy a screen. Reproducing the co-evolved representation, router, optimizer, checker stack, and accumulated failure corpus is a different problem.",
};

export const closing = {
  eyebrow: "The category",
  line1: "A building is not a picture.",
  line2: "It is a coupled physical system with millions of interdependent decisions.",
  final: "Oma compiles those decisions.",
  sub:
    "We are not building another BIM plugin. We are building the computational layer underneath complete building design.",
};

export const disclosures = {
  paretoDistinct:
    "Different prototype candidates won different objectives. The investor page presents the best observed result by objective and never merges every best percentage into one fictional design.",
  verification:
    "Prototype results are modeled, conceptual, or proxy outcomes from a bounded research search — not realized construction savings or a permit-ready design.",
  license:
    "Source model: BIM4LCA Nordic Timber Office research federation, CC BY-SA 4.0.",
};
