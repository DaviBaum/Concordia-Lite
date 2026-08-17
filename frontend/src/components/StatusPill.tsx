import type { Capability, VerificationStatus } from "../types";

const capabilityLabels: Record<Capability, string> = {
  optimized: "Optimized",
  checked: "Checked",
  visualized_only: "Visualized only",
  not_modeled: "Not modeled",
};

export function CapabilityBadge({ capability }: { capability: Capability }) {
  return <span className={`pill capability capability--${capability}`}>{capabilityLabels[capability]}</span>;
}

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  return <span className={`pill verification verification--${status}`}>{status.replaceAll("_", " ")}</span>;
}

export function CandidateStatus({ status }: { status: string }) {
  const label = status === "pareto" ? "analytical Pareto" : status.replaceAll("_", " ");
  return <span className={`pill candidate-status candidate-status--${status}`}>{label}</span>;
}
