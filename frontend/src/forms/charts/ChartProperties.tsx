import { useState } from "react";
import { CHART_KINDS, MAX_ROWS, MAX_SERIES } from "./model";
import type { ChartConfig, ChartKind } from "./model";
import type { FormField } from "../types";
import { ServiceReading, ServiceTry } from "../ServiceFields";

const KEY_RE = /^[A-Za-z_][A-Za-z0-9_]{0,63}$/;
const KEYS_ONLY_LIST = (t: string) =>
  t
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean)
    .slice(0, MAX_SERIES);

/** Parses the rows typed as JSON: a list of flat objects, or the reason it is not one. */
export function parseRows(text: string): { rows: Record<string, unknown>[] } | { error: string } {
  if (!text.trim()) return { rows: [] };
  let v: unknown;
  try {
    v = JSON.parse(text);
  } catch {
    return { error: "Ce n'est pas du JSON valide." };
  }
  if (!Array.isArray(v) || v.length > MAX_ROWS) return { error: `Une liste de ${MAX_ROWS} lignes au plus est attendue.` };
  const flat = (r: unknown) =>
    typeof r === "object" && r !== null && !Array.isArray(r) && Object.values(r).every((x) => x === null || ["string", "number", "boolean"].includes(typeof x));
  return v.every(flat)
    ? { rows: v as Record<string, unknown>[] }
    : { error: "Chaque ligne est un objet dont les valeurs sont du texte, un nombre ou un booléen." };
}

/** The properties of a chart block: kind, columns, options and the rows written in the form (a workflow's own rows replace them). */
export function ChartProperties({ field, connections = [], onChange }: { field: FormField; connections?: string[]; onChange: (f: FormField) => void }) {
  const chart: ChartConfig = field.chart ?? { kind: "bar" };
  const [text, setText] = useState(() => JSON.stringify(chart.rows ?? [], null, 1));
  const [error, setError] = useState("");
  const setChart = (patch: Partial<ChartConfig>) => onChange({ ...field, chart: { ...chart, ...patch } });
  const kind = (k: ChartKind) =>
    setChart({
      kind: k,
      donut: k === "pie" ? chart.donut : undefined,
      stacked: k === "bar" ? chart.stacked : undefined,
      ...(k === "scatter" || k === "pie" ? { y: (chart.y ?? []).slice(0, 1) } : {}),
    });
  const rows = (t: string) => {
    setText(t);
    const r = parseRows(t);
    if ("error" in r) return setError(r.error);
    setError("");
    setChart({ rows: r.rows });
  };
  const keyOk = KEY_RE.test(field.key);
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
              {k.label} — {k.hint}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="fp-cx">{chart.kind === "scatter" ? "Colonne de la position horizontale" : "Colonne des catégories"}</label>
        <input
          id="fp-cx"
          value={chart.x ?? ""}
          maxLength={64}
          onChange={(e) => setChart({ x: e.target.value || undefined })}
          placeholder="la première colonne par défaut"
        />
      </div>
      <div className="field">
        <label htmlFor="fp-cy">{chart.kind === "scatter" || chart.kind === "pie" ? "Colonne tracée" : "Colonnes tracées (séparées par des virgules)"}</label>
        <input
          id="fp-cy"
          value={(chart.y ?? []).join(", ")}
          onChange={(e) => setChart({ y: KEYS_ONLY_LIST(e.target.value).slice(0, chart.kind === "scatter" || chart.kind === "pie" ? 1 : MAX_SERIES) })}
          placeholder="les colonnes de nombres par défaut"
        />
      </div>
      <div className="field">
        <label htmlFor="fp-cunit">Unité (facultative)</label>
        <input id="fp-cunit" value={chart.unit ?? ""} maxLength={12} onChange={(e) => setChart({ unit: e.target.value || undefined })} />
      </div>
      {chart.kind === "pie" && (
        <label className="check">
          <input type="checkbox" checked={Boolean(chart.donut)} onChange={(e) => setChart({ donut: e.target.checked || undefined })} /> En anneau
        </label>
      )}
      {chart.kind === "bar" && (
        <label className="check">
          <input type="checkbox" checked={Boolean(chart.stacked)} onChange={(e) => setChart({ stacked: e.target.checked || undefined })} /> Barres empilées
        </label>
      )}
      <div className="field">
        <label htmlFor="fp-crows">Lignes de données écrites dans le formulaire (JSON)</label>
        <textarea
          id="fp-crows"
          rows={7}
          spellCheck={false}
          value={text}
          onChange={(e) => rows(e.target.value)}
          aria-invalid={error ? true : undefined}
          aria-describedby="fp-crows-h"
        />
        <p id="fp-crows-h" className={error ? "hint field-error" : "hint"} role={error ? "alert" : undefined}>
          {error || `Une liste d'objets, ${MAX_ROWS} lignes au plus. Dans une étape « Formulaire », les lignes calculées par le workflow remplacent celles-ci.`}
        </p>
      </div>
      <div className="field field-inline">
        <input
          id="fp-csrv"
          type="checkbox"
          checked={Boolean(field.prefill)}
          onChange={(e) => {
            const { prefill: _p, ...rest } = field;
            onChange(e.target.checked ? { ...rest, prefill: { connection: connections[0] ?? "", path: "/" } } : rest);
          }}
        />
        <label htmlFor="fp-csrv">Lignes lues depuis un service web</label>
      </div>
      {field.prefill && (
        <div>
          <p className="hint">
            Le serveur appelle le service par une connexion de l'espace (aucun secret côté navigateur) et ne garde que des lignes simples ({MAX_ROWS} au plus).
            Les lignes calculées par un workflow, si elles existent, passent avant. Dans une étape « Formulaire » d'un workflow, lisez le service avec une étape
            HTTP puis passez ses lignes au graphique.
          </p>
          <ServiceReading
            idPrefix="fp-chart"
            kind="prefill"
            value={field.prefill}
            connections={connections}
            onChange={(v) => onChange({ ...field, prefill: v as NonNullable<FormField["prefill"]> })}
          />
          <ServiceTry kind="prefill" chart config={field.prefill} />
        </div>
      )}
      <div className="field">
        <label htmlFor="fp-ckey">Clé du bloc (pour l'alimenter depuis un workflow)</label>
        <input
          id="fp-ckey"
          value={field.key}
          maxLength={64}
          onChange={(e) => onChange({ ...field, key: e.target.value })}
          aria-invalid={keyOk ? undefined : true}
        />
        <p className="hint">
          Dans l'étape « Formulaire » : préremplissage <code>{field.key}</code> = les lignes (par exemple <code>{"{{ steps.lecture.output.rows }}"}</code>).
        </p>
      </div>
    </div>
  );
}
