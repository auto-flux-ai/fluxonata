import { useState, type ReactNode } from "react";
import { HelpTip } from "../../components/HelpTip";
import { Overlay } from "../../components/Overlay";
import { FormIcon } from "../FormIcon";
import { ModeTabs } from "../ModeTabs";
import { ServiceReading, ServiceTry } from "../ServiceFields";
import type { FormField } from "../types";
import { Chart } from "./Chart";
import { parseRows } from "./rows";
import { MAX_ROWS, MAX_SERIES } from "./model";
import type { ChartConfig } from "./model";

type Tab = "look" | "data" | "service" | "flow";
const KEY_RE = /^[A-Za-z_][A-Za-z0-9_]{0,63}$/;
const names = (t: string) =>
  t
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
const valid = (p: FormField["prefill"]) => !p || (p.connection.trim() !== "" && p.path.startsWith("/"));

/** « Configurer le graphique », in a window centred on the screen (like the conditions and the services): one tab per question — how it
 * is drawn, which rows are written in the form, which web service gives the rows, how a workflow feeds it — and a live preview that
 * stays in view. Nothing changes until « Appliquer ». */
export function ChartOverlay({
  field,
  connections,
  onApply,
  onClose,
}: {
  field: FormField;
  connections: string[];
  onApply: (f: FormField) => void;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<Tab>("look");
  const [chart, setChart] = useState<ChartConfig>(field.chart ?? { kind: "bar" });
  const [prefill, setPrefill] = useState(field.prefill);
  const [key, setKey] = useState(field.key);
  const [text, setText] = useState(() => JSON.stringify(chart.rows ?? [], null, 1));
  const parsed = parseRows(text);
  const keyOk = KEY_RE.test(key);
  const ok = !("error" in parsed) && valid(prefill) && keyOk;
  const patch = (p: Partial<ChartConfig>) => setChart((c) => ({ ...c, ...p }));
  const single = chart.kind === "scatter" || chart.kind === "pie";
  const apply = () => {
    const { prefill: _p, ...rest } = field;
    onApply({ ...rest, key, chart: { ...chart, rows: "rows" in parsed ? parsed.rows : chart.rows }, ...(prefill ? { prefill } : {}) });
    onClose();
  };
  const tabs = [
    { id: "look", label: "Affichage", icon: "chart" as const },
    { id: "data", label: "Données", icon: "braces" as const },
    { id: "service", label: `Service web${prefill ? " ✓" : ""}`, icon: "link" as const },
    { id: "flow", label: "Workflow", icon: "wand" as const },
  ];
  const panes: Record<Tab, ReactNode> = {
    look: (
      <div className="sv-card">
        <div className="field">
          <label htmlFor="co-x">{chart.kind === "scatter" ? "Colonne de la position horizontale" : "Colonne des catégories"}</label>
          <input
            id="co-x"
            value={chart.x ?? ""}
            maxLength={64}
            onChange={(e) => patch({ x: e.target.value || undefined })}
            placeholder="la première colonne par défaut"
          />
        </div>
        <div className="field">
          <label htmlFor="co-y">{single ? "Colonne tracée" : "Colonnes tracées (séparées par des virgules)"}</label>
          <input
            id="co-y"
            value={(chart.y ?? []).join(", ")}
            onChange={(e) => patch({ y: names(e.target.value).slice(0, single ? 1 : MAX_SERIES) })}
            placeholder="les colonnes de nombres par défaut"
          />
        </div>
        <div className="field">
          <label htmlFor="co-unit">Unité (facultative)</label>
          <input id="co-unit" value={chart.unit ?? ""} maxLength={12} onChange={(e) => patch({ unit: e.target.value || undefined })} placeholder="€, %, k€…" />
        </div>
        {chart.kind === "pie" && (
          <label className="check">
            <input type="checkbox" checked={Boolean(chart.donut)} onChange={(e) => patch({ donut: e.target.checked || undefined })} /> En anneau
          </label>
        )}
        {chart.kind === "bar" && (
          <label className="check">
            <input type="checkbox" checked={Boolean(chart.stacked)} onChange={(e) => patch({ stacked: e.target.checked || undefined })} /> Barres empilées
          </label>
        )}
      </div>
    ),
    data: (
      <div className="sv-card">
        <div className="field">
          <label htmlFor="co-rows">Lignes de données écrites dans le formulaire (JSON)</label>
          <textarea
            id="co-rows"
            className="mono"
            rows={12}
            spellCheck={false}
            value={text}
            onChange={(e) => setText(e.target.value)}
            aria-invalid={"error" in parsed ? true : undefined}
            aria-describedby="co-rows-h"
          />
          <p id="co-rows-h" className={"error" in parsed ? "hint field-error" : "hint"} role={"error" in parsed ? "alert" : undefined}>
            {"error" in parsed
              ? parsed.error
              : `Une liste d'objets, ${MAX_ROWS} lignes au plus : ce sont les données d'exemple et celles qui restent si rien d'autre n'en fournit.`}
          </p>
        </div>
      </div>
    ),
    service: (
      <div className="sv-pane">
        <div className="sv-switch field field-inline">
          <input
            id="co-srv"
            type="checkbox"
            checked={Boolean(prefill)}
            onChange={(e) => setPrefill(e.target.checked ? { connection: connections[0] ?? "", path: "/" } : undefined)}
          />
          <label htmlFor="co-srv">Lignes lues depuis un service web</label>
          <HelpTip label="Aide : service web">
            Le serveur appelle le service par une connexion de l'espace (aucun secret côté navigateur) et ne garde que des lignes simples ({MAX_ROWS} au plus).
            Si le service ne répond pas, les lignes écrites restent affichées.
          </HelpTip>
        </div>
        {prefill && (
          <div className="sv-cols">
            <ServiceReading
              idPrefix="co-chart"
              kind="prefill"
              value={prefill}
              connections={connections}
              onChange={(v) => setPrefill(v as NonNullable<FormField["prefill"]>)}
            />
            <ServiceTry kind="prefill" chart config={prefill} />
          </div>
        )}
      </div>
    ),
    flow: (
      <div className="sv-card">
        <div className="field">
          <label htmlFor="co-key">Clé du bloc</label>
          <input id="co-key" value={key} maxLength={64} onChange={(e) => setKey(e.target.value)} aria-invalid={keyOk ? undefined : true} />
          {!keyOk && (
            <p role="alert" className="field-error">
              Lettres, chiffres et _ ; commence par une lettre ou _.
            </p>
          )}
        </div>
        <p className="hint">
          Dans une étape « Formulaire » d'un workflow, le préremplissage <code>{key}</code> reçoit les lignes, par exemple{" "}
          <code>{"{{ steps.lecture.output.rows }}"}</code> : elles passent avant le service web et les lignes écrites.
        </p>
      </div>
    ),
  };
  return (
    <Overlay
      variant="modal"
      wide
      title={`Graphique — « ${field.label || field.key} »`}
      onClose={onClose}
      footer={
        <>
          <button type="button" onClick={onClose}>
            Annuler
          </button>
          <button type="button" className="primary" onClick={apply} disabled={!ok}>
            Appliquer
          </button>
        </>
      }
    >
      <div className="sv-top">
        <div className="cc-tabs">
          <ModeTabs label="Réglages du graphique" active={tab} onChange={(t) => setTab(t as Tab)} tabs={tabs} />
        </div>
        {!ok && (
          <span role="alert" className="field-error sv-bad">
            <FormIcon name="warn" size={14} /> {"error" in parsed ? "Lignes JSON invalides" : !keyOk ? "Clé invalide" : "Connexion et chemin (« / … ») requis"}
          </span>
        )}
      </div>
      <div className="sv-cols">
        <div className="sv-form">{panes[tab]}</div>
        <section className="sv-card" aria-label="Aperçu">
          <h3>
            <FormIcon name="eye" size={16} /> Aperçu
          </h3>
          <Chart config={{ ...chart, rows: "rows" in parsed ? parsed.rows : chart.rows }} data={undefined} title={field.label} />
        </section>
      </div>
    </Overlay>
  );
}
