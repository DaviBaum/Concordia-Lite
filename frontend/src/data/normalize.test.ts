import validBundle from "../../e2e/fixtures/recorded-run.json";
import invalidBundle from "../../e2e/fixtures/missing-metrics.json";
import { BundleValidationError, normalizeBundle } from "./normalize";

const structuredFailureBundle = (): Record<string, any> => {
  const bundle = structuredClone(validBundle) as unknown as Record<string, any>;
  bundle.candidates[0].engineering_feasible = false;
  bundle.candidates[0].status = "screened_infeasible";
  bundle.candidates[0].failure_reasons = ["route congestion"];
  bundle.candidates[0].constraints = [{
    key: "route_congestion",
    status: "fail",
    margin: { value: -0.22, unit: "1" },
    message: "Stored congestion exceeded the bound.",
    evaluator: "constraint-kernel",
    evidence_id: "ev-cost-base",
    critical: true,
  }];
  bundle.evidence[0].bindings = [
    { candidate_id: "candidate-baseline", kind: "metric", key: "modeled_cost", unit: "EUR", status: "unknown" },
    { candidate_id: "candidate-baseline", kind: "constraint", key: "route_congestion", unit: "1", status: "fail" },
  ];
  bundle.manifest.actual_counts.feasible_candidates = 1;
  bundle.manifest.actual_counts.engineering_feasible_candidates = 1;
  bundle.manifest.actual_counts.infeasible_candidates = 1;
  bundle.manifest.actual_counts.engineering_infeasible_candidates = 1;
  bundle.failures = [{
    candidate_id: "candidate-baseline",
    parent_id: null,
    status: "screened_infeasible",
    reasons: ["route congestion"],
    violations: [{
      key: "route_congestion",
      status: "fail",
      margin: { value: -0.22, unit: "1" },
      message: "Stored congestion exceeded the bound.",
      evaluator: "constraint-kernel",
      evidence_id: "ev-cost-base",
    }],
    transformation_ids: [],
    evidence_ids: ["ev-cost-base"],
    repair_attempts: [],
  }];
  return bundle;
};

describe("normalizeBundle", () => {
  it("accepts an evidence-complete portable run", () => {
    const result = normalizeBundle(validBundle);
    expect(result.manifest.run_id).toBe("test-run-20260816");
    expect(result.candidates).toHaveLength(2);
    expect(result.candidates[1].metrics.modeled_cost.evidence_id).toBe("ev-cost-final");
    expect(result.evidence).toHaveLength(4);
  });

  it("rejects a candidate with missing metric payload", () => {
    expect(() => normalizeBundle(invalidBundle)).toThrow(BundleValidationError);
    expect(() => normalizeBundle(invalidBundle)).toThrow(/metrics is required and cannot be empty/);
  });

  it("rejects mixed units for the same metric key before Pareto plotting", () => {
    const broken = structuredClone(validBundle) as unknown as Record<string, any>;
    broken.candidates[1].metrics.modeled_cost.unit = "USD";
    expect(() => normalizeBundle(broken)).toThrow(/metric modeled_cost uses inconsistent units across candidates/);
  });

  it("rejects dangling metric evidence instead of inventing provenance", () => {
    const broken = structuredClone(validBundle);
    broken.candidates[0].metrics.modeled_cost.evidence_id = "does-not-exist";
    expect(() => normalizeBundle(broken)).toThrow(/references missing evidence does-not-exist/);
  });

  it("rejects contradictory evidence bindings and missing artifact hashes", () => {
    const broken = structuredClone(validBundle) as unknown as Record<string, any>;
    broken.evidence[0].unit = "kg";
    delete broken.evidence[1].artifact_hash;
    expect(() => normalizeBundle(broken)).toThrow(/metric modeled_cost has no exact explicit evidence binding/);
    expect(() => normalizeBundle(broken)).toThrow(/artifact_hash is required/);
  });

  it("rejects claim records whose candidate or metric contract does not resolve", () => {
    const broken = structuredClone(validBundle) as unknown as Record<string, any>;
    broken.claims[0].comparison_candidate = "candidate-missing";
    expect(() => normalizeBundle(broken)).toThrow(/comparison_candidate does not resolve/);
  });

  it("requires a completed projection and unique candidate identities", () => {
    const unsealed = structuredClone(validBundle) as unknown as Record<string, any>;
    unsealed.manifest.state = "running";
    delete unsealed.manifest.completed_at;
    expect(() => normalizeBundle(unsealed)).toThrow(/manifest.state must be completed/);
    const duplicate = structuredClone(validBundle) as unknown as Record<string, any>;
    duplicate.candidates[1].candidate_id = duplicate.candidates[0].candidate_id;
    expect(() => normalizeBundle(duplicate)).toThrow(/duplicate candidate_id/);
  });

  it("requires source identity and qualification instead of falling back to generic copy", () => {
    const stripped = structuredClone(validBundle) as unknown as Record<string, any>;
    delete stripped.source.source_kind;
    delete stripped.source.source_hash;
    delete stripped.source.optimization_qualification;
    delete stripped.source.limitations;
    expect(() => normalizeBundle(stripped)).toThrow(/source.source_kind is required/);
    expect(() => normalizeBundle(stripped)).toThrow(/source.source_hash is required/);
    expect(() => normalizeBundle(stripped)).toThrow(/source.optimization_qualification/);
    expect(() => normalizeBundle(stripped)).toThrow(/source.limitations must be an array/);
  });

  it("requires the manifest and source hashes to identify the same source", () => {
    const broken = structuredClone(validBundle) as unknown as Record<string, any>;
    broken.manifest.source_hash = "different-source-hash";
    expect(() => normalizeBundle(broken)).toThrow(/manifest.source_hash must match source.source_hash/);
  });

  it("requires claims to resolve stored evidence and a pass-verified comparison", () => {
    const broken = structuredClone(validBundle) as unknown as Record<string, any>;
    broken.claims[0].artifacts = ["missing-artifact"];
    broken.claims[0].source_inputs = [];
    broken.claims[0].verification_status = "unknown";
    broken.candidates[0].verification_status = "unknown";
    broken.candidates[1].verification_status = "unknown";
    expect(() => normalizeBundle(broken)).toThrow(/artifact missing-artifact does not resolve/);
    expect(() => normalizeBundle(broken)).toThrow(/verification_status must be pass/);
    expect(() => normalizeBundle(broken)).toThrow(/baseline candidate must have pass verification/);
    expect(() => normalizeBundle(broken)).toThrow(/comparison candidate must have pass verification/);
    expect(() => normalizeBundle(broken)).toThrow(/artifacts must include the baseline candidate verification artifact hash/);
    expect(() => normalizeBundle(broken)).toThrow(/artifacts must include the baseline metric evidence_id/);
    expect(() => normalizeBundle(broken)).toThrow(/source_inputs must include the baseline candidate design_hash/);
    expect(() => normalizeBundle(broken)).toThrow(/source_inputs must include source.source_hash/);
  });

  it("recomputes claim deltas from the two stored metric rows", () => {
    const wrongAbsolute = structuredClone(validBundle) as unknown as Record<string, any>;
    wrongAbsolute.claims[0].absolute_value = -69000;
    expect(() => normalizeBundle(wrongAbsolute)).toThrow(/absolute_value does not equal comparison metric minus baseline metric/);

    const wrongRelative = structuredClone(validBundle) as unknown as Record<string, any>;
    wrongRelative.claims[0].relative_value = -0.7;
    expect(() => normalizeBundle(wrongRelative)).toThrow(/relative_value does not equal absolute delta divided by baseline metric/);

    const wrongRelativeUnit = structuredClone(validBundle) as unknown as Record<string, any>;
    wrongRelativeUnit.claims[0].relative_value = { value: -0.07, unit: "percent" };
    expect(() => normalizeBundle(wrongRelativeUnit)).toThrow(/relative_value unit must be 1/);
  });

  it("requires claim scope, fidelity, uncertainty, and evaluator to match stored evidence", () => {
    const mutations: Array<[string, unknown, RegExp]> = [
      ["model_scope", "forged scope", /must equal the comparison metric model_scope/],
      ["fidelity", "F0", /must equal the comparison metric fidelity/],
      ["uncertainty", null, /must equal the comparison metric uncertainty/],
      ["evaluator", "forged-evaluator", /bound evidence evaluator/],
    ];
    mutations.forEach(([field, value, message]) => {
      const bundle = structuredClone(validBundle) as unknown as Record<string, any>;
      bundle.claims[0][field] = value;
      expect(() => normalizeBundle(bundle)).toThrow(message);
    });
    const incompatibleBaseline = structuredClone(validBundle) as unknown as Record<string, any>;
    incompatibleBaseline.candidates[0].metrics.modeled_cost.model_scope = "other scope";
    expect(() => normalizeBundle(incompatibleBaseline)).toThrow(/model_scope values are incompatible/);
  });

  it("treats stored null claim uncertainty and omitted metric uncertainty as the same absence", () => {
    const bundle = structuredClone(validBundle) as unknown as Record<string, any>;
    bundle.claims[0].uncertainty = null;
    delete bundle.candidates[0].metrics.modeled_cost.uncertainty;
    delete bundle.candidates[1].metrics.modeled_cost.uncertainty;
    expect(normalizeBundle(bundle).claims[0].uncertainty).toBeUndefined();
  });

  it("requires pass and fail verification projections to resolve exactly one agreeing report", () => {
    const missingHash = structuredClone(validBundle) as unknown as Record<string, any>;
    delete missingHash.candidates[0].verification_artifact_hash;
    expect(() => normalizeBundle(missingHash)).toThrow(/must have a verification_artifact_hash/);

    const mismatchedStatus = structuredClone(validBundle) as unknown as Record<string, any>;
    mismatchedStatus.verification_reports[1].status = "fail";
    expect(() => normalizeBundle(mismatchedStatus)).toThrow(/verification report status .* contradicts/);

    const duplicate = structuredClone(validBundle) as unknown as Record<string, any>;
    duplicate.verification_reports.push(structuredClone(duplicate.verification_reports[0]));
    expect(() => normalizeBundle(duplicate)).toThrow(/exactly one verification report/);

    const falseFinalist = structuredClone(validBundle) as unknown as Record<string, any>;
    falseFinalist.candidates[1].verification_status = "unknown";
    expect(() => normalizeBundle(falseFinalist)).toThrow(/status verified_finalist requires pass verification/);
  });

  it("requires a distinct pass-verified selected finalist", () => {
    const baselineSelected = structuredClone(validBundle) as unknown as Record<string, any>;
    baselineSelected.selected_candidate_id = baselineSelected.baseline_candidate_id;
    expect(() => normalizeBundle(baselineSelected)).toThrow(/must differ from baseline_candidate_id/);

    const nonFinalist = structuredClone(validBundle) as unknown as Record<string, any>;
    nonFinalist.candidates[1].status = "pareto";
    expect(() => normalizeBundle(nonFinalist)).toThrow(/must resolve to a verified_finalist candidate/);

    const missingSelection = structuredClone(validBundle) as unknown as Record<string, any>;
    missingSelection.selected_candidate_id = null;
    expect(() => normalizeBundle(missingSelection)).toThrow(/is required when an eligible verified finalist exists/);

    const honestNoFinalist = structuredClone(validBundle) as unknown as Record<string, any>;
    honestNoFinalist.selected_candidate_id = null;
    honestNoFinalist.candidates[1].status = "pareto";
    honestNoFinalist.candidates[1].verification_status = "unknown";
    delete honestNoFinalist.candidates[1].verification_artifact_hash;
    honestNoFinalist.verification_reports = honestNoFinalist.verification_reports.slice(0, 1);
    honestNoFinalist.manifest.actual_counts.verification_attempts = 1;
    honestNoFinalist.manifest.actual_counts.release_pass_candidates = 1;
    honestNoFinalist.manifest.actual_counts.release_not_evaluated_candidates = 1;
    honestNoFinalist.manifest.actual_counts.verified_finalists = 0;
    honestNoFinalist.claims = [];
    expect(normalizeBundle(honestNoFinalist).selected_candidate_id).toBeUndefined();
  });

  it("requires a selected verified finalist to remain in the stored Pareto set", () => {
    const outsidePareto = structuredClone(validBundle) as unknown as Record<string, any>;
    outsidePareto.pareto_candidate_ids = [];
    outsidePareto.manifest.actual_counts.pareto_candidates = 0;
    outsidePareto.candidates[1].pareto_member = false;
    expect(() => normalizeBundle(outsidePareto)).toThrow(/selected_candidate_id must belong to pareto_candidate_ids/);
    expect(() => normalizeBundle(outsidePareto)).toThrow(/selected candidate must have pareto_member true/);
  });

  it("validates integer manifest counts against stored rows, events, reports, and Pareto IDs", () => {
    const negative = structuredClone(validBundle) as unknown as Record<string, any>;
    negative.manifest.actual_counts.explicit_proposals = -1;
    expect(() => normalizeBundle(negative)).toThrow(/actual_counts.explicit_proposals must be a nonnegative integer/);

    const wrongFeasible = structuredClone(validBundle) as unknown as Record<string, any>;
    wrongFeasible.candidates[0].engineering_feasible = false;
    expect(() => normalizeBundle(wrongFeasible)).toThrow(/engineering_feasible_candidates does not match stored bundle rows/);

    const wrongEvents = structuredClone(validBundle) as unknown as Record<string, any>;
    wrongEvents.manifest.actual_counts.fidelity_1_evaluations = 2;
    expect(() => normalizeBundle(wrongEvents)).toThrow(/fidelity_1_evaluations does not match stored bundle rows/);

    const wrongPareto = structuredClone(validBundle) as unknown as Record<string, any>;
    wrongPareto.manifest.actual_counts.pareto_candidates = 2;
    expect(() => normalizeBundle(wrongPareto)).toThrow(/pareto_candidates does not match stored bundle rows/);
  });

  it("rejects edited or reordered event ledger structure", () => {
    const broken = structuredClone(validBundle) as unknown as Record<string, any>;
    broken.events[1].event_id = broken.events[0].event_id;
    broken.events[1].sequence = 3;
    broken.events[1].timestamp = "not-a-time";
    broken.events[1].type = "arbitrary_presentation_event";
    broken.events[1].candidate_id = null;
    [broken.events[0], broken.events[4]] = [broken.events[4], broken.events[0]];
    expect(() => normalizeBundle(broken)).toThrow(/duplicate event_id/);
    expect(() => normalizeBundle(broken)).toThrow(/sequence must be contiguous and ordered from zero/);
    expect(() => normalizeBundle(broken)).toThrow(/timestamp must be parseable/);
    expect(() => normalizeBundle(broken)).toThrow(/type arbitrary_presentation_event is not supported/);
    expect(() => normalizeBundle(broken)).toThrow(/must begin with exactly one run_initialized/);
  });

  it("rejects an edited event under its old content identity and timezone-free timestamps", () => {
    const edited = structuredClone(validBundle) as unknown as Record<string, any>;
    edited.events[1].payload = { presentation_only_edit: true };
    expect(() => normalizeBundle(edited)).toThrow(/event_id does not match canonical content/);

    const localTime = structuredClone(validBundle) as unknown as Record<string, any>;
    localTime.events[1].timestamp = "2026-08-16T12:02:00";
    expect(() => normalizeBundle(localTime)).toThrow(/timestamp must include an explicit timezone/);
  });

  it("requires per-candidate Pareto membership to agree with the stored ID set", () => {
    const broken = structuredClone(validBundle) as unknown as Record<string, any>;
    broken.candidates[0].pareto_member = true;
    expect(() => normalizeBundle(broken)).toThrow(/pareto_member contradicts pareto_candidate_ids/);
  });

  it("adapts authoritative Python model dumps without turning unknown evidence green", () => {
    const modelDump = structuredClone(validBundle) as unknown as Record<string, any>;
    modelDump.layers[0].capability = "Checked";
    modelDump.layers[1].capability = "Optimized";
    modelDump.candidates[1].metrics.modeled_cost.uncertainty = {
      p10: { value: 900000, unit: "EUR" },
      p50: { value: 930000, unit: "EUR" },
      p90: { value: 970000, unit: "EUR" },
    };
    modelDump.evidence[2] = {
      evidence_id: "ev-cost-final",
      kind: "modeled_cost",
      formula: "Stored quantity x stored unit cost",
      inputs: { stored_total: { value: 930000, unit: "EUR" } },
      assumptions: ["Test only"],
      validity_domain: ["conceptual modeled scope"],
      fidelity: "fidelity_3",
      evaluator: "test-cost",
      evaluator_version: "1.0",
      artifact_hash: "hash-cost-final",
      bindings: [{ candidate_id: "candidate-verified", kind: "metric", key: "modeled_cost", unit: "EUR", status: "unknown" }],
    };
    modelDump.claims[0].absolute_value = { value: -70000, unit: "EUR" };
    modelDump.claims[0].relative_value = { value: -0.07, unit: "1" };
    const result = normalizeBundle(modelDump);
    expect(result.layers[0].capability).toBe("checked");
    expect(result.layers[1].capability).toBe("optimized");
    expect(result.evidence.find((item) => item.evidence_id === "ev-cost-final")).toMatchObject({
      solver_version: "1.0",
      bindings: [{ candidate_id: "candidate-verified", kind: "metric", key: "modeled_cost", unit: "EUR", status: "unknown" }],
    });
    expect(result.claims[0].absolute_value).toBe(-70000);
    expect(result.causal_chains[0].qualified).toBe(false);
  });

  it("preserves every explicit evidence binding without first-reference inference", () => {
    const bundle = structuredClone(validBundle) as unknown as Record<string, any>;
    const record = bundle.evidence[0];
    record.bindings = [
      { candidate_id: "candidate-baseline", kind: "metric", key: "modeled_cost", unit: "EUR", status: "unknown" },
      { candidate_id: "candidate-verified", kind: "constraint", key: "clearance_gate", unit: "not_applicable", status: "pass" },
    ];
    delete record.candidate_id;
    delete record.metric_key;
    delete record.unit;
    delete record.status;
    const normalized = normalizeBundle(bundle);
    expect(normalized.evidence[0].bindings).toEqual(record.bindings);
    expect(normalized.evidence[0]).not.toHaveProperty("candidate_id");
    expect(normalized.evidence[0]).not.toHaveProperty("status");
  });

  it("preserves structured violations and repair attempts from a fresh run", () => {
    const bundle = structuredClone(validBundle) as unknown as Record<string, any>;
    bundle.candidates[0].engineering_feasible = false;
    bundle.candidates[0].status = "screened_infeasible";
    bundle.candidates[0].transformations = [{ transformation_id: "transform-failed", name: "route_obstruction", repair_of: null }];
    bundle.candidates[0].failure_reasons = ["route congestion"];
    bundle.candidates[0].constraints = [{
      key: "route_congestion",
      status: "fail",
      margin: { value: -0.22, unit: "1" },
      message: "Stored congestion exceeded the bound.",
      evaluator: "constraint-kernel",
      evidence_id: "ev-cost-base",
      critical: true,
    }];
    bundle.evidence[0].bindings = [
      { candidate_id: "candidate-baseline", kind: "metric", key: "modeled_cost", unit: "EUR", status: "unknown" },
      { candidate_id: "candidate-baseline", kind: "constraint", key: "route_congestion", unit: "1", status: "fail" },
    ];
    bundle.candidates[1].parent_id = "candidate-baseline";
    bundle.candidates[1].transformations = [{ transformation_id: "repair-1", name: "route_reassignment", repair_of: "candidate-baseline" }];
    bundle.manifest.actual_counts.feasible_candidates = 1;
    bundle.manifest.actual_counts.engineering_feasible_candidates = 1;
    bundle.manifest.actual_counts.infeasible_candidates = 1;
    bundle.manifest.actual_counts.engineering_infeasible_candidates = 1;
    bundle.manifest.actual_counts.repaired_candidates = 1;
    bundle.failures = [{
      candidate_id: "candidate-baseline",
      parent_id: null,
      status: "screened_infeasible",
      reasons: ["route congestion"],
      violations: [{
        key: "route_congestion",
        status: "fail",
        margin: { value: -0.22, unit: "1" },
        message: "Stored congestion exceeded the bound.",
        evaluator: "constraint-kernel",
        evidence_id: "ev-cost-base",
      }],
      transformation_ids: ["transform-failed"],
      evidence_ids: ["ev-cost-base"],
      repair_attempts: [{
        failed_parent_id: "candidate-baseline",
        repaired_child_id: "candidate-verified",
        repair_transformation_id: "repair-1",
        repair_operator: "route_reassignment",
        outcome: "engineering_feasible_child",
        remaining_failure_reasons: [],
        metric_deltas: { modeled_cost: { value: -70000, unit: "EUR" } },
      }],
    }];
    const failure = normalizeBundle(bundle).failures[0];
    expect(failure.violations[0]).toMatchObject({ key: "route_congestion", status: "fail", margin: { value: -0.22, unit: "1" }, evaluator: "constraint-kernel" });
    expect(failure.repair_attempts[0]).toMatchObject({ repaired_child_id: "candidate-verified", repair_operator: "route_reassignment", outcome: "engineering_feasible_child", metric_deltas: { modeled_cost: { value: -70000, unit: "EUR" } } });
  });

  it("rejects failure prose and violations that contradict canonical candidate constraints", () => {
    const mutations: Array<(bundle: Record<string, any>) => void> = [
      (bundle) => { bundle.failures[0].reasons[0] = "fabricated reason"; },
      (bundle) => { bundle.failures[0].violations[0].key = "fabricated_key"; },
      (bundle) => { bundle.failures[0].violations[0].message = "Fabricated message."; },
      (bundle) => { bundle.failures[0].violations[0].evaluator = "fabricated-evaluator"; },
      (bundle) => { bundle.failures[0].violations[0].margin.value = -0.21; },
      (bundle) => { bundle.failures[0].violations[0].margin.unit = "m"; },
    ];
    mutations.forEach((mutate, index) => {
      const bundle = structuredFailureBundle();
      mutate(bundle);
      expect(() => normalizeBundle(bundle), `mutation ${index}`).toThrow(/must exactly match/);
    });
    const missing = structuredFailureBundle();
    missing.failures[0].violations = [];
    expect(() => normalizeBundle(missing)).toThrow(/must exactly match/);
    const extraneous = structuredFailureBundle();
    extraneous.failures[0].violations.push(structuredClone(extraneous.failures[0].violations[0]));
    expect(() => normalizeBundle(extraneous)).toThrow(/must exactly match/);
  });

  it("preserves stored effects while keeping an unqualified no-geometry chain empty", () => {
    const normalized = normalizeBundle(validBundle);
    const chain = normalized.causal_chains[0];
    expect(chain.baseline_candidate_id).toBe("candidate-baseline");
    expect(chain).toMatchObject({ qualified: false, score: 0, counterfactual_effect_id: undefined, candidate_geometry_artifact_hash: undefined, score_components: {}, nodes: [], edges: [] });
    expect(normalized.counterfactual_effects[0]).toMatchObject({ effect_id: "counterfactual:fixture-effect", evidence_hash: "counterfactual:fixture-effect", compared_candidate_id: "candidate-verified", reproducible: true, metric_deltas: { modeled_cost: { value: -70000, unit: "EUR" } } });
  });

  it("rejects malformed portable and causal hash identities without pretending to authenticate an upload", () => {
    const badSection = structuredClone(validBundle) as unknown as Record<string, any>;
    badSection.portable_section_hashes.evidence = "portable-section:not-a-digest";
    expect(() => normalizeBundle(badSection)).toThrow(/portable_section_hashes.evidence must be a canonical SHA-256 identity/);
    const badCausal = structuredClone(validBundle) as unknown as Record<string, any>;
    badCausal.causal_payload_hash = "causal-payload:not-a-digest";
    expect(() => normalizeBundle(badCausal)).toThrow(/causal_payload_hash must be a canonical SHA-256 identity/);
  });

  it("rejects a fabricated qualified hero when no candidate geometry artifact resolves", () => {
    const bundle = structuredClone(validBundle) as unknown as Record<string, any>;
    const chain = bundle.causal_chains[0];
    chain.qualifies = true;
    chain.score = 0.8;
    chain.counterfactual_effect_id = bundle.counterfactual_effects[0].effect_id;
    chain.score_components = { impact: 0.8 };
    expect(() => normalizeBundle(bundle)).toThrow(/qualifying discovery requires a resolving candidate geometry artifact hash/);
  });

  it("rejects duplicate or unresolved counterfactual effect identities", () => {
    const duplicate = structuredClone(validBundle) as unknown as Record<string, any>;
    duplicate.counterfactual_effects.push(structuredClone(duplicate.counterfactual_effects[0]));
    expect(() => normalizeBundle(duplicate)).toThrow(/duplicate counterfactual effect_id/);
    const unresolved = structuredClone(validBundle) as unknown as Record<string, any>;
    unresolved.causal_chains[0].counterfactual_effect_id = "missing-effect";
    expect(() => normalizeBundle(unresolved)).toThrow(/counterfactual effect missing-effect does not resolve/);
  });

  it("preserves a packaged baseline GLB as visualized-only source geometry", () => {
    const bundle = structuredClone(validBundle) as unknown as Record<string, any>;
    bundle.baseline_geometry = {
      status: "available",
      artifact_path: "baseline/baseline_geometry.glb",
      semantic_sidecar_path: "baseline/baseline_geometry.semantic.json",
      capability: "visualized_only",
      coverage: "source federation meshes from the audited ingest",
      sha256: "a".repeat(64),
      byte_size: 11_900_000,
    };
    const result = normalizeBundle(bundle);
    expect(result.baseline_geometry).toMatchObject({
      artifact_url: "/api/runs/test-run-20260816/artifacts/baseline/baseline_geometry.glb",
      semantic_sidecar_url: "/api/runs/test-run-20260816/artifacts/baseline/baseline_geometry.semantic.json",
      capability: "visualized_only",
      format: "glb",
      coverage: "source federation meshes from the audited ingest",
      byte_size: 11_900_000,
    });
  });

  it("enriches only the safe packaged baseline GLB URL with canonical source observation metadata", () => {
    const bundle = structuredClone(validBundle) as unknown as Record<string, any>;
    bundle.candidates[0].geometry.path = "baseline/baseline_geometry.glb";
    bundle.candidates[0].geometry.semantic_sidecar = "baseline/baseline_geometry.semantic.json";
    bundle.candidates[0].geometry.capability = "source baseline visualization only";
    bundle.source.observations = {
      baseline_geometry: {
        capability: "visualized_only",
        coverage_note: "Budgeted and truncated source federation coverage.",
        qualification_note: "Visualization only; not engineering-analysis geometry.",
        geometry: { path: "data/private/source.glb", sha256: "a".repeat(64), byte_size: 11_900_000 },
        semantic_sidecar: { path: "data/private/source.semantic.json", sha256: "b".repeat(64), byte_size: 42_000 },
      },
    };
    const asset = normalizeBundle(bundle).baseline_geometry;
    expect(asset).toMatchObject({
      artifact_url: "/api/runs/test-run-20260816/artifacts/baseline/baseline_geometry.glb",
      semantic_sidecar_url: "/api/runs/test-run-20260816/artifacts/baseline/baseline_geometry.semantic.json",
      sha256: "a".repeat(64),
      byte_size: 11_900_000,
      semantic_sidecar_sha256: "b".repeat(64),
      semantic_sidecar_byte_size: 42_000,
    });
    expect(asset?.coverage).toContain("Budgeted and truncated");
    expect(asset?.artifact_url).not.toContain("data/private");
  });
});
