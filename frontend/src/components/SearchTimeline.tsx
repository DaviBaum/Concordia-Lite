import { useEffect, useMemo, useRef, useState } from "react";
import type { RunEvent, RunManifest } from "../types";
import { EmptyState } from "./EmptyState";
import { formatDuration, formatTimestamp, shortId } from "../utils/format";

export function timelineModeLabel(manifest: RunManifest, events: RunEvent[], integrityVerified = false): string {
  const ledger = integrityVerified ? "sealed recorded ledger" : "recorded event projection (integrity unverified)";
  if (manifest.presentation_mode === "cache_hit") {
    return `Cache replay from ${ledger} — originally computed ${formatTimestamp(manifest.cached_at ?? manifest.completed_at)}`;
  }
  if (manifest.presentation_mode === "live") {
    const hasNewEvaluation = events.some((event) => event.type === "fidelity_evaluation_completed");
    return hasNewEvaluation ? `Background recomputation post-completion replay — ${ledger}` : `Background recomputation mode recorded in ${ledger} — no evaluation events stored; not presented as live progress`;
  }
  if (manifest.presentation_mode === "recorded") {
    const speed = manifest.replay_speed === undefined ? "unspecified speed" : `${manifest.replay_speed}×`;
    return `${integrityVerified ? "Sealed recorded ledger" : "Recorded event projection · integrity unverified"} — original wall time ${formatDuration(manifest.recorded_wall_time_s)} — replaying at ${speed}`;
  }
  return "Run mode unavailable — replay or cache provenance was not recorded";
}

export function eventCounts(events: RunEvent[]): Record<string, number> {
  return events.reduce<Record<string, number>>((counts, event) => {
    counts[event.type] = (counts[event.type] ?? 0) + 1;
    return counts;
  }, {});
}

function TimelineRail({ events, visibleCount }: { events: RunEvent[]; visibleCount: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = "#253137";
    context.fillRect(0, 1, canvas.width, 1);
    events.forEach((event, index) => {
      const x = (index / Math.max(1, events.length - 1)) * (canvas.width - 1);
      const visible = index < visibleCount;
      context.globalAlpha = visible ? 0.85 : 0.16;
      context.strokeStyle = event.type === "verification_passed" ? "#d9ff76" : event.type.includes("failed") || event.type.includes("infeasible") ? "#ff6978" : "#69b9ff";
      context.beginPath();
      context.moveTo(x, 1);
      context.lineTo(x, visible ? 18 : 8);
      context.stroke();
    });
    context.globalAlpha = 1;
  }, [events, visibleCount]);
  return <canvas ref={ref} className="event-rail" width="1200" height="30" role="img" aria-label={`${visibleCount} of ${events.length} recorded events visible`} />;
}

export function SearchTimeline({ manifest, events, integrityVerified = false }: { manifest: RunManifest; events: RunEvent[]; integrityVerified?: boolean }) {
  const ordered = useMemo(() => [...events].sort((a, b) => a.timestamp.localeCompare(b.timestamp)), [events]);
  const [visibleCount, setVisibleCount] = useState(ordered.length);
  const counts = useMemo(() => eventCounts(ordered.slice(0, visibleCount)), [ordered, visibleCount]);
  const eventTypes = [
    ["candidate_proposed", "Proposals"],
    ["candidate_screened_infeasible", "Screened infeasible"],
    ["candidate_repaired", "Repairs"],
    ["cache_hit", "Cache hits"],
    ["candidate_promoted", "Promotions"],
    ["verification_passed", "Verified"],
    ["verification_failed", "Verification failed"],
  ] as const;

  if (ordered.length === 0) return <EmptyState title="No recorded event ledger supplied" detail="Search progress and event counts cannot be reconstructed. No animated computation will be shown." tone="error" />;

  return (
    <section className="timeline-layout">
      <div className="panel timeline-hero">
        <div className="timeline-mode"><span className={`live-dot live-dot--${manifest.presentation_mode}`} />{timelineModeLabel(manifest, events, integrityVerified)}</div>
        <div className="timeline-counts">
          <div><span>F1 engineering-feasible rows</span><strong>{manifest.actual_counts?.engineering_feasible_candidates === undefined ? "unavailable" : manifest.actual_counts.engineering_feasible_candidates.toLocaleString()}</strong></div>
          {eventTypes.map(([type, label]) => <div key={type}><span>{label}</span><strong>{(counts[type] ?? 0).toLocaleString()}</strong></div>)}
        </div>
        <label className="replay-control">
          <span>Recorded event <strong>{visibleCount.toLocaleString()}</strong> of {ordered.length.toLocaleString()}</span>
          <input type="range" min="1" max={ordered.length} value={Math.max(1, visibleCount)} onChange={(event) => setVisibleCount(Number(event.target.value))} aria-label="Timeline replay position" />
        </label>
        <TimelineRail events={ordered} visibleCount={visibleCount} />
      </div>
      <div className="panel event-ledger">
        <div className="panel-heading"><div><span className="eyebrow">{integrityVerified ? "Sealed recorded ledger" : "Recorded event projection · integrity unverified"}</span><h2>Event ledger</h2></div><span className="panel-count">{visibleCount}</span></div>
        <ol className="event-list">
          {ordered.slice(Math.max(0, visibleCount - 14), visibleCount).reverse().map((event) => (
            <li key={event.event_id}>
              <span className={`event-icon event-icon--${event.type}`} />
              <div><strong>{event.type.replaceAll("_", " ")}</strong><span>{formatTimestamp(event.timestamp)}{event.candidate_id ? ` · ${shortId(event.candidate_id)}` : ""}</span></div>
              <code>{event.event_id}</code>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
