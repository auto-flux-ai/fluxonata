import type { ChartConfig } from "../forms/charts/model";

export type Tone = "ok" | "warn" | "bad";
export type WidgetKind = "kpi" | "gauge" | "chart" | "table" | "list" | "status" | "text" | "clock";
export const WIDGET_KINDS: WidgetKind[] = ["kpi", "gauge", "chart", "table", "list", "status", "text", "clock"];
/** Kinds that read one value / rows / nothing. */
export const FIGURE_KINDS: WidgetKind[] = ["kpi", "gauge"];
export const ROW_KINDS: WidgetKind[] = ["chart", "table", "list", "status"];
export const STATIC_KINDS: WidgetKind[] = ["text", "clock"];
export const KIND_LABELS: Record<WidgetKind, string> = {
  kpi: "Indicateur (un chiffre)",
  gauge: "Jauge (anneau ou barre)",
  chart: "Graphique",
  table: "Tableau",
  list: "Liste",
  status: "Mosaïque d'état (serveurs, services)",
  text: "Texte / consigne",
  clock: "Horloge",
};
export const SCALAR_METRICS: MetricName[] = ["runs_total", "runs_failed", "runs_running", "success_rate"];
export type Environment = "dev" | "test" | "prod";
export const METRICS = ["runs_total", "runs_failed", "runs_running", "success_rate", "runs_per_day", "runs_by_workflow"] as const;
export type MetricName = (typeof METRICS)[number];

export type Source =
  | { type: "http"; connection: string; path: string; value_path?: string }
  | { type: "sql"; connection: string; statement: string; max_rows?: number; timeout_seconds?: number }
  | { type: "workflow"; workflow: string; value_path?: string }
  | { type: "metric"; name: MetricName; days?: number }
  | { type: "static" };
export type SourceType = Source["type"];

export interface Threshold {
  when: "gte" | "gt" | "lte" | "lt";
  value: number;
  tone: Tone;
}
export interface KpiDisplay {
  label?: string;
  unit?: string;
  decimals?: number;
  thresholds?: Threshold[];
  /** show the change since the previous reading (▲/▼) */
  trend?: boolean;
  /** draw the last readings as a small curve */
  sparkline?: boolean;
  /** which direction is good news (colours the change) */
  good?: "up" | "down";
}
export interface GaugeDisplay extends KpiDisplay {
  style?: "ring" | "bar";
  /** the value that fills the gauge (100 by default) */
  max?: number;
}
export interface ListDisplay {
  title?: string;
  subtitle?: string;
  value?: string;
  badge?: string;
  progress?: string;
  max_rows?: number;
  badge_tones?: Record<string, Tone>;
}
export interface StatusDisplay {
  label?: string;
  status?: string;
  detail?: string;
  max_rows?: number;
  tones?: Record<string, Tone>;
}
export interface TextDisplay {
  text?: string;
  tone?: Tone;
}
export interface ClockDisplay {
  timezone?: string;
  format?: "time" | "date" | "datetime";
  label?: string;
}
export type ChartDisplay = Omit<ChartConfig, "rows">;
export interface TableDisplay {
  columns?: string[];
  max_rows?: number;
}
export type Display = KpiDisplay | GaugeDisplay | ChartDisplay | TableDisplay | ListDisplay | StatusDisplay | TextDisplay | ClockDisplay;

/** What the server keeps for a figure (kpi, gauge): the value, its tone and its last readings (24 at most). */
export interface FigureData {
  value?: number | string | null;
  tone?: Tone | null;
  history?: number[];
}

export interface Snapshot {
  status: "pending" | "ok" | "error";
  data: unknown;
  fetched_at: string | null;
  error: string;
  stale: boolean;
}
/** Free placement on a 12-column grid: column, row, width and height in cells (a row is 64 px). */
export interface Layout {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Widget {
  key: string;
  kind: WidgetKind;
  title: string;
  source: Source;
  display: Display;
  refresh_seconds: number;
  environment: Environment;
  layout: Layout;
  snapshot?: Snapshot;
}

export interface Dashboard {
  slug: string;
  name: string;
  description: string;
  is_home: boolean;
  /** a draft (made by an assistant, or not yet shared) is seen by editors only */
  published: boolean;
  /** also read by the members whose role is « catalogue » (who hold no view right on the workspace) */
  for_catalog: boolean;
  widgets: Widget[];
  can_edit: boolean;
  updated_at: string;
}
export interface DashboardSummary {
  slug: string;
  name: string;
  description: string;
  is_home: boolean;
  published: boolean;
  for_catalog: boolean;
  widgets_count: number;
  /** the layout in miniature: where each widget sits, and of what kind */
  tiles: (Layout & { kind: WidgetKind })[];
  updated_at: string;
}
export interface DashboardBody {
  name: string;
  description: string;
  is_home: boolean;
  published: boolean;
  for_catalog: boolean;
  widgets: Omit<Widget, "snapshot">[];
}

export const REFRESH_PRESETS: [number, string][] = [
  [60, "1 minute"],
  [300, "5 minutes"],
  [900, "15 minutes"],
  [3600, "1 heure"],
  [21600, "6 heures"],
  [86400, "24 heures"],
];
export const METRIC_LABELS: Record<MetricName, string> = {
  runs_total: "Exécutions (total)",
  runs_failed: "Exécutions en échec",
  runs_running: "Exécutions en cours",
  success_rate: "Taux de réussite (%)",
  runs_per_day: "Exécutions par jour",
  runs_by_workflow: "Exécutions par workflow",
};
export const TONE_LABELS: Record<Tone, string> = { ok: "Normal", warn: "Attention", bad: "Critique" };

/** Default content of a new widget of a kind (size in grid cells: 12 columns, rows of 64 px). */
export function newWidget(kind: WidgetKind): Widget {
  const base = { key: "", title: "", refresh_seconds: 300, environment: "prod" as Environment };
  const at = (w: number, h: number): Layout => ({ x: 0, y: 0, w, h });
  switch (kind) {
    case "kpi":
      return { ...base, kind, source: { type: "metric", name: "runs_failed", days: 7 }, display: { label: "", decimals: 0 }, layout: at(3, 3) };
    case "gauge":
      return {
        ...base,
        kind,
        source: { type: "metric", name: "success_rate", days: 7 },
        display: { style: "ring", max: 100, unit: "%", decimals: 0 },
        layout: at(3, 4),
      };
    case "chart":
      return { ...base, kind, source: { type: "metric", name: "runs_per_day", days: 7 }, display: { kind: "bar" }, layout: at(6, 4) };
    case "list":
      return {
        ...base,
        kind,
        source: { type: "metric", name: "runs_by_workflow", days: 7 },
        display: { title: "workflow", value: "runs", max_rows: 5 },
        layout: at(4, 5),
      };
    case "status":
      return {
        ...base,
        kind,
        source: { type: "http", connection: "", path: "/" },
        display: { label: "nom", status: "etat", max_rows: 40 },
        layout: at(6, 4),
      };
    case "text":
      return { ...base, kind, source: { type: "static" }, display: { text: "" }, layout: at(4, 3) };
    case "clock":
      return { ...base, kind, source: { type: "static" }, display: { timezone: "Europe/Paris", format: "datetime" }, layout: at(3, 3) };
    default:
      return { ...base, kind, source: { type: "metric", name: "runs_by_workflow", days: 7 }, display: { max_rows: 10 }, layout: at(6, 4) };
  }
}
