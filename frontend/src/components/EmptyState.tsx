import type { ReactNode } from "react";

interface EmptyStateProps {
  eyebrow?: string;
  title: string;
  detail: string;
  action?: ReactNode;
  tone?: "neutral" | "error";
}

export function EmptyState({ eyebrow = "No recorded evidence", title, detail, action, tone = "neutral" }: EmptyStateProps) {
  return (
    <section className={`empty-state empty-state--${tone}`} role={tone === "error" ? "alert" : "status"}>
      <span className="eyebrow">{eyebrow}</span>
      <div className="empty-state__mark" aria-hidden="true">{tone === "error" ? "!" : "∅"}</div>
      <h2>{title}</h2>
      <p>{detail}</p>
      {action && <div className="empty-state__action">{action}</div>}
    </section>
  );
}
