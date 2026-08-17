import { useState } from "react";
import type { Candidate, FailureRecord, FailureViolation, RepairAttempt } from "../types";
import { formatNumber } from "../utils/format";
import { CandidateStatus, VerificationBadge } from "./StatusPill";
import { EmptyState } from "./EmptyState";

const failureLabel = (failure: FailureRecord): string =>
  failure.violations[0]?.key ?? failure.reasons[0] ?? "Failure details not recorded";

function ViolationDetails({ violation }: { violation: FailureViolation }) {
  return (
    <section className="violation-record">
      <div className="violation-record__identity"><strong>{violation.key}</strong><VerificationBadge status={violation.status} /></div>
      {violation.margin && <dl><dt>Margin</dt><dd>{formatNumber(violation.margin.value)} {violation.margin.unit}</dd></dl>}
      {violation.location && <dl><dt>Declared location</dt><dd>{violation.location}</dd></dl>}
      {violation.message && <p>{violation.message}</p>}
      {violation.calculation && violation.calculation !== violation.message && <pre>{violation.calculation}</pre>}
      <dl className="violation-record__provenance">
        <dt>Evaluator</dt><dd>{violation.evaluator ?? "Not stored"}</dd>
        <dt>Evidence</dt><dd>{violation.evidence_id ?? "Not stored"}</dd>
      </dl>
    </section>
  );
}

function RepairDetails({ attempt, candidates }: { attempt: RepairAttempt; candidates: Candidate[] }) {
  const repaired = candidates.find((candidate) => candidate.candidate_id === attempt.repaired_child_id);
  const deltas = Object.entries(attempt.metric_deltas);
  return (
    <section className="repair-record">
      <h4>{attempt.repaired_child_id || "Child identity not stored"}</h4>
      <dl>
        <dt>Operator</dt><dd>{attempt.repair_operator ?? "Not stored"}</dd>
        <dt>Transformation</dt><dd>{attempt.repair_transformation_id ?? "Not stored"}</dd>
        <dt>Outcome</dt><dd>{attempt.outcome ?? "Not stored"}</dd>
      </dl>
      {repaired && <div className="repair-record__badges"><CandidateStatus status={repaired.status} /><VerificationBadge status={repaired.verification_status} /></div>}
      {deltas.length > 0 ? <div className="repair-record__deltas"><span>Stored metric deltas</span>{deltas.map(([key, delta]) => <code key={key}>{key}: {formatNumber(delta.value)} {delta.unit}</code>)}</div> : <p>No metric deltas were stored for this attempt.</p>}
      {attempt.remaining_failure_reasons.length > 0 && <div><span className="eyebrow">Remaining failure reasons</span><ul>{attempt.remaining_failure_reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></div>}
    </section>
  );
}

export function FailureRepair({ failures, candidates }: { failures: FailureRecord[]; candidates: Candidate[] }) {
  const [index, setIndex] = useState(0);
  if (failures.length === 0) return <EmptyState title="No recorded failure example" detail="This run bundle contains no structured failed-candidate artifact. Concordia-Lite will not script one for presentation." />;
  const failure = failures[Math.min(index, failures.length - 1)];
  const failedCandidate = candidates.find((candidate) => candidate.candidate_id === failure.candidate_id);
  return (
    <section className="failure-layout">
      <aside className="panel failure-index">
        <span className="eyebrow">Recorded failures</span><h2>{failures.length} available</h2>
        {failures.map((item, itemIndex) => <button type="button" key={`${item.candidate_id}-${itemIndex}`} className={itemIndex === index ? "is-active" : ""} onClick={() => setIndex(itemIndex)}><span>{failureLabel(item)}</span><code>{item.candidate_id}</code></button>)}
      </aside>
      <div className="panel failure-story">
        <div className="failure-story__header"><div><span className="eyebrow">Stored failed candidate</span><h2>{failureLabel(failure)}</h2></div>{failedCandidate && <div><CandidateStatus status={failedCandidate.status} /><VerificationBadge status={failedCandidate.verification_status} /></div>}</div>
        <div className="failure-chain">
          <article><span className="chain-index">01</span><span className="eyebrow">Proposed candidate</span><h3>{failure.candidate_id}</h3><p>{failedCandidate?.transformations.join(" · ") || (failure.transformation_ids.length > 0 ? failure.transformation_ids.join(" · ") : "No transformation IDs were stored.")}</p>{failure.reasons.length > 0 && <ul>{failure.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}</article>
          <div className="chain-arrow">↓</div>
          <article className="failure-chain__violation"><span className="chain-index">02</span><span className="eyebrow">Exact stored violation rows</span>{failure.violations.length > 0 ? failure.violations.map((violation, violationIndex) => <ViolationDetails key={`${violation.key}-${violationIndex}`} violation={violation} />) : <p>No structured violation rows were stored.</p>}</article>
          <div className="chain-arrow">↓</div>
          <article><span className="chain-index">03</span><span className="eyebrow">Stored repair attempts</span>{failure.repair_attempts.length > 0 ? failure.repair_attempts.map((attempt, attemptIndex) => <RepairDetails key={`${attempt.repaired_child_id}-${attemptIndex}`} attempt={attempt} candidates={candidates} />) : <p>No repair attempt was stored for this failed candidate.</p>}</article>
        </div>
      </div>
    </section>
  );
}
