import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type ApiError } from "../api";
import { useApp } from "../context";
import type { Dashboard, DashboardBody, DashboardSummary, Display, Source, WidgetKind } from "./types";

const POLL_MS = 30_000;

export function useDashboards() {
  const { workspace } = useApp();
  return useQuery({
    queryKey: ["dashboards", workspace.slug, "list"],
    queryFn: () => api<{ results: DashboardSummary[] }>(`/workspaces/${workspace.slug}/dashboards/`),
  });
}

/** One dashboard; re-read every 30 s while the tab is visible (react-query pauses it in the background) unless it is being edited. */
export function useDashboard(slug: string, poll = true) {
  const { workspace } = useApp();
  return useQuery({
    queryKey: ["dashboards", workspace.slug, "one", slug],
    queryFn: () => api<Dashboard>(`/workspaces/${workspace.slug}/dashboards/${encodeURIComponent(slug)}/`),
    refetchInterval: poll ? POLL_MS : false,
    refetchIntervalInBackground: false,
  });
}

export function useHomeDashboard() {
  const { workspace } = useApp();
  return useQuery({
    queryKey: ["dashboards", workspace.slug, "home"],
    queryFn: () => api<{ dashboard: Dashboard | null }>(`/workspaces/${workspace.slug}/dashboards/home/`),
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: false,
  });
}

export function useDashboardActions() {
  const { workspace } = useApp();
  const qc = useQueryClient();
  const base = `/workspaces/${workspace.slug}/dashboards/`;
  const refresh = () => qc.invalidateQueries({ queryKey: ["dashboards", workspace.slug] });
  return {
    create: async (name: string, description = "") => {
      const d = await api<Dashboard>(base, { json: { name, description } });
      await refresh();
      return d;
    },
    save: async (slug: string, body: DashboardBody) => {
      const d = await api<Dashboard>(`${base}${encodeURIComponent(slug)}/`, { method: "PUT", json: body });
      await refresh();
      return d;
    },
    remove: async (slug: string) => {
      await api<void>(`${base}${encodeURIComponent(slug)}/`, { method: "DELETE" });
      await refresh();
    },
    refreshWidget: (slug: string, key: string) =>
      api<{ status: string }>(`${base}${encodeURIComponent(slug)}/widgets/${encodeURIComponent(key)}/refresh/`, { method: "POST", json: {} }),
    preview: (kind: WidgetKind, source: Source, display: Display, sample: unknown) =>
      api<{ data?: unknown; problem?: string; problems?: Record<string, string> }>(`${base}preview/`, {
        json: { kind, source, display, ...(sample === null || sample === undefined ? {} : { sample }) },
      }),
  };
}

/** The first readable message of an API error: « Widget 2 : … » for a problem inside a widget (DRF puts the field problems in `details`). */
export function firstProblem(e: unknown): string {
  const err = e as Partial<ApiError> | undefined;
  const leaf = (v: unknown, path: string[]): [string[], string] | null => {
    if (typeof v === "string") return [path, v];
    if (Array.isArray(v)) return v.length ? leaf(v[0], path) : null;
    if (v && typeof v === "object")
      for (const [k, x] of Object.entries(v)) {
        const f = leaf(x, [...path, k]);
        if (f) return f;
      }
    return null;
  };
  const found = leaf(err?.details ?? null, []);
  if (found) {
    const [path, message] = found;
    const i = path[0] === "widgets" && /^\d+$/.test(path[1] ?? "") ? Number(path[1]) + 1 : 0;
    return i ? `Widget ${i} : ${message}` : message;
  }
  return err?.message || "L'enregistrement a échoué.";
}
