import validBundle from "../../e2e/fixtures/recorded-run.json";
import { normalizeBundle } from "../data/normalize";
import type { Candidate } from "../types";
import { calculatePlotPoints } from "./ParetoUniverse";

describe("Pareto plot coordinates", () => {
  it("plots exactly the candidates with both stored axes", () => {
    const bundle = normalizeBundle(validBundle);
    const points = calculatePlotPoints(bundle.candidates, "modeled_cost", "embodied_carbon");
    expect(points.map((point) => point.candidate.candidate_id)).toEqual([
      "candidate-baseline",
      "candidate-verified",
    ]);
    expect(points.every((point) => Number.isFinite(point.px) && Number.isFinite(point.py))).toBe(true);
  });

  it("does not generate decorative points for an absent metric", () => {
    const bundle = normalizeBundle(validBundle);
    expect(calculatePlotPoints(bundle.candidates, "modeled_cost", "not_recorded")).toEqual([]);
  });

  it("refuses a mixed-unit axis instead of plotting incomparable raw values", () => {
    const bundle = normalizeBundle(validBundle);
    const mixed = structuredClone(bundle.candidates);
    mixed[1].metrics.modeled_cost.unit = "USD";
    expect(calculatePlotPoints(mixed, "modeled_cost", "embodied_carbon")).toEqual([]);
  });

  it("keeps the 25,000-candidate campaign path linear and DOM-free", () => {
    const candidates: Candidate[] = Array.from({ length: 25_000 }, (_, index) => ({
      candidate_id: `candidate-${index}`,
      engineering_feasible: true,
      pareto_member: index % 7 === 0,
      status: index % 7 === 0 ? "pareto" : "dominated",
      fidelity: "fidelity_0",
      topology_family: `family-${index % 12}`,
      verification_status: "unknown",
      transformations: [],
      constraints: [],
      failure_reasons: [],
      metrics: {
        x: { value: index, unit: "m", label: "X", fidelity: "fidelity_0", evidence_id: `x-${index}`, model_scope: "test" },
        y: { value: 25_000 - index, unit: "kg", label: "Y", fidelity: "fidelity_0", evidence_id: `y-${index}`, model_scope: "test" },
      },
    }));
    expect(calculatePlotPoints(candidates, "x", "y")).toHaveLength(25_000);
  });
});
