/**
 * Data of a chart block: what the form definition says (kind, which columns) and the rows to draw (the form's own static
 * rows, or the values computed by the workflow). Everything is bounded here, whatever the source: a chart never draws more
 * than the limits below, and nothing is read as markup, only as text and finite numbers.
 */
export type ChartKind = "bar" | "line" | "scatter" | "pie" | "radar";
export const CHART_KINDS: { kind: ChartKind; label: string; hint: string }[] = [
  { kind: "bar", label: "Histogramme", hint: "Une barre par catégorie" },
  { kind: "line", label: "Courbe", hint: "Évolution sur des catégories ordonnées" },
  { kind: "scatter", label: "Nuage de points", hint: "Deux nombres par point" },
  { kind: "pie", label: "Camembert", hint: "Parts d'un tout" },
  { kind: "radar", label: "Radar", hint: "Plusieurs critères sur une toile" },
];

export const MAX_ROWS = 200;
export const MAX_SERIES = 8;
export const MAX_LABEL = 60;

export interface ChartConfig {
  kind: ChartKind;
  /** column of the rows that names each category (bar, line, pie, radar) or gives the horizontal position (scatter) */
  x?: string;
  /** columns drawn as series (numbers); scatter: exactly the column of the vertical position; pie: the first one only */
  y?: string[];
  /** rows written in the form itself; the values given by the workflow replace them */
  rows?: Record<string, unknown>[];
  /** pie only: a ring instead of a disc */
  donut?: boolean;
  /** bar only: stacked instead of side by side */
  stacked?: boolean;
  /** text after the numbers (« % », « € »…) */
  unit?: string;
}

export interface Series {
  name: string;
  values: (number | null)[];
}
export interface ChartModel {
  kind: ChartKind;
  /** categories (bar, line, pie, radar) */
  labels: string[];
  series: Series[];
  /** scatter only: points of each series, in the same order as `series` */
  points: { x: number; y: number }[][];
  donut: boolean;
  stacked: boolean;
  unit: string;
  /** rows or series dropped to stay within the limits */
  truncated: boolean;
}
export type ChartResult = { ok: true; model: ChartModel } | { ok: false; reason: string };

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const text = (v: unknown): string => (typeof v === "string" ? v : typeof v === "number" || typeof v === "boolean" ? String(v) : "").slice(0, MAX_LABEL);
/** A finite number, from a number or a plain numeric string; anything else is a gap. */
export function num(v: unknown): number | null {
  const n = typeof v === "number" ? v : typeof v === "string" && /^\s*-?\d+([.,]\d+)?(e-?\d+)?\s*$/i.test(v) ? Number(v.replace(",", ".")) : NaN;
  return Number.isFinite(n) ? n : null;
}

function columns(rows: Record<string, unknown>[], x: string | undefined, y: string[] | undefined): { x: string; y: string[] } {
  const keys: string[] = [];
  for (const r of rows.slice(0, 20)) for (const k of Object.keys(r)) if (!keys.includes(k)) keys.push(k);
  const xKey = x && keys.includes(x) ? x : (x ?? keys[0] ?? "");
  const wanted = (y ?? []).filter((k) => k !== xKey);
  const found = wanted.length ? wanted : keys.filter((k) => k !== xKey && rows.some((r) => num(r[k]) !== null));
  return { x: xKey, y: found.slice(0, MAX_SERIES) };
}

/** The model to draw, or why there is nothing to draw (shown to the person instead of an empty frame). */
export function buildModel(config: ChartConfig, raw: unknown): ChartResult {
  const source = Array.isArray(raw) ? raw : config.rows;
  if (!Array.isArray(source) || source.length === 0) return { ok: false, reason: "Aucune donnée à afficher." };
  const all = source.filter(isRecord);
  if (all.length === 0) return { ok: false, reason: "Les données ne sont pas une liste de lignes (objets)." };
  const rows = all.slice(0, MAX_ROWS);
  const cols = columns(rows, config.x, config.y);
  const base = {
    kind: config.kind,
    donut: Boolean(config.donut),
    stacked: Boolean(config.stacked),
    unit: text(config.unit),
    truncated: all.length > rows.length || (config.y?.length ?? 0) > MAX_SERIES,
  };
  if (config.kind === "scatter") {
    const yKey = cols.y[0];
    if (!yKey) return { ok: false, reason: "Un nuage de points demande une colonne pour la position verticale." };
    const pts = rows.flatMap((r) => {
      const x = num(r[cols.x]);
      const y = num(r[yKey]);
      return x === null || y === null ? [] : [{ x, y }];
    });
    if (pts.length === 0) return { ok: false, reason: "Aucun point avec deux nombres valides." };
    return { ok: true, model: { ...base, labels: [], series: [{ name: yKey, values: [] }], points: [pts] } };
  }
  if (cols.y.length === 0) return { ok: false, reason: "Aucune colonne de nombres à tracer." };
  const labels = rows.map((r, i) => text(r[cols.x]) || String(i + 1));
  let series = cols.y.map((k) => ({ name: k, values: rows.map((r) => num(r[k])) }));
  if (config.kind === "pie") series = series.slice(0, 1);
  if (config.kind === "pie" && series[0]?.values.every((v) => v === null || v <= 0))
    return { ok: false, reason: "Un camembert demande au moins une valeur positive." };
  return { ok: true, model: { ...base, labels, series, points: [] } };
}

/** The usual short form of a number in a chart (thousands separated, at most 3 decimals). */
export const fmt = (n: number): string => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 3 }).format(n);
