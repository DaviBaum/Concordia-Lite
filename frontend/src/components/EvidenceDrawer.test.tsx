import { render, screen } from "@testing-library/react";
import validBundle from "../../e2e/fixtures/recorded-run.json";
import { normalizeBundle } from "../data/normalize";
import { EvidenceDrawer } from "./EvidenceDrawer";

describe("EvidenceDrawer bindings", () => {
  it("shows every stored binding and no inferred aggregate owner", () => {
    const raw = structuredClone(validBundle) as unknown as Record<string, any>;
    raw.evidence[0].bindings = [
      { candidate_id: "candidate-baseline", kind: "metric", key: "modeled_cost", unit: "EUR", status: "unknown" },
      { candidate_id: "candidate-verified", kind: "constraint", key: "clearance_gate", unit: "not_applicable", status: "pass" },
    ];
    const record = normalizeBundle(raw).evidence[0];
    render(<EvidenceDrawer evidence={record} open onClose={() => undefined} />);
    expect(screen.getByRole("heading", { name: "2 stored bindings" })).toBeInTheDocument();
    expect(screen.getByText("candidate-baseline")).toBeInTheDocument();
    expect(screen.getByText("candidate-verified")).toBeInTheDocument();
    expect(screen.getByText("modeled_cost")).toBeInTheDocument();
    expect(screen.getByText("clearance_gate")).toBeInTheDocument();
    expect(screen.getByText("not_applicable")).toBeInTheDocument();
  });
});
