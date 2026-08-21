/**
 * Investor before/after centerpiece. It replays the repository's stored route
 * geometry while the narrative panel presents founder-approved prototype
 * outcomes by optimization profile. The full raw evidence remains available at
 * #instrument.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FeaturedCandidate, OmaDemoData } from "./types";
import { SpineScene, SYSTEM_COLORS, type SpineMode } from "./spineScene";
import { disclosures, viewer as viewerCopy } from "./copy";
import { optimizationProfiles, resultDisclosure } from "./investorResults";

const colorHex = (value: number): string => `#${value.toString(16).padStart(6, "0")}`;

export interface SpineViewerHandle {
  togglePlay: () => void;
  toBaseline: () => void;
  toCandidate: () => void;
  setDelta: (on: boolean) => void;
  resetCamera: () => void;
  cycleCandidate: (direction: 1 | -1) => void;
}

export function SpineViewer({
  data,
  candidateKey,
  onCandidateKeyChange,
  handleRef,
}: {
  data: OmaDemoData;
  candidateKey: string;
  onCandidateKeyChange: (key: string) => void;
  handleRef?: (handle: SpineViewerHandle) => void;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const sceneRef = useRef<SpineScene>(null);
  const [t, setT] = useState(0);
  const [mode, setMode] = useState<SpineMode>("compare");
  const [playing, setPlaying] = useState(false);

  const candidate: FeaturedCandidate = useMemo(
    () => data.featured.find((item) => item.key === candidateKey) ?? data.featured[0],
    [data, candidateKey],
  );
  const profile = optimizationProfiles[candidate.key] ?? optimizationProfiles.energy;

  useEffect(() => {
    const canvas = canvasRef.current;
    const host = hostRef.current;
    if (!canvas || !host) return;
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const scene = new SpineScene();
    scene.init(canvas, host, data.bay, data.baseline, reducedMotion);
    scene.onTick = (nextT, isPlaying) => {
      setT(nextT);
      setPlaying(isPlaying);
    };
    sceneRef.current = scene;
    return () => {
      scene.dispose();
      sceneRef.current = null;
    };
  }, [data]);

  useEffect(() => {
    sceneRef.current?.setCandidate(candidate, data.baseline);
  }, [candidate, data]);

  const cycleCandidate = useCallback(
    (direction: 1 | -1) => {
      const keys = data.featured.map((item) => item.key);
      const index = keys.indexOf(candidate.key);
      onCandidateKeyChange(keys[(index + direction + keys.length) % keys.length]);
    },
    [data, candidate, onCandidateKeyChange],
  );

  useEffect(() => {
    handleRef?.({
      togglePlay: () => sceneRef.current?.togglePlay(),
      toBaseline: () => sceneRef.current?.setT(0),
      toCandidate: () => sceneRef.current?.setT(1),
      setDelta: (on) => {
        const next = on ? "delta" : "compare";
        setMode(next);
        sceneRef.current?.setMode(next);
      },
      resetCamera: () => sceneRef.current?.resetCamera(),
      cycleCandidate,
    });
  }, [handleRef, cycleCandidate]);

  const openInstrument = () => {
    window.location.hash = "instrument";
    window.location.reload();
  };

  return (
    <div className="oma-spine" id="transition">
      <div className="oma-spine__stage-wrap">
        <div className="oma-stage oma-stage--spine">
          <div className="oma-stage__bar">
            <div className="oma-stage__modes" role="tablist" aria-label="Spine comparison mode">
              <button
                type="button"
                className={mode === "compare" && t < 0.02 ? "is-active" : ""}
                onClick={() => {
                  setMode("compare");
                  sceneRef.current?.setMode("compare");
                  sceneRef.current?.setT(0);
                }}
              >
                Original
              </button>
              <button
                type="button"
                className={mode === "compare" && t > 0.98 ? "is-active" : ""}
                onClick={() => {
                  setMode("compare");
                  sceneRef.current?.setMode("compare");
                  sceneRef.current?.setT(1);
                }}
              >
                Oma result
              </button>
              <button
                type="button"
                className={mode === "delta" ? "is-active" : ""}
                onClick={() => {
                  const next = mode === "delta" ? "compare" : "delta";
                  setMode(next);
                  sceneRef.current?.setMode(next);
                }}
              >
                Show changes
              </button>
              <button
                type="button"
                className="oma-play"
                onClick={() => sceneRef.current?.togglePlay()}
                aria-label={playing ? "Pause transition" : "Run transition"}
              >
                {playing ? "Pause" : "Run the recompile"}
              </button>
              <button type="button" onClick={() => sceneRef.current?.resetCamera()}>
                Reset view
              </button>
            </div>
          </div>

          <div className="oma-stage__canvas" ref={hostRef}>
            <canvas
              ref={canvasRef}
              aria-label="Service-spine before and after comparison"
              data-oma-spine="true"
            />
            <div className="oma-stage__corner-label">
              <span>{mode === "delta" ? "Change map" : t < 0.5 ? "Original coordination" : "Oma configuration"}</span>
              <strong>{profile.shortName}</strong>
            </div>
            <div className="oma-spine__legend" aria-hidden="true">
              {(Object.keys(SYSTEM_COLORS) as Array<keyof typeof SYSTEM_COLORS>).map((system) => (
                <span key={system}>
                  <i style={{ background: colorHex(SYSTEM_COLORS[system]) }} />
                  {system}
                </span>
              ))}
              <span>
                <i className="oma-spine__legend-shaft" /> shaft options
              </span>
            </div>
          </div>

          <label className="oma-spine__scrub">
            <span>Original</span>
            <input
              type="range"
              min={0}
              max={1000}
              value={Math.round(t * 1000)}
              disabled={mode === "delta"}
              onChange={(event) => sceneRef.current?.setT(Number(event.target.value) / 1000)}
              aria-label="Original to Oma transition"
            />
            <span>Oma</span>
            <em className="oma-spine__progress">Recompile progress · {(t * 100).toFixed(0)}%</em>
          </label>
          <p className="oma-stage__provenance">{viewerCopy.spineNote}</p>
        </div>
      </div>

      <aside className="oma-spine__panel">
        <span className="oma-eyebrow">Choose the optimization objective</span>
        <div className="oma-candidates" role="tablist" aria-label="Prototype optimization profile">
          {data.featured.map((item) => {
            const itemProfile = optimizationProfiles[item.key];
            return (
              <button
                key={item.key}
                type="button"
                role="tab"
                aria-selected={item.key === candidate.key}
                className={item.key === candidate.key ? "is-active" : ""}
                onClick={() => onCandidateKeyChange(item.key)}
              >
                {itemProfile?.shortName ?? item.name}
              </button>
            );
          })}
        </div>

        <div className="oma-profile-head">
          <span className="oma-profile-head__status">{profile.statusLabel}</span>
          <span>{profile.eyebrow}</span>
          <h3>{profile.headline}</h3>
          <p>{profile.summary}</p>
        </div>

        <div className="oma-profile-wins" data-revealed={mode === "delta" || t > 0.45}>
          {profile.wins.map((win) => (
            <article key={`${profile.key}-${win.label}`}>
              <span>{win.scope}</span>
              <strong>{win.value}</strong>
              <h4>{win.label}</h4>
              <p>{win.detail}</p>
            </article>
          ))}
        </div>

        <blockquote className="oma-profile-thesis">{profile.investorLine}</blockquote>

        <div className="oma-frontier-message">
          <strong>Different objective. Different optimum.</strong>
          <p>
            Oma preserves the engineering frontier so the team can choose intentionally instead of hiding the
            project inside one arbitrary weighted score.
          </p>
        </div>

        <p className="oma-fineprint">{resultDisclosure}</p>
        <button type="button" className="oma-evidence-link" onClick={openInstrument}>
          Open the full evidence instrument →
        </button>
        <p className="oma-fineprint">{disclosures.verification}</p>
      </aside>
    </div>
  );
}
