import type { Tone, Widget } from "./types";

export const TONE_ICON: Record<Tone, string> = { ok: "✓", warn: "!", bad: "✕" };

export const cell = (v: unknown): string => {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "object") return JSON.stringify(v).slice(0, 120);
  return String(v);
};

export const num = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

export function formatNumber(v: number, decimals = 0): string {
  return new Intl.NumberFormat("fr-FR", { minimumFractionDigits: decimals, maximumFractionDigits: decimals }).format(v);
}

export function formatValue(v: unknown, d: { decimals?: number; unit?: string }): string {
  if (v === null || v === undefined) return "—";
  if (typeof v !== "number") return String(v);
  const text = formatNumber(v, d.decimals ?? 0);
  return d.unit ? `${text} ${d.unit}` : text;
}

const ENV_NAMES: Record<string, string> = { prod: "production", test: "test", dev: "développement" };

/** Why a list of rows is empty, in the words of the widget's source: for the internal indicators, no run in the period and environment. */
export function emptyHint(widget: Widget, fallback: string): string {
  const src = widget.source;
  if (src.type !== "metric") return fallback;
  const days = src.days ?? 7;
  return `Aucune exécution sur ${days > 1 ? `les ${days} derniers jours` : "le dernier jour"} en ${ENV_NAMES[widget.environment] ?? widget.environment}.`;
}
