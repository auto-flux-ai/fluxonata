import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppContext, type Ctx } from "../context";
import type { Widget } from "./types";

export const kpi = (over: Partial<Widget> = {}): Widget => ({
  key: "echecs",
  kind: "kpi",
  title: "Échecs",
  source: { type: "metric", name: "runs_failed", days: 7 },
  display: { label: "sur 7 jours", unit: "", decimals: 0 },
  refresh_seconds: 300,
  environment: "prod",
  layout: { x: 0, y: 0, w: 3, h: 2 },
  snapshot: { status: "ok", data: { value: 12, tone: "bad" }, fetched_at: new Date(Date.now() - 3 * 60_000).toISOString(), error: "", stale: false },
  ...over,
});

export const chart = (over: Partial<Widget> = {}): Widget => ({
  key: "jour",
  kind: "chart",
  title: "Par jour",
  source: { type: "metric", name: "runs_per_day", days: 7 },
  display: { kind: "bar", x: "jour", y: ["n"] },
  refresh_seconds: 300,
  environment: "prod",
  layout: { x: 3, y: 0, w: 6, h: 4 },
  snapshot: {
    status: "ok",
    data: {
      rows: [
        { jour: "lun", n: 3 },
        { jour: "mar", n: 5 },
      ],
    },
    fetched_at: new Date().toISOString(),
    error: "",
    stale: false,
  },
  ...over,
});

export const table = (over: Partial<Widget> = {}): Widget => ({
  key: "wf",
  kind: "table",
  title: "Par workflow",
  source: { type: "metric", name: "runs_by_workflow", days: 7 },
  display: { max_rows: 10 },
  refresh_seconds: 300,
  environment: "prod",
  layout: { x: 0, y: 4, w: 6, h: 4 },
  snapshot: {
    status: "ok",
    data: {
      columns: ["workflow", "n"],
      rows: [
        { workflow: "alpha", n: 4 },
        { workflow: "beta", n: 1 },
      ],
    },
    fetched_at: new Date().toISOString(),
    error: "",
    stale: false,
  },
  ...over,
});

export function ctxWith(can = true): Ctx {
  return {
    workspace: {
      slug: "team-a",
      environments: [
        { kind: "prod", name: "Production" },
        { kind: "test", name: "Test" },
      ],
    },
    can: () => can,
    me: { username: "dana" },
  } as unknown as Ctx;
}

/** Renders with the app context, a fresh query client and a router (`path` is the route pattern, `at` the location). */
export function show(ui: ReactElement, { can = true, at = "/", path = "*" }: { can?: boolean; at?: string; path?: string } = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AppContext.Provider value={ctxWith(can)}>
        <MemoryRouter initialEntries={[at]}>
          <Routes>
            <Route path={path} element={ui} />
          </Routes>
        </MemoryRouter>
      </AppContext.Provider>
    </QueryClientProvider>,
  );
}

const snap = (data: unknown): Widget["snapshot"] => ({ status: "ok", data, fetched_at: new Date().toISOString(), error: "", stale: false });
const base = { refresh_seconds: 300, environment: "prod" as const, layout: { x: 0, y: 0, w: 3, h: 4 } };

export const gauge = (over: Partial<Widget> = {}): Widget => ({
  ...base,
  key: "taux",
  kind: "gauge",
  title: "Taux de réussite",
  source: { type: "metric", name: "success_rate", days: 7 },
  display: { style: "ring", max: 100, unit: "%", decimals: 0 },
  snapshot: snap({ value: 94, tone: "warn" }),
  ...over,
});

export const list = (over: Partial<Widget> = {}): Widget => ({
  ...base,
  key: "cmd",
  kind: "list",
  title: "Commandes",
  source: { type: "http", connection: "svc", path: "/orders" },
  display: { title: "nom", subtitle: "detail", value: "montant", badge: "statut", progress: "avancement", badge_tones: { Confirmée: "ok", Annulée: "bad" } },
  snapshot: snap({
    rows: [
      { nom: "Commande 1", detail: "Souris", montant: 12, statut: "Confirmée", avancement: 80 },
      { nom: "Commande 2", detail: "Écran", montant: 99, statut: "Annulée", avancement: 10 },
      { nom: "Commande 3", detail: "Clavier", montant: 40, statut: "Autre", avancement: null },
    ],
  }),
  ...over,
});

export const text = (over: Partial<Widget> = {}): Widget => ({
  ...base,
  key: "note",
  kind: "text",
  title: "Consigne",
  source: { type: "static" },
  display: { text: "Astreinte : <b>voir</b> le planning", tone: "warn" },
  ...over,
});

export const clock = (over: Partial<Widget> = {}): Widget => ({
  ...base,
  key: "heure",
  kind: "clock",
  title: "Heure",
  source: { type: "static" },
  display: { timezone: "Asia/Tokyo", format: "time", label: "Tokyo" },
  ...over,
});
