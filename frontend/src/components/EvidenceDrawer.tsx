import { useEffect, useRef } from "react";
import type { EvidenceRecord } from "../types";
import { VerificationBadge } from "./StatusPill";

interface EvidenceDrawerProps {
  evidence?: EvidenceRecord;
  open: boolean;
  onClose: () => void;
}

function KeyValue({ label, value }: { label: string; value: string }) {
  return (
    <div className="evidence-kv">
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

export function EvidenceDrawer({ evidence, open, onClose }: EvidenceDrawerProps) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [open, onClose]);

  if (!open) return null;
  const bindingKeys = evidence ? Array.from(new Set(evidence.bindings.map((binding) => binding.key))) : [];
  const bindingStatuses = evidence ? Array.from(new Set(evidence.bindings.map((binding) => binding.status))) : [];
  return (
    <div className="drawer-layer" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <aside className="evidence-drawer" role="dialog" aria-modal="true" aria-labelledby="evidence-title">
        <header className="drawer-header">
          <div>
            <span className="eyebrow">Calculation evidence</span>
            <h2 id="evidence-title">{bindingKeys.length === 1 ? bindingKeys[0].replaceAll("_", " ") : bindingKeys.length > 1 ? `${bindingKeys.length} stored bindings` : "Evidence unavailable"}</h2>
          </div>
          <button ref={closeRef} className="icon-button" type="button" onClick={onClose} aria-label="Close evidence drawer">×</button>
        </header>
        {!evidence ? (
          <div className="drawer-missing" role="alert">
            The referenced evidence record is not present. This metric cannot be presented as verified.
          </div>
        ) : (
          <div className="drawer-content">
            <div className="evidence-status-row">
              {bindingStatuses.map((status) => <VerificationBadge key={status} status={status} />)}
              {bindingStatuses.length === 0 && <span className="danger-text">No ownership status stored</span>}
              <code>{evidence.evidence_id}</code>
            </div>
            <dl className="evidence-grid">
              <KeyValue label="Formula / model" value={evidence.formula} />
              <KeyValue label="Evaluator" value={evidence.evaluator} />
              <KeyValue label="Solver version" value={evidence.solver_version} />
              <KeyValue label="Fidelity" value={evidence.fidelity} />
              <KeyValue label="Validity domain" value={evidence.validity_domain} />
              <KeyValue label="Source" value={evidence.source} />
              <KeyValue label="Uncertainty" value={evidence.uncertainty ?? "Not quantified"} />
              <KeyValue label="Artifact hash" value={evidence.artifact_hash} />
            </dl>
            <section className="drawer-section">
              <h3>Explicit ownership bindings</h3>
              {evidence.bindings.length === 0 ? <p className="danger-text">No candidate or metric ownership binding was stored. Ownership is not inferred by the browser.</p> : (
                <div className="responsive-table"><table className="technical-table evidence-binding-table"><thead><tr><th>Candidate</th><th>Kind</th><th>Key</th><th>Unit</th><th>Status</th></tr></thead><tbody>{evidence.bindings.map((binding) => (
                  <tr key={`${binding.candidate_id}-${binding.kind}-${binding.key}-${binding.unit}`}><td><code>{binding.candidate_id}</code></td><td>{binding.kind}</td><td>{binding.key}</td><td>{binding.unit}</td><td><VerificationBadge status={binding.status} /></td></tr>
                ))}</tbody></table></div>
              )}
            </section>
            <section className="drawer-section">
              <h3>Inputs</h3>
              {Object.keys(evidence.input_values).length === 0 ? <p className="muted">No input values recorded.</p> : (
                <table className="technical-table"><tbody>{Object.entries(evidence.input_values).map(([key, value]) => <tr key={key}><th>{key}</th><td>{String(value)}</td></tr>)}</tbody></table>
              )}
            </section>
            <section className="drawer-section">
              <h3>Residuals</h3>
              {!evidence.residuals || Object.keys(evidence.residuals).length === 0 ? <p className="muted">No residuals recorded.</p> : (
                <table className="technical-table"><tbody>{Object.entries(evidence.residuals).map(([key, value]) => <tr key={key}><th>{key}</th><td>{String(value)}</td></tr>)}</tbody></table>
              )}
            </section>
            <section className="drawer-section">
              <h3>Assumptions</h3>
              {evidence.assumptions.length === 0 ? <p className="muted">No assumptions recorded.</p> : <ul>{evidence.assumptions.map((item) => <li key={item}>{item}</li>)}</ul>}
            </section>
          </div>
        )}
      </aside>
    </div>
  );
}
