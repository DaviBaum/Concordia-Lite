import { useId, useMemo, useState } from "react";
import type {
  BrowserGeometryAsset,
  Candidate,
  GeometryArtifact,
  GeometryElement,
  GeometryPoint,
  HeatmapMode,
  LayerDefinition,
  ViewMode,
} from "../types";
import { CapabilityBadge, CandidateStatus, VerificationBadge } from "./StatusPill";
import { EmptyState } from "./EmptyState";
import { GlbViewport } from "./GlbViewport";

interface BuildingXrayProps {
  baseline: Candidate;
  candidate: Candidate;
  candidates: Candidate[];
  layers: LayerDefinition[];
  baselineGeometry?: BrowserGeometryAsset;
  onSelectCandidate: (candidateId: string) => void;
  onOpenEvidence: (evidenceId: string) => void;
}

type Phase = "before" | "after";

const pointsAttribute = (points: GeometryPoint[]): string => points.map(({ x, y }) => `${x},${y}`).join(" ");

const heatValue = (element: GeometryElement, heatmap: HeatmapMode): number | undefined => {
  if (heatmap === "congestion") return element.congestion;
  if (heatmap === "clearance") return element.clearance;
  if (heatmap === "shadow_price") return element.shadow_price;
  return undefined;
};

const heatColor = (value: number): string => {
  const normalized = Math.max(0, Math.min(1, value));
  const hue = (1 - normalized) * 150;
  return `hsl(${hue} 78% 55%)`;
};

function SystemScene({
  geometry,
  layers,
  enabledLayers,
  floor,
  phase,
  shellOpacity,
  exploded,
  heatmap,
  selectedElementId,
  onSelectElement,
  clip,
  muted,
}: {
  geometry: GeometryArtifact;
  layers: LayerDefinition[];
  enabledLayers: Set<string>;
  floor: string;
  phase: Phase;
  shellOpacity: number;
  exploded: boolean;
  heatmap: HeatmapMode;
  selectedElementId?: string;
  onSelectElement: (element: GeometryElement) => void;
  clip?: string;
  muted?: boolean;
}) {
  const layerMap = new Map(layers.map((layer) => [layer.id, layer]));
  return (
    <g clipPath={clip} className={muted ? "scene-phase scene-phase--muted" : "scene-phase"}>
      {geometry.shell && (
        <polygon
          points={pointsAttribute(geometry.shell)}
          className="building-shell"
          style={{ opacity: shellOpacity }}
        />
      )}
      {geometry.elements.map((element, index) => {
        const points = phase === "before" ? element.before : element.after;
        if (!points || !enabledLayers.has(element.layer_id) || (floor !== "all" && element.floor !== floor)) return null;
        const layer = layerMap.get(element.layer_id);
        const storedHeat = heatValue(element, heatmap);
        const stroke = storedHeat !== undefined ? heatColor(storedHeat) : layer?.color ?? "#b3bec4";
        const explodedOffset = exploded ? (Array.from(enabledLayers).indexOf(element.layer_id) + 1) * -8 : 0;
        return (
          <polyline
            key={`${phase}-${element.element_id}`}
            points={pointsAttribute(points)}
            transform={`translate(0 ${explodedOffset})`}
            className={`system-element ${selectedElementId === element.element_id ? "system-element--selected" : ""} ${phase === "before" ? "system-element--before" : ""}`}
            style={{ stroke }}
            tabIndex={0}
            role="button"
            aria-label={`${element.label}, ${phase}, ${layer?.label ?? element.layer_id}`}
            onClick={() => onSelectElement(element)}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                onSelectElement(element);
              }
            }}
            vectorEffect="non-scaling-stroke"
            data-index={index}
          />
        );
      })}
    </g>
  );
}

function BuildingSvg({
  geometry,
  layers,
  enabledLayers,
  floor,
  mode,
  split,
  xray,
  exploded,
  heatmap,
  selectedElement,
  onSelectElement,
  label,
}: {
  geometry: GeometryArtifact;
  layers: LayerDefinition[];
  enabledLayers: Set<string>;
  floor: string;
  mode: Exclude<ViewMode, "side_by_side">;
  split: number;
  xray: boolean;
  exploded: boolean;
  heatmap: HeatmapMode;
  selectedElement?: GeometryElement;
  onSelectElement: (element: GeometryElement) => void;
  label: string;
}) {
  const clipId = useId().replaceAll(":", "");
  const [minX, minY, width, height] = geometry.view_box;
  const splitWidth = width * (split / 100);
  const common = {
    geometry,
    layers,
    enabledLayers,
    floor,
    shellOpacity: xray ? 0.12 : 0.5,
    exploded,
    heatmap,
    selectedElementId: selectedElement?.element_id,
    onSelectElement,
  };
  return (
    <svg
      className="building-svg"
      viewBox={geometry.view_box.join(" ")}
      role="img"
      aria-label={label}
      preserveAspectRatio="xMidYMid meet"
    >
      <defs>
        <pattern id={`${clipId}-grid`} width="32" height="32" patternUnits="userSpaceOnUse">
          <path d="M 32 0 L 0 0 0 32" className="scene-grid" fill="none" />
        </pattern>
        <clipPath id={`${clipId}-split`}>
          <rect x={minX} y={minY} width={splitWidth} height={height} />
        </clipPath>
      </defs>
      <rect x={minX} y={minY} width={width} height={height} fill={`url(#${clipId}-grid)`} />
      {mode === "original" && <SystemScene {...common} phase="before" />}
      {mode === "optimized" && <SystemScene {...common} phase="after" />}
      {mode === "overlay" && (
        <>
          <SystemScene {...common} phase="before" muted />
          <SystemScene {...common} phase="after" />
        </>
      )}
      {mode === "split" && (
        <>
          <SystemScene {...common} phase="after" muted />
          <SystemScene {...common} phase="before" clip={`url(#${clipId}-split)`} />
          <line x1={minX + splitWidth} x2={minX + splitWidth} y1={minY} y2={minY + height} className="split-line" />
        </>
      )}
    </svg>
  );
}

function DetailList({ label, values }: { label: string; values?: string[] }) {
  return (
    <div className="element-detail__item">
      <dt>{label}</dt>
      <dd>{values && values.length > 0 ? values.join(" · ") : "Not recorded"}</dd>
    </div>
  );
}

export function BuildingXray({ baseline, candidate, candidates, layers, baselineGeometry, onSelectCandidate, onOpenEvidence }: BuildingXrayProps) {
  const [enabledLayers, setEnabledLayers] = useState(() => new Set(layers.filter((layer) => layer.capability !== "not_modeled").map((layer) => layer.id)));
  const [viewMode, setViewMode] = useState<ViewMode>("overlay");
  const [split, setSplit] = useState(50);
  const [xray, setXray] = useState(true);
  const [exploded, setExploded] = useState(false);
  const [floor, setFloor] = useState("all");
  const [heatmap, setHeatmap] = useState<HeatmapMode>("none");
  const [selectedElement, setSelectedElement] = useState<GeometryElement>();
  const geometry = candidate.geometry;
  const sourceGeometry = baselineGeometry ?? baseline.geometry?.browser_asset;
  const availableFloors = geometry?.floors ?? [];
  const heatmapAvailable = useMemo(
    () => heatmap === "none" || Boolean(geometry?.elements.some((element) => heatValue(element, heatmap) !== undefined)),
    [geometry, heatmap],
  );

  const toggleLayer = (id: string) => {
    setEnabledLayers((current) => {
      const next = new Set(current);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };

  return (
    <section className="building-workspace">
      <aside className="layer-panel panel">
        <div className="panel-heading">
          <div><span className="eyebrow">Model scope</span><h2>Systems</h2></div>
          <span className="panel-count">{enabledLayers.size}/{layers.length}</span>
        </div>
        <div className="layer-list">
          {layers.length === 0 ? <p className="muted">No layer manifest was stored.</p> : layers.map((layer) => (
            <label className={`layer-row ${layer.capability === "not_modeled" ? "layer-row--unavailable" : ""}`} key={layer.id}>
              <input
                type="checkbox"
                checked={enabledLayers.has(layer.id)}
                onChange={() => toggleLayer(layer.id)}
                disabled={layer.capability === "not_modeled"}
              />
              <span className="layer-swatch" style={{ backgroundColor: layer.color }} aria-hidden="true" />
              <span className="layer-label">{layer.label}</span>
              <CapabilityBadge capability={layer.capability} />
            </label>
          ))}
        </div>
        <div className="layer-panel__note">
          Capability labels describe this run’s declared model scope—not whole-building validation.
        </div>
      </aside>

      <div className="scene-column">
        <div className="source-model-stage panel">
          {sourceGeometry ? (
            <GlbViewport asset={sourceGeometry} identity={baseline.candidate_id} />
          ) : (
            <EmptyState
              eyebrow="Source federation GLB unavailable"
              title="No browser model was packaged"
              detail="This run does not expose a stored GLB artifact URL. The interface will not replace it with a decorative or inferred model."
              tone="error"
            />
          )}
        </div>
        <div className="scene-toolbar panel">
          <span className="scene-toolbar__scope">Analytical candidate diff controls</span>
          <label className="control control--candidate">
            <span>Comparison candidate</span>
            <select value={candidate.candidate_id} onChange={(event) => onSelectCandidate(event.target.value)}>
              {candidates.map((item) => <option key={item.candidate_id} value={item.candidate_id}>{item.candidate_id} · {item.status}</option>)}
            </select>
          </label>
          <div className="segmented" aria-label="Comparison view">
            {(["overlay", "split", "side_by_side", "original", "optimized"] as ViewMode[]).map((mode) => (
              <button key={mode} type="button" className={viewMode === mode ? "is-active" : ""} onClick={() => setViewMode(mode)}>
                {mode.replaceAll("_", " ")}
              </button>
            ))}
          </div>
          <label className="control control--compact"><span>Floor</span><select value={floor} onChange={(event) => setFloor(event.target.value)}><option value="all">All floors</option>{availableFloors.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
          <label className="control control--compact"><span>Field</span><select value={heatmap} onChange={(event) => setHeatmap(event.target.value as HeatmapMode)}><option value="none">Discipline</option><option value="congestion">Congestion</option><option value="clearance">Clearance</option><option value="shadow_price">Shadow price</option></select></label>
          <button className={`toggle ${xray ? "is-active" : ""}`} type="button" onClick={() => setXray((value) => !value)} aria-pressed={xray}>X-ray</button>
          <button className={`toggle ${exploded ? "is-active" : ""}`} type="button" onClick={() => setExploded((value) => !value)} aria-pressed={exploded}>Explode</button>
        </div>

        <div className="scene-stage panel">
          <div className="scene-stage__meta">
            <div><span className="eyebrow">Candidate analytical geometry</span><strong>{candidate.candidate_id}</strong></div>
            <div className="scene-stage__badges"><CandidateStatus status={candidate.status} /><VerificationBadge status={candidate.verification_status} /></div>
          </div>
          {!geometry ? (
            <EmptyState
              eyebrow="Geometry artifact unavailable"
              title="This candidate cannot be drawn"
              detail="No stored geometry payload was supplied. Concordia-Lite will not substitute a decorative building or infer geometry from metrics."
              tone="error"
            />
          ) : geometry.elements.length === 0 ? (
            <EmptyState title="No analytical candidate diff geometry" detail={geometry.reason ?? "The source GLB is a baseline visualization only; no selectable optimization-diff elements were stored for this candidate."} tone="error" />
          ) : (
            <>
              {!heatmapAvailable && (
                <div className="scene-warning" role="status">No stored {heatmap.replaceAll("_", " ")} field exists for this candidate. Discipline colors remain visible.</div>
              )}
              {viewMode === "side_by_side" ? (
                <div className="side-by-side">
                  <figure><figcaption>Original · {baseline.candidate_id}</figcaption><BuildingSvg geometry={geometry} layers={layers} enabledLayers={enabledLayers} floor={floor} mode="original" split={split} xray={xray} exploded={exploded} heatmap={heatmapAvailable ? heatmap : "none"} selectedElement={selectedElement} onSelectElement={setSelectedElement} label="Original building systems" /></figure>
                  <figure><figcaption>Selected · {candidate.candidate_id}</figcaption><BuildingSvg geometry={geometry} layers={layers} enabledLayers={enabledLayers} floor={floor} mode="optimized" split={split} xray={xray} exploded={exploded} heatmap={heatmapAvailable ? heatmap : "none"} selectedElement={selectedElement} onSelectElement={setSelectedElement} label="Selected candidate building systems" /></figure>
                </div>
              ) : (
                <BuildingSvg geometry={geometry} layers={layers} enabledLayers={enabledLayers} floor={floor} mode={viewMode} split={split} xray={xray} exploded={exploded} heatmap={heatmapAvailable ? heatmap : "none"} selectedElement={selectedElement} onSelectElement={setSelectedElement} label={`${viewMode.replaceAll("_", " ")} building comparison`} />
              )}
              {viewMode === "split" && <label className="split-control"><span>Original</span><input type="range" min="0" max="100" value={split} onChange={(event) => setSplit(Number(event.target.value))} aria-label="Before and after split position" /><span>Selected</span></label>}
              <div className="scene-legend"><span><i className="legend-line legend-line--before" /> Original geometry</span><span><i className="legend-line" /> Selected geometry</span>{heatmap !== "none" && heatmapAvailable && <span className="heat-legend">Stored field scale <i /> low <i /> high</span>}</div>
            </>
          )}
        </div>

        <section className="element-detail panel" aria-live="polite">
          <div className="panel-heading"><div><span className="eyebrow">Semantic selection</span><h2>{selectedElement?.label ?? "Select an element"}</h2></div>{selectedElement && <code>{selectedElement.stable_id}</code>}</div>
          {!selectedElement ? <p className="muted">Select a route or element in the X-ray to open identity, lineage, quantities, constraints, and evidence.</p> : (
            <>
              <dl className="element-detail__grid">
                <div className="element-detail__item"><dt>Stable ID</dt><dd>{selectedElement.stable_id}</dd></div>
                <div className="element-detail__item"><dt>Source IFC GUID</dt><dd>{selectedElement.source_ifc_guid ?? "Not imported / unavailable"}</dd></div>
                <div className="element-detail__item"><dt>Why it changed</dt><dd>{selectedElement.why_changed ?? "No change rationale recorded"}</dd></div>
                <DetailList label="Lineage" values={selectedElement.lineage} />
                <DetailList label="Connected systems" values={selectedElement.connected_systems} />
                <DetailList label="Quantities" values={selectedElement.quantities} />
                <DetailList label="Cost / carbon" values={selectedElement.cost_carbon_contribution} />
                <DetailList label="Affected constraints" values={selectedElement.affected_constraints} />
                <DetailList label="Analyses" values={selectedElement.analyses} />
              </dl>
              <div className="element-detail__actions">
                {selectedElement.evidence_ids && selectedElement.evidence_ids.length > 0 ? selectedElement.evidence_ids.map((id) => <button className="text-button" type="button" key={id} onClick={() => onOpenEvidence(id)}>Open evidence {id} ↗</button>) : <span className="danger-text">No element evidence links recorded.</span>}
              </div>
            </>
          )}
        </section>
      </div>
    </section>
  );
}
