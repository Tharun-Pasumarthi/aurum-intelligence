import type { DecimalValue } from "../types/api";

export function toNumeric(value: DecimalValue | null | undefined): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function formatMoney(
  value: DecimalValue | null | undefined,
  currency: string = "USD",
  digits = 2
): string {
  const num = toNumeric(value);
  if (num === null) return "—";
  const prefix = currency.toUpperCase() === "INR" ? "₹" : "$";
  return `${prefix}${num.toLocaleString("en-IN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

export function formatTimestampUtc(iso: string | null | undefined): string {
  if (!iso) return "No timestamp";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "Invalid timestamp";
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export type FreshnessLevel = "fresh" | "aging" | "stale" | "missing";

export function evaluateFreshness(
  iso: string | null | undefined,
  staleHours = 24
): { label: string; level: FreshnessLevel } {
  if (!iso) return { label: "No observation", level: "missing" };
  const ts = new Date(iso).getTime();
  if (Number.isNaN(ts)) return { label: "Unknown", level: "missing" };

  const diffMs = Math.max(0, Date.now() - ts);
  const mins = Math.floor(diffMs / 60000);
  const hours = Math.floor(diffMs / 3600000);
  const days = Math.floor(hours / 24);

  let label: string;
  if (mins < 1) label = "Just now";
  else if (mins < 60) label = `${mins}m ago`;
  else if (hours < 48) label = `${hours}h ago`;
  else label = `${days}d ago`;

  if (hours <= 2) return { label, level: "fresh" };
  if (hours <= staleHours) return { label, level: "aging" };
  return { label: `${label} (Stale)`, level: "stale" };
}
