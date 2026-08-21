/** Typed schema for the sealed Oma investor data pack. */

export type Modality = "modeled" | "conceptual" | "proxy" | "measured" | "derived";

export interface MetricDelta {
  baseline: number;
  candidate: number;
  unit: string | null;
  percent_change: number | null;
  evidence_id: string | null;
  model_scope: string;
}

export interface RouteRecord {
  system: "ventilation" | "hydronic" | "electrical";
  lane_id: string;
  length_m: number;
  bends: number;
  penetrations: number;
  status: string;
  points: Array<[number, number, number]>;
}

export interface TopologyChoice {
  shaft_id: string;
  ventilation_lane_id: string;
  hydronic_lane_id: string;
  electrical_lane_id: string;
  structural_catalog_id: string;
  equipment_option_id: string;
  shared_rack: boolean;
}

export interface FeaturedCandidate {
  key: string;
  name: string;
  candidate_id: string;
  status: string;
  pareto_member: boolean;
  verification_status: string;
  topology_family: string | null;
  choice: TopologyChoice;
  metrics: Record<string, MetricDelta>;
  routes: RouteRecord[];
  structural_utilization: number | null;
  structural_utilization_percent_change: number | null;
}

export interface BayShaft {
  id: string;
  x: number;
  y: number;
  width_m: number;
  depth_m: number;
}

export interface BayGeometry {
  width_m: number;
  depth_m: number;
  clear_height_m: number;
  shafts: BayShaft[];
  lanes: Array<{ id: string; elevation_m: number }>;
  obstacles: Array<{
    id: string;
    role: string;
    min: [number, number, number];
    max: [number, number, number];
  }>;
  building_name: string;
  attribution: string;
}

export interface BaselineRecord {
  choice: TopologyChoice;
  metrics: Record<
    string,
    { value: number; unit: string | null; evidence_id: string | null; model_scope: string }
  >;
  routes: RouteRecord[];
  structural_utilization: number | null;
}

export interface ParetoPoint {
  candidate_id: string;
  status: string;
  energy_kwh: number;
  cost_eur: number;
  carbon_kg: number;
  usable_m2: number;
  fan_kwh: number;
  penetrations: number;
}

export interface PublicClaimWitness {
  display: string;
  approved_numeric: number;
  computed_best_numeric: number;
  label: string;
  scope: Modality;
  metric: string;
  kind: string;
  baseline: number;
  candidate: number;
  unit: string | null;
  candidate_id: string;
  candidate_status: string | null;
  pareto_member: boolean;
  model_scope: string;
  verified_against_sealed_archive: boolean;
}

export interface OmaDemoData {
  schema: "oma-demo-data.v1" | "oma-demo-data.v2";
  provenance: {
    run_id: string;
    code_commit: string;
    seed: number;
    completed_at: string;
    recorded_wall_time_s: number;
    source_building: string;
    source_attribution: string;
    source_status: string;
    glb_sha256: string;
    note: string;
  };
  counts: {
    explicit_proposals: number;
    feasible: number;
    infeasible_rejected: number;
    repair_attempts: number;
    repair_successes: number;
    pareto: number;
    verified_finalists: number;
    wall_time_s: number;
  };
  /** Present in v2. Every public number is re-validated by the exporter. */
  public_claims?: Record<string, PublicClaimWitness>;
  bay: BayGeometry;
  baseline: BaselineRecord;
  featured: FeaturedCandidate[];
  pareto_points: ParetoPoint[];
}
