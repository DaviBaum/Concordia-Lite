import { useEffect, useRef } from "react";
import type { VerificationArtifactRecord } from "../types";
import { VerificationBadge } from "./StatusPill";

interface VerificationDrawerProps {
  report?: VerificationArtifactRecord;
  open: boolean;
  onClose: () => void;
}

export function VerificationDrawer({ report, open, onClose }: VerificationDrawerProps) {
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
  return (
    <div className="drawer-layer" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <aside className="evidence-drawer" role="dialog" aria-modal="true" aria-labelledby="verification-title">
        <header className="drawer-header">
          <div><span className="eyebrow">Stored verification artifact</span><h2 id="verification-title">Verification report</h2></div>
          <button ref={closeRef} className="icon-button" type="button" onClick={onClose} aria-label="Close verification drawer">×</button>
        </header>
        {!report ? <div className="drawer-missing" role="alert">The referenced verification report is not present in this projection.</div> : (
          <div className="drawer-content">
            <div className="evidence-status-row"><VerificationBadge status={report.status} /><code>{report.artifact_hash}</code></div>
            <dl className="evidence-grid">
              <div className="evidence-kv"><dt>Candidate</dt><dd>{report.candidate_id}</dd></div>
              <div className="evidence-kv"><dt>Stored path</dt><dd>{report.path}</dd></div>
            </dl>
            <section className="drawer-section">
              <h3>Embedded verification projection</h3>
              <p className="muted">This is the stored report projection referenced by the claim. It is displayed without browser recomputation.</p>
              <pre className="verification-payload">{JSON.stringify(report.details, null, 2)}</pre>
            </section>
          </div>
        )}
      </aside>
    </div>
  );
}
