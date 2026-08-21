/** Investor narrative sections: proof, outcomes, architecture, moat, close. */

import { useEffect, useRef, useState } from "react";
import type { OmaDemoData } from "./types";
import {
  architectureStages,
  closing,
  disclosures,
  moat,
  outcomes,
  positioning,
  proof,
  reveal,
} from "./copy";
import { frontierHighlights, resultDisclosure } from "./investorResults";

function useCountUp(target: number, active: boolean, durationMs = 1150): number {
  const [value, setValue] = useState(0);
  useEffect(() => {
    if (!active) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setValue(target);
      return;
    }
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const raw = Math.min(1, (now - start) / durationMs);
      const eased = 1 - (1 - raw) ** 4;
      setValue(Math.round(target * eased));
      if (raw < 1) frame = window.requestAnimationFrame(tick);
    };
    frame = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(frame);
  }, [target, active, durationMs]);
  return value;
}

function useInView(threshold = 0.25): [React.RefObject<HTMLDivElement | null>, boolean] {
  const ref = useRef<HTMLDivElement>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const observer = new IntersectionObserver(
      (entries) => entries.forEach((entry) => entry.isIntersecting && setInView(true)),
      { threshold },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [threshold]);
  return [ref, inView];
}

export function SearchFunnel({ data }: { data: OmaDemoData }) {
  const [ref, inView] = useInView();
  const counts = data.counts;
  const items = [
    {
      value: useCountUp(counts.explicit_proposals, inView),
      label: "configurations searched",
      detail: "A bounded but coupled physical design space",
    },
    {
      value: useCountUp(counts.feasible, inView),
      label: "feasible designs found",
      detail: "Survived the prototype constraints",
    },
    {
      value: useCountUp(counts.infeasible_rejected, inView),
      label: "infeasible designs rejected",
      detail: "Stopped before becoming downstream coordination problems",
    },
    {
      value: useCountUp(counts.repair_successes, inView),
      label: "broken designs repaired",
      detail: "Transformed into new feasible configurations",
    },
    {
      value: useCountUp(counts.pareto, inView),
      label: "Pareto alternatives surfaced",
      detail: "A frontier rather than one arbitrary answer",
    },
  ];

  return (
    <section className="oma-section oma-proof" id="proof" ref={ref}>
      <header className="oma-section__head oma-section__head--split">
        <div>
          <span className="oma-eyebrow">{proof.eyebrow}</span>
          <h2>{proof.headline}</h2>
        </div>
        <p>{proof.lede}</p>
      </header>

      <div className="oma-proof__engine" data-inview={inView}>
        <div className="oma-proof__rail" aria-hidden="true" />
        {items.map((item, index) => (
          <article key={item.label} style={{ transitionDelay: `${index * 90}ms` }}>
            <span className="oma-proof__index">0{index + 1}</span>
            <strong>{item.value.toLocaleString()}</strong>
            <h3>{item.label}</h3>
            <p>{item.detail}</p>
          </article>
        ))}
        <article className="oma-proof__time">
          <span className="oma-proof__index">06</span>
          <strong>≈{(counts.wall_time_s / 60).toFixed(1)} min</strong>
          <h3>full recorded search</h3>
          <p>Hundreds of physical configurations explored on prototype-scale compute.</p>
        </article>
      </div>

      <div className="oma-proof__callout">
        <span>What mattered</span>
        <p>{proof.funnelNote}</p>
      </div>
      <p className="oma-proof__scope">{proof.scope}</p>
    </section>
  );
}

export function FrontierHighlights() {
  const [ref, inView] = useInView(0.15);
  return (
    <section className="oma-section oma-outcomes" id="outcomes" ref={ref}>
      <header className="oma-section__head oma-section__head--split">
        <div>
          <span className="oma-eyebrow">{outcomes.eyebrow}</span>
          <h2>{outcomes.headline}</h2>
        </div>
        <p>{outcomes.lede}</p>
      </header>

      <div className="oma-outcome-grid" data-inview={inView}>
        {frontierHighlights.map((item, index) => (
          <article key={`${item.value}-${item.label}`} data-accent={item.accent} style={{ transitionDelay: `${index * 55}ms` }}>
            <span>{item.scope}</span>
            <strong>{item.value}</strong>
            <h3>{item.label}</h3>
            <p>{item.detail}</p>
          </article>
        ))}
      </div>
      <div className="oma-outcomes__disclosure">
        <span>Read this correctly</span>
        <p>{resultDisclosure}</p>
      </div>
    </section>
  );
}

export function ArchitectureDiagram() {
  const [active, setActive] = useState<string>("ir");
  const stage = architectureStages.find((item) => item.id === active) ?? architectureStages[0];

  return (
    <section className="oma-section oma-architecture" id="architecture">
      <header className="oma-section__head oma-section__head--split">
        <div>
          <span className="oma-eyebrow">{reveal.eyebrow}</span>
          <h2>{reveal.headline}</h2>
        </div>
        <p>{reveal.body}</p>
      </header>

      <div className="oma-architecture__manifesto">
        <span>System thesis</span>
        <p>{positioning.architectureThesis}</p>
      </div>

      <div className="oma-arch" role="group" aria-label="Oma architecture loop">
        <div className="oma-arch__track" aria-hidden="true" />
        <div className="oma-arch__stages">
          {architectureStages.map((item, index) => (
            <button
              type="button"
              key={item.id}
              className={item.id === active ? "is-active" : ""}
              onMouseEnter={() => setActive(item.id)}
              onFocus={() => setActive(item.id)}
              onClick={() => setActive(item.id)}
            >
              <span>{String(index + 1).padStart(2, "0")}</span>
              <strong>{item.name}</strong>
            </button>
          ))}
        </div>
        <div className="oma-arch__detail" role="status">
          <span>{architectureStages.findIndex((item) => item.id === stage.id) + 1} / {architectureStages.length}</span>
          <h3>{stage.name}</h3>
          <p>{stage.blurb}</p>
          <div className="oma-arch__loop">Design → route → verify → repair → recompile</div>
        </div>
      </div>
    </section>
  );
}

export function MoatSection() {
  return (
    <section className="oma-section oma-moat-section" id="moat">
      <header className="oma-section__head oma-section__head--split">
        <div>
          <span className="oma-eyebrow">{moat.eyebrow}</span>
          <h2>{moat.headline}</h2>
        </div>
        <p>{moat.statement}</p>
      </header>

      <div className="oma-moat">
        {moat.items.map((item) => (
          <article key={item.name}>
            <span>{item.index}</span>
            <h3>{item.name}</h3>
            <p>{item.body}</p>
          </article>
        ))}
      </div>

      <div className="oma-flywheel" aria-label="Oma compounding data flywheel">
        <div className="oma-flywheel__core">
          <span>Oma</span>
          <strong>compounds</strong>
        </div>
        <ol>
          {moat.flywheel.map((item, index) => (
            <li key={item}>
              <span>{String(index + 1).padStart(2, "0")}</span>
              {item}
            </li>
          ))}
        </ol>
      </div>
      <p className="oma-moat__kicker">{moat.kicker}</p>
    </section>
  );
}

export function ClosingSection({ data }: { data: OmaDemoData }) {
  const openInstrument = () => {
    window.location.hash = "instrument";
    window.location.reload();
  };

  return (
    <section className="oma-section oma-closing" id="closing">
      <span className="oma-eyebrow">{closing.eyebrow}</span>
      <p>{closing.line1}</p>
      <p>{closing.line2}</p>
      <h2>{closing.final}</h2>
      <p className="oma-closing__sub">{closing.sub}</p>
      <div className="oma-closing__actions">
        <a href="#hero">Return to the top ↑</a>
        <button type="button" onClick={openInstrument}>Open technical evidence →</button>
      </div>
      <footer className="oma-footer">
        <span>
          Prototype run <code>{data.provenance.run_id}</code> · commit <code>{data.provenance.code_commit.slice(0, 10)}</code>
        </span>
        <span>{disclosures.verification}</span>
        <span>{disclosures.license}</span>
      </footer>
    </section>
  );
}
