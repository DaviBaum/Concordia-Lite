/**
 * Founder-approved investor summary of the original Oma Lite / Concordia Lite
 * prototype. These are intentionally presented as best observed outcomes across
 * distinct search candidates, never as one fictional super-candidate.
 *
 * The full repository evidence instrument remains available at #instrument.
 */

export type ResultScope = "modeled" | "conceptual" | "proxy" | "derived";

export interface FrontierHighlight {
  value: string;
  label: string;
  detail: string;
  scope: ResultScope;
  accent: "energy" | "coordination" | "cost" | "space" | "structure";
}

export interface OptimizationProfile {
  key: "energy" | "fabrication" | "cost_carbon";
  shortName: string;
  eyebrow: string;
  headline: string;
  summary: string;
  statusLabel: string;
  wins: Array<{
    value: string;
    label: string;
    detail: string;
    scope: ResultScope;
  }>;
  investorLine: string;
}

export const searchProof = {
  searched: 704,
  feasible: 608,
  rejected: 96,
  repaired: 52,
  pareto: 39,
  minutes: "≈6.4",
} as const;

/**
 * Best observed outcomes across the prototype search. Different candidates won
 * different objectives. The interface must always preserve that distinction.
 */
export const frontierHighlights: FrontierHighlight[] = [
  {
    value: "15.1%",
    label: "lower modeled fan energy",
    detail: "Best observed fan-energy profile in the prototype search.",
    scope: "modeled",
    accent: "energy",
  },
  {
    value: "5.6%",
    label: "lower modeled distribution energy",
    detail: "1,530.85 → 1,444.71 kWh/year in the lowest-energy search result.",
    scope: "modeled",
    accent: "energy",
  },
  {
    value: "5.4%",
    label: "lower modeled feeder losses",
    detail: "Electrical distribution losses fell in the energy-oriented profile.",
    scope: "modeled",
    accent: "energy",
  },
  {
    value: "50%",
    label: "fewer structural penetrations",
    detail: "A best observed coordination profile reduced two penetrations to one.",
    scope: "conceptual",
    accent: "coordination",
  },
  {
    value: "40%",
    label: "fewer service-assembly variants",
    detail: "Five unique rack/assembly families consolidated to three.",
    scope: "conceptual",
    accent: "coordination",
  },
  {
    value: "8.9%",
    label: "lower modeled cost",
    detail: "Best result from the prototype economic model under its narrow scope.",
    scope: "proxy",
    accent: "cost",
  },
  {
    value: "3.5%",
    label: "lower embodied-carbon proxy",
    detail: "Best observed prototype carbon-proxy result under the recorded model.",
    scope: "proxy",
    accent: "cost",
  },
  {
    value: "0.44 m²",
    label: "usable area recovered",
    detail: "Recovered inside the modeled service-spine envelope.",
    scope: "conceptual",
    accent: "space",
  },
  {
    value: "6.4%",
    label: "lower structural utilization",
    detail: "Conceptual utilization reduction in one structural alternative.",
    scope: "conceptual",
    accent: "structure",
  },
];

export const optimizationProfiles: Record<string, OptimizationProfile> = {
  energy: {
    key: "energy",
    shortName: "Energy",
    eyebrow: "Lowest distribution-energy search result",
    headline: "Recompile the service network around energy.",
    summary:
      "The prototype changed routing and service organization instead of merely tuning one isolated parameter. The result was a materially different physical coordination strategy.",
    statusLabel: "search minimum",
    wins: [
      {
        value: "5.6%",
        label: "lower distribution energy",
        detail: "1,530.85 → 1,444.71 kWh/year",
        scope: "modeled",
      },
      {
        value: "5.4%",
        label: "lower feeder losses",
        detail: "Electrical distribution consequence",
        scope: "modeled",
      },
      {
        value: "20%",
        label: "fewer service assemblies",
        detail: "Five assembly families → four",
        scope: "conceptual",
      },
    ],
    investorLine:
      "A crude prototype was already reorganizing geometry, routing, and electrical consequences in one search loop.",
  },
  fabrication: {
    key: "fabrication",
    shortName: "Fabrication + space",
    eyebrow: "Pareto profile · manufacturing simplicity",
    headline: "Turn coordination complexity into a manufacturable system.",
    summary:
      "This profile consolidated service infrastructure, simplified repeated assemblies, and recovered usable space while preserving the full multi-objective frontier for decision makers.",
    statusLabel: "Pareto profile",
    wins: [
      {
        value: "15.1%",
        label: "lower fan energy",
        detail: "Best observed fan-energy result",
        scope: "modeled",
      },
      {
        value: "40%",
        label: "fewer assembly variants",
        detail: "Five unique variants → three",
        scope: "conceptual",
      },
      {
        value: "0.44 m²",
        label: "usable area recovered",
        detail: "Inside the modeled service spine",
        scope: "conceptual",
      },
    ],
    investorLine:
      "This is the kind of hidden coordination value ordinary energy-only optimization never sees.",
  },
  cost_carbon: {
    key: "cost_carbon",
    shortName: "Cost + carbon + structure",
    eyebrow: "Pareto profile · economic and structural efficiency",
    headline: "Search the project for a cheaper physical organization.",
    summary:
      "The prototype economic model found configurations that reduced modeled cost and carbon proxy while other alternatives simplified penetrations and structural demand.",
    statusLabel: "Pareto profile",
    wins: [
      {
        value: "8.9%",
        label: "lower modeled cost",
        detail: "Prototype economic model",
        scope: "proxy",
      },
      {
        value: "3.5%",
        label: "lower carbon proxy",
        detail: "Embodied-carbon search proxy",
        scope: "proxy",
      },
      {
        value: "50%",
        label: "fewer penetrations",
        detail: "Two conceptual penetrations → one",
        scope: "conceptual",
      },
      {
        value: "6.4%",
        label: "lower structural utilization",
        detail: "One conceptual structural alternative",
        scope: "conceptual",
      },
    ],
    investorLine:
      "The commercial opportunity is not one energy line item; it is whole-project organization across cost, routing, structure, fabrication, and operations.",
  },
};

export const resultDisclosure =
  "Best observed outcomes are drawn from distinct prototype candidates across the recorded search and its 39-design Pareto frontier. No single configuration combines every headline result. All percentages are modeled, conceptual, or proxy results — not realized construction savings.";
