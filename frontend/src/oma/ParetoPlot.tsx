/** Restrained interactive scatter of the 39 stored Pareto members (real data only). */

import { useMemo, useState } from "react";
import type { OmaDemoData, ParetoPoint } from "./types";

export function ParetoPlot({ data, focusedCandidateId, onFocus }: {
  data: OmaDemoData;
  focusedCandidateId?: string;
  onFocus?: (candidateId: string) => void;
}) {
  const [hover, setHover] = useState<ParetoPoint>();
  const points = data.pareto_points;
  const baseline = data.baseline.metrics;
  const layout = useMemo(() => {
    const xs = points.map((p) => p.energy_kwh).concat(baseline.annual_distribution_energy.value);
    const ys = points.map((p) => p.cost_eur).concat(baseline.modeled_cost.value);
    const xLo = Math.min(...xs);
    const xHi = Math.max(...xs);
    const yLo = Math.min(...ys);
    const yHi = Math.max(...ys);
    const xPad = (xHi - xLo) * 0.1 || 1;
    const yPad = (yHi - yLo) * 0.1 || 1;
    return { xLo: xLo - xPad, xHi: xHi + xPad, yLo: yLo - yPad, yHi: yHi + yPad };
  }, [points, baseline]);

  const W = 760;
  const H = 420;
  const ML = 78;
  const MB = 52;
  const MT = 16;
  const MR = 20;
  const sx = (v: number) => ML + ((v - layout.xLo) / (layout.xHi - layout.xLo)) * (W - ML - MR);
  const sy = (v: number) => H - MB - ((v - layout.yLo) / (layout.yHi - layout.yLo)) * (H - MT - MB);
  const ticks = (lo: number, hi: number) => Array.from({ length: 5 }, (_, i) => lo + ((hi - lo) * i) / 4);
  const featuredIds = new Set(data.featured.map((f) => f.candidate_id));
  const bx = sx(baseline.annual_distribution_energy.value);
  const by = sy(baseline.modeled_cost.value);

  return (
    <figure className="oma-pareto">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Stored Pareto front: modeled distribution energy versus modeled cost proxy">
        {ticks(layout.xLo, layout.xHi).map((v) => (
          <g key={`x${v}`}>
            <line x1={sx(v)} x2={sx(v)} y1={MT} y2={H - MB} className="oma-pareto__grid" />
            <text x={sx(v)} y={H - MB + 20} textAnchor="middle" className="oma-pareto__tick">{v.toFixed(0)}</text>
          </g>
        ))}
        {ticks(layout.yLo, layout.yHi).map((v) => (
          <g key={`y${v}`}>
            <line x1={ML} x2={W - MR} y1={sy(v)} y2={sy(v)} className="oma-pareto__grid" />
            <text x={ML - 8} y={sy(v) + 4} textAnchor="end" className="oma-pareto__tick">{v.toFixed(0)}</text>
          </g>
        ))}
        <text x={(ML + W - MR) / 2} y={H - 10} textAnchor="middle" className="oma-pareto__axis">Modeled distribution energy (kWh/yr)</text>
        <text x={16} y={(MT + H - MB) / 2} textAnchor="middle" className="oma-pareto__axis" transform={`rotate(-90 16 ${(MT + H - MB) / 2})`}>Modeled cost proxy (EUR)</text>
        <g>
          <line x1={bx - 9} x2={bx + 9} y1={by} y2={by} className="oma-pareto__baseline-mark" />
          <line x1={bx} x2={bx} y1={by - 9} y2={by + 9} className="oma-pareto__baseline-mark" />
          <text x={bx + 12} y={by - 8} className="oma-pareto__label">baseline</text>
        </g>
        {points.map((point) => {
          const featured = featuredIds.has(point.candidate_id);
          const focused = point.candidate_id === focusedCandidateId;
          return (
            <circle
              key={point.candidate_id}
              cx={sx(point.energy_kwh)}
              cy={sy(point.cost_eur)}
              r={focused ? 9 : featured ? 7 : 4.5}
              className={`oma-pareto__dot ${featured ? "oma-pareto__dot--featured" : ""} ${focused ? "oma-pareto__dot--focused" : ""}`}
              tabIndex={0}
              role="button"
              aria-label={`Pareto member ${point.candidate_id.slice(10, 22)}, ${point.energy_kwh.toFixed(0)} kilowatt hours, ${point.cost_eur.toFixed(0)} euro proxy`}
              onMouseEnter={() => setHover(point)}
              onMouseLeave={() => setHover(undefined)}
              onFocus={() => setHover(point)}
              onBlur={() => setHover(undefined)}
              onClick={() => onFocus?.(point.candidate_id)}
            />
          );
        })}
      </svg>
      {hover && (
        <div className="oma-pareto__tip" role="status">
          <code>{hover.candidate_id.slice(0, 22)}…</code>
          <span>{hover.energy_kwh.toFixed(1)} kWh/yr · {hover.cost_eur.toFixed(0)} EUR proxy · {hover.carbon_kg.toFixed(0)} kgCO₂e · {hover.penetrations} penetration{hover.penetrations === 1 ? "" : "s"}</span>
        </div>
      )}
      <figcaption>
        All 39 stored Pareto members from the sealed run — no synthetic points. Members that differ only in
        other objectives share identical modeled energy/cost values and overlap exactly ({new Set(points.map((p) => `${p.energy_kwh.toFixed(2)}|${p.cost_eur.toFixed(2)}`)).size} distinct
        positions). Larger dots are the candidates featured above; the cross is the baseline.
      </figcaption>
    </figure>
  );
}
