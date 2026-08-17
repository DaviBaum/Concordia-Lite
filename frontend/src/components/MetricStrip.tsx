import type { Candidate, EvidenceRecord } from "../types";
import { formatMetric, formatUncertainty } from "../utils/format";

interface MetricStripProps {
  candidate: Candidate;
  evidence: EvidenceRecord[];
  onOpenEvidence: (evidenceId: string) => void;
  limit?: number;
}

export function MetricStrip({ candidate, evidence, onOpenEvidence, limit = 4 }: MetricStripProps) {
  const entries = Object.entries(candidate.metrics).slice(0, limit);
  return (
    <div className="metric-strip" aria-label={`Stored metrics for ${candidate.candidate_id}`}>
      {entries.map(([key, metric]) => {
        const record = evidence.find((item) => item.evidence_id === metric.evidence_id);
        const available = Boolean(record?.bindings.some((binding) =>
          binding.candidate_id === candidate.candidate_id
          && binding.kind === "metric"
          && binding.key === key
          && binding.unit === metric.unit
        ));
        return (
          <button
            className="metric-card"
            key={key}
            type="button"
            onClick={() => onOpenEvidence(metric.evidence_id)}
            disabled={!available}
            title={available ? "Open calculation evidence" : record ? "Evidence exists but has no exact ownership binding for this metric" : "Referenced evidence artifact is unavailable"}
          >
            <span className="metric-card__label">{metric.label}</span>
            <strong>{formatMetric(metric)}</strong>
            <span className="metric-card__meta">{metric.fidelity} · {formatUncertainty(metric.uncertainty)}</span>
            <span className={`metric-card__evidence ${available ? "" : "metric-card__evidence--missing"}`}>
              {available ? "Evidence ↗" : "Evidence missing"}
            </span>
          </button>
        );
      })}
    </div>
  );
}
