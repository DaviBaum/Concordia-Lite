import type { MetricValue, UncertaintyInterval } from "../types";

const numberFormatter = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 3,
  minimumFractionDigits: 0,
});

export function formatNumber(value: number): string {
  if (value !== 0 && (Math.abs(value) >= 1_000_000 || Math.abs(value) < 0.001)) {
    return value.toExponential(2);
  }
  return numberFormatter.format(value);
}

export function formatMetric(metric: MetricValue): string {
  return `${formatNumber(metric.value)} ${metric.unit}`.trim();
}

export function formatUncertainty(value: number | UncertaintyInterval | undefined): string {
  if (value === undefined) return "Not quantified";
  if (typeof value === "number") return `±${formatNumber(value)}`;
  const suffix = value.method ? ` · ${value.method}` : "";
  return `${formatNumber(value.lower)}–${formatNumber(value.upper)}${suffix}`;
}

export function shortId(value: string, length = 12): string {
  return value.length > length ? `${value.slice(0, length)}…` : value;
}

export function formatDuration(seconds: number | undefined): string {
  if (seconds === undefined) return "unavailable";
  if (seconds < 60) return `${formatNumber(seconds)} s`;
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remaining = Math.round(seconds % 60);
  return hours > 0 ? `${hours}h ${minutes}m ${remaining}s` : `${minutes}m ${remaining}s`;
}

export function formatTimestamp(value: string | undefined): string {
  if (!value) return "unavailable";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}
