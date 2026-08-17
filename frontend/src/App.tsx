import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { fetchRunBundle, fetchRunCatalog, parseUploadedBundle } from "./data/api";
import type { PortableRunBundle, RunCatalogEntry } from "./types";
import { BuildingXray } from "./components/BuildingXray";
import { CausalChainView } from "./components/CausalChainView";
import { EmptyState } from "./components/EmptyState";
import { EvidenceDrawer } from "./components/EvidenceDrawer";
import { EvidenceLedger } from "./components/EvidenceLedger";
import { FailureRepair } from "./components/FailureRepair";
import { MetricStrip } from "./components/MetricStrip";
import { ParetoUniverse } from "./components/ParetoUniverse";
import { SearchTimeline } from "./components/SearchTimeline";
import { RunActions } from "./components/RunActions";
import { CandidateStatus, VerificationBadge } from "./components/StatusPill";
import { formatTimestamp, shortId } from "./utils/format";

type Tab = "building" | "pareto" | "timeline" | "failures" | "causal" | "evidence";
type LoadState = "loading" | "ready" | "error";

const navItems: Array<{ id: Tab; label: string; index: string }> = [
  { id: "building", label: "Building X-ray", index: "01" },
  { id: "pareto", label: "Pareto universe", index: "02" },
  { id: "timeline", label: "Search timeline", index: "03" },
  { id: "failures", label: "Failure + repair", index: "04" },
  { id: "causal", label: "Causal chain", index: "05" },
  { id: "evidence", label: "Evidence", index: "06" },
];

function Logo() {
  return <div className="brand" aria-label="Concordia-Lite"><span className="brand-mark" aria-hidden="true"><i /><i /><i /></span><span>CONCORDIA<strong>/LITE</strong></span></div>;
}

const apiPresentationLabel = (mode: PortableRunBundle["manifest"]["presentation_mode"]): string => {
  if (mode === "live") return "Local API · post-completion replay";
  if (mode === "cache_hit") return "Local API · cached replay";
  if (mode === "recorded") return "Local API · recorded replay";
  return "Local API · mode unavailable";
};

function FileButton({ onFile, compact = false }: { onFile: (file: File) => void; compact?: boolean }) {
  const ref = useRef<HTMLInputElement>(null);
  return <><input ref={ref} type="file" accept="application/json,.json" hidden onChange={(event) => { const file = event.target.files?.[0]; if (file) onFile(file); event.target.value = ""; }} /><button className={compact ? "secondary-button secondary-button--compact" : "primary-button"} type="button" onClick={() => ref.current?.click()}>Open portable JSON</button></>;
}

function Landing({ catalog, state, error, onLoadRun, onFile, onRetry }: { catalog: RunCatalogEntry[]; state: LoadState; error?: string; onLoadRun: (entry: RunCatalogEntry) => void; onFile: (file: File) => void; onRetry: () => void }) {
  return (
    <main className="landing">
      <header className="landing-header"><Logo /><span className="landing-header__meta">Evidence-first coupled building search</span></header>
      <section className="landing-hero">
        <div className="landing-copy"><span className="eyebrow">Investor evidence instrument</span><h1>The building first.<br /><em>Every claim opens.</em></h1><p>Load a completed run from the local API or a schema-validated read-only JSON projection. Standalone-file integrity cannot be independently verified; the interface never invents candidates, geometry, calculations, or improvements.</p><div className="landing-actions"><FileButton onFile={onFile} /><button className="secondary-button" type="button" onClick={onRetry}>Check local API</button></div><div className="truth-line"><span />No LLM is required at runtime · stored computation only</div></div>
        <div className="run-gateway panel">
          <div className="panel-heading"><div><span className="eyebrow">/api/runs</span><h2>Completed runs</h2></div><span className={`connection-state connection-state--${state}`}>{state}</span></div>
          {state === "loading" ? <div className="loading-state"><i /><span>Reading the local run catalog…</span></div> : state === "error" ? <div className="gateway-error" role="alert"><strong>Local API unavailable</strong><p>{error}</p><span>A portable bundle can still be inspected offline.</span></div> : catalog.length === 0 ? <div className="gateway-empty"><span>∅</span><strong>No completed run bundles exposed</strong><p>The application will not load a sample campaign as though it were real.</p></div> : <div className="run-list">{catalog.map((entry) => <button type="button" key={entry.run_id} onClick={() => onLoadRun(entry)}><span><strong>{entry.run_id}</strong><small>{formatTimestamp(entry.created_at)}</small></span><span><i className={`run-state run-state--${entry.state}`} />{entry.state}</span><b>{entry.candidate_count === undefined ? "count unavailable" : `${entry.candidate_count.toLocaleString()} candidates`} →</b></button>)}</div>}
        </div>
      </section>
      <footer className="landing-footer"><span>Nordic Office Service-Spine Challenge</span><span>Conceptual engineering scope · not permit-ready</span></footer>
    </main>
  );
}

function SourceOverview({ bundle, candidate, onOpenEvidence }: { bundle: PortableRunBundle; candidate: PortableRunBundle["candidates"][number]; onOpenEvidence: (id: string) => void }) {
  const sourceDescriptor = `${bundle.source.source_kind ?? ""} ${bundle.source.status}`.toLowerCase();
  const qualification = (bundle.source.optimization_qualification ?? bundle.source.status).toLowerCase();
  const synthetic = sourceDescriptor.includes("synthetic") || sourceDescriptor.includes("fixture");
  const unqualified = qualification.includes("unqualified") || qualification.includes("pending");
  const sourceContract = synthetic
    ? "Synthetic fixture replay only. Apparent redesign demonstrates software behavior, not an engineering authorization or investor claim."
    : unqualified
      ? "Analytical proxy exploration only. Source choice eligibility remains pending architectural-intent review; the visible source architecture is not authorized for redesign."
      : "The stored run is limited to the disciplines and model scope declared below. It does not authorize source-architecture changes or imply permit-ready design.";
  return (
    <>
      <section className="opening-panel panel">
        <div className="opening-panel__identity"><span className="eyebrow">Declared source contract</span><h1>{bundle.source.building_name}</h1><p>{bundle.source.attribution}</p><div className="source-status"><i />{bundle.source.status}</div></div>
        <div className="opening-panel__contract"><span className="contract-lock" aria-hidden="true">⌁</span><blockquote>“{sourceContract}”</blockquote></div>
        <dl className="opening-panel__run"><div><dt>Run</dt><dd title={bundle.manifest.run_id}>{shortId(bundle.manifest.run_id, 18)}</dd></div><div><dt>Focused candidate</dt><dd title={candidate.candidate_id}>{shortId(candidate.candidate_id, 18)}</dd></div><div><dt>Run state</dt><dd>{bundle.manifest.state}</dd></div><div><dt>Code</dt><dd>{bundle.manifest.code_commit ? shortId(bundle.manifest.code_commit) : "unavailable"}</dd></div></dl>
      </section>
      <MetricStrip candidate={candidate} evidence={bundle.evidence} onOpenEvidence={onOpenEvidence} />
      <details className="scope-disclosure panel">
        <summary><span><span className="eyebrow">Scope + limitations</span><strong>What this run modeled—and what it did not</strong></span><span>Open disclosure +</span></summary>
        <div className="scope-grid"><section><h3>Protected architecture</h3>{bundle.source.protected_architecture.length > 0 ? <ul>{bundle.source.protected_architecture.map((item) => <li key={item}>{item}</li>)}</ul> : <p className="muted">No protected-intent summary stored.</p>}</section><section><h3>Modeled disciplines</h3>{bundle.source.modeled_disciplines.length > 0 ? <ul>{bundle.source.modeled_disciplines.map((item) => <li key={item}>{item}</li>)}</ul> : <p className="muted">No modeled-discipline summary stored.</p>}</section><section><h3>Not modeled</h3>{bundle.source.unmodeled_disciplines.length > 0 ? <ul>{bundle.source.unmodeled_disciplines.map((item) => <li key={item}>{item}</li>)}</ul> : <p className="muted">No unmodeled-discipline summary stored.</p>}</section><section><h3>License + source links</h3><p>{bundle.source.license ? `${bundle.source.license.spdx} · ${bundle.source.license.name}` : "License metadata not stored."}</p>{Object.keys(bundle.source.source_urls).length > 0 ? <ul>{Object.entries(bundle.source.source_urls).map(([label, url]) => <li key={label}><a href={url} target="_blank" rel="noreferrer">{label.replaceAll("_", " ")}</a></li>)}</ul> : <p className="muted">No source URLs stored.</p>}</section><section><h3>Declared modifications</h3>{bundle.source.modifications.length > 0 ? <ul>{bundle.source.modifications.map((item) => <li key={item}>{item}</li>)}</ul> : <p className="muted">No source modifications declared.</p>}</section><section className="scope-limitations"><h3>Known limitations</h3>{bundle.source.limitations.length > 0 ? <ul>{bundle.source.limitations.map((item) => <li key={item}>{item}</li>)}</ul> : <p className="danger-text">No source limitations were supplied.</p>}</section></div>
      </details>
    </>
  );
}

export function App() {
  const [catalog, setCatalog] = useState<RunCatalogEntry[]>([]);
  const [catalogState, setCatalogState] = useState<LoadState>("loading");
  const [catalogError, setCatalogError] = useState<string>();
  const [bundle, setBundle] = useState<PortableRunBundle>();
  const [bundleError, setBundleError] = useState<string>();
  const [bundleLoading, setBundleLoading] = useState(false);
  const [focusedCandidateId, setFocusedCandidateId] = useState("");
  const [selectedEvidenceId, setSelectedEvidenceId] = useState<string>();
  const [activeTab, setActiveTab] = useState<Tab>("building");
  const [sourceKind, setSourceKind] = useState<"api" | "portable">("api");

  const loadCatalog = useCallback(() => {
    const controller = new AbortController();
    setCatalogState("loading");
    setCatalogError(undefined);
    fetchRunCatalog(controller.signal).then((entries) => { setCatalog(entries); setCatalogState("ready"); }).catch((error: unknown) => {
      if (error instanceof DOMException && error.name === "AbortError") return;
      setCatalogState("error");
      setCatalogError(error instanceof Error ? error.message : "Unknown API error");
    });
    return () => controller.abort();
  }, []);

  useEffect(() => loadCatalog(), [loadCatalog]);

  const applyBundle = useCallback((next: PortableRunBundle, source: "api" | "portable") => {
    setBundle(next);
    setFocusedCandidateId(next.selected_candidate_id ?? next.baseline_candidate_id);
    setBundleError(undefined);
    setBundleLoading(false);
    setActiveTab("building");
    setSourceKind(source);
  }, []);
  const applyApiBundle = useCallback((next: PortableRunBundle) => applyBundle(next, "api"), [applyBundle]);

  const loadEntry = async (entry: RunCatalogEntry) => {
    setBundleLoading(true); setBundleError(undefined);
    try { applyBundle(await fetchRunBundle(entry), "api"); }
    catch (error) { setBundleError(error instanceof Error ? error.message : "Run load failed"); setBundleLoading(false); }
  };

  const loadFile = async (file: File) => {
    setBundleLoading(true); setBundleError(undefined);
    try { applyBundle(await parseUploadedBundle(file), "portable"); }
    catch (error) { setBundleError(error instanceof Error ? error.message : "Bundle load failed"); setBundleLoading(false); }
  };

  const focusedCandidate = useMemo(() => bundle?.candidates.find((candidate) => candidate.candidate_id === focusedCandidateId), [bundle, focusedCandidateId]);
  const baseline = useMemo(() => bundle?.candidates.find((candidate) => candidate.candidate_id === bundle.baseline_candidate_id), [bundle]);
  const selectedEvidence = bundle?.evidence.find((record) => record.evidence_id === selectedEvidenceId);

  if (!bundle) {
    return <><Landing catalog={catalog} state={catalogState} error={catalogError} onLoadRun={loadEntry} onFile={loadFile} onRetry={loadCatalog} />{bundleLoading && <div className="global-loading" role="status"><i />Validating stored run artifacts…</div>}{bundleError && <div className="global-error" role="alert"><strong>Run rejected</strong><span>{bundleError}</span><button type="button" onClick={() => setBundleError(undefined)}>Dismiss</button></div>}</>;
  }
  if (!focusedCandidate || !baseline) {
    return <EmptyState title="Candidate identity contract failed" detail="The focused or baseline candidate no longer resolves. Reload the completed run projection." tone="error" action={<button className="secondary-button" type="button" onClick={() => setBundle(undefined)}>Return to run gateway</button>} />;
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <Logo />
        <nav aria-label="Investor evidence views">{navItems.map((item) => <button type="button" key={item.id} className={activeTab === item.id ? "is-active" : ""} onClick={() => setActiveTab(item.id)}><small>{item.index}</small>{item.label}</button>)}</nav>
        <div className="app-header__actions"><span className="bundle-origin">{sourceKind === "portable" ? "Portable projection · read-only · integrity unverified" : apiPresentationLabel(bundle.manifest.presentation_mode)}</span>{sourceKind === "api" && <nav className="snapshot-downloads" aria-label="Run snapshot downloads"><a href={`/api/runs/${encodeURIComponent(bundle.manifest.run_id)}/bundle`} download title="Schema-validated portable frontend projection; not the full archive">Projection JSON</a><a href={`/api/runs/${encodeURIComponent(bundle.manifest.run_id)}/archive`} download title="Full point-in-time snapshot containing the sealed core plus derived artifacts">Full snapshot</a></nav>}<FileButton compact onFile={loadFile} /><button className="icon-button" type="button" onClick={() => setBundle(undefined)} aria-label="Close run">×</button></div>
      </header>
      <main className="app-main">
        <SourceOverview bundle={bundle} candidate={focusedCandidate} onOpenEvidence={setSelectedEvidenceId} />
        {sourceKind === "api" && <RunActions runId={bundle.manifest.run_id} onLoadBundle={applyApiBundle} />}
        <div className="view-heading"><div><span className="view-index">{navItems.find((item) => item.id === activeTab)?.index}</span><span className="eyebrow">Evidence surface</span><h2>{navItems.find((item) => item.id === activeTab)?.label}</h2></div><div className="selected-state">{!bundle.selected_candidate_id && <span className="selection-disclosure">No stored selected finalist - current focus is analytical inspection only</span>}<CandidateStatus status={focusedCandidate.status} /><VerificationBadge status={focusedCandidate.verification_status} /></div></div>
        {activeTab === "building" && <BuildingXray key={bundle.manifest.run_id} baseline={baseline} candidate={focusedCandidate} candidates={bundle.candidates} layers={bundle.layers} baselineGeometry={bundle.baseline_geometry} onSelectCandidate={setFocusedCandidateId} onOpenEvidence={setSelectedEvidenceId} />}
        {activeTab === "pareto" && <ParetoUniverse candidates={bundle.candidates} baselineCandidateId={bundle.baseline_candidate_id} selectedCandidateId={bundle.selected_candidate_id} focusedCandidateId={focusedCandidate.candidate_id} onFocusCandidate={setFocusedCandidateId} onOpenEvidence={setSelectedEvidenceId} />}
        {activeTab === "timeline" && <SearchTimeline manifest={bundle.manifest} events={bundle.events} integrityVerified={sourceKind === "api"} />}
        {activeTab === "failures" && <FailureRepair failures={bundle.failures} candidates={bundle.candidates} />}
        {activeTab === "causal" && <CausalChainView chains={bundle.causal_chains} effects={bundle.counterfactual_effects} evidence={bundle.evidence} onOpenEvidence={setSelectedEvidenceId} />}
        {activeTab === "evidence" && <EvidenceLedger evidence={bundle.evidence} claims={bundle.claims} candidates={bundle.candidates} verificationReports={bundle.verification_reports} onOpenEvidence={setSelectedEvidenceId} />}
      </main>
      <footer className="app-footer"><span>Best found under this contract, search budget, and model scope.</span><span>Run {bundle.manifest.run_id} · source {bundle.manifest.source_hash ? shortId(bundle.manifest.source_hash) : "hash unavailable"}{bundle.manifest.dirty === true ? " · dirty worktree recorded" : ""}</span></footer>
      <EvidenceDrawer evidence={selectedEvidence} open={selectedEvidenceId !== undefined} onClose={() => setSelectedEvidenceId(undefined)} />
      {bundleLoading && <div className="global-loading" role="status"><i />Validating stored run artifacts…</div>}
      {bundleError && <div className="global-error" role="alert"><strong>Run rejected</strong><span>{bundleError}</span><button type="button" onClick={() => setBundleError(undefined)}>Dismiss</button></div>}
    </div>
  );
}
