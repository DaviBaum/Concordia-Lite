import { useMemo, useState } from "react";
import type { Candidate, ClaimRecord, EvidenceRecord, VerificationArtifactRecord } from "../types";
import { EmptyState } from "./EmptyState";
import { VerificationBadge } from "./StatusPill";
import { VerificationDrawer } from "./VerificationDrawer";
import { formatNumber, shortId } from "../utils/format";

const canonicalClaimStatement = (claim: ClaimRecord, candidates: Candidate[]): string => {
  const baseline = candidates.find((candidate) => candidate.candidate_id === claim.baseline_candidate)?.metrics[claim.metric];
  const comparison = candidates.find((candidate) => candidate.candidate_id === claim.comparison_candidate)?.metrics[claim.metric];
  if (!baseline || !comparison) return "Validated claim metric rows are unavailable.";
  const presentationNumber = (value: number) => value.toLocaleString("en-US", { maximumFractionDigits: 6 });
  return `${comparison.label} changed from ${presentationNumber(baseline.value)} ${baseline.unit} to ${presentationNumber(comparison.value)} ${comparison.unit} within ${comparison.model_scope}.`;
};

export function EvidenceLedger({ evidence, claims, candidates, verificationReports, onOpenEvidence }: { evidence: EvidenceRecord[]; claims: ClaimRecord[]; candidates: Candidate[]; verificationReports: VerificationArtifactRecord[]; onOpenEvidence: (id: string) => void }) {
  const [status, setStatus] = useState("all");
  const [query, setQuery] = useState("");
  const [verificationArtifactHash, setVerificationArtifactHash] = useState<string>();
  const filtered = useMemo(() => evidence.filter((record) => {
    const matchesStatus = status === "all" || record.bindings.some((binding) => binding.status === status);
    const bindings = record.bindings.map((binding) => `${binding.candidate_id} ${binding.kind} ${binding.key} ${binding.unit} ${binding.status}`).join(" ");
    const haystack = `${record.evidence_id} ${record.calculation_kind} ${record.evaluator} ${bindings}`.toLowerCase();
    return matchesStatus && haystack.includes(query.trim().toLowerCase());
  }), [evidence, query, status]);
  if (evidence.length === 0) return <EmptyState title="Evidence ledger unavailable" detail="This bundle contains no calculation records. Metrics cannot be promoted as verified evidence." tone="error" />;
  const passingBindings = evidence.flatMap((item) => item.bindings).filter((binding) => binding.status === "pass").length;
  return (
    <section className="evidence-layout">
      <div className="panel evidence-overview">
        <div><span className="eyebrow">Machine-resolvable records</span><h2>Evidence ledger</h2><p>Every visible metric links here without being recomputed in the browser. Ownership is read only from explicit stored bindings.</p></div>
        <div className="evidence-overview__stats"><div><strong>{evidence.length}</strong><span>evidence records</span></div><div><strong>{claims.length}</strong><span>claim records</span></div><div><strong>{passingBindings}</strong><span>passing bindings</span></div></div>
      </div>
      <div className="panel claim-ledger-panel">
        <div className="panel-heading"><div><span className="eyebrow">Validated machine-readable claims</span><h2>Claim ledger</h2></div><span>{claims.length} stored</span></div>
        {claims.length === 0 ? <p className="table-empty">No pass-verified numerical claims were stored for this run.</p> : (
          <div className="responsive-table"><table className="claim-ledger"><thead><tr><th>Claim</th><th>Canonical stored-value statement</th><th>Delta</th><th>Status + limits</th><th>Locations</th><th>Artifacts</th></tr></thead><tbody>{claims.map((claim) => (
            <tr key={claim.claim_id}>
              <td><code>{claim.claim_id}</code><small>{claim.metric}</small></td>
              <td>{canonicalClaimStatement(claim, candidates)}<small>Baseline <code>{claim.baseline_candidate}</code> / comparison <code>{claim.comparison_candidate}</code></small></td>
              <td><strong>{formatNumber(claim.absolute_value)} {claim.unit}</strong><small>{claim.relative_value === undefined ? "Relative delta unavailable" : `Relative delta ${formatNumber(claim.relative_value)}`}</small></td>
              <td><VerificationBadge status={claim.verification_status} /><ul>{claim.limitations.map((item) => <li key={item}>{item}</li>)}</ul></td>
              <td><small>Report: {claim.report_locations.join("; ")}</small><small>UI: {claim.ui_locations.join("; ")}</small></td>
              <td><ul className="claim-artifacts">{claim.artifacts.map((artifact) => {
                if (evidence.some((record) => record.evidence_id === artifact)) return <li key={artifact}><button type="button" className="text-button" onClick={() => onOpenEvidence(artifact)}>{shortId(artifact, 18)} - open evidence</button></li>;
                if (verificationReports.some((record) => record.artifact_hash === artifact)) return <li key={artifact}><button type="button" className="text-button" onClick={() => setVerificationArtifactHash(artifact)}>{shortId(artifact, 18)} - open verification</button></li>;
                return <li key={artifact}><code title={artifact}>{shortId(artifact, 18)}</code></li>;
              })}</ul></td>
            </tr>
          ))}</tbody></table></div>
        )}
      </div>
      <div className="panel evidence-table-panel">
        <div className="table-controls"><label className="control"><span>Search records</span><input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="binding, evaluator, candidate..." /></label><label className="control control--compact"><span>Binding status</span><select value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">All statuses</option><option value="pass">Pass</option><option value="fail">Fail</option><option value="unknown">Unknown</option><option value="not_modeled">Not modeled</option></select></label></div>
        <div className="responsive-table"><table className="evidence-table"><thead><tr><th>Record</th><th>Explicit bindings</th><th>Evaluator</th><th>Fidelity</th><th>Statuses</th><th /></tr></thead><tbody>{filtered.map((record) => {
          const statuses = Array.from(new Set(record.bindings.map((binding) => binding.status)));
          return <tr key={record.evidence_id}><td><strong>{record.calculation_kind.replaceAll("_", " ")}</strong><code>{record.evidence_id}</code></td><td>{record.bindings.length === 0 ? <span className="danger-text">Unbound</span> : <ul className="evidence-binding-list">{record.bindings.map((binding) => <li key={`${binding.candidate_id}-${binding.kind}-${binding.key}-${binding.unit}`} title={binding.candidate_id}><code>{shortId(binding.candidate_id)}</code><span>{binding.kind} / {binding.key} [{binding.unit}]</span></li>)}</ul>}</td><td>{record.evaluator}<small>{record.solver_version}</small></td><td>{record.fidelity}</td><td><div className="binding-statuses">{statuses.map((bindingStatus) => <VerificationBadge key={bindingStatus} status={bindingStatus} />)}{statuses.length === 0 && <span className="danger-text">none</span>}</div></td><td><button type="button" className="text-button" onClick={() => onOpenEvidence(record.evidence_id)}>Open ↗</button></td></tr>;
        })}</tbody></table></div>
        {filtered.length === 0 && <p className="table-empty">No evidence records match this filter.</p>}
      </div>
      <VerificationDrawer report={verificationReports.find((record) => record.artifact_hash === verificationArtifactHash)} open={verificationArtifactHash !== undefined} onClose={() => setVerificationArtifactHash(undefined)} />
    </section>
  );
}
