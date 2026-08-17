import { normalizeBundle } from "./normalize";
import type { LiveChallenge, LiveRunJob, PortableRunBundle, RandomRecomputeResult, ReportGenerationResult, RunCatalogEntry } from "../types";

const asRecord = (value: unknown): Record<string, unknown> | null =>
  typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;

async function fetchJson(url: string, signal?: AbortSignal): Promise<unknown> {
  const response = await fetch(url, { headers: { Accept: "application/json" }, signal });
  if (!response.ok) throw new Error(await responseMessage(response));
  return response.json() as Promise<unknown>;
}

async function responseMessage(response: Response): Promise<string> {
  let detail = response.statusText;
  try {
    const payload = asRecord(await response.json());
    if (payload && typeof payload.detail === "string") detail = payload.detail;
  } catch {
    // The HTTP status remains authoritative when the response has no JSON body.
  }
  return `${response.status} ${detail}`.trim();
}

async function postJson(url: string, body?: unknown, signal?: AbortSignal): Promise<unknown> {
  const response = await fetch(url, {
    method: "POST",
    headers: { Accept: "application/json", ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
  if (!response.ok) throw new Error(await responseMessage(response));
  return response.json() as Promise<unknown>;
}

export async function fetchRunCatalog(signal?: AbortSignal): Promise<RunCatalogEntry[]> {
  const payload = await fetchJson("/api/runs", signal);
  const root = asRecord(payload);
  const rawRuns = Array.isArray(payload) ? payload : root && Array.isArray(root.runs) ? root.runs : [];
  return rawRuns.flatMap((raw): RunCatalogEntry[] => {
    const item = asRecord(raw);
    if (!item || typeof item.run_id !== "string") return [];
    return [{
      run_id: item.run_id,
      state: typeof item.state === "string" ? item.state : "unknown",
      created_at: typeof item.created_at === "string" ? item.created_at : undefined,
      candidate_count: typeof item.candidate_count === "number" ? item.candidate_count : undefined,
      bundle_url: typeof item.bundle_url === "string" ? item.bundle_url : undefined,
      embedded_bundle: item.bundle ?? (Array.isArray(item.candidates) ? item : undefined),
    }];
  });
}

export async function fetchRunBundle(entry: RunCatalogEntry, signal?: AbortSignal): Promise<PortableRunBundle> {
  if (entry.embedded_bundle) return normalizeBundle(entry.embedded_bundle);
  const urls = entry.bundle_url
    ? [entry.bundle_url]
    : [`/api/runs/${encodeURIComponent(entry.run_id)}`, `/api/runs/${encodeURIComponent(entry.run_id)}/bundle`];
  const failures: string[] = [];
  for (const url of urls) {
    try {
      return normalizeBundle(await fetchJson(url, signal));
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      failures.push(`${url}: ${error instanceof Error ? error.message : "unknown failure"}`);
    }
  }
  throw new Error(`Run ${entry.run_id} could not be loaded. ${failures.join(" | ")}`);
}

export async function parseUploadedBundle(file: File): Promise<PortableRunBundle> {
  let parsed: unknown;
  try {
    parsed = JSON.parse(await file.text()) as unknown;
  } catch (error) {
    throw new Error(`The selected file is not valid JSON: ${error instanceof Error ? error.message : "parse failed"}`);
  }
  return normalizeBundle(parsed);
}

const parseLiveRunJob = (payload: unknown): LiveRunJob => {
  const item = asRecord(payload);
  if (!item || typeof item.job_id !== "string") throw new Error("Live-run response omitted job_id");
  const state = item.state === "queued" || item.state === "running" || item.state === "completed" || item.state === "failed"
    ? item.state
    : "unknown";
  const actualCounts: Record<string, number> = {};
  const rawCounts = asRecord(item.actual_counts);
  if (rawCounts) {
    for (const [key, value] of Object.entries(rawCounts)) if (typeof value === "number" && Number.isFinite(value)) actualCounts[key] = value;
  }
  return {
    job_id: item.job_id,
    state,
    challenge: typeof item.challenge === "string" ? item.challenge : "unknown",
    seed: typeof item.seed === "number" && Number.isFinite(item.seed) ? item.seed : 0,
    cache_use: typeof item.cache_use === "string" ? item.cache_use : undefined,
    disconnect_cache: typeof item.disconnect_cache === "boolean" ? item.disconnect_cache : undefined,
    run_id: typeof item.run_id === "string" ? item.run_id : undefined,
    bundle_url: typeof item.bundle_url === "string" ? item.bundle_url : undefined,
    recorded_wall_time_s: typeof item.recorded_wall_time_s === "number" ? item.recorded_wall_time_s : undefined,
    actual_counts: Object.keys(actualCounts).length > 0 ? actualCounts : undefined,
    error_type: typeof item.error_type === "string" ? item.error_type : undefined,
    error: typeof item.error === "string" ? item.error : undefined,
  };
};

export async function startBoundedLiveRun(challenge: LiveChallenge, signal?: AbortSignal): Promise<LiveRunJob> {
  return parseLiveRunJob(await postJson("/api/live-runs", {
    challenge,
    seed: 20260816,
    disconnect_cache: true,
  }, signal));
}

export async function fetchLiveRunJob(jobId: string, signal?: AbortSignal): Promise<LiveRunJob> {
  return parseLiveRunJob(await fetchJson(`/api/live-runs/${encodeURIComponent(jobId)}`, signal));
}

const parseRandomRecomputeResult = (payload: unknown): RandomRecomputeResult => {
  const item = asRecord(payload);
  if (!item) throw new Error("Random recomputation endpoint returned a non-object response");
  if (typeof item.run_id !== "string" || !item.run_id) throw new Error("Random recomputation response omitted run_id");
  if (typeof item.candidate_id !== "string" || !item.candidate_id) throw new Error("Random recomputation response omitted candidate_id");
  if (typeof item.status !== "string" || !item.status) throw new Error("Random recomputation response omitted verifier status");
  if (item.selection_policy !== "uniform_os_random_over_stored_candidate_ids") throw new Error("Random recomputation response did not declare its stored-candidate selection policy");
  if (item.recomputation_class !== "fresh_isolated_duplicate_recomputation") throw new Error("Random recomputation response did not declare an isolated duplicate recomputation");
  if (item.fidelity_3 !== false) throw new Error("Random recomputation response did not explicitly declare that it is not F3");
  if (item.cache_use !== "none") throw new Error("Random recomputation response did not declare cache_use none");
  if (item.persisted !== false) throw new Error("Random recomputation response did not explicitly declare that it is not persisted");
  return {
    run_id: item.run_id,
    candidate_id: item.candidate_id,
    selection_policy: item.selection_policy,
    recomputation_class: item.recomputation_class,
    fidelity_3: item.fidelity_3,
    cache_use: item.cache_use,
    persisted: item.persisted,
    status: item.status,
  };
};

export async function recomputeRandomCandidate(runId: string, signal?: AbortSignal): Promise<RandomRecomputeResult> {
  const result = parseRandomRecomputeResult(
    await postJson(`/api/runs/${encodeURIComponent(runId)}/recompute-random`, undefined, signal),
  );
  if (result.run_id !== runId) throw new Error("Random recomputation response run_id did not match the requested run");
  return result;
}

export async function generateRunReports(runId: string, signal?: AbortSignal): Promise<ReportGenerationResult> {
  const payload = asRecord(await postJson(`/api/runs/${encodeURIComponent(runId)}/reports`, undefined, signal));
  if (!payload) throw new Error("Report endpoint returned a non-object response");
  const rawArtifacts = asRecord(payload.artifacts);
  const artifact = (key: string): string | undefined => rawArtifacts && typeof rawArtifacts[key] === "string" ? rawArtifacts[key] as string : undefined;
  const artifacts = { html: artifact("html"), pdf: artifact("pdf"), claim_ledger: artifact("claim_ledger"), report_artifacts: artifact("report_artifacts") };
  if (!artifacts.html && !artifacts.pdf && !artifacts.claim_ledger && !artifacts.report_artifacts) throw new Error("Report endpoint returned no download artifacts");
  return {
    status: payload.status === "created" || payload.status === "existing" ? payload.status : "unknown",
    report_hash: typeof payload.report_hash === "string" ? payload.report_hash : undefined,
    artifacts,
  };
}
