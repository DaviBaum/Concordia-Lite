/** The Oma investor experience: cinematic, local-first, presenter-ready. */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { OmaDemoData } from "./types";
import { hero, positioning, viewer as viewerCopy } from "./copy";
import { FederationViewer, type FederationMode } from "./FederationViewer";
import { SpineViewer, type SpineViewerHandle } from "./SpineViewer";
import { ParetoPlot } from "./ParetoPlot";
import {
  ArchitectureDiagram,
  ClosingSection,
  FrontierHighlights,
  MoatSection,
  SearchFunnel,
} from "./sections";

interface PresenterStep {
  id: string;
  title: string;
  cue: string;
  apply?: () => void;
}

function scrollToSection(id: string): void {
  document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
}

export function OmaPage({ data }: { data: OmaDemoData }) {
  const [federationMode, setFederationMode] = useState<FederationMode>("exterior");
  const [candidateKey, setCandidateKey] = useState("energy");
  const [presenter, setPresenter] = useState(
    () => new URLSearchParams(window.location.search).get("presenter") === "1",
  );
  const [step, setStep] = useState(0);
  const [notesOpen, setNotesOpen] = useState(true);
  const spineHandle = useRef<SpineViewerHandle>(null);
  const registerSpine = useCallback((handle: SpineViewerHandle) => {
    spineHandle.current = handle;
  }, []);

  const steps: PresenterStep[] = useMemo(
    () => [
      {
        id: "hero",
        title: "The category",
        cue:
          "Architecture is still coordinated through disconnected tools and manual handoffs. Most AI products draw and stop. Oma is building the compiler underneath complete building design.",
        apply: () => scrollToSection("hero"),
      },
      {
        id: "building-exterior",
        title: "The real building",
        cue:
          "This is the actual multidisciplinary research building behind the prototype — not a stock rendering. Oma begins with a real building state.",
        apply: () => {
          setFederationMode("exterior");
          scrollToSection("building");
        },
      },
      {
        id: "building-xray",
        title: "The hidden coordination problem",
        cue:
          "Under the shell are systems competing for the same space: structure, electrical, ventilation, plumbing. This invisible coordination problem is where Oma operates.",
        apply: () => {
          setFederationMode("xray");
          scrollToSection("building");
        },
      },
      {
        id: "proof",
        title: "The prototype engine",
        cue:
          "The crude prototype searched 704 configurations in 6.4 minutes, found 608 feasible designs, rejected 96 infeasible states, repaired 52 broken configurations, and surfaced 39 Pareto alternatives.",
        apply: () => scrollToSection("proof"),
      },
      {
        id: "outcomes",
        title: "The best observed outcomes",
        cue:
          "Across different candidate profiles, the prototype cut modeled fan energy up to 15.1%, distribution energy 5.6%, feeder losses 5.4%, penetrations 50%, assembly variety 40%, modeled cost 8.9%, and carbon proxy 3.5%.",
        apply: () => scrollToSection("outcomes"),
      },
      {
        id: "transition-energy",
        title: "Recompile around energy",
        cue:
          "Watch the stored geometry transition. This profile changed the physical routing strategy and reduced modeled distribution energy 5.6%, feeder losses 5.4%, and service-assembly variety 20%.",
        apply: () => {
          setCandidateKey("energy");
          scrollToSection("transition-section");
          window.setTimeout(() => spineHandle.current?.togglePlay(), 650);
        },
      },
      {
        id: "transition-fabrication",
        title: "Recompile around fabrication",
        cue:
          "A different objective produces a different optimum: 15.1% lower modeled fan energy, 40% fewer assembly variants, and 0.44 square meters of usable area recovered.",
        apply: () => {
          setCandidateKey("fabrication");
          scrollToSection("transition-section");
          window.setTimeout(() => spineHandle.current?.toCandidate(), 350);
        },
      },
      {
        id: "transition-cost",
        title: "Recompile around cost + carbon",
        cue:
          "The economic search found configurations up to 8.9% lower in modeled cost and 3.5% lower in embodied-carbon proxy, while another structural profile halved penetrations and reduced conceptual utilization 6.4%.",
        apply: () => {
          setCandidateKey("cost_carbon");
          scrollToSection("transition-section");
          window.setTimeout(() => spineHandle.current?.toCandidate(), 350);
        },
      },
      {
        id: "frontier",
        title: "Not one fake optimum",
        cue:
          "The prototype returned 39 Pareto-optimal alternatives. Oma preserves the frontier so the team can choose intentionally instead of burying engineering judgment inside one hidden score.",
        apply: () => scrollToSection("frontier"),
      },
      {
        id: "architecture",
        title: "The full Oma stack",
        cue:
          "The prototype proved the loop. The full stack connects Claude, the Oma MCP, a spatial semantic building graph, ANANKE, the Oma Router, and independent verification.",
        apply: () => scrollToSection("architecture"),
      },
      {
        id: "moat",
        title: "The moat compounds",
        cue:
          "The model is not the moat. The closed loop underneath it compounds: representation, tools, routing, mathematical optimization, checkers, repairs, and the corpus of solved and rejected building states.",
        apply: () => scrollToSection("moat"),
      },
      {
        id: "closing",
        title: "Oma",
        cue:
          "A building is not a picture. It is a coupled physical system with millions of decisions. Oma compiles those decisions. Stop there and let the line land.",
        apply: () => scrollToSection("closing"),
      },
    ],
    [],
  );

  const goToStep = useCallback(
    (index: number) => {
      const clamped = Math.max(0, Math.min(steps.length - 1, index));
      setStep(clamped);
      steps[clamped].apply?.();
    },
    [steps],
  );

  const startPresenter = useCallback(() => {
    setPresenter(true);
    setStep(0);
    steps[0].apply?.();
  }, [steps]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) return;
      switch (event.key) {
        case " ":
          event.preventDefault();
          spineHandle.current?.togglePlay();
          break;
        case "b":
        case "B":
          spineHandle.current?.toBaseline();
          break;
        case "a":
        case "A":
          spineHandle.current?.toCandidate();
          break;
        case "d":
        case "D":
          spineHandle.current?.setDelta(true);
          break;
        case "x":
        case "X":
          setFederationMode((mode) => (mode === "xray" ? "exterior" : "xray"));
          break;
        case "r":
        case "R":
          spineHandle.current?.resetCamera();
          break;
        case "ArrowRight":
          if (presenter) {
            event.preventDefault();
            goToStep(step + 1);
          } else {
            spineHandle.current?.cycleCandidate(1);
          }
          break;
        case "ArrowLeft":
          if (presenter) {
            event.preventDefault();
            goToStep(step - 1);
          } else {
            spineHandle.current?.cycleCandidate(-1);
          }
          break;
        case "n":
        case "N":
          if (presenter) setNotesOpen((open) => !open);
          break;
        case "Escape":
          setPresenter(false);
          break;
        default:
          break;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [presenter, step, goToStep]);

  useEffect(() => {
    if (presenter) steps[step]?.apply?.();
    // Apply only when presenter mode first mounts; later steps route through goToStep.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presenter]);

  const heroStats = [
    { value: data.counts.explicit_proposals.toLocaleString(), label: "searched" },
    { value: data.counts.repair_successes.toLocaleString(), label: "repaired" },
    { value: data.counts.pareto.toLocaleString(), label: "Pareto alternatives" },
    { value: `≈${(data.counts.wall_time_s / 60).toFixed(1)}m`, label: "full run" },
  ];

  return (
    <div className={`oma ${presenter ? "oma--presenter" : ""}`}>
      <header className="oma-header">
        <a className="oma-wordmark" href="#hero" aria-label="Oma home">Oma</a>
        <nav aria-label="Page sections">
          <a href="#proof">Proof</a>
          <a href="#transition-section">Recompile</a>
          <a href="#architecture">Stack</a>
          <a href="#moat">Moat</a>
        </nav>
        <button type="button" className="oma-header__demo" onClick={startPresenter}>
          Start investor demo
        </button>
      </header>

      <main>
        <section className="oma-hero" id="hero">
          <div className="oma-hero__grid" aria-hidden="true" />
          <div className="oma-hero__copy">
            <span className="oma-eyebrow">{hero.eyebrow}</span>
            <h1>
              <span>{hero.headline}</span>
              <em>{hero.punch}</em>
            </h1>
            <p className="oma-hero__sub">{hero.sub}</p>
            <div className="oma-hero__actions">
              <button
                type="button"
                className="oma-cta"
                onClick={() => {
                  scrollToSection("transition-section");
                  window.setTimeout(() => spineHandle.current?.togglePlay(), 650);
                }}
              >
                {hero.ctaPrimary}
              </button>
              <button type="button" className="oma-cta oma-cta--ghost" onClick={() => scrollToSection("proof")}>
                {hero.ctaSecondary}
              </button>
            </div>
            <p className="oma-hero__proof">{hero.proofLine}</p>
          </div>

          <aside className="oma-hero__system">
            <span>Closed-loop building compiler</span>
            <ol>
              <li><b>01</b><strong>Intent</strong><em>architecture + constraints</em></li>
              <li><b>02</b><strong>Claude</strong><em>reasoning + orchestration</em></li>
              <li><b>03</b><strong>Spatial IR</strong><em>machine-readable building</em></li>
              <li><b>04</b><strong>ANANKE</strong><em>whole-project search</em></li>
              <li><b>05</b><strong>Oma Router</strong><em>physical network synthesis</em></li>
              <li><b>06</b><strong>Verification</strong><em>reject + repair + repeat</em></li>
            </ol>
            <p>{hero.categoryTag}</p>
          </aside>

          <div className="oma-hero__stats">
            {heroStats.map((stat) => (
              <div key={stat.label}>
                <strong>{stat.value}</strong>
                <span>{stat.label}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="oma-section oma-building" id="building">
          <header className="oma-section__head oma-section__head--split">
            <div>
              <span className="oma-eyebrow">{viewerCopy.eyebrow}</span>
              <h2>{viewerCopy.headline}</h2>
            </div>
            <p>{positioning.category}</p>
          </header>
          <FederationViewer
            mode={federationMode}
            onModeChange={setFederationMode}
            glbSha={data.provenance.glb_sha256}
          />
          <div className="oma-building__facts">
            <article>
              <span>01</span>
              <strong>Real source model</strong>
              <p>A multidisciplinary building federation, not a stock image.</p>
            </article>
            <article>
              <span>02</span>
              <strong>Systems exposed</strong>
              <p>Exterior, X-ray, systems-only, and section modes reveal coordination.</p>
            </article>
            <article>
              <span>03</span>
              <strong>Physical decisions</strong>
              <p>Routes, shafts, lanes, penetrations, racks, and structural constraints.</p>
            </article>
          </div>
        </section>

        <SearchFunnel data={data} />
        <FrontierHighlights />

        <section className="oma-section oma-transition-section" id="transition-section">
          <header className="oma-section__head oma-section__head--split">
            <div>
              <span className="oma-eyebrow">Before / after · stored route geometry</span>
              <h2>The building recompiles in front of you.</h2>
            </div>
            <p>{positioning.short}</p>
          </header>
          <SpineViewer
            data={data}
            candidateKey={candidateKey}
            onCandidateKeyChange={setCandidateKey}
            handleRef={registerSpine}
          />
          <p className="oma-keys" aria-hidden="true">
            <kbd>Space</kbd> transition · <kbd>B</kbd> original · <kbd>A</kbd> Oma · <kbd>D</kbd> changes · <kbd>X</kbd> X-ray · <kbd>R</kbd> reset · <kbd>←</kbd><kbd>→</kbd> profile
          </p>
        </section>

        <section className="oma-section oma-frontier" id="frontier">
          <header className="oma-section__head oma-section__head--split">
            <div>
              <span className="oma-eyebrow">39 Pareto-optimal alternatives</span>
              <h2>Not one answer. A map of what is possible.</h2>
            </div>
            <p>
              Every point is a different physical configuration. The search exposes the design frontier rather than
              hiding engineering consequences inside a single arbitrary score.
            </p>
          </header>
          <ParetoPlot
            data={data}
            focusedCandidateId={data.featured.find((item) => item.key === candidateKey)?.candidate_id}
            onFocus={(candidateId) => {
              const featured = data.featured.find((item) => item.candidate_id === candidateId);
              if (featured) {
                setCandidateKey(featured.key);
                scrollToSection("transition-section");
              }
            }}
          />
        </section>

        <ArchitectureDiagram />
        <MoatSection />
        <ClosingSection data={data} />
      </main>

      {presenter && (
        <div className="oma-presenter" role="dialog" aria-label="Presenter controls">
          <div className="oma-presenter__bar">
            <button type="button" onClick={() => goToStep(step - 1)} disabled={step === 0} aria-label="Previous step">←</button>
            <span className="oma-presenter__step">
              <em>{String(step + 1).padStart(2, "0")}/{String(steps.length).padStart(2, "0")}</em>
              {steps[step].title}
            </span>
            <button type="button" onClick={() => goToStep(step + 1)} disabled={step === steps.length - 1} aria-label="Next step">→</button>
            <button type="button" className="oma-presenter__notes-toggle" onClick={() => setNotesOpen((open) => !open)} aria-pressed={notesOpen}>Notes</button>
            <button type="button" onClick={() => setPresenter(false)} aria-label="Exit presenter mode">Exit</button>
          </div>
          {notesOpen && <p className="oma-presenter__cue">{steps[step].cue}</p>}
        </div>
      )}
    </div>
  );
}
