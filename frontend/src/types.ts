export type VerificationStatus = "pass" | "fail" | "unknown" | "not_modeled";
export type Capability = "optimized" | "checked" | "visualized_only" | "not_modeled";
export type RunPresentationMode = "recorded" | "cache_hit" | "live" | "unknown";
export type LiveChallenge = "lock_original_shaft" | "prohibit_equipment" | "additional_clearance" | "prohibit_catalog";
export type ViewMode = "overlay" | "split" | "side_by_side" | "original" | "optimized";
export type HeatmapMode = "none" | "congestion" | "clearance" | "shadow_price";

export interface UncertaintyInterval {
  lower: number;
  upper: number;
  method?: string;
}

export interface MetricValue {
  value: number;
  unit: string;
  label: string;
  uncertainty?: number | UncertaintyInterval;
  fidelity: string;
  evidence_id: string;
  model_scope: string;
}

export interface GeometryPoint {
  x: number;
  y: number;
}

export interface GeometryElement {
  element_id: string;
  stable_id: string;
  source_ifc_guid?: string;
  label: string;
  layer_id: string;
  floor?: string;
  before?: GeometryPoint[];
  after?: GeometryPoint[];
  why_changed?: string;
  lineage?: string[];
  connected_systems?: string[];
  quantities?: string[];
  cost_carbon_contribution?: string[];
  affected_constraints?: string[];
  analyses?: string[];
  evidence_ids?: string[];
  congestion?: number;
  clearance?: number;
  shadow_price?: number;
}

export interface BrowserGeometryAsset {
  artifact_url: string;
  format: "glb";
  role: string;
  capability: Capability;
  coverage?: string;
  semantic_sidecar_url?: string;
  semantic_sidecar_sha256?: string;
  semantic_sidecar_byte_size?: number;
  sha256?: string;
  byte_size?: number;
}

export interface GeometryArtifact {
  view_box: [number, number, number, number];
  shell?: GeometryPoint[];
  elements: GeometryElement[];
  floors: string[];
  status?: string;
  reason?: string;
  browser_asset?: BrowserGeometryAsset;
}

export interface Candidate {
  candidate_id: string;
  engineering_feasible: boolean;
  pareto_member: boolean;
  status: string;
  fidelity: string;
  topology_family: string;
  verification_status: VerificationStatus;
  verification_artifact_hash?: string;
  design_hash?: string;
  metrics: Record<string, MetricValue>;
  parent_id?: string;
  transformations: string[];
  constraints: CandidateConstraint[];
  failure_reasons: string[];
  geometry?: GeometryArtifact;
}

export interface CandidateConstraint {
  key: string;
  status: VerificationStatus;
  margin?: { value: number; unit: string };
  message: string;
  evaluator: string;
  evidence_id: string;
  critical: boolean;
}

export interface RunEvent {
  event_id: string;
  sequence: number;
  type: string;
  timestamp: string;
  candidate_id?: string;
  payload: Record<string, unknown>;
}

export interface LayerDefinition {
  id: string;
  label: string;
  capability: Capability;
  color: string;
}

export interface RunManifest {
  run_id: string;
  state: string;
  presentation_mode: RunPresentationMode;
  created_at?: string;
  completed_at?: string;
  code_commit?: string;
  source_hash?: string;
  dirty?: boolean;
  recorded_wall_time_s?: number;
  replay_speed?: number;
  cached_at?: string;
  actual_counts?: Record<string, number>;
  hero_selection_rule: Record<string, unknown>;
  hero_discovery_rule?: string;
  summary: Record<string, number | string>;
}

export interface SourceDescription {
  building_name: string;
  attribution: string;
  status: string;
  source_kind: string;
  source_hash: string;
  optimization_qualification: string;
  license?: { spdx: string; name: string; url?: string; legal_code_url?: string };
  source_urls: Record<string, string>;
  modifications: string[];
  limitations: string[];
  protected_architecture: string[];
  modeled_disciplines: string[];
  unmodeled_disciplines: string[];
  observations: Record<string, unknown>;
}

export interface FailureViolation {
  key: string;
  status: VerificationStatus;
  margin?: { value: number; unit: string };
  message?: string;
  evaluator?: string;
  evidence_id?: string;
  location?: string;
  calculation?: string;
}

export interface RepairAttempt {
  failed_parent_id: string;
  repaired_child_id: string;
  repair_transformation_id: string;
  repair_operator: string;
  outcome: "engineering_feasible_child" | "infeasible_child" | "duplicate_existing_candidate";
  remaining_failure_reasons: string[];
  metric_deltas: Record<string, { value: number; unit: string }>;
}

export interface FailureRecord {
  candidate_id: string;
  parent_id?: string;
  status: string;
  reasons: string[];
  violations: FailureViolation[];
  transformation_ids: string[];
  evidence_ids: string[];
  repair_attempts: RepairAttempt[];
}

export type CausalEdgeType =
  | "deterministic_dependency"
  | "physical_dependency"
  | "counterfactual_attribution"
  | "human_annotation";

export interface CausalNode {
  id: string;
  label: string;
  dependency_type?: CausalEdgeType;
  metric_delta?: string;
  metric_deltas: Record<string, { value: number; unit: string }>;
  uncertainty?: string;
  evidence_hash?: string;
}

export interface CausalEdge {
  source: string;
  target: string;
  type: CausalEdgeType;
  evidence_hash?: string;
}

export interface CausalChain {
  discovery_id: string;
  baseline_candidate_id: string;
  candidate_id: string;
  qualified: boolean;
  score?: number;
  rule_hash?: string;
  rule_config: Record<string, unknown>;
  counterfactual_effect_id?: string;
  candidate_geometry_artifact_hash?: string;
  message?: string;
  score_components: Record<string, number>;
  nodes: CausalNode[];
  edges: CausalEdge[];
}

export interface CounterfactualEffect {
  effect_id: string;
  transformation_group: string;
  compared_candidate_id: string;
  counterfactual_design_hash: string;
  counterfactual_evaluation_hash: string;
  counterfactual_feasible: boolean;
  reproducible: boolean;
  affected_domains: string[];
  metric_deltas: Record<string, { value: number; unit: string }>;
  benefit_values: Record<string, number>;
  benefit_value_semantics: string;
  tradeoffs: string[];
  evidence_hash: string;
}

export interface EvidenceBinding {
  candidate_id: string;
  kind: string;
  key: string;
  unit: string;
  status: VerificationStatus;
}

export interface EvidenceRecord {
  evidence_id: string;
  claim_id?: string;
  calculation_kind: string;
  bindings: EvidenceBinding[];
  formula: string;
  input_values: Record<string, string | number>;
  source: string;
  assumptions: string[];
  validity_domain: string;
  fidelity: string;
  evaluator: string;
  solver_version: string;
  residuals?: Record<string, string | number>;
  uncertainty?: string;
  artifact_hash: string;
}

export interface ClaimRecord {
  claim_id: string;
  statement: string;
  baseline_candidate: string;
  comparison_candidate: string;
  metric: string;
  absolute_value: number;
  relative_value?: number;
  unit: string;
  uncertainty?: number | UncertaintyInterval;
  model_scope: string;
  fidelity: string;
  evaluator: string;
  source_inputs: string[];
  artifacts: string[];
  verification_status: VerificationStatus;
  limitations: string[];
  report_locations: string[];
  ui_locations: string[];
}

export interface VerificationArtifactRecord {
  candidate_id: string;
  status: VerificationStatus;
  artifact_hash: string;
  path: string;
  details: Record<string, unknown>;
}

export interface PortableRunBundle {
  manifest: RunManifest;
  source: SourceDescription;
  layers: LayerDefinition[];
  candidates: Candidate[];
  baseline_candidate_id: string;
  selected_candidate_id?: string;
  pareto_candidate_ids: string[];
  baseline_geometry?: BrowserGeometryAsset;
  events: RunEvent[];
  failures: FailureRecord[];
  counterfactual_effects: CounterfactualEffect[];
  causal_chains: CausalChain[];
  causal_payload_hash: string;
  evidence: EvidenceRecord[];
  claims: ClaimRecord[];
  verification_reports: VerificationArtifactRecord[];
  portable_section_hashes: Record<string, string>;
}

export interface RunCatalogEntry {
  run_id: string;
  state: string;
  created_at?: string;
  candidate_count?: number;
  bundle_url?: string;
  embedded_bundle?: unknown;
}

export interface LiveRunJob {
  job_id: string;
  state: "queued" | "running" | "completed" | "failed" | "unknown";
  challenge: string;
  seed: number;
  cache_use?: string;
  disconnect_cache?: boolean;
  run_id?: string;
  bundle_url?: string;
  recorded_wall_time_s?: number;
  actual_counts?: Record<string, number>;
  error_type?: string;
  error?: string;
}

export interface RandomRecomputeResult {
  run_id: string;
  candidate_id: string;
  selection_policy: "uniform_os_random_over_stored_candidate_ids";
  recomputation_class: "fresh_isolated_duplicate_recomputation";
  fidelity_3: false;
  cache_use: "none";
  persisted: false;
  status: string;
}

export interface ReportGenerationResult {
  status: "created" | "existing" | "unknown";
  report_hash?: string;
  artifacts: {
    html?: string;
    pdf?: string;
    claim_ledger?: string;
    report_artifacts?: string;
  };
}
