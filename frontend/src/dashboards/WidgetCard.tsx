import { useState, type ReactNode } from "react";
import { relativeDate } from "../i18n";
import { Chart } from "../forms/charts/Chart";
import type { ChartConfig } from "../forms/charts/model";
import type { ApiError } from "../api";
import { cell, emptyHint } from "./format";
import { Gauge, Kpi } from "./Figures";
import { ListWidget } from "./ListWidget";
import { StatusGrid } from "./StatusGrid";
import { ClockWidget, TextWidget } from "./TextClock";
import type { ChartDisplay, Snapshot, TableDisplay, Widget } from "./types";
import { STATIC_KINDS } from "./types";
import "./dashboards.css";

function Table({ widget, data }: { widget: Widget; data: unknown }) {
  const d = widget.display as TableDisplay;
  const { columns = [], rows = [] } = (data ?? {}) as { columns?: string[]; rows?: Record<string, unknown>[] };
  const shown = d.columns?.length ? d.columns : columns;
  const list = rows.slice(0, d.max_rows ?? 100);
  if (!shown.length || !list.length) return <p className="hint">{emptyHint(widget, "Aucune ligne.")}</p>;
  const seen = new Map<string, number>();
  const keyed = list.map((r) => {
    const base = shown.map((c) => cell(r[c])).join("|");
    const n = (seen.get(base) ?? 0) + 1;
    seen.set(base, n);
    return { r, key: `${base}#${n}` }; // une ligne identique à une autre se distingue par son rang parmi ses semblables
  });
  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: zone défilante : elle doit rester atteignable au clavier (WCAG 2.1.1), justifié le 2026-12-14
    <section className="dw-table" tabIndex={0} aria-label={`Tableau : ${widget.title}`}>
      <table>
        <thead>
          <tr>
            {shown.map((c) => (
              <th key={c} scope="col">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {keyed.map(({ r, key }) => (
            <tr key={key}>
              {shown.map((c) => (
                <td key={c}>{cell(r[c])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/** What a widget shows for a given piece of data (also used by the preview of the editor, with no snapshot around it). */
export function WidgetBody({ widget, data }: { widget: Widget; data: unknown }) {
  if (widget.kind === "kpi") return <Kpi widget={widget} data={data} />;
  if (widget.kind === "gauge") return <Gauge widget={widget} data={data} />;
  if (widget.kind === "list") return <ListWidget widget={widget} data={data} />;
  if (widget.kind === "status") return <StatusGrid widget={widget} data={data} />;
  if (widget.kind === "text") return <TextWidget widget={widget} />;
  if (widget.kind === "clock") return <ClockWidget widget={widget} />;
  if (widget.kind === "table") return <Table widget={widget} data={data} />;
  const rows = ((data ?? {}) as { rows?: unknown }).rows;
  if (Array.isArray(rows) && rows.length === 0 && widget.source.type === "metric") return <p className="hint">{emptyHint(widget, "")}</p>;
  return <Chart config={widget.display as ChartDisplay as ChartConfig} data={Array.isArray(rows) ? rows : []} title={widget.title} quiet />;
}

const hasData = (s: Snapshot | undefined) => s !== undefined && s.data !== null && s.data !== undefined;
const isStatic = (w: Widget) => STATIC_KINDS.includes(w.kind);

interface Props {
  widget: Widget;
  /** Asks the server for a new reading; the card says if it was refused (429). */
  onRefresh?: (key: string) => Promise<unknown>;
  /** Tools of the edit mode (modify, move, delete), put in the header. */
  actions?: ReactNode;
}

/** A widget: title, the last reading the server kept (never a call to the source from here), its age and what went wrong, if anything. */
export function WidgetCard({ widget, onRefresh, actions }: Props) {
  const s = widget.snapshot;
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const refresh = async () => {
    if (!onRefresh) return;
    setBusy(true);
    setNote("");
    try {
      await onRefresh(widget.key);
      setNote("Actualisation demandée.");
    } catch (e) {
      setNote((e as ApiError).status === 429 ? "Actualisation trop fréquente : réessayez dans un instant." : "L'actualisation n'a pas pu être demandée.");
    } finally {
      setBusy(false);
    }
  };
  const fixed = isStatic(widget); // a note or a clock reads nothing: always ready
  const pending = !fixed && (!s || s.status === "pending");
  return (
    <article className={`dw${s?.stale ? " stale" : ""}`} aria-label={widget.title}>
      <header className="dw-h">
        <h3>{widget.title}</h3>
        <span className="dw-tools">
          {actions}
          {onRefresh && !fixed && (
            <button
              type="button"
              className="icon-btn dw-refresh"
              onClick={() => void refresh()}
              disabled={busy}
              aria-label={`Actualiser « ${widget.title} »`}
              title="Actualiser"
            >
              ↻
            </button>
          )}
        </span>
      </header>
      <div className="dw-b">
        {pending && !hasData(s) && (
          <p className="hint" role="status">
            Première lecture en cours…
          </p>
        )}
        {!fixed && s?.status === "error" && (
          <p className="dw-err" role="status">
            <span aria-hidden="true">✕</span> {s.error || "Les données n'ont pas pu être lues."}
            {hasData(s) ? " Dernière valeur connue ci-dessous." : ""}
          </p>
        )}
        {(fixed || hasData(s)) && <WidgetBody widget={widget} data={s?.data} />}
      </div>
      <footer className="dw-f">
        {!fixed && s?.fetched_at && (
          <span className="hint" title={s.fetched_at}>
            À jour {relativeDate(s.fetched_at)}
          </span>
        )}
        {!fixed && s?.stale && s.fetched_at && <span className="dw-stale">Données périmées</span>}
        <span className="hint" role="status" aria-live="polite">
          {note}
        </span>
      </footer>
    </article>
  );
}
