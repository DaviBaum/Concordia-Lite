import { useState } from "react";
import type { CausalChain, CausalEdgeType, CounterfactualEffect, EvidenceRecord } from "../types";
import { formatNumber } from "../utils/format";
import { EmptyState } from "./EmptyState";

const edgeLabels: Record<CausalEdgeType, string> = {
  deterministic_dependency: "Deterministic dependency",
  physical_dependency: "Physical dependency",
  counterfactual_attribution: "Counterfactual attribution",
  human_annotation: "Human annotation",
};

function EvidenceReference({ label, value, evidence, onOpenEvidence }: { label: string; value?: string; evidence: EvidenceRecord[]; onOpenEvidence: (id: string) => void }) {
  if (!value) return <div><dt>{label}</dt><dd>Not stored</dd></div>;
  const record = evidence.find((item) => item.evidence_id === value || item.artifact_hash === value);
  return <div><dt>{label}</dt><dd>{record ? <button className="inline-evidence-link" type="button" onClick={() => onOpenEvidence(record.evidence_id)}>{value}</button> : <><code>{value}</code><small>Identifier retained; no matching calculation payload is embedded in this projection.</small></>}</dd></div>;
}

function InlineEvidenceReference({ value, evidence, onOpenEvidence }: { value: string; evidence: EvidenceRecord[]; onOpenEvidence: (id: string) => void }) {
  const record = evidence.find((item) => item.evidence_id === value || item.artifact_hash === value);
  return record ? <button className="inline-evidence-link" type="button" onClick={() => onOpenEvidence(record.evidence_id)}>{value}</button> : <><code>{value}</code><small>Payload not embedded in this projection.</small></>;
}

export function CausalChainView({ chains, effects, evidence, onOpenEvidence }: { chains: CausalChain[]; effects: CounterfactualEffect[]; evidence: EvidenceRecord[]; onOpenEvidence: (id: string) => void }) {
  const qualified = chains.filter((chain) => chain.qualified);
  const [index, setIndex] = useState(0);
  if (qualified.length === 0) {
    return <EmptyState eyebrow="Preregistered hero rule" title="No qualifying verified cross-domain discovery was found in this run." detail="A discovery is shown only when the verified candidate, uncertainty, domain breadth, counterfactual, and visible-manifestation gates all pass." />;
  }
  const chain = qualified[Math.min(index, qualified.length - 1)];
  const scoreComponents = Object.entries(chain.score_components);
  const ruleConfig = Object.keys(chain.rule_config).length > 0 ? JSON.stringify(chain.rule_config, null, 2) : undefined;
  const effect = effects.find((item) => item.effect_id === chain.counterfactual_effect_id);
  return (
    <section className="causal-layout">
      <div className="panel causal-heading">
        <div><span className="eyebrow">Automatically selected discovery</span><h2>{chain.discovery_id}</h2><p>{chain.baseline_candidate_id || "Baseline identity unavailable"} → {chain.candidate_id || "Candidate identity unavailable"}</p>{chain.message && <p className="causal-message">{chain.message}</p>}</div>
        {qualified.length > 1 && <label className="control control--compact"><span>Discovery</span><select value={index} onChange={(event) => setIndex(Number(event.target.value))}>{qualified.map((item, itemIndex) => <option value={itemIndex} key={item.discovery_id}>{item.discovery_id}</option>)}</select></label>}
      </div>
      <div className="panel causal-contract">
        <dl>
          <div><dt>Preregistered score</dt><dd>{chain.score === undefined ? "Not stored" : formatNumber(chain.score)}</dd></div>
          <EvidenceReference label="Rule/config hash" value={chain.rule_hash} evidence={evidence} onOpenEvidence={onOpenEvidence} />
          <div><dt>Counterfactual effect</dt><dd>{effect ? effect.effect_id : chain.counterfactual_effect_id ? `${chain.counterfactual_effect_id} (unresolved)` : "Not stored"}</dd></div>
        </dl>
        {effect && <section className="counterfactual-effect"><div className="counterfactual-effect__identity"><span className="eyebrow">Resolved counterfactual effect</span><strong>{effect.transformation_group}</strong></div><dl><div><dt>Compared candidate</dt><dd>{effect.compared_candidate_id}</dd></div><div><dt>Counterfactual design hash</dt><dd><code>{effect.counterfactual_design_hash}</code></dd></div><div><dt>Counterfactual evaluation hash</dt><dd><code>{effect.counterfactual_evaluation_hash}</code></dd></div><div><dt>Feasible / reproducible</dt><dd>{effect.counterfactual_feasible ? "feasible" : "infeasible"} / {effect.reproducible ? "reproducible" : "not reproducible"}</dd></div><div><dt>Affected domains</dt><dd>{effect.affected_domains.length > 0 ? effect.affected_domains.join(" · ") : "None stored"}</dd></div><EvidenceReference label="Effect evidence hash" value={effect.evidence_hash} evidence={evidence} onOpenEvidence={onOpenEvidence} /></dl><div className="counterfactual-effect__results"><section><span className="eyebrow">Recomputed metric deltas</span>{Object.keys(effect.metric_deltas).length > 0 ? Object.entries(effect.metric_deltas).map(([key, delta]) => <code key={key}>{key}: {formatNumber(delta.value)} {delta.unit}</code>) : <p>None stored.</p>}</section><section><span className="eyebrow">Endpoint benefit values</span><small>{effect.benefit_value_semantics}</small>{Object.entries(effect.benefit_values).map(([key, value]) => <code key={key}>{key}: {formatNumber(value)}</code>)}</section><section><span className="eyebrow">Stored tradeoffs</span>{effect.tradeoffs.length > 0 ? <ul>{effect.tradeoffs.map((tradeoff) => <li key={tradeoff}>{tradeoff}</li>)}</ul> : <p>None stored.</p>}</section></div></section>}
        <div className="causal-contract__detail"><section><span className="eyebrow">Score components</span>{scoreComponents.length > 0 ? <dl>{scoreComponents.map(([key, value]) => <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd>{formatNumber(value)}</dd></div>)}</dl> : <p>No score components were stored.</p>}</section><section><span className="eyebrow">Rule configuration</span>{ruleConfig ? <pre>{ruleConfig}</pre> : <p>No rule configuration was stored.</p>}</section></div>
      </div>
      <div className="panel causal-chain">
        {chain.nodes.map((node, nodeIndex) => {
          const inbound = chain.edges.filter((edge) => edge.target === node.id);
          const metricDeltas = Object.entries(node.metric_deltas);
          return (
            <div className="causal-step" key={node.id}>
              {inbound.map((edge, edgeIndex) => <div key={`${edge.source}-${edge.target}-${edgeIndex}`} className={`causal-edge causal-edge--${edge.type}`}><span>↓</span><div><strong>{edgeLabels[edge.type]}</strong><code>{edge.source} → {edge.target}</code>{edge.evidence_hash ? <InlineEvidenceReference value={edge.evidence_hash} evidence={evidence} onOpenEvidence={onOpenEvidence} /> : <small>Edge evidence hash not stored.</small>}</div></div>)}
              <details>
                <summary><span className="causal-step__index">{String(nodeIndex + 1).padStart(2, "0")}</span><h3>{node.label}</h3><span className="summary-open">Evidence +</span></summary>
                <dl><div><dt>Dependency type</dt><dd>{node.dependency_type ? edgeLabels[node.dependency_type] : "Not stored"}</dd></div><div><dt>Exact metric deltas</dt><dd>{metricDeltas.length > 0 ? metricDeltas.map(([key, delta]) => <code key={key}>{key}: {formatNumber(delta.value)} {delta.unit}</code>) : node.metric_delta ?? "Not recorded"}</dd></div><div><dt>Uncertainty</dt><dd>{node.uncertainty ?? "Not recorded"}</dd></div><EvidenceReference label="Node evidence" value={node.evidence_hash} evidence={evidence} onOpenEvidence={onOpenEvidence} /></dl>
              </details>
            </div>
          );
        })}
      </div>
      <div className="causal-legend panel">{Object.entries(edgeLabels).map(([type, label]) => <span key={type} className={`causal-edge-key causal-edge-key--${type}`}><i />{label}</span>)}</div>
    </section>
  );
}
