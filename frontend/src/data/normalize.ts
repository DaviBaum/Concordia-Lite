import type {
  BrowserGeometryAsset,
  Candidate,
  CandidateConstraint,
  Capability,
  CausalChain,
  CausalEdge,
  CausalEdgeType,
  CausalNode,
  CounterfactualEffect,
  EvidenceBinding,
  EvidenceRecord,
  FailureRecord,
  FailureViolation,
  GeometryArtifact,
  GeometryElement,
  GeometryPoint,
  LayerDefinition,
  MetricValue,
  PortableRunBundle,
  RepairAttempt,
  RunEvent,
  RunManifest,
  SourceDescription,
  UncertaintyInterval,
  VerificationStatus,
  VerificationArtifactRecord,
  ClaimRecord,
} from "../types";
import { canonicalEventId, canonicalProjectionHash, hasExplicitEventTimezone } from "./eventIdentity";

export class BundleValidationError extends Error {
  readonly issues: string[];

  constructor(issues: string[]) {
    super(`Portable run bundle rejected: ${issues.join("; ")}`);
    this.name = "BundleValidationError";
    this.issues = issues;
  }
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const stringValue = (value: unknown, fallback = ""): string =>
  typeof value === "string" ? value : fallback;

const optionalString = (value: unknown): string | undefined =>
  typeof value === "string" && value.length > 0 ? value : undefined;

const finiteNumber = (value: unknown): number | undefined =>
  typeof value === "number" && Number.isFinite(value) ? value : undefined;

const presentationEqual = (actual: number, expected: number): boolean =>
  Math.abs(actual - expected) <= 1e-9 * Math.max(1, Math.abs(actual), Math.abs(expected));

const stableStoredJson = (value: unknown): string => {
  if (Array.isArray(value)) return `[${value.map(stableStoredJson).join(",")}]`;
  if (isRecord(value)) return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${stableStoredJson(value[key])}`).join(",")}}`;
  return JSON.stringify(value) ?? "undefined";
};

const uncertaintyShape = (value: unknown): { kind: string; units: string[] } => {
  if (value === null || value === undefined) return { kind: "absent", units: [] };
  if (finiteNumber(value) !== undefined) return { kind: "scalar", units: [] };
  if (!isRecord(value)) return { kind: "invalid", units: [] };
  const intervalKeys = ["p10", "p50", "p90"];
  const hasInterval = intervalKeys.every((key) => isRecord(value[key]));
  const units = (hasInterval ? intervalKeys.map((key) => optionalString(recordValue(value[key]).unit)) : [optionalString(value.unit)])
    .filter((unit): unit is string => Boolean(unit));
  if (hasInterval) return { kind: "interval", units: Array.from(new Set(units)).sort() };
  if (finiteNumber(value.lower) !== undefined && finiteNumber(value.upper) !== undefined) return { kind: "bounds", units: Array.from(new Set(units)).sort() };
  return { kind: "invalid", units: Array.from(new Set(units)).sort() };
};

const stringArray = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];

const recordValue = (value: unknown): Record<string, unknown> => (isRecord(value) ? value : {});

const verificationStatus = (value: unknown): VerificationStatus => {
  if (value === "pass" || value === "fail" || value === "unknown" || value === "not_modeled") {
    return value;
  }
  return "unknown";
};

const validVerificationStatus = (value: unknown): value is VerificationStatus =>
  value === "pass" || value === "fail" || value === "unknown" || value === "not_modeled";

const capability = (value: unknown): Capability => {
  const normalized = typeof value === "string" ? value.trim().toLowerCase().replaceAll(" ", "_").replaceAll("-", "_") : value;
  if (
    normalized === "optimized" ||
    normalized === "checked" ||
    normalized === "visualized_only" ||
    normalized === "not_modeled"
  ) {
    return normalized;
  }
  if (typeof normalized === "string" && normalized.includes("visual")) return "visualized_only";
  return "not_modeled";
};

const artifactUrl = (value: unknown, runId: string, role: string): string | undefined => {
  const raw = optionalString(value)?.replaceAll("\\", "/");
  if (!raw) return undefined;
  if (/^(https?:|blob:|data:model\/gltf-binary)/i.test(raw) || raw.startsWith("/")) return raw;
  const clean = raw.replace(/^\.\//, "");
  const parts = clean.split("/");
  if (parts.some((part) => part === "" || part === "." || part === "..")) return undefined;
  const relative = parts.length === 1 && role.includes("baseline") ? `baseline/${clean}` : clean;
  return `/api/runs/${encodeURIComponent(runId)}/artifacts/${relative.split("/").map(encodeURIComponent).join("/")}`;
};

const coverageLabel = (value: unknown): string | undefined => {
  const direct = optionalString(value);
  if (direct) return direct;
  if (Array.isArray(value)) {
    const labels = stringArray(value);
    return labels.length > 0 ? labels.join(", ") : undefined;
  }
  if (!isRecord(value)) return undefined;
  const status = optionalString(value.status);
  const disciplines = stringArray(value.disciplines ?? value.layers);
  const count = finiteNumber(value.entity_count ?? value.element_count ?? value.mesh_count);
  const parts = [status, disciplines.length > 0 ? disciplines.join(", ") : undefined, count === undefined ? undefined : `${count} declared entities`]
    .filter((item): item is string => Boolean(item));
  return parts.length > 0 ? parts.join(" · ") : undefined;
};

const parseBrowserGeometryAsset = (
  value: unknown,
  runId: string,
  defaultRole: string,
  semanticFallback?: unknown,
): BrowserGeometryAsset | undefined => {
  if (typeof value === "string") {
    const url = artifactUrl(value, runId, defaultRole);
    if (!url || !url.toLowerCase().includes(".glb")) return undefined;
    return { artifact_url: url, format: "glb", role: defaultRole, capability: "visualized_only" };
  }
  if (!isRecord(value)) return undefined;
  const nested = value.browser_asset ?? value.asset ?? value.glb;
  if (nested !== undefined && nested !== value) {
    const parsed = parseBrowserGeometryAsset(nested, runId, defaultRole, value.semantic_sidecar ?? semanticFallback);
    if (parsed) return parsed;
  }
  const role = stringValue(value.role, defaultRole);
  const rawUrl = value.artifact_url ?? value.glb_url ?? value.url ?? value.artifact_path ?? value.path ?? value.filename;
  const url = artifactUrl(rawUrl, runId, role);
  const format = stringValue(value.format).toLowerCase();
  if (!url || (format && format !== "glb") || (!format && !url.toLowerCase().includes(".glb"))) return undefined;
  const semanticRaw = value.semantic_sidecar_url
    ?? value.semantic_url
    ?? value.semantic_sidecar_path
    ?? value.semantic_sidecar
    ?? semanticFallback;
  const semanticValue = isRecord(semanticRaw)
    ? semanticRaw.artifact_url ?? semanticRaw.url ?? semanticRaw.artifact_path ?? semanticRaw.path ?? semanticRaw.filename
    : semanticRaw;
  return {
    artifact_url: url,
    format: "glb",
    role,
    capability: optionalString(value.capability) ? capability(value.capability) : "visualized_only",
    coverage: coverageLabel(value.coverage_label ?? value.geometry_coverage ?? value.coverage),
    semantic_sidecar_url: artifactUrl(semanticValue, runId, "geometry_semantic_sidecar"),
    sha256: optionalString(value.sha256 ?? value.artifact_sha256),
    byte_size: finiteNumber(value.byte_size),
  };
};

const parseUncertainty = (value: unknown): number | UncertaintyInterval | undefined => {
  const number = finiteNumber(value);
  if (number !== undefined) return number;
  if (!isRecord(value)) return undefined;
  const p10 = recordValue(value.p10);
  const p90 = recordValue(value.p90);
  const lower = finiteNumber(value.lower) ?? finiteNumber(p10.value);
  const upper = finiteNumber(value.upper) ?? finiteNumber(p90.value);
  if (lower === undefined || upper === undefined) return undefined;
  return { lower, upper, method: optionalString(value.method) ?? (Object.keys(p10).length > 0 ? "P10–P90" : undefined) };
};

const parseMetric = (key: string, value: unknown, path: string, issues: string[]): MetricValue | null => {
  if (!isRecord(value)) {
    issues.push(`${path}.${key} must be an object, not a presentation-only number`);
    return null;
  }
  const number = finiteNumber(value.value);
  const unit = stringValue(value.unit);
  const fidelity = stringValue(value.fidelity);
  const evidenceId = stringValue(value.evidence_id);
  const modelScope = optionalString(value.model_scope);
  if (number === undefined) issues.push(`${path}.${key}.value must be a finite number`);
  if (!unit) issues.push(`${path}.${key}.unit is required`);
  if (!fidelity) issues.push(`${path}.${key}.fidelity is required`);
  if (!evidenceId) issues.push(`${path}.${key}.evidence_id is required`);
  if (!modelScope) issues.push(`${path}.${key}.model_scope is required`);
  if (number === undefined || !unit || !fidelity || !evidenceId || !modelScope) return null;
  return {
    value: number,
    unit,
    label: stringValue(value.label, key.replaceAll("_", " ")),
    uncertainty: parseUncertainty(value.uncertainty),
    fidelity,
    evidence_id: evidenceId,
    model_scope: modelScope,
  };
};

const parsePoint = (value: unknown): GeometryPoint | null => {
  if (Array.isArray(value) && value.length >= 2) {
    const x = finiteNumber(value[0]);
    const y = finiteNumber(value[1]);
    return x !== undefined && y !== undefined ? { x, y } : null;
  }
  if (isRecord(value)) {
    const x = finiteNumber(value.x);
    const y = finiteNumber(value.y);
    return x !== undefined && y !== undefined ? { x, y } : null;
  }
  return null;
};

const parsePoints = (value: unknown): GeometryPoint[] | undefined => {
  if (!Array.isArray(value)) return undefined;
  const points = value.map(parsePoint).filter((point): point is GeometryPoint => point !== null);
  return points.length >= 2 ? points : undefined;
};

const parseGeometryElement = (value: unknown, index: number): GeometryElement | null => {
  if (!isRecord(value)) return null;
  const elementId = stringValue(value.element_id, `element-${index}`);
  return {
    element_id: elementId,
    stable_id: stringValue(value.stable_id, elementId),
    source_ifc_guid: optionalString(value.source_ifc_guid),
    label: stringValue(value.label, elementId),
    layer_id: stringValue(value.layer_id, "unknown"),
    floor: optionalString(value.floor),
    before: parsePoints(value.before),
    after: parsePoints(value.after),
    why_changed: optionalString(value.why_changed),
    lineage: stringArray(value.lineage),
    connected_systems: stringArray(value.connected_systems),
    quantities: stringArray(value.quantities),
    cost_carbon_contribution: stringArray(value.cost_carbon_contribution),
    affected_constraints: stringArray(value.affected_constraints),
    analyses: stringArray(value.analyses),
    evidence_ids: stringArray(value.evidence_ids),
    congestion: finiteNumber(value.congestion),
    clearance: finiteNumber(value.clearance),
    shadow_price: finiteNumber(value.shadow_price),
  };
};

const parseGeometry = (value: unknown, runId: string): GeometryArtifact | undefined => {
  if (!isRecord(value)) return undefined;
  const rawViewBox = value.view_box;
  const viewBox: [number, number, number, number] =
    Array.isArray(rawViewBox) && rawViewBox.length === 4 && rawViewBox.every((item) => finiteNumber(item) !== undefined)
      ? (rawViewBox as [number, number, number, number])
      : [0, 0, 1000, 600];
  const elements = Array.isArray(value.elements)
    ? value.elements
        .map((element, index) => parseGeometryElement(element, index))
        .filter((element): element is GeometryElement => element !== null)
    : [];
  return {
    view_box: viewBox,
    shell: parsePoints(value.shell),
    elements,
    floors: stringArray(value.floors),
    status: optionalString(value.status),
    reason: optionalString(value.reason),
    browser_asset: parseBrowserGeometryAsset(value, runId, "candidate_geometry"),
  };
};

const transformationLabels = (value: unknown): string[] =>
  Array.isArray(value)
    ? value.flatMap((raw) => {
        if (typeof raw === "string") return [raw];
        if (!isRecord(raw)) return [];
        const name = stringValue(raw.name, stringValue(raw.transformation_id));
        return name ? [name] : [];
      })
    : [];

const parseCandidateConstraints = (value: unknown, candidateIndex: number, issues: string[]): CandidateConstraint[] => {
  if (!Array.isArray(value)) {
    issues.push(`candidates[${candidateIndex}].constraints must be an array`);
    return [];
  }
  return value.flatMap((raw, constraintIndex) => {
    const path = `candidates[${candidateIndex}].constraints[${constraintIndex}]`;
    if (!isRecord(raw)) {
      issues.push(`${path} must be an object`);
      return [];
    }
    const key = optionalString(raw.key);
    const message = optionalString(raw.message);
    const evaluator = optionalString(raw.evaluator);
    const evidenceId = optionalString(raw.evidence_id);
    if (!key) issues.push(`${path}.key is required`);
    if (!validVerificationStatus(raw.status)) issues.push(`${path}.status is required`);
    if (!message) issues.push(`${path}.message is required`);
    if (!evaluator) issues.push(`${path}.evaluator is required`);
    if (!evidenceId) issues.push(`${path}.evidence_id is required`);
    if (typeof raw.critical !== "boolean") issues.push(`${path}.critical must be boolean`);
    const margin = recordValue(raw.margin);
    const marginValue = finiteNumber(margin.value);
    const marginUnit = optionalString(margin.unit);
    if (raw.margin !== null && (raw.margin === undefined || marginValue === undefined || !marginUnit)) {
      issues.push(`${path}.margin must be a finite stored quantity or null`);
    }
    if (!key || !validVerificationStatus(raw.status) || !message || !evaluator || !evidenceId || typeof raw.critical !== "boolean") return [];
    return [{
      key,
      status: raw.status,
      margin: marginValue !== undefined && marginUnit ? { value: marginValue, unit: marginUnit } : undefined,
      message,
      evaluator,
      evidence_id: evidenceId,
      critical: raw.critical,
    }];
  });
};

const parseCandidate = (value: unknown, index: number, issues: string[], runId: string): Candidate | null => {
  if (!isRecord(value)) {
    issues.push(`candidates[${index}] must be an object`);
    return null;
  }
  const candidateId = stringValue(value.candidate_id);
  if (!candidateId) {
    issues.push(`candidates[${index}].candidate_id is required`);
    return null;
  }
  if (!isRecord(value.metrics) || Object.keys(value.metrics).length === 0) {
    issues.push(`candidates[${index}].metrics is required and cannot be empty`);
    return null;
  }
  if (typeof value.engineering_feasible !== "boolean") {
    issues.push(`candidates[${index}].engineering_feasible must be boolean`);
  }
  if (typeof value.pareto_member !== "boolean") {
    issues.push(`candidates[${index}].pareto_member must be boolean`);
  }
  const metrics: Record<string, MetricValue> = {};
  for (const [key, metric] of Object.entries(value.metrics)) {
    const parsed = parseMetric(key, metric, `candidates[${index}].metrics`, issues);
    if (parsed) metrics[key] = parsed;
  }
  const rawVerification = recordValue(value.verification);
  if (!Array.isArray(value.failure_reasons) || value.failure_reasons.some((reason) => typeof reason !== "string" || reason.length === 0)) {
    issues.push(`candidates[${index}].failure_reasons must be an array of nonempty strings`);
  }
  const constraints = parseCandidateConstraints(value.constraints, index, issues);
  const engineeringFeasibleFromConstraints = !constraints.some((constraint) => constraint.critical && constraint.status === "fail");
  if (typeof value.engineering_feasible === "boolean" && value.engineering_feasible !== engineeringFeasibleFromConstraints) {
    issues.push(`candidates[${index}].engineering_feasible contradicts critical constraint rows`);
  }
  return {
    candidate_id: candidateId,
    engineering_feasible: value.engineering_feasible === true,
    pareto_member: value.pareto_member === true,
    status: stringValue(value.status, "unknown"),
    fidelity: stringValue(value.fidelity, "unknown"),
    topology_family: stringValue(value.topology_family, "unclassified"),
    verification_status: verificationStatus(value.verification_status),
    verification_artifact_hash: optionalString(value.verification_artifact_hash) ?? optionalString(rawVerification.artifact_hash),
    design_hash: optionalString(value.design_hash),
    metrics,
    parent_id: optionalString(value.parent_id),
    transformations: transformationLabels(value.transformations),
    constraints,
    failure_reasons: stringArray(value.failure_reasons),
    geometry: parseGeometry(value.geometry, runId),
  };
};

const parseManifest = (value: unknown, root: Record<string, unknown>, issues: string[]): RunManifest => {
  const item = recordValue(value);
  const runId = stringValue(item.run_id, stringValue(root.run_id));
  if (!runId) issues.push("manifest.run_id is required");
  const requestedMode = stringValue(item.presentation_mode, stringValue(item.mode, "unknown"));
  const presentationMode =
    requestedMode === "recorded" || requestedMode === "cache_hit" || requestedMode === "live"
      ? requestedMode
      : "unknown";
  const rawSummary = recordValue(item.summary);
  const summary: Record<string, number | string> = {};
  for (const [key, summaryValue] of Object.entries(rawSummary)) {
    if (typeof summaryValue === "string" || finiteNumber(summaryValue) !== undefined) summary[key] = summaryValue as number | string;
  }
  const actualCounts: Record<string, number> = {};
  if (!isRecord(item.actual_counts)) issues.push("manifest.actual_counts must be an object");
  for (const [key, count] of Object.entries(recordValue(item.actual_counts))) {
    const parsed = finiteNumber(count);
    if (parsed === undefined || !Number.isInteger(parsed) || parsed < 0) {
      issues.push(`manifest.actual_counts.${key} must be a nonnegative integer`);
    } else {
      actualCounts[key] = parsed;
    }
  }
  return {
    run_id: runId,
    state: stringValue(item.state, "unknown"),
    presentation_mode: presentationMode,
    created_at: optionalString(item.created_at),
    completed_at: optionalString(item.completed_at),
    code_commit: optionalString(item.code_commit),
    source_hash: optionalString(item.source_hash),
    dirty: typeof item.dirty === "boolean" ? item.dirty : undefined,
    recorded_wall_time_s: finiteNumber(item.recorded_wall_time_s),
    replay_speed: finiteNumber(item.replay_speed),
    cached_at: optionalString(item.cached_at),
    actual_counts: Object.keys(actualCounts).length > 0 ? actualCounts : undefined,
    hero_selection_rule: recordValue(item.hero_selection_rule),
    hero_discovery_rule: optionalString(item.hero_discovery_rule),
    summary,
  };
};

const parseSource = (value: unknown, issues: string[]): SourceDescription => {
  const item = recordValue(value);
  const buildingName = stringValue(item.building_name, stringValue(item.project_name));
  const attribution = stringValue(item.attribution);
  const status = stringValue(item.status);
  const sourceKind = stringValue(item.source_kind);
  const sourceHash = stringValue(item.source_hash);
  const qualification = stringValue(item.optimization_qualification);
  const rawLicense = recordValue(item.license);
  const licenseSpdx = stringValue(rawLicense.spdx);
  const licenseName = stringValue(rawLicense.name);
  const sourceUrls: Record<string, string> = {};
  for (const [key, url] of Object.entries(recordValue(item.source_urls))) {
    if (typeof url === "string" && url.trim()) sourceUrls[key] = url;
  }
  const modifications = stringArray(item.modifications);
  if (!buildingName) issues.push("source.building_name is required");
  if (!attribution) issues.push("source.attribution is required");
  if (!status) issues.push("source.status is required");
  if (!sourceKind) issues.push("source.source_kind is required");
  if (!sourceHash) issues.push("source.source_hash is required");
  if (qualification !== "qualified" && qualification !== "unqualified") issues.push("source.optimization_qualification must be qualified or unqualified");
  if (!Array.isArray(item.limitations)) issues.push("source.limitations must be an array");
  if (sourceKind.toLowerCase().includes("bim4lca")) {
    if (licenseSpdx !== "CC-BY-SA-4.0") issues.push("BIM4LCA source.license.spdx must be CC-BY-SA-4.0");
    if (Object.keys(sourceUrls).length === 0) issues.push("BIM4LCA source.source_urls is required");
    if (modifications.length === 0) issues.push("BIM4LCA source.modifications is required");
  }
  return {
    building_name: buildingName,
    attribution,
    status,
    source_kind: sourceKind,
    source_hash: sourceHash,
    optimization_qualification: qualification,
    license: licenseSpdx && licenseName ? { spdx: licenseSpdx, name: licenseName, url: optionalString(rawLicense.url), legal_code_url: optionalString(rawLicense.legal_code_url) } : undefined,
    source_urls: sourceUrls,
    modifications,
    limitations: stringArray(item.limitations),
    protected_architecture: stringArray(item.protected_architecture),
    modeled_disciplines: stringArray(item.modeled_disciplines),
    unmodeled_disciplines: stringArray(item.unmodeled_disciplines),
    observations: recordValue(item.observations),
  };
};

const parseLayers = (value: unknown): LayerDefinition[] =>
  Array.isArray(value)
    ? value.flatMap((raw, index) => {
        if (!isRecord(raw)) return [];
        const id = stringValue(raw.id, `layer-${index}`);
        return [{ id, label: stringValue(raw.label, id), capability: capability(raw.capability), color: stringValue(raw.color, "#9aa4aa") }];
      })
    : [];

const supportedEventTypes = new Set([
  "run_initialized", "cache_hit", "cache_miss", "live_challenge_applied",
  "fidelity_evaluation_started", "fidelity_evaluation_completed", "candidate_proposed",
  "candidate_duplicate", "candidate_screened_infeasible", "candidate_repaired",
  "run_checkpointed", "pareto_archive_changed", "candidate_dominated", "candidate_promoted",
  "verification_started", "verification_passed", "verification_failed", "verification_unknown",
  "verification_not_modeled", "counterfactual_started", "counterfactual_completed", "run_completed",
]);

const candidateEventTypes = new Set([
  "fidelity_evaluation_started", "fidelity_evaluation_completed", "candidate_proposed",
  "candidate_duplicate", "candidate_screened_infeasible", "candidate_repaired",
  "pareto_archive_changed", "candidate_dominated", "candidate_promoted", "verification_started",
  "verification_passed", "verification_failed", "verification_unknown", "verification_not_modeled",
  "counterfactual_started", "counterfactual_completed",
]);

export const portableHashedSections = [
  "manifest", "source", "layers", "candidates", "events", "failures",
  "counterfactual_effects", "causal_chains", "evidence", "claims",
  "verification_reports", "adversarial_scenarios", "benchmark_validation", "reproduction",
] as const;

const parseEvents = (value: unknown, issues: string[]): RunEvent[] => {
  if (!Array.isArray(value)) {
    issues.push("events must be an array");
    return [];
  }
  const events: RunEvent[] = [];
  const eventIds = new Set<string>();
  const sequences = new Set<number>();
  let previousTimestamp = Number.NEGATIVE_INFINITY;
  value.forEach((raw, index) => {
    if (!isRecord(raw)) {
      issues.push(`events[${index}] must be an object`);
      return;
    }
    const eventId = optionalString(raw.event_id);
    const sequence = finiteNumber(raw.sequence);
    const type = optionalString(raw.type);
    const timestamp = optionalString(raw.timestamp);
    const parsedTimestamp = timestamp ? Date.parse(timestamp) : Number.NaN;
    if (!eventId) issues.push(`events[${index}].event_id is required`);
    else if (eventIds.has(eventId)) issues.push(`duplicate event_id ${eventId}`);
    else eventIds.add(eventId);
    if (sequence === undefined || !Number.isInteger(sequence) || sequence < 0) issues.push(`events[${index}].sequence must be a nonnegative integer`);
    else {
      if (sequences.has(sequence)) issues.push(`duplicate event sequence ${sequence}`);
      sequences.add(sequence);
      if (sequence !== index) issues.push(`events[${index}].sequence must be contiguous and ordered from zero`);
    }
    if (!type) issues.push(`events[${index}].type is required`);
    else if (!supportedEventTypes.has(type)) issues.push(`events[${index}].type ${type} is not supported`);
    if (!timestamp || !Number.isFinite(parsedTimestamp)) issues.push(`events[${index}].timestamp must be parseable`);
    else if (!hasExplicitEventTimezone(timestamp)) issues.push(`events[${index}].timestamp must include an explicit timezone`);
    else {
      if (parsedTimestamp < previousTimestamp) issues.push(`events[${index}].timestamp is earlier than the preceding event`);
      previousTimestamp = parsedTimestamp;
    }
    if (raw.candidate_id !== undefined && raw.candidate_id !== null && !optionalString(raw.candidate_id)) issues.push(`events[${index}].candidate_id must be a nonempty string or null`);
    if (type && candidateEventTypes.has(type) && !optionalString(raw.candidate_id)) issues.push(`events[${index}] type ${type} requires candidate_id`);
    if (!isRecord(raw.payload)) issues.push(`events[${index}].payload must be an object`);
    const event: RunEvent = {
      event_id: eventId ?? "",
      sequence: sequence ?? -1,
      type: type ?? "",
      timestamp: timestamp ?? "",
      candidate_id: optionalString(raw.candidate_id),
      payload: recordValue(raw.payload),
    };
    events.push(event);
    if (
      eventId && sequence !== undefined && Number.isInteger(sequence) && sequence >= 0 && type &&
      timestamp && hasExplicitEventTimezone(timestamp) && isRecord(raw.payload)
    ) {
      const expectedEventId = canonicalEventId(event);
      if (expectedEventId !== eventId) issues.push(`events[${index}].event_id does not match canonical content`);
    }
  });
  if (events[0]?.type !== "run_initialized") issues.push("events must begin with exactly one run_initialized event");
  if (events.at(-1)?.type !== "run_completed") issues.push("events for a completed run must end with exactly one run_completed event");
  if (events.filter((event) => event.type === "run_initialized").length !== 1) issues.push("events must contain exactly one run_initialized event");
  if (events.filter((event) => event.type === "run_completed").length !== 1) issues.push("events must contain exactly one run_completed event");
  return events;
};

const parseFailures = (value: unknown, issues: string[]): FailureRecord[] => {
  if (!Array.isArray(value)) {
    issues.push("failures must be an array");
    return [];
  }
  return value.flatMap((raw, failureIndex) => {
    if (!isRecord(raw)) {
      issues.push(`failures[${failureIndex}] must be an object`);
      return [];
    }
    const candidateId = optionalString(raw.candidate_id);
    const status = optionalString(raw.status);
    const reasons = stringArray(raw.reasons);
    if (!candidateId) issues.push(`failures[${failureIndex}].candidate_id is required`);
    if (raw.parent_id !== null && raw.parent_id !== undefined && !optionalString(raw.parent_id)) issues.push(`failures[${failureIndex}].parent_id must be a nonempty string or null`);
    if (!status) issues.push(`failures[${failureIndex}].status is required`);
    if (!Array.isArray(raw.reasons) || reasons.length === 0 || reasons.length !== raw.reasons.length) issues.push(`failures[${failureIndex}].reasons must contain nonempty strings`);
    if (!Array.isArray(raw.transformation_ids) || stringArray(raw.transformation_ids).length !== raw.transformation_ids.length) issues.push(`failures[${failureIndex}].transformation_ids must be a string array`);
    if (!Array.isArray(raw.evidence_ids) || stringArray(raw.evidence_ids).length !== raw.evidence_ids.length) issues.push(`failures[${failureIndex}].evidence_ids must be a string array`);
    if (!Array.isArray(raw.violations) || raw.violations.length === 0) issues.push(`failures[${failureIndex}].violations must contain at least one row`);
    const violations: FailureViolation[] = Array.isArray(raw.violations) ? raw.violations.flatMap((entry, violationIndex) => {
      if (!isRecord(entry)) {
        issues.push(`failures[${failureIndex}].violations[${violationIndex}] must be an object`);
        return [];
      }
      const key = optionalString(entry.key);
      const message = optionalString(entry.message);
      const evaluator = optionalString(entry.evaluator);
      const evidenceId = optionalString(entry.evidence_id);
      if (!key) issues.push(`failures[${failureIndex}].violations[${violationIndex}].key is required`);
      if (entry.status !== "fail") issues.push(`failures[${failureIndex}].violations[${violationIndex}].status must be fail`);
      if (!message) issues.push(`failures[${failureIndex}].violations[${violationIndex}].message is required`);
      if (!evaluator) issues.push(`failures[${failureIndex}].violations[${violationIndex}].evaluator is required`);
      if (!evidenceId) issues.push(`failures[${failureIndex}].violations[${violationIndex}].evidence_id is required`);
      const margin = recordValue(entry.margin);
      const marginValue = finiteNumber(margin.value);
      const marginUnit = optionalString(margin.unit);
      if (entry.margin !== null && entry.margin !== undefined && (marginValue === undefined || !marginUnit)) issues.push(`failures[${failureIndex}].violations[${violationIndex}].margin must be null or a finite value and unit`);
      return [{ key: key ?? "", status: "fail", margin: marginValue !== undefined && marginUnit ? { value: marginValue, unit: marginUnit } : undefined, message, evaluator, evidence_id: evidenceId }];
    }) : [];
    if (!Array.isArray(raw.repair_attempts)) issues.push(`failures[${failureIndex}].repair_attempts must be an array`);
    const repairAttempts: RepairAttempt[] = Array.isArray(raw.repair_attempts) ? raw.repair_attempts.flatMap((entry, repairIndex) => {
      if (!isRecord(entry)) {
        issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] must be an object`);
        return [];
      }
      const failedParentId = optionalString(entry.failed_parent_id);
      const repairedChildId = optionalString(entry.repaired_child_id);
      const transformationId = optionalString(entry.repair_transformation_id);
      const operator = optionalString(entry.repair_operator);
      const outcome = entry.outcome;
      if (!failedParentId) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}].failed_parent_id is required`);
      if (!repairedChildId) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}].repaired_child_id is required`);
      if (!transformationId) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}].repair_transformation_id is required`);
      if (!operator) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}].repair_operator is required`);
      if (outcome !== "engineering_feasible_child" && outcome !== "infeasible_child" && outcome !== "duplicate_existing_candidate") issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}].outcome is invalid`);
      if (!Array.isArray(entry.remaining_failure_reasons) || stringArray(entry.remaining_failure_reasons).length !== entry.remaining_failure_reasons.length) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}].remaining_failure_reasons must be a string array`);
      if (!isRecord(entry.metric_deltas)) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}].metric_deltas must be an object`);
      const deltas: Record<string, { value: number; unit: string }> = {};
      for (const [key, rawDelta] of Object.entries(recordValue(entry.metric_deltas))) {
        const delta = recordValue(rawDelta);
        const deltaValue = finiteNumber(delta.value);
        const deltaUnit = optionalString(delta.unit);
        if (deltaValue === undefined || !deltaUnit) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}].metric_deltas.${key} must contain a finite value and unit`);
        else deltas[key] = { value: deltaValue, unit: deltaUnit };
      }
      if (!failedParentId || !repairedChildId || !transformationId || !operator || (outcome !== "engineering_feasible_child" && outcome !== "infeasible_child" && outcome !== "duplicate_existing_candidate")) return [];
      return [{ failed_parent_id: failedParentId, repaired_child_id: repairedChildId, repair_transformation_id: transformationId, repair_operator: operator, outcome, remaining_failure_reasons: stringArray(entry.remaining_failure_reasons), metric_deltas: deltas }];
    }) : [];
    return [{ candidate_id: candidateId ?? "", parent_id: optionalString(raw.parent_id), status: status ?? "", reasons, violations, transformation_ids: stringArray(raw.transformation_ids), evidence_ids: stringArray(raw.evidence_ids), repair_attempts: repairAttempts }];
  });
};

const causalEdgeType = (value: unknown): CausalEdgeType => {
  if (
    value === "deterministic_dependency" ||
    value === "physical_dependency" ||
    value === "counterfactual_attribution" ||
    value === "human_annotation"
  ) return value;
  return "human_annotation";
};

const parseCounterfactualEffects = (value: unknown, issues: string[]): CounterfactualEffect[] => {
  if (!Array.isArray(value)) return [];
  const effects: CounterfactualEffect[] = [];
  const ids = new Set<string>();
  value.forEach((raw, index) => {
    if (!isRecord(raw)) {
      issues.push(`counterfactual_effects[${index}] must be an object`);
      return;
    }
    const effectId = stringValue(raw.effect_id);
    const comparedCandidateId = stringValue(raw.compared_candidate_id);
    const designHash = stringValue(raw.counterfactual_design_hash);
    const evaluationHash = stringValue(raw.counterfactual_evaluation_hash);
    const evidenceHash = stringValue(raw.evidence_hash);
    if (!effectId) issues.push(`counterfactual_effects[${index}].effect_id is required`);
    else if (ids.has(effectId)) issues.push(`duplicate counterfactual effect_id ${effectId}`);
    else ids.add(effectId);
    if (!comparedCandidateId) issues.push(`counterfactual_effects[${index}].compared_candidate_id is required`);
    if (!designHash) issues.push(`counterfactual_effects[${index}].counterfactual_design_hash is required`);
    if (!evaluationHash) issues.push(`counterfactual_effects[${index}].counterfactual_evaluation_hash is required`);
    if (!evidenceHash) issues.push(`counterfactual_effects[${index}].evidence_hash is required`);
    if (typeof raw.counterfactual_feasible !== "boolean") issues.push(`counterfactual_effects[${index}].counterfactual_feasible must be boolean`);
    if (typeof raw.reproducible !== "boolean") issues.push(`counterfactual_effects[${index}].reproducible must be boolean`);
    const metricDeltas: Record<string, { value: number; unit: string }> = {};
    for (const [key, rawDelta] of Object.entries(recordValue(raw.metric_deltas))) {
      const delta = recordValue(rawDelta);
      const deltaValue = finiteNumber(delta.value);
      const deltaUnit = optionalString(delta.unit);
      if (deltaValue === undefined || !deltaUnit) issues.push(`counterfactual_effects[${index}].metric_deltas.${key} must contain a finite value and unit`);
      else metricDeltas[key] = { value: deltaValue, unit: deltaUnit };
    }
    const benefitValues: Record<string, number> = {};
    for (const [key, rawBenefit] of Object.entries(recordValue(raw.benefit_values))) {
      const benefit = finiteNumber(rawBenefit);
      if (benefit === undefined) issues.push(`counterfactual_effects[${index}].benefit_values.${key} must be finite`);
      else benefitValues[key] = benefit;
    }
    effects.push({
      effect_id: effectId,
      transformation_group: stringValue(raw.transformation_group, "Not stored"),
      compared_candidate_id: comparedCandidateId,
      counterfactual_design_hash: designHash,
      counterfactual_evaluation_hash: evaluationHash,
      counterfactual_feasible: raw.counterfactual_feasible === true,
      reproducible: raw.reproducible === true,
      affected_domains: stringArray(raw.affected_domains),
      metric_deltas: metricDeltas,
      benefit_values: benefitValues,
      benefit_value_semantics: stringValue(raw.benefit_value_semantics, "Not stored"),
      tradeoffs: stringArray(raw.tradeoffs),
      evidence_hash: evidenceHash,
    });
  });
  return effects;
};

const parseCausalNodes = (value: unknown): CausalNode[] =>
  Array.isArray(value)
    ? value.flatMap((raw, index) => {
      if (!isRecord(raw)) return [];
        const rawMetricDeltas = recordValue(raw.metric_deltas);
        const metricDeltas: Record<string, { value: number; unit: string }> = {};
        for (const [key, quantity] of Object.entries(rawMetricDeltas)) {
          const item = recordValue(quantity);
          const value = finiteNumber(item.value);
          const unit = optionalString(item.unit);
          if (value !== undefined && unit) metricDeltas[key] = { value, unit };
        }
        const deltaLabel = Object.keys(metricDeltas).length > 0
          ? Object.entries(metricDeltas).map(([key, quantity]) => `${key}: ${quantity.value} ${quantity.unit}`).join(" · ")
          : undefined;
        return [{
          id: stringValue(raw.id, `node-${index}`),
          label: stringValue(raw.label, "Unlabeled causal node"),
          dependency_type: optionalString(raw.dependency_type) ? causalEdgeType(raw.dependency_type) : undefined,
          metric_delta: optionalString(raw.metric_delta) ?? deltaLabel,
          metric_deltas: metricDeltas,
          uncertainty: optionalString(raw.uncertainty),
          evidence_hash: optionalString(raw.evidence_hash),
        }];
      })
    : [];

const parseCausalEdges = (value: unknown): CausalEdge[] =>
  Array.isArray(value)
    ? value.flatMap((raw) => {
        if (!isRecord(raw)) return [];
        return [{ source: stringValue(raw.source), target: stringValue(raw.target), type: causalEdgeType(raw.type), evidence_hash: optionalString(raw.evidence_hash) }];
      })
    : [];

const parseCausalChains = (value: unknown, baselineCandidateId: string): CausalChain[] =>
  Array.isArray(value)
    ? value.flatMap((raw) => {
        if (!isRecord(raw)) return [];
        const scoreComponents: Record<string, number> = {};
        for (const [key, score] of Object.entries(recordValue(raw.score_components))) {
          const parsed = finiteNumber(score);
          if (parsed !== undefined) scoreComponents[key] = parsed;
        }
        return [{
          discovery_id: stringValue(raw.discovery_id, "unassigned-discovery"),
          baseline_candidate_id: stringValue(raw.baseline_candidate_id, baselineCandidateId),
          candidate_id: stringValue(raw.candidate_id),
          qualified: raw.qualified === true || raw.qualifies === true,
          score: finiteNumber(raw.score),
          rule_hash: optionalString(raw.rule_hash),
          rule_config: recordValue(raw.rule_config),
          counterfactual_effect_id: optionalString(raw.counterfactual_effect_id),
          candidate_geometry_artifact_hash: optionalString(raw.candidate_geometry_artifact_hash),
          message: optionalString(raw.message),
          score_components: scoreComponents,
          nodes: parseCausalNodes(raw.nodes),
          edges: parseCausalEdges(raw.edges),
        }];
      })
    : [];

const parseEvidenceBindings = (raw: Record<string, unknown>, evidenceIndex: number, issues: string[]): EvidenceBinding[] => {
  const declared = Array.isArray(raw.bindings) ? raw.bindings : [];
  const source = declared.length > 0
    ? declared
    : optionalString(raw.candidate_id) && optionalString(raw.metric_key)
      ? [{ candidate_id: raw.candidate_id, kind: "metric", key: raw.metric_key, unit: raw.unit, status: raw.status }]
      : [];
  const bindings: EvidenceBinding[] = [];
  const identities = new Set<string>();
  source.forEach((value, bindingIndex) => {
    if (!isRecord(value)) {
      issues.push(`evidence[${evidenceIndex}].bindings[${bindingIndex}] must be an object`);
      return;
    }
    const candidateId = stringValue(value.candidate_id);
    const kind = stringValue(value.kind);
    const key = stringValue(value.key, stringValue(value.metric_key));
    const unit = stringValue(value.unit);
    if (!candidateId) issues.push(`evidence[${evidenceIndex}].bindings[${bindingIndex}].candidate_id is required`);
    if (!kind) issues.push(`evidence[${evidenceIndex}].bindings[${bindingIndex}].kind is required`);
    if (!key) issues.push(`evidence[${evidenceIndex}].bindings[${bindingIndex}].key is required`);
    if (!unit) issues.push(`evidence[${evidenceIndex}].bindings[${bindingIndex}].unit is required`);
    if (!validVerificationStatus(value.status)) issues.push(`evidence[${evidenceIndex}].bindings[${bindingIndex}].status is required`);
    if (!candidateId || !kind || !key || !unit || !validVerificationStatus(value.status)) return;
    const identity = `${candidateId}\0${kind}\0${key}\0${unit}`;
    if (identities.has(identity)) issues.push(`evidence[${evidenceIndex}] contains a duplicate binding for ${candidateId} ${kind} ${key}`);
    identities.add(identity);
    bindings.push({ candidate_id: candidateId, kind, key, unit, status: value.status });
  });
  return bindings;
};

const parseEvidence = (value: unknown, issues: string[]): EvidenceRecord[] =>
  Array.isArray(value)
    ? value.flatMap((raw, evidenceIndex) => {
        if (!isRecord(raw)) return [];
        const rawInputs = recordValue(raw.input_values ?? raw.inputs);
        const inputValues: Record<string, string | number> = {};
        for (const [key, input] of Object.entries(rawInputs)) {
          if (typeof input === "string" || finiteNumber(input) !== undefined) inputValues[key] = input as string | number;
          else if (input !== undefined) inputValues[key] = JSON.stringify(input);
        }
        const rawResiduals = recordValue(raw.residuals);
        const residuals: Record<string, string | number> = {};
        for (const [key, residual] of Object.entries(rawResiduals)) {
          if (typeof residual === "string" || finiteNumber(residual) !== undefined) residuals[key] = residual as string | number;
        }
        return [{
          evidence_id: stringValue(raw.evidence_id),
          claim_id: optionalString(raw.claim_id),
          calculation_kind: stringValue(raw.kind, "calculation_evidence"),
          bindings: parseEvidenceBindings(raw, evidenceIndex, issues),
          formula: stringValue(raw.formula, "Formula unavailable"),
          input_values: inputValues,
          source: stringValue(raw.source, "Source unavailable"),
          assumptions: stringArray(raw.assumptions),
          validity_domain: stringValue(raw.validity_domain, stringArray(raw.validity_domain).join("; ") || "Validity domain unavailable"),
          fidelity: stringValue(raw.fidelity, "unknown"),
          evaluator: stringValue(raw.evaluator, "Evaluator unavailable"),
          solver_version: stringValue(raw.solver_version, stringValue(raw.evaluator_version, "unknown")),
          residuals,
          uncertainty: optionalString(raw.uncertainty),
          artifact_hash: stringValue(raw.artifact_hash, "Artifact hash unavailable"),
        }];
      })
    : [];

const parseClaims = (value: unknown): ClaimRecord[] =>
  Array.isArray(value)
    ? value.flatMap((raw) => {
        if (!isRecord(raw)) return [];
        const absoluteQuantity = recordValue(raw.absolute_value);
        const relativeQuantity = recordValue(raw.relative_value);
        const absoluteValue = finiteNumber(raw.absolute_value) ?? finiteNumber(absoluteQuantity.value);
        if (absoluteValue === undefined) return [];
        return [{
          claim_id: stringValue(raw.claim_id),
          statement: stringValue(raw.statement),
          baseline_candidate: stringValue(raw.baseline_candidate),
          comparison_candidate: stringValue(raw.comparison_candidate),
          metric: stringValue(raw.metric),
          absolute_value: absoluteValue,
          relative_value: finiteNumber(raw.relative_value) ?? finiteNumber(relativeQuantity.value),
          unit: stringValue(raw.unit, stringValue(absoluteQuantity.unit)),
          uncertainty: parseUncertainty(raw.uncertainty),
          model_scope: stringValue(raw.model_scope, "Model scope unavailable"),
          fidelity: stringValue(raw.fidelity, "unknown"),
          evaluator: stringValue(raw.evaluator, "Evaluator unavailable"),
          source_inputs: stringArray(raw.source_inputs),
          artifacts: stringArray(raw.artifacts),
          verification_status: verificationStatus(raw.verification_status),
          limitations: stringArray(raw.limitations),
          report_locations: stringArray(raw.report_locations ?? raw.report_ui_locations),
          ui_locations: stringArray(raw.ui_locations ?? raw.report_ui_locations),
        }];
      })
    : [];

const parseVerificationReports = (value: unknown, issues: string[]): VerificationArtifactRecord[] =>
  Array.isArray(value)
    ? value.flatMap((raw, index) => {
        if (!isRecord(raw)) {
          issues.push(`verification_reports[${index}] must be an object`);
          return [];
        }
        const candidateId = stringValue(raw.candidate_id);
        const artifactHash = stringValue(raw.artifact_hash);
        const artifactPath = stringValue(raw.path);
        if (!candidateId) issues.push(`verification_reports[${index}].candidate_id is required`);
        if (!validVerificationStatus(raw.status)) issues.push(`verification_reports[${index}].status is required`);
        if (!artifactHash) issues.push(`verification_reports[${index}].artifact_hash is required`);
        if (!artifactPath) issues.push(`verification_reports[${index}].path is required`);
        return candidateId && validVerificationStatus(raw.status) && artifactHash && artifactPath
          ? [{ candidate_id: candidateId, status: raw.status, artifact_hash: artifactHash, path: artifactPath, details: { ...raw } }]
          : [];
      })
    : [];

export function normalizeBundle(input: unknown): PortableRunBundle {
  const issues: string[] = [];
  const root = recordValue(input);
  const nested = isRecord(root.bundle) ? root.bundle : root;
  const portableSectionHashes = recordValue(nested.portable_section_hashes);
  if (stableStoredJson(Object.keys(portableSectionHashes).sort()) !== stableStoredJson([...portableHashedSections].sort())) {
    issues.push("portable_section_hashes must contain the exact required section set");
  }
  // Python's canonical identity preserves int versus integral-float types, while
  // JSON.parse intentionally collapses both to a JavaScript number. The API store
  // verifies these digests before serving a run; an uploaded projection can only
  // validate their declared shape and remains explicitly integrity-unverified.
  for (const section of portableHashedSections) {
    const sectionHash = portableSectionHashes[section];
    if (typeof sectionHash !== "string" || !/^portable-section:[0-9a-f]{64}$/.test(sectionHash)) {
      issues.push(`portable_section_hashes.${section} must be a canonical SHA-256 identity`);
    }
  }
  const manifest = parseManifest(nested.manifest ?? nested.run_manifest, nested, issues);
  if (manifest.state !== "completed") issues.push("manifest.state must be completed for an investor projection");
  if (!manifest.completed_at) issues.push("manifest.completed_at is required for a completed investor projection");
  const source = parseSource(nested.source ?? nested.source_manifest, issues);
  if (!manifest.source_hash) issues.push("manifest.source_hash is required");
  else if (manifest.source_hash !== source.source_hash) issues.push("manifest.source_hash must match source.source_hash");
  const events = parseEvents(nested.events, issues);
  const rawCandidates = Array.isArray(nested.candidates) ? nested.candidates : [];
  if (rawCandidates.length === 0) issues.push("candidates must contain at least the source baseline");
  const candidates = rawCandidates
    .map((candidate, index) => parseCandidate(candidate, index, issues, manifest.run_id))
    .filter((candidate): candidate is Candidate => candidate !== null);
  const candidateIds = new Set<string>();
  for (const candidate of candidates) {
    if (candidateIds.has(candidate.candidate_id)) issues.push(`duplicate candidate_id ${candidate.candidate_id}`);
    candidateIds.add(candidate.candidate_id);
  }
  for (const event of events) {
    if (event.candidate_id && !candidateIds.has(event.candidate_id)) {
      issues.push(`event ${event.event_id} candidate ${event.candidate_id} does not resolve`);
    }
  }
  const unitsByMetric = new Map<string, Set<string>>();
  for (const candidate of candidates) {
    for (const [metricKey, metric] of Object.entries(candidate.metrics)) {
      const units = unitsByMetric.get(metricKey) ?? new Set<string>();
      units.add(metric.unit);
      unitsByMetric.set(metricKey, units);
    }
  }
  for (const [metricKey, units] of unitsByMetric) {
    if (units.size > 1) issues.push(`metric ${metricKey} uses inconsistent units across candidates`);
  }
  if (!Array.isArray(nested.pareto_candidate_ids)) issues.push("pareto_candidate_ids must be an array");
  const paretoCandidateIds = stringArray(nested.pareto_candidate_ids);
  if (Array.isArray(nested.pareto_candidate_ids) && paretoCandidateIds.length !== nested.pareto_candidate_ids.length) {
    issues.push("pareto_candidate_ids must contain only strings");
  }
  const uniqueParetoCandidateIds = new Set(paretoCandidateIds);
  if (uniqueParetoCandidateIds.size !== paretoCandidateIds.length) issues.push("pareto_candidate_ids must be unique");
  for (const candidateId of paretoCandidateIds) {
    if (!candidateIds.has(candidateId)) issues.push(`pareto candidate ${candidateId} does not resolve`);
  }
  for (const candidate of candidates) {
    if (candidate.pareto_member !== uniqueParetoCandidateIds.has(candidate.candidate_id)) {
      issues.push(`candidate ${candidate.candidate_id}.pareto_member contradicts pareto_candidate_ids`);
    }
  }
  const baselineCandidateId = stringValue(nested.baseline_candidate_id);
  if (!baselineCandidateId) issues.push("baseline_candidate_id is required");
  if (baselineCandidateId && !candidates.some((candidate) => candidate.candidate_id === baselineCandidateId)) {
    issues.push("baseline_candidate_id does not resolve to a candidate");
  }
  const selectedCandidateId = optionalString(nested.selected_candidate_id);
  if (selectedCandidateId && !candidates.some((candidate) => candidate.candidate_id === selectedCandidateId)) {
    issues.push("selected_candidate_id does not resolve to a candidate");
  }
  if (selectedCandidateId) {
    const selectedParetoCandidate = candidates.find((candidate) => candidate.candidate_id === selectedCandidateId);
    if (!uniqueParetoCandidateIds.has(selectedCandidateId)) issues.push("selected_candidate_id must belong to pareto_candidate_ids");
    if (selectedParetoCandidate && selectedParetoCandidate.pareto_member !== true) issues.push("selected candidate must have pareto_member true");
  }
  const rawEvidence = Array.isArray(nested.evidence) ? nested.evidence : [];
  const rawEvidenceById = new Map<string, Record<string, unknown>>();
  rawEvidence.forEach((raw, index) => {
    if (!isRecord(raw)) {
      issues.push(`evidence[${index}] must be an object`);
      return;
    }
    const evidenceId = stringValue(raw.evidence_id);
    if (!evidenceId) issues.push(`evidence[${index}].evidence_id is required`);
    else if (rawEvidenceById.has(evidenceId)) issues.push(`duplicate evidence_id ${evidenceId}`);
    else rawEvidenceById.set(evidenceId, raw);
    if (!optionalString(raw.artifact_hash)) issues.push(`evidence[${index}].artifact_hash is required`);
    if (!optionalString(raw.formula)) issues.push(`evidence[${index}].formula is required`);
    if (!optionalString(raw.fidelity)) issues.push(`evidence[${index}].fidelity is required`);
    if (!optionalString(raw.evaluator)) issues.push(`evidence[${index}].evaluator is required`);
    if (!optionalString(raw.solver_version ?? raw.evaluator_version)) issues.push(`evidence[${index}].evaluator version is required`);
    if (!isRecord(raw.input_values ?? raw.inputs)) issues.push(`evidence[${index}].inputs must be an object`);
    if (!optionalString(raw.validity_domain) && stringArray(raw.validity_domain).length === 0) issues.push(`evidence[${index}].validity_domain is required`);
  });
  const evidence = parseEvidence(rawEvidence, issues);
  const evidenceById = new Map(evidence.map((record) => [record.evidence_id, record]));
  const evidenceIds = new Set(evidence.map((record) => record.evidence_id));
  for (const record of evidence) {
    if (record.bindings.length === 0) issues.push(`evidence ${record.evidence_id} has no explicit ownership bindings`);
    for (const binding of record.bindings) {
      if (!candidateIds.has(binding.candidate_id)) {
        issues.push(`evidence ${record.evidence_id} binding candidate ${binding.candidate_id} does not resolve`);
      }
    }
  }
  for (const candidate of candidates) {
    for (const [metricKey, metric] of Object.entries(candidate.metrics)) {
      if (!evidenceIds.has(metric.evidence_id)) {
        issues.push(`candidate ${candidate.candidate_id} metric ${metricKey} references missing evidence ${metric.evidence_id}`);
      }
      const record = evidenceById.get(metric.evidence_id);
      if (record && !record.bindings.some((binding) =>
        binding.candidate_id === candidate.candidate_id
        && binding.kind === "metric"
        && binding.key === metricKey
        && binding.unit === metric.unit
      )) {
        issues.push(`candidate ${candidate.candidate_id} metric ${metricKey} has no exact explicit evidence binding`);
      }
    }
    for (const constraint of candidate.constraints) {
      const record = evidenceById.get(constraint.evidence_id);
      if (!record) {
        issues.push(`candidate ${candidate.candidate_id} constraint ${constraint.key} references missing evidence ${constraint.evidence_id}`);
        continue;
      }
      const unit = constraint.margin?.unit ?? "not_applicable";
      if (!record.bindings.some((binding) =>
        binding.candidate_id === candidate.candidate_id
        && binding.kind === "constraint"
        && binding.key === constraint.key
        && binding.unit === unit
        && binding.status === constraint.status
      )) issues.push(`candidate ${candidate.candidate_id} constraint ${constraint.key} has no exact explicit evidence binding`);
    }
  }
  const verificationReports = parseVerificationReports(nested.verification_reports, issues);
  const verificationReportsByCandidate = new Map<string, VerificationArtifactRecord[]>();
  for (const report of verificationReports) {
    const candidate = candidates.find((item) => item.candidate_id === report.candidate_id);
    if (!candidate) issues.push(`verification report candidate ${report.candidate_id} does not resolve`);
    const reports = verificationReportsByCandidate.get(report.candidate_id) ?? [];
    reports.push(report);
    verificationReportsByCandidate.set(report.candidate_id, reports);
    if (candidate?.verification_artifact_hash && candidate.verification_artifact_hash !== report.artifact_hash) {
      issues.push(`verification report hash for ${report.candidate_id} contradicts the candidate projection`);
    }
  }
  for (const candidate of candidates) {
    const reports = verificationReportsByCandidate.get(candidate.candidate_id) ?? [];
    if (candidate.verification_status === "pass" || candidate.verification_status === "fail") {
      if (!candidate.verification_artifact_hash) {
        issues.push(`candidate ${candidate.candidate_id} with ${candidate.verification_status} verification must have a verification_artifact_hash`);
      }
      if (reports.length !== 1) {
        issues.push(`candidate ${candidate.candidate_id} with ${candidate.verification_status} verification must resolve to exactly one verification report`);
      } else {
        if (reports[0].status !== candidate.verification_status) issues.push(`verification report status for ${candidate.candidate_id} contradicts the candidate projection`);
        if (candidate.verification_artifact_hash && reports[0].artifact_hash !== candidate.verification_artifact_hash) issues.push(`verification report hash for ${candidate.candidate_id} contradicts the candidate projection`);
      }
    }
    if (candidate.status === "verified_finalist" && candidate.verification_status !== "pass") {
      issues.push(`candidate ${candidate.candidate_id} status verified_finalist requires pass verification`);
    }
    if (candidate.verification_artifact_hash && !reports.some((report) => report.artifact_hash === candidate.verification_artifact_hash)) {
      issues.push(`candidate ${candidate.candidate_id} verification artifact does not resolve to a stored report`);
    }
  }
  if (selectedCandidateId) {
    const selected = candidates.find((candidate) => candidate.candidate_id === selectedCandidateId);
    if (selectedCandidateId === baselineCandidateId) issues.push("selected_candidate_id must differ from baseline_candidate_id");
    if (selected && selected.status !== "verified_finalist") issues.push("selected_candidate_id must resolve to a verified_finalist candidate");
    if (selected && selected.verification_status !== "pass") issues.push("selected finalist must have pass verification");
    if (selected && (!selected.verification_artifact_hash || (verificationReportsByCandidate.get(selected.candidate_id) ?? []).length !== 1)) {
      issues.push("selected finalist must resolve to exactly one matching verification report");
    }
  } else {
    const eligibleFinalists = candidates.filter((candidate) =>
      candidate.candidate_id !== baselineCandidateId
      && candidate.status === "verified_finalist"
      && candidate.verification_status === "pass"
      && Boolean(candidate.verification_artifact_hash)
      && (verificationReportsByCandidate.get(candidate.candidate_id) ?? []).length === 1
    );
    if (eligibleFinalists.length > 0) issues.push("selected_candidate_id is required when an eligible verified finalist exists");
  }
  const rawCandidateById = new Map<string, Record<string, unknown>>();
  for (const rawCandidate of rawCandidates) {
    if (isRecord(rawCandidate) && optionalString(rawCandidate.candidate_id)) rawCandidateById.set(rawCandidate.candidate_id as string, rawCandidate);
  }
  const rawClaims = Array.isArray(nested.claims) ? nested.claims : [];
  const claims = parseClaims(rawClaims);
  const claimIds = new Set<string>();
  const knownClaimArtifacts = new Set<string>([
    ...rawEvidenceById.keys(),
    ...rawEvidence.flatMap((raw) => isRecord(raw) && optionalString(raw.artifact_hash) ? [raw.artifact_hash as string] : []),
    ...candidates.flatMap((candidate) => candidate.verification_artifact_hash ? [candidate.verification_artifact_hash] : []),
    ...verificationReports.map((report) => report.artifact_hash),
  ]);
  rawClaims.forEach((raw, index) => {
    if (!isRecord(raw)) {
      issues.push(`claims[${index}] must be an object`);
      return;
    }
    const claimId = stringValue(raw.claim_id);
    if (!claimId) issues.push(`claims[${index}].claim_id is required`);
    else if (claimIds.has(claimId)) issues.push(`duplicate claim_id ${claimId}`);
    else claimIds.add(claimId);
    if (!optionalString(raw.statement)) issues.push(`claims[${index}].statement is required`);
    const baselineClaimId = stringValue(raw.baseline_candidate);
    const comparisonClaimId = stringValue(raw.comparison_candidate);
    const baselineClaim = candidates.find((candidate) => candidate.candidate_id === baselineClaimId);
    const comparisonClaim = candidates.find((candidate) => candidate.candidate_id === comparisonClaimId);
    const claimArtifacts = stringArray(raw.artifacts);
    const claimSourceInputs = stringArray(raw.source_inputs);
    if (!baselineClaim) issues.push(`claims[${index}].baseline_candidate does not resolve`);
    if (!comparisonClaim) issues.push(`claims[${index}].comparison_candidate does not resolve`);
    const metricKey = stringValue(raw.metric);
    if (!metricKey) issues.push(`claims[${index}].metric is required`);
    if (baselineClaim && metricKey && !baselineClaim.metrics[metricKey]) issues.push(`claims[${index}] metric ${metricKey} is absent from the baseline candidate`);
    if (comparisonClaim && metricKey && !comparisonClaim.metrics[metricKey]) issues.push(`claims[${index}] metric ${metricKey} is absent from the comparison candidate`);
    if (raw.verification_status !== "pass") issues.push(`claims[${index}].verification_status must be pass`);
    if (baselineClaim && baselineClaim.verification_status !== "pass") issues.push(`claims[${index}] baseline candidate must have pass verification`);
    if (comparisonClaim && comparisonClaim.verification_status !== "pass") issues.push(`claims[${index}] comparison candidate must have pass verification`);
    for (const [role, candidate] of [["baseline", baselineClaim], ["comparison", comparisonClaim]] as const) {
      if (!candidate) continue;
      if (!candidate.verification_artifact_hash) issues.push(`claims[${index}] ${role} candidate verification artifact hash is required`);
      else if (!claimArtifacts.includes(candidate.verification_artifact_hash)) issues.push(`claims[${index}] artifacts must include the ${role} candidate verification artifact hash`);
      const metricEvidenceId = candidate.metrics[metricKey]?.evidence_id;
      if (metricEvidenceId && !claimArtifacts.includes(metricEvidenceId)) issues.push(`claims[${index}] artifacts must include the ${role} metric evidence_id`);
      if (!candidate.design_hash) issues.push(`claims[${index}] ${role} candidate design_hash is required`);
      else if (!claimSourceInputs.includes(candidate.design_hash)) issues.push(`claims[${index}] source_inputs must include the ${role} candidate design_hash`);
    }
    if (!claimSourceInputs.includes(source.source_hash)) issues.push(`claims[${index}] source_inputs must include source.source_hash`);
    const absoluteQuantity = recordValue(raw.absolute_value);
    const absoluteNumber = finiteNumber(raw.absolute_value) ?? finiteNumber(absoluteQuantity.value);
    if (absoluteNumber === undefined) issues.push(`claims[${index}].absolute_value must be finite`);
    const unit = stringValue(raw.unit, stringValue(absoluteQuantity.unit));
    if (!unit) issues.push(`claims[${index}].unit is required`);
    const metricUnits = [baselineClaim?.metrics[metricKey]?.unit, comparisonClaim?.metrics[metricKey]?.unit].filter(Boolean);
    if (unit && metricUnits.some((metricUnit) => metricUnit !== unit)) issues.push(`claims[${index}] unit ${unit} does not match metric ${metricKey}`);
    const baselineMetric = baselineClaim?.metrics[metricKey];
    const comparisonMetric = comparisonClaim?.metrics[metricKey];
    const rawBaselineMetric = recordValue(recordValue(rawCandidateById.get(baselineClaimId)?.metrics)[metricKey]);
    const rawComparisonMetric = recordValue(recordValue(rawCandidateById.get(comparisonClaimId)?.metrics)[metricKey]);
    if (baselineMetric && comparisonMetric) {
      if (baselineMetric.model_scope !== comparisonMetric.model_scope) issues.push(`claims[${index}] baseline and comparison metric model_scope values are incompatible`);
      if (raw.model_scope !== comparisonMetric.model_scope) issues.push(`claims[${index}].model_scope must equal the comparison metric model_scope`);
      if (raw.fidelity !== comparisonMetric.fidelity) issues.push(`claims[${index}].fidelity must equal the comparison metric fidelity`);
      if (stableStoredJson(raw.uncertainty ?? null) !== stableStoredJson(rawComparisonMetric.uncertainty ?? null)) issues.push(`claims[${index}].uncertainty must equal the comparison metric uncertainty`);
      const baselineUncertainty = uncertaintyShape(rawBaselineMetric.uncertainty);
      const comparisonUncertainty = uncertaintyShape(rawComparisonMetric.uncertainty);
      if (
        baselineUncertainty.kind !== "absent" && comparisonUncertainty.kind !== "absent"
        && (baselineUncertainty.kind !== comparisonUncertainty.kind || stableStoredJson(baselineUncertainty.units) !== stableStoredJson(comparisonUncertainty.units))
      ) issues.push(`claims[${index}] baseline and comparison metric uncertainty values are incompatible`);
      const comparisonEvidence = evidenceById.get(comparisonMetric.evidence_id);
      if (!comparisonEvidence || raw.evaluator !== comparisonEvidence.evaluator) issues.push(`claims[${index}].evaluator must equal the comparison metric bound evidence evaluator`);
    }
    if (absoluteNumber !== undefined && baselineMetric && comparisonMetric && baselineMetric.unit === comparisonMetric.unit && unit === baselineMetric.unit) {
      const expectedAbsolute = comparisonMetric.value - baselineMetric.value;
      if (!presentationEqual(absoluteNumber, expectedAbsolute)) issues.push(`claims[${index}].absolute_value does not equal comparison metric minus baseline metric`);
      const relativeQuantity = recordValue(raw.relative_value);
      const relativeNumber = finiteNumber(raw.relative_value) ?? finiteNumber(relativeQuantity.value);
      if (isRecord(raw.relative_value) && stringValue(relativeQuantity.unit) !== "1") issues.push(`claims[${index}].relative_value unit must be 1`);
      if (baselineMetric.value === 0) {
        if (relativeNumber !== undefined) issues.push(`claims[${index}].relative_value must be absent when the baseline metric is zero`);
      } else {
        const expectedRelative = expectedAbsolute / baselineMetric.value;
        if (relativeNumber === undefined) issues.push(`claims[${index}].relative_value is required for a nonzero baseline metric`);
        else if (!presentationEqual(relativeNumber, expectedRelative)) issues.push(`claims[${index}].relative_value does not equal absolute delta divided by baseline metric`);
      }
    }
    for (const field of ["model_scope", "fidelity", "evaluator", "verification_status"] as const) {
      if (!optionalString(raw[field])) issues.push(`claims[${index}].${field} is required`);
    }
    const locations = stringArray(raw.report_locations ?? raw.ui_locations ?? raw.report_ui_locations);
    if (claimSourceInputs.length === 0) issues.push(`claims[${index}].source_inputs is required`);
    if (claimArtifacts.length === 0) issues.push(`claims[${index}].artifacts is required`);
    for (const artifact of claimArtifacts) {
      if (!knownClaimArtifacts.has(artifact)) issues.push(`claims[${index}] artifact ${artifact} does not resolve to a stored artifact`);
    }
    if (stringArray(raw.limitations).length === 0) issues.push(`claims[${index}].limitations is required`);
    if (locations.length === 0) issues.push(`claims[${index}].report/UI locations are required`);
  });
  if (claims.length !== rawClaims.length) issues.push("one or more claim records could not be normalized");
  const failures = parseFailures(nested.failures, issues);
  const transformationsFor = (candidateId: string): Map<string, Record<string, unknown>> => {
    const result = new Map<string, Record<string, unknown>>();
    const raw = rawCandidateById.get(candidateId);
    for (const transformation of Array.isArray(raw?.transformations) ? raw.transformations : []) {
      if (isRecord(transformation) && optionalString(transformation.transformation_id)) result.set(transformation.transformation_id as string, transformation);
    }
    return result;
  };
  const failureCandidateIds = new Set<string>();
  for (const [failureIndex, failure] of failures.entries()) {
    const failedCandidate = candidates.find((candidate) => candidate.candidate_id === failure.candidate_id);
    if (!failedCandidate) {
      issues.push(`failures[${failureIndex}] candidate ${failure.candidate_id} does not resolve`);
      continue;
    }
    if (failureCandidateIds.has(failure.candidate_id)) issues.push(`duplicate failure candidate_id ${failure.candidate_id}`);
    failureCandidateIds.add(failure.candidate_id);
    if (failedCandidate.engineering_feasible) issues.push(`failures[${failureIndex}] candidate must be engineering infeasible`);
    if (failure.status !== failedCandidate.status) issues.push(`failures[${failureIndex}].status contradicts the candidate row`);
    if (failure.parent_id && !candidateIds.has(failure.parent_id)) issues.push(`failures[${failureIndex}].parent_id does not resolve`);
    if (failure.parent_id !== failedCandidate.parent_id) issues.push(`failures[${failureIndex}].parent_id contradicts the candidate row`);
    if (stableStoredJson(failure.reasons) !== stableStoredJson(failedCandidate.failure_reasons)) issues.push(`failures[${failureIndex}].reasons must exactly match candidate failure_reasons`);
    const expectedViolations = failedCandidate.constraints.filter((constraint) => constraint.critical && constraint.status === "fail");
    const violationIdentities = failure.violations.map((violation) => stableStoredJson({
      key: violation.key,
      status: violation.status,
      margin: violation.margin ?? null,
      message: violation.message,
      evaluator: violation.evaluator,
      evidence_id: violation.evidence_id,
    })).sort();
    const constraintIdentities = expectedViolations.map((constraint) => stableStoredJson({
      key: constraint.key,
      status: constraint.status,
      margin: constraint.margin ?? null,
      message: constraint.message,
      evaluator: constraint.evaluator,
      evidence_id: constraint.evidence_id,
    })).sort();
    if (stableStoredJson(violationIdentities) !== stableStoredJson(constraintIdentities)) issues.push(`failures[${failureIndex}].violations must exactly match the failed candidate critical fail constraints`);
    const failedTransformations = transformationsFor(failure.candidate_id);
    for (const transformationId of failure.transformation_ids) {
      if (!failedTransformations.has(transformationId)) issues.push(`failures[${failureIndex}] transformation ${transformationId} does not resolve on the failed candidate`);
    }
    for (const evidenceId of failure.evidence_ids) {
      const record = evidenceById.get(evidenceId);
      if (!record) issues.push(`failures[${failureIndex}] evidence ${evidenceId} does not resolve`);
      else if (!record.bindings.some((binding) => binding.candidate_id === failure.candidate_id)) issues.push(`failures[${failureIndex}] evidence ${evidenceId} is not bound to the failed candidate`);
    }
    for (const [violationIndex, violation] of failure.violations.entries()) {
      const record = violation.evidence_id ? evidenceById.get(violation.evidence_id) : undefined;
      if (!record) issues.push(`failures[${failureIndex}].violations[${violationIndex}] evidence does not resolve`);
      else if (!record.bindings.some((binding) => binding.candidate_id === failure.candidate_id)) issues.push(`failures[${failureIndex}].violations[${violationIndex}] evidence is not bound to the failed candidate`);
    }
    for (const [repairIndex, attempt] of failure.repair_attempts.entries()) {
      if (attempt.failed_parent_id !== failure.candidate_id) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}].failed_parent_id contradicts the failure candidate`);
      const child = candidates.find((candidate) => candidate.candidate_id === attempt.repaired_child_id);
      if (!child) {
        issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] child ${attempt.repaired_child_id} does not resolve`);
        continue;
      }
      const childTransformation = transformationsFor(child.candidate_id).get(attempt.repair_transformation_id);
      const duplicateEvent = events.find((event) => event.type === "candidate_duplicate" && event.candidate_id === child.candidate_id && event.payload.repair_of === failure.candidate_id && event.payload.repair_transformation_id === attempt.repair_transformation_id);
      if (!childTransformation && !duplicateEvent) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] transformation does not resolve`);
      if (childTransformation) {
        if (childTransformation.repair_of !== failure.candidate_id) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] transformation repair_of contradicts the failed parent`);
        if (childTransformation.name !== attempt.repair_operator) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] repair operator contradicts the transformation`);
      }
      if (attempt.outcome !== "duplicate_existing_candidate" && child.parent_id !== failure.candidate_id) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] child parent_id contradicts the failed parent`);
      if (attempt.outcome === "engineering_feasible_child" && (!child.engineering_feasible || attempt.remaining_failure_reasons.length > 0)) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] engineering-feasible outcome contradicts child state`);
      if (attempt.outcome === "infeasible_child" && child.engineering_feasible) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] infeasible outcome contradicts child state`);
      for (const [metricKey, delta] of Object.entries(attempt.metric_deltas)) {
        const before = failedCandidate.metrics[metricKey];
        const after = child.metrics[metricKey];
        if (!before || !after) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] metric delta ${metricKey} does not resolve on both candidates`);
        else if (before.unit !== after.unit || delta.unit !== before.unit) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] metric delta ${metricKey} unit is inconsistent`);
        else if (!presentationEqual(delta.value, after.value - before.value)) issues.push(`failures[${failureIndex}].repair_attempts[${repairIndex}] metric delta ${metricKey} contradicts stored candidate values`);
      }
    }
  }
  for (const candidate of candidates) {
    if (candidate.failure_reasons.length > 0 && !failureCandidateIds.has(candidate.candidate_id)) {
      issues.push(`candidate ${candidate.candidate_id} has failure_reasons but no canonical failure record`);
    }
  }
  const actualCounts = manifest.actual_counts ?? {};
  const reconcileCount = (key: string, expected: number, required = true): void => {
    if (!Object.prototype.hasOwnProperty.call(actualCounts, key)) {
      if (required) issues.push(`manifest.actual_counts.${key} is required`);
    } else if (actualCounts[key] !== expected) {
      issues.push(`manifest.actual_counts.${key} does not match stored bundle rows (${actualCounts[key]} != ${expected})`);
    }
  };
  const engineeringFeasible = candidates.filter((candidate) => candidate.engineering_feasible).length;
  const engineeringInfeasible = candidates.length - engineeringFeasible;
  reconcileCount("feasible_candidates", engineeringFeasible);
  reconcileCount("engineering_feasible_candidates", engineeringFeasible);
  reconcileCount("infeasible_candidates", engineeringInfeasible);
  reconcileCount("engineering_infeasible_candidates", engineeringInfeasible);
  reconcileCount("explicit_proposals", events.filter((event) => event.type === "candidate_proposed").length);
  reconcileCount("fidelity_1_evaluations", events.filter((event) => event.type === "fidelity_evaluation_completed").length);
  reconcileCount("verification_attempts", verificationReports.length);
  reconcileCount("release_pass_candidates", verificationReports.filter((report) => report.status === "pass").length);
  reconcileCount("release_fail_candidates", verificationReports.filter((report) => report.status === "fail").length);
  reconcileCount("release_unknown_candidates", verificationReports.filter((report) => report.status === "unknown").length);
  reconcileCount("release_not_modeled_candidates", verificationReports.filter((report) => report.status === "not_modeled").length);
  const reportedCandidateIds = new Set(verificationReports.filter((report) => candidateIds.has(report.candidate_id)).map((report) => report.candidate_id));
  reconcileCount("release_not_evaluated_candidates", candidates.length - reportedCandidateIds.size);
  reconcileCount("verified_finalists", candidates.filter((candidate) => candidate.candidate_id !== baselineCandidateId && candidate.verification_status === "pass").length);
  reconcileCount("pareto_candidates", uniqueParetoCandidateIds.size);
  const repairedCandidates = rawCandidates.filter((raw) => isRecord(raw) && Array.isArray(raw.transformations) && raw.transformations.some((item) => isRecord(item) && optionalString(item.repair_of))).length;
  reconcileCount("repaired_candidates", repairedCandidates);
  const repairAttempts = failures.flatMap((failure) => failure.repair_attempts);
  reconcileCount("repair_attempts", repairAttempts.length, false);
  reconcileCount("repair_successes", repairAttempts.filter((attempt) => attempt.outcome === "engineering_feasible_child").length, false);
  reconcileCount("isolated_duplicate_recomputation_calls", verificationReports.length, false);
  const counterfactualEffects = parseCounterfactualEffects(nested.counterfactual_effects, issues);
  const counterfactualById = new Map(counterfactualEffects.map((effect) => [effect.effect_id, effect]));
  for (const effect of counterfactualEffects) {
    if (!candidateIds.has(effect.compared_candidate_id)) issues.push(`counterfactual effect ${effect.effect_id} compared candidate ${effect.compared_candidate_id} does not resolve`);
    if (effect.effect_id !== effect.evidence_hash) issues.push(`counterfactual effect ${effect.effect_id}.evidence_hash must equal effect_id`);
  }
  // As with section hashes, the Python causal digest is type-preserving across
  // integers and integral floats. The browser validates its identity shape and
  // the complete causal graph contract, while API-backed runs were hash-checked
  // by the store before delivery.
  if (typeof nested.causal_payload_hash !== "string" || !/^causal-payload:[0-9a-f]{64}$/.test(nested.causal_payload_hash)) {
    issues.push("causal_payload_hash must be a canonical SHA-256 identity");
  }
  const causalChains = parseCausalChains(nested.causal_chains, baselineCandidateId);
  const discoveryIds = new Set<string>();
  const expectedHeroRuleHash = Object.keys(manifest.hero_selection_rule).length > 0
    ? canonicalProjectionHash(manifest.hero_selection_rule, "hero-rule")
    : undefined;
  for (const chain of causalChains) {
    if (discoveryIds.has(chain.discovery_id)) issues.push(`duplicate causal discovery_id ${chain.discovery_id}`);
    discoveryIds.add(chain.discovery_id);
    if (!candidateIds.has(chain.baseline_candidate_id)) issues.push(`causal chain ${chain.discovery_id} baseline candidate does not resolve`);
    if (!candidateIds.has(chain.candidate_id)) issues.push(`causal chain ${chain.discovery_id} candidate does not resolve`);
    if (chain.score === undefined) issues.push(`causal chain ${chain.discovery_id}.score must be finite`);
    if (!chain.rule_hash) issues.push(`causal chain ${chain.discovery_id}.rule_hash is required`);
    if (Object.keys(chain.rule_config).length === 0) issues.push(`causal chain ${chain.discovery_id}.rule_config is required`);
    if (expectedHeroRuleHash) {
      if (stableStoredJson(chain.rule_config) !== stableStoredJson(manifest.hero_selection_rule)) issues.push(`causal chain ${chain.discovery_id}.rule_config contradicts manifest.hero_selection_rule`);
      if (chain.rule_hash !== expectedHeroRuleHash) issues.push(`causal chain ${chain.discovery_id}.rule_hash contradicts manifest.hero_selection_rule`);
      const expectedDiscoveryId = canonicalProjectionHash({ candidate: chain.candidate_id, rule: expectedHeroRuleHash }, "discovery");
      if (chain.discovery_id !== expectedDiscoveryId) issues.push(`causal chain ${chain.discovery_id}.discovery_id contradicts candidate and rule`);
    }
    const nodeIds = new Set<string>();
    for (const node of chain.nodes) {
      if (nodeIds.has(node.id)) issues.push(`causal chain ${chain.discovery_id} contains duplicate node ${node.id}`);
      nodeIds.add(node.id);
    }
    for (const edge of chain.edges) {
      if (!nodeIds.has(edge.source) || !nodeIds.has(edge.target)) issues.push(`causal chain ${chain.discovery_id} edge ${edge.source} -> ${edge.target} does not resolve to stored nodes`);
    }
    if (chain.counterfactual_effect_id) {
      const effect = counterfactualById.get(chain.counterfactual_effect_id);
      if (!effect) issues.push(`causal chain ${chain.discovery_id} counterfactual effect ${chain.counterfactual_effect_id} does not resolve`);
      else {
        if (effect.compared_candidate_id !== chain.candidate_id) issues.push(`causal chain ${chain.discovery_id} candidate contradicts counterfactual effect ${effect.effect_id}`);
        for (const hash of [...chain.nodes.map((node) => node.evidence_hash), ...chain.edges.map((edge) => edge.evidence_hash)].filter((value): value is string => Boolean(value))) {
          if (hash !== effect.evidence_hash) issues.push(`causal chain ${chain.discovery_id} evidence hash contradicts counterfactual effect ${effect.effect_id}`);
        }
      }
    } else if (chain.qualified) issues.push(`causal chain ${chain.discovery_id} qualifying discovery requires a counterfactual effect`);
    if (chain.qualified) {
      const candidate = candidates.find((item) => item.candidate_id === chain.candidate_id);
      const declaredGeometryHash = candidate?.geometry?.browser_asset?.sha256;
      if (chain.candidate_id !== selectedCandidateId) issues.push(`causal chain ${chain.discovery_id} qualifying candidate must be selected`);
      if (candidate?.verification_status !== "pass") issues.push(`causal chain ${chain.discovery_id} qualifying candidate must be pass verified`);
      if (!chain.candidate_geometry_artifact_hash || chain.candidate_geometry_artifact_hash !== declaredGeometryHash) issues.push(`causal chain ${chain.discovery_id} qualifying discovery requires a resolving candidate geometry artifact hash`);
    } else if (
      chain.score !== 0
      || chain.counterfactual_effect_id !== undefined
      || chain.candidate_geometry_artifact_hash !== undefined
      || chain.nodes.length > 0
      || chain.edges.length > 0
      || Object.keys(chain.score_components).length > 0
    ) issues.push(`causal chain ${chain.discovery_id} unqualified result must not expose hero evidence`);
  }
  if (issues.length > 0) throw new BundleValidationError(issues);
  const rawSource = recordValue(nested.source ?? nested.source_manifest);
  const rawManifest = recordValue(nested.manifest ?? nested.run_manifest);
  const artifactRecords = [nested.artifacts, rawSource.artifacts, rawSource.derived_artifacts, rawManifest.artifacts]
    .flatMap((value) => Array.isArray(value) ? value : [])
    .filter(isRecord);
  const semanticArtifact = artifactRecords.find((artifact) => {
    const role = stringValue(artifact.role).toLowerCase();
    const filename = stringValue(artifact.filename ?? artifact.path ?? artifact.artifact_path).toLowerCase();
    return role.includes("semantic") && (filename.endsWith(".json") || role.includes("sidecar"));
  });
  const geometryArtifact = artifactRecords.find((artifact) => {
    const role = stringValue(artifact.role).toLowerCase();
    const filename = stringValue(artifact.filename ?? artifact.path ?? artifact.artifact_path).toLowerCase();
    return filename.endsWith(".glb") && (role.includes("baseline") || role.includes("geometry"));
  });
  const explicitBaselineGeometry = nested.baseline_geometry
    ?? nested.baseline_geometry_artifact
    ?? rawSource.baseline_geometry
    ?? rawSource.geometry;
  const packagedBaselineGeometry = parseBrowserGeometryAsset(
    explicitBaselineGeometry ?? geometryArtifact,
    manifest.run_id,
    "baseline_visualization_geometry",
    semanticArtifact,
  ) ?? candidates.find((item) => item.candidate_id === baselineCandidateId)?.geometry?.browser_asset;
  const baselineObservation = recordValue(recordValue(rawSource.observations).baseline_geometry);
  const observedGeometry = recordValue(baselineObservation.geometry);
  const observedSidecar = recordValue(baselineObservation.semantic_sidecar);
  const observationCoverage = [optionalString(baselineObservation.coverage_note), optionalString(baselineObservation.qualification_note)]
    .filter((item): item is string => Boolean(item))
    .join(" ");
  const baselineGeometry: BrowserGeometryAsset | undefined = packagedBaselineGeometry ? {
    ...packagedBaselineGeometry,
    capability: optionalString(baselineObservation.capability) ? capability(baselineObservation.capability) : packagedBaselineGeometry.capability,
    coverage: packagedBaselineGeometry.coverage ?? (observationCoverage || undefined),
    sha256: packagedBaselineGeometry.sha256 ?? optionalString(observedGeometry.sha256),
    byte_size: packagedBaselineGeometry.byte_size ?? finiteNumber(observedGeometry.byte_size),
    semantic_sidecar_sha256: packagedBaselineGeometry.semantic_sidecar_sha256 ?? optionalString(observedSidecar.sha256),
    semantic_sidecar_byte_size: packagedBaselineGeometry.semantic_sidecar_byte_size ?? finiteNumber(observedSidecar.byte_size),
  } : undefined;
  return {
    manifest,
    source,
    layers: parseLayers(nested.layers),
    candidates,
    baseline_candidate_id: baselineCandidateId,
    selected_candidate_id: selectedCandidateId,
    pareto_candidate_ids: paretoCandidateIds,
    baseline_geometry: baselineGeometry,
    events,
    failures,
    counterfactual_effects: counterfactualEffects,
    causal_chains: causalChains,
    causal_payload_hash: stringValue(nested.causal_payload_hash),
    evidence,
    claims,
    verification_reports: verificationReports,
    portable_section_hashes: Object.fromEntries(Object.entries(portableSectionHashes).filter((entry): entry is [string, string] => typeof entry[1] === "string")),
  };
}
