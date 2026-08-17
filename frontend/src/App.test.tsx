import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import validBundle from "../e2e/fixtures/recorded-run.json";
import { App } from "./App";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("investor application", () => {
  it("shows an honest empty catalog without fallback data", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ runs: [] }) }));
    render(<App />);
    expect(await screen.findByText("No completed run bundles exposed")).toBeInTheDocument();
    expect(screen.queryByText("Nordic Test Office")).not.toBeInTheDocument();
  });

  it("loads an embedded API bundle and opens calculation evidence", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ runs: [{ run_id: "test-run-20260816", state: "completed", bundle: validBundle }] }),
    }));
    render(<App />);
    const runButton = await screen.findByRole("button", { name: /test-run-20260816/ });
    fireEvent.click(runButton);
    expect(await screen.findByText("Nordic Test Office")).toBeInTheDocument();
    const evidenceButtons = screen.getAllByTitle("Open calculation evidence");
    fireEvent.click(evidenceButtons[0]);
    expect(screen.getByRole("dialog", { name: /modeled cost/i })).toBeInTheDocument();
    expect(screen.getByText("Stored quantity × stored unit cost")).toBeInTheDocument();
  });

  it("exposes capability-scoped layer controls", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ runs: [{ run_id: "test-run-20260816", state: "completed", bundle: validBundle }] }),
    }));
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /test-run-20260816/ }));
    const ventilation = await screen.findByRole("checkbox", { name: /Ventilation/ });
    expect(ventilation).toBeChecked();
    fireEvent.click(ventilation);
    await waitFor(() => expect(ventilation).not.toBeChecked());
    expect(screen.getByRole("checkbox", { name: /Whole-building energy/ })).toBeDisabled();
  });

  it("renders claim identities, canonical stored-value wording, locations, and evidence links", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ runs: [{ run_id: "test-run-20260816", state: "completed", bundle: validBundle }] }),
    }));
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /test-run-20260816/ }));
    const navigation = await screen.findByRole("navigation", { name: "Investor evidence views" });
    fireEvent.click(within(navigation).getByRole("button", { name: /Evidence/ }));
    expect(await screen.findByText("Claim ledger")).toBeInTheDocument();
    expect(screen.getByText("CL-001")).toBeInTheDocument();
    expect(screen.getByText(/changed from 1,000,000 EUR to 930,000 EUR within UI test fixture/)).toBeInTheDocument();
    expect(screen.getByText("Relative delta -0.07")).toBeInTheDocument();
    expect(screen.getByText(/Report: test report/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /ev-cost-base - open evidence/ }));
    expect(screen.getByRole("dialog", { name: /modeled cost/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close evidence drawer" }));
    fireEvent.click(screen.getByRole("button", { name: /verifier-hash-base.*open verification/ }));
    const verificationDrawer = screen.getByRole("dialog", { name: "Verification report" });
    expect(within(verificationDrawer).getByText("candidate-baseline")).toBeInTheDocument();
    expect(within(verificationDrawer).getByText("verifier-hash-baseline")).toBeInTheDocument();
  });

  it("labels a no-finalist run as analytical inspection instead of selecting the baseline", async () => {
    const noFinalist = structuredClone(validBundle) as unknown as Record<string, any>;
    noFinalist.selected_candidate_id = null;
    noFinalist.candidates[1].status = "pareto";
    noFinalist.candidates[1].verification_status = "unknown";
    delete noFinalist.candidates[1].verification_artifact_hash;
    noFinalist.verification_reports = noFinalist.verification_reports.slice(0, 1);
    noFinalist.manifest.actual_counts.verification_attempts = 1;
    noFinalist.manifest.actual_counts.release_pass_candidates = 1;
    noFinalist.manifest.actual_counts.release_not_evaluated_candidates = 1;
    noFinalist.manifest.actual_counts.verified_finalists = 0;
    noFinalist.claims = [];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ runs: [{ run_id: "test-run-20260816", state: "completed", bundle: noFinalist }] }),
    }));
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /test-run-20260816/ }));
    expect(await screen.findByText(/No stored selected finalist - current focus is analytical inspection only/)).toBeInTheDocument();
    expect(screen.getByText("Focused candidate")).toBeInTheDocument();
    const navigation = screen.getByRole("navigation", { name: "Investor evidence views" });
    fireEvent.click(within(navigation).getByRole("button", { name: /Pareto universe/ }));
    expect(await screen.findByText("Focused baseline")).toBeInTheDocument();
    expect(screen.queryByText("Selected finalist")).not.toBeInTheDocument();
  });
});
