import { useEffect, useState } from "react";
import type { ControlPrefill } from "../controls";
import { paramsOf } from "../ControlInput";
import type { LookupFn } from "../DefinitionForm";

export interface ChartRows {
  rows: unknown;
  loading: boolean;
  error: string;
}

/** The rows a web service gives a chart (read by the server through a connection of the workspace, never by the browser). Nothing is asked
 * when the form already holds rows (a workflow computed them) or when there is no way to ask (a preview). The placeholders of the path
 * are filled with the form's values; a change waits a moment so typing does not flood the service. */
export function useChartRows(
  key: string,
  cfg: ControlPrefill | undefined,
  values: Record<string, unknown>,
  lookup: LookupFn | undefined,
  held: boolean,
): ChartRows {
  const params = JSON.stringify(paramsOf(cfg?.params, values));
  const wanted = Boolean(cfg) && Boolean(lookup) && !held;
  const [state, setState] = useState<ChartRows>({ rows: undefined, loading: false, error: "" });
  useEffect(() => {
    if (!wanted || !lookup) return;
    let live = true;
    setState((s) => ({ ...s, loading: true, error: "" }));
    const timer = window.setTimeout(() => {
      lookup(key, JSON.parse(params) as Record<string, string>, "prefill")
        .then((r) => {
          if (live) setState({ rows: r, loading: false, error: "" });
        })
        .catch((e: unknown) => {
          if (live) setState({ rows: undefined, loading: false, error: e instanceof Error ? e.message : "Les données n'ont pas pu être chargées." });
        });
    }, 300);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [key, wanted, lookup, params]);
  return state;
}
