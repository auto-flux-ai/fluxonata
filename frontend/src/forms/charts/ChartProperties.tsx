import { useState } from "react";
import { IconLabel } from "../FormIcon";
import type { FormField } from "../types";
import { ChartOverlay } from "./ChartOverlay";
import { CHART_KINDS } from "./model";
import type { ChartKind } from "./model";

export { parseRows } from "./rows";

/** The properties of a chart block, kept short: its title, its kind, a summary, and « Configurer le graphique » (a window with tabs and a
 * live preview) for columns, rows, web service and workflow. */
export function ChartProperties({ field, connections = [], onChange }: { field: FormField; connections?: string[]; onChange: (f: FormField) => void }) {
  const [open, setOpen] = useState(false);
  const chart = field.chart ?? { kind: "bar" as ChartKind };
  const kind = (k: ChartKind) =>
    onChange({
      ...field,
      chart: {
        ...chart,
        kind: k,
        donut: k === "pie" ? chart.donut : undefined,
        stacked: k === "bar" ? chart.stacked : undefined,
        ...(k === "scatter" || k === "pie" ? { y: (chart.y ?? []).slice(0, 1) } : {}),
      },
    });
  const n = chart.rows?.length ?? 0;
  return (
    <div>
      <div className="field">
        <label htmlFor="fp-label">Titre du graphique</label>
        <input id="fp-label" value={field.label} onChange={(e) => onChange({ ...field, label: e.target.value })} maxLength={160} />
      </div>
      <div className="field">
        <label htmlFor="fp-ckind">Type de graphique</label>
        <select id="fp-ckind" value={chart.kind} onChange={(e) => kind(e.target.value as ChartKind)}>
          {CHART_KINDS.map((k) => (
            <option key={k.kind} value={k.kind}>
              {k.label}
            </option>
          ))}
        </select>
        <p className="hint">{CHART_KINDS.find((k) => k.kind === chart.kind)?.hint}</p>
      </div>
      <dl className="ch-sum" aria-label="Résumé du graphique">
        <dt>Colonnes</dt>
        <dd>
          {chart.x || "1ʳᵉ colonne"} → {(chart.y ?? []).join(", ") || "colonnes numériques"}
        </dd>
        <dt>Données</dt>
        <dd>
          {field.prefill ? (
            <>
              service <code>{field.prefill.connection || "(connexion ?)"}</code> · <code>{field.prefill.path}</code>
            </>
          ) : (
            `${n} ligne${n > 1 ? "s" : ""} écrite${n > 1 ? "s" : ""}`
          )}
        </dd>
        {chart.unit && (
          <>
            <dt>Unité</dt>
            <dd>{chart.unit}</dd>
          </>
        )}
      </dl>
      <button type="button" className="primary" onClick={() => setOpen(true)} aria-haspopup="dialog">
        <IconLabel icon="sliders">Configurer le graphique</IconLabel>
      </button>
      {open && <ChartOverlay field={field} connections={connections} onApply={onChange} onClose={() => setOpen(false)} />}
    </div>
  );
}
