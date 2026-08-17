import { useEffect, useMemo, useRef, useState } from "react";
import type { Candidate, MetricValue } from "../types";
import { CandidateStatus, VerificationBadge } from "./StatusPill";
import { EmptyState } from "./EmptyState";
import { formatMetric, formatUncertainty, shortId } from "../utils/format";

interface ParetoUniverseProps {
  candidates: Candidate[];
  baselineCandidateId: string;
  selectedCandidateId?: string;
  focusedCandidateId: string;
  onFocusCandidate: (candidateId: string) => void;
  onOpenEvidence: (evidenceId: string) => void;
}

interface PlotPoint {
  candidate: Candidate;
  x: number;
  y: number;
  px: number;
  py: number;
}

const colors: Record<string, string> = {
  proposed: "#738087",
  duplicate: "#566166",
  screened_infeasible: "#db5b68",
  solver_failed: "#ad5660",
  repaired: "#e8ae4d",
  feasible: "#6bc7b4",
  dominated: "#637078",
  pareto: "#8b7cf6",
  promoted: "#65b6ff",
  verification_failed: "#ff6675",
  verified_finalist: "#d9ff76",
};

function interval(metric: MetricValue): [number, number] | undefined {
  if (typeof metric.uncertainty === "number") return [metric.value - metric.uncertainty, metric.value + metric.uncertainty];
  if (metric.uncertainty) return [metric.uncertainty.lower, metric.uncertainty.upper];
  return undefined;
}

const unsupportedProxy = (metric?: MetricValue): boolean => Boolean(
  metric && `${metric.label} ${metric.model_scope}`.toLowerCase().includes("unsupported"),
);

export function calculatePlotPoints(
  candidates: Candidate[],
  xKey: string,
  yKey: string,
  width = 920,
  height = 410,
): PlotPoint[] {
  const eligible = candidates.filter((candidate) => candidate.metrics[xKey] && candidate.metrics[yKey]);
  if (eligible.length === 0) return [];
  if (new Set(eligible.map((candidate) => candidate.metrics[xKey].unit)).size !== 1) return [];
  if (new Set(eligible.map((candidate) => candidate.metrics[yKey].unit)).size !== 1) return [];
  const xValues = eligible.map((candidate) => candidate.metrics[xKey].value);
  const yValues = eligible.map((candidate) => candidate.metrics[yKey].value);
  const xMin = Math.min(...xValues);
  const xMax = Math.max(...xValues);
  const yMin = Math.min(...yValues);
  const yMax = Math.max(...yValues);
  const xSpan = xMax - xMin || 1;
  const ySpan = yMax - yMin || 1;
  const margin = { left: 66, right: 24, top: 26, bottom: 52 };
  return eligible.map((candidate) => {
    const x = candidate.metrics[xKey].value;
    const y = candidate.metrics[yKey].value;
    return {
      candidate,
      x,
      y,
      px: margin.left + ((x - xMin) / xSpan) * (width - margin.left - margin.right),
      py: height - margin.bottom - ((y - yMin) / ySpan) * (height - margin.top - margin.bottom),
    };
  });
}

export function ParetoUniverse({ candidates, baselineCandidateId, selectedCandidateId, focusedCandidateId, onFocusCandidate, onOpenEvidence }: ParetoUniverseProps) {
  const metricKeys = useMemo(() => {
    const counts = new Map<string, number>();
    for (const candidate of candidates) for (const key of Object.keys(candidate.metrics)) counts.set(key, (counts.get(key) ?? 0) + 1);
    return Array.from(counts).filter(([, count]) => count > 0).map(([key]) => key);
  }, [candidates]);
  const supportedMetricKeys = metricKeys.filter((key) => !candidates.some((candidate) => unsupportedProxy(candidate.metrics[key])));
  const preferredX = ["annual_distribution_energy", "distribution_energy", "ventilation_route_length", "usable_area"]
    .find((key) => supportedMetricKeys.includes(key)) ?? supportedMetricKeys[0] ?? metricKeys[0] ?? "";
  const preferredY = ["usable_area", "penetration_count", "pump_energy", "fan_energy", "feeder_loss_energy"]
    .find((key) => key !== preferredX && supportedMetricKeys.includes(key))
    ?? supportedMetricKeys.find((key) => key !== preferredX)
    ?? metricKeys.find((key) => key !== preferredX)
    ?? preferredX;
  const [xKey, setXKey] = useState(preferredX);
  const [yKey, setYKey] = useState(preferredY);
  const [statusFilter, setStatusFilter] = useState("all");
  const [focusId, setFocusId] = useState(focusedCandidateId);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const filtered = useMemo(() => statusFilter === "all" ? candidates : candidates.filter((candidate) => candidate.status === statusFilter), [candidates, statusFilter]);
  const points = useMemo(() => calculatePlotPoints(filtered, xKey, yKey), [filtered, xKey, yKey]);
  const focused = candidates.find((candidate) => candidate.candidate_id === focusedCandidateId)
    ?? candidates.find((candidate) => candidate.candidate_id === selectedCandidateId)
    ?? candidates.find((candidate) => candidate.candidate_id === baselineCandidateId)
    ?? candidates[0];
  const xRepresentative = candidates.find((item) => item.metrics[xKey])?.metrics[xKey];
  const yRepresentative = candidates.find((item) => item.metrics[yKey])?.metrics[yKey];
  const statuses = Array.from(new Set(candidates.map((candidate) => candidate.status))).sort();

  useEffect(() => {
    if (!metricKeys.includes(xKey)) setXKey(preferredX);
    if (!metricKeys.includes(yKey)) setYKey(preferredY);
  }, [metricKeys, preferredX, preferredY, xKey, yKey]);

  useEffect(() => setFocusId(focusedCandidateId), [focusedCandidateId]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;
    const width = canvas.width;
    const height = canvas.height;
    const xUnit = points[0]?.candidate.metrics[xKey].unit ?? "";
    const yUnit = points[0]?.candidate.metrics[yKey].unit ?? "";
    context.clearRect(0, 0, width, height);
    context.fillStyle = "#0c1114";
    context.fillRect(0, 0, width, height);
    context.strokeStyle = "#263139";
    context.lineWidth = 1;
    context.font = "11px ui-monospace, SFMono-Regular, Consolas, monospace";
    context.fillStyle = "#8d9ba3";
    for (let step = 0; step <= 5; step += 1) {
      const px = 66 + step * ((width - 90) / 5);
      const py = 26 + step * ((height - 78) / 5);
      context.beginPath(); context.moveTo(px, 26); context.lineTo(px, height - 52); context.stroke();
      context.beginPath(); context.moveTo(66, py); context.lineTo(width - 24, py); context.stroke();
    }
    let xMin = Number.POSITIVE_INFINITY;
    let xMax = Number.NEGATIVE_INFINITY;
    let yMin = Number.POSITIVE_INFINITY;
    let yMax = Number.NEGATIVE_INFINITY;
    for (const point of points) {
      xMin = Math.min(xMin, point.x);
      xMax = Math.max(xMax, point.x);
      yMin = Math.min(yMin, point.y);
      yMax = Math.max(yMax, point.y);
    }
    const xScale = (width - 90) / ((xMax - xMin) || 1);
    const yScale = (height - 78) / ((yMax - yMin) || 1);
    if (points.length > 0) {
      context.fillText(`${xMin.toLocaleString()} ${xUnit}`, 66, height - 28);
      context.textAlign = "right";
      context.fillText(`${xMax.toLocaleString()} ${xUnit}`, width - 24, height - 28);
      context.textAlign = "left";
      context.fillText(`${yMax.toLocaleString()} ${yUnit}`, 8, 20);
      context.fillText(`${yMin.toLocaleString()} ${yUnit}`, 8, height - 52);
    }
    for (const point of points) {
      const xMetric = point.candidate.metrics[xKey];
      const yMetric = point.candidate.metrics[yKey];
      const xInterval = interval(xMetric);
      const yInterval = interval(yMetric);
      const isSelected = point.candidate.candidate_id === selectedCandidateId;
      const isBaseline = point.candidate.candidate_id === baselineCandidateId;
      context.globalAlpha = point.candidate.status === "dominated" ? 0.45 : 0.92;
      if (xInterval || yInterval) {
        context.strokeStyle = "#819098";
        context.lineWidth = 1;
        if (xInterval) {
          context.beginPath();
          context.moveTo(point.px - (point.x - xInterval[0]) * xScale, point.py);
          context.lineTo(point.px + (xInterval[1] - point.x) * xScale, point.py);
          context.stroke();
        }
        if (yInterval) {
          context.beginPath();
          context.moveTo(point.px, point.py + (point.y - yInterval[0]) * yScale);
          context.lineTo(point.px, point.py - (yInterval[1] - point.y) * yScale);
          context.stroke();
        }
      }
      context.beginPath();
      context.arc(point.px, point.py, isSelected ? 6 : 3.5, 0, Math.PI * 2);
      context.fillStyle = colors[point.candidate.status] ?? "#91a0a8";
      context.fill();
      if (isSelected || isBaseline) {
        context.strokeStyle = isBaseline ? "#ffffff" : "#d9ff76";
        context.lineWidth = 2;
        context.stroke();
      }
    }
    context.globalAlpha = 1;
  }, [points, xKey, yKey, candidates, selectedCandidateId, baselineCandidateId]);

  if (metricKeys.length === 0) return <EmptyState title="No candidate metric table" detail="The Pareto universe requires stored numerical metric objects. No decorative points will be rendered." tone="error" />;

  return (
    <section className="pareto-layout">
      <div className="panel pareto-panel">
        <div className="panel-heading panel-heading--wrap">
          <div><span className="eyebrow">Every stored candidate</span><h2>Pareto universe</h2></div>
          <div className="plot-controls">
            <label className="control control--compact"><span>X axis</span><select value={xKey} onChange={(event) => setXKey(event.target.value)}>{metricKeys.map((key) => <option value={key} key={key}>{candidates.find((item) => item.metrics[key])?.metrics[key].label ?? key}</option>)}</select></label>
            <label className="control control--compact"><span>Y axis</span><select value={yKey} onChange={(event) => setYKey(event.target.value)}>{metricKeys.map((key) => <option value={key} key={key}>{candidates.find((item) => item.metrics[key])?.metrics[key].label ?? key}</option>)}</select></label>
            <label className="control control--compact"><span>Status</span><select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="all">All statuses</option>{statuses.map((status) => <option key={status} value={status}>{status.replaceAll("_", " ")}</option>)}</select></label>
            <form className="focus-candidate" onSubmit={(event) => { event.preventDefault(); if (candidates.some((item) => item.candidate_id === focusId)) onFocusCandidate(focusId); }}>
              <label className="control control--compact"><span>Focus candidate</span><input aria-label="Focus Pareto candidate" value={focusId} onChange={(event) => setFocusId(event.target.value)} /></label>
              <button type="submit" className="toggle" disabled={!candidates.some((item) => item.candidate_id === focusId)}>Load</button>
            </form>
          </div>
        </div>
        <div className={`axis-scope ${unsupportedProxy(xRepresentative) || unsupportedProxy(yRepresentative) ? "axis-scope--warning" : ""}`} role="status">
          <strong>Stored axis scope</strong>
          <span>X: {xRepresentative?.model_scope ?? "unavailable"}</span>
          <span>Y: {yRepresentative?.model_scope ?? "unavailable"}</span>
          {(unsupportedProxy(xRepresentative) || unsupportedProxy(yRepresentative)) && <b>Unsupported proxy selected - not a headline claim</b>}
        </div>
        <div className="canvas-wrap">
          <canvas
            ref={canvasRef}
            className="pareto-canvas"
            width="920"
            height="410"
            role="img"
            aria-label={`Candidate plot of ${xKey} against ${yKey}; ${points.length} stored candidates visible`}
            onClick={(event) => {
              const canvas = canvasRef.current;
              if (!canvas) return;
              const rect = canvas.getBoundingClientRect();
              const clickX = (event.clientX - rect.left) * (canvas.width / rect.width);
              const clickY = (event.clientY - rect.top) * (canvas.height / rect.height);
              const closest = points.reduce<{ point: PlotPoint; distance: number } | null>((current, point) => {
                const distance = Math.hypot(point.px - clickX, point.py - clickY);
                return !current || distance < current.distance ? { point, distance } : current;
              }, null);
              if (closest && closest.distance <= 14) onFocusCandidate(closest.point.candidate.candidate_id);
            }}
          />
          {points.length === 0 && <div className="canvas-empty">No candidates have both selected metrics under this filter.</div>}
        </div>
        <div className="plot-footer"><span>{points.length.toLocaleString()} / {candidates.length.toLocaleString()} candidate rows</span><span>Lime outline = stored selected finalist · white outline = baseline · whiskers = stored uncertainty</span></div>
      </div>
      {focused && (
        <aside className="panel candidate-inspector">
          <span className="eyebrow">{focused.candidate_id === selectedCandidateId ? "Selected finalist" : focused.candidate_id === baselineCandidateId ? "Focused baseline" : "Focused point"}</span>
          <h2>{shortId(focused.candidate_id, 18)}</h2>
          <div className="candidate-inspector__badges"><CandidateStatus status={focused.status} /><VerificationBadge status={focused.verification_status} /></div>
          <dl>
            <div><dt>Fidelity</dt><dd>{focused.fidelity}</dd></div>
            <div><dt>Topology family</dt><dd>{focused.topology_family}</dd></div>
            <div><dt>Parent</dt><dd>{focused.parent_id ? shortId(focused.parent_id) : "Root / unavailable"}</dd></div>
          </dl>
          <div className="candidate-metrics">
            {Object.entries(focused.metrics).map(([key, metric]) => (
              <button type="button" key={key} onClick={() => onOpenEvidence(metric.evidence_id)}>
                <span>{metric.label}</span><strong>{formatMetric(metric)}</strong><small>{metric.model_scope} · {formatUncertainty(metric.uncertainty)} · evidence ↗</small>
              </button>
            ))}
          </div>
        </aside>
      )}
    </section>
  );
}
