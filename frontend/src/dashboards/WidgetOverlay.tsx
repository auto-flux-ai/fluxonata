import { useEffect, useEffectEvent, useState, type ReactNode } from "react";
import { HelpTip } from "../components/HelpTip";
import { Overlay } from "../components/Overlay";
import { ModeTabs } from "../forms/ModeTabs";
import { FormIcon } from "../forms/FormIcon";
import { HTTP_KINDS } from "../forms/types";
import { firstProblem, useDashboardActions } from "./api";
import { inGrid } from "./grid";
import { uniqueKey } from "./keys";
import { WidgetCard } from "./WidgetCard";
import { WidgetGallery } from "./WidgetGallery";
import { ChartSettings, ClockSettings, Field, GaugeSettings, KpiSettings, ListSettings, names, StatusSettings, TextSettings } from "./WidgetFields";
import type {
  ChartDisplay,
  Environment,
  GaugeDisplay,
  KpiDisplay,
  ListDisplay,
  StatusDisplay,
  MetricName,
  Source,
  SourceType,
  TableDisplay,
  Widget,
  WidgetKind,
} from "./types";
import { FIGURE_KINDS, KIND_LABELS, METRICS, METRIC_LABELS, newWidget, REFRESH_PRESETS, ROW_KINDS, SCALAR_METRICS, STATIC_KINDS, WIDGET_KINDS } from "./types";

type Tab = "source" | "display" | "refresh";
export interface ConnectionInfo {
  name: string;
  kind: string;
}
export interface WorkflowInfo {
  slug: string;
  name: string;
}
interface Props {
  widget: Widget | null;
  /** a new widget starts with the gallery of models (editing an existing one never does) */
  gallery?: boolean;
  existingKeys: string[];
  connections: ConnectionInfo[];
  workflows: WorkflowInfo[];
  /** environments that exist in the workspace (a widget can only read from one of them); all three when unknown */
  environments?: Environment[];
  onApply: (w: Widget) => void;
  onClose: () => void;
}

const SOURCE_LABELS: Record<Exclude<SourceType, "static">, string> = {
  http: "API externe (HTTP)",
  sql: "Base de données (SQL)",
  workflow: "Résultat d'un workflow",
  metric: "Indicateur interne",
};
const SQL_KINDS = ["postgres", "mysql"];

const validZone = (tz: string) => {
  try {
    new Intl.DateTimeFormat("fr-FR", { timeZone: tz });
    return true;
  } catch {
    return false;
  }
};

/** What the kind of widget itself needs (apart from its source): a text, a column, a valid time zone, numeric thresholds. */
function displayProblem(w: Widget): string {
  if ((w.kind === "kpi" || w.kind === "gauge") && ((w.display as KpiDisplay).thresholds ?? []).some((t) => !Number.isFinite(t.value)))
    return "Chaque seuil a une valeur numérique.";
  if (w.kind === "text" && !((w.display as { text?: string }).text ?? "").trim()) return "Écrivez le texte à afficher.";
  if (w.kind === "list" && !(w.display as ListDisplay).title) return "Indiquez la colonne du titre de chaque ligne.";
  if (w.kind === "status") {
    const d = w.display as StatusDisplay;
    if (!d.label || !d.status) return "Indiquez les colonnes du nom et de l'état de chaque case.";
    if (Object.keys(d.tones ?? {}).some((k) => !k.trim())) return "Chaque couleur d'état a un texte.";
  }
  if (w.kind === "clock" && !validZone((w.display as { timezone?: string }).timezone || "Europe/Paris")) return "Fuseau horaire inconnu (ex. Europe/Paris).";
  if (w.kind === "gauge" && (w.display as GaugeDisplay).max !== undefined && !(((w.display as GaugeDisplay).max as number) > 0))
    return "La valeur maximale est positive.";
  const badges = Object.keys((w.display as ListDisplay).badge_tones ?? {});
  if (w.kind === "list" && badges.some((b) => !b.trim())) return "Chaque couleur de badge a un texte.";
  return "";
}

/** The columns of the rows of a reading (what the server kept), to offer them when no preview is available. */
function columnsOf(data: unknown): string[] {
  const d = (data ?? {}) as { columns?: unknown; rows?: unknown };
  if (Array.isArray(d.columns)) return d.columns.filter((c): c is string => typeof c === "string");
  const out: string[] = [];
  for (const r of (Array.isArray(d.rows) ? d.rows : []).slice(0, 20))
    if (r && typeof r === "object") for (const k of Object.keys(r)) if (!out.includes(k)) out.push(k);
  return out.slice(0, 20);
}

/** Why the draft cannot be applied yet (empty when it can). */
export function problemOf(w: Widget): string {
  if (!w.title.trim()) return "Donnez un titre au widget.";
  if (w.title.length > 120) return "Titre de 120 caractères au plus.";
  const s = w.source;
  if (s.type === "http") {
    if (!s.connection.trim()) return "Choisissez une connexion.";
    if (!s.path.startsWith("/")) return "Le chemin commence par « / ».";
  }
  if (s.type === "sql") {
    if (!s.connection.trim()) return "Choisissez une connexion.";
    const q = s.statement.trim().replace(/;+\s*$/, "");
    if (!q) return "Écrivez la requête SELECT.";
    if (q.length > 2000) return "Requête de 2 000 caractères au plus.";
    if (q.includes(";")) return "Une seule instruction (pas de « ; » au milieu).";
  }
  if (s.type === "workflow" && !s.workflow) return "Choisissez un workflow.";
  if (w.refresh_seconds < 60 || w.refresh_seconds > 86400) return "Actualisation entre 1 minute et 24 heures.";
  if (STATIC_KINDS.includes(w.kind) !== (s.type === "static")) return "Un texte ou une horloge n'a pas de source ; les autres genres en ont besoin.";
  if (s.type === "metric" && SCALAR_METRICS.includes(s.name) !== FIGURE_KINDS.includes(w.kind))
    return FIGURE_KINDS.includes(w.kind)
      ? "Ce genre lit une valeur : choisissez un indicateur chiffré."
      : "Ce genre lit des lignes : choisissez « par jour » ou « par workflow ».";
  return displayProblem(w);
}

/** « Widget », in a window centred on the screen (like the chart and the services): source, display, refresh, and a preview on a pasted sample
 * reply (no call is made). Nothing changes until « Appliquer ». */
const ALL_ENVIRONMENTS: Environment[] = ["prod", "test", "dev"];
const ENVIRONMENT_LABELS: Record<Environment, string> = { prod: "Production", test: "Test", dev: "Développement" };

export function WidgetOverlay({ widget, gallery, existingKeys, connections, workflows, environments = ALL_ENVIRONMENTS, onApply, onClose }: Props) {
  // a new widget starts in production when the workspace has one, else in its first environment
  const inWorkspace = (w: Widget): Widget =>
    environments.length === 0 || environments.includes(w.environment) ? w : { ...w, environment: environments[0] ?? w.environment };
  const [draft, setDraftRaw] = useState<Widget>(() => (widget ? widget : inWorkspace(newWidget("kpi"))));
  const setDraft: typeof setDraftRaw = (v) => setDraftRaw((d) => (typeof v === "function" ? v(d) : v));
  const [stage, setStage] = useState<"gallery" | "edit">(gallery && !widget ? "gallery" : "edit");
  const [columns, setColumns] = useState<string[]>([]);
  const [tab, setTab] = useState<Tab>("source");
  const [sample, setSample] = useState("");
  const [preview, setPreview] = useState<{ data?: unknown; problem?: string }>({});
  const { preview: callPreviewRaw } = useDashboardActions();
  const callPreview = useEffectEvent(callPreviewRaw);
  const problem = problemOf(draft);
  const patch = (p: Partial<Widget>) => setDraft((d) => ({ ...d, ...p }));
  const setSource = (s: Source) => patch({ source: s });
  const setDisplay = (p: object) => setDraft((d) => ({ ...d, display: { ...d.display, ...p } }));
  const kind = (k: WidgetKind) =>
    setDraft((d) => {
      const fresh = newWidget(k);
      return {
        ...fresh,
        key: d.key,
        title: d.title,
        refresh_seconds: d.refresh_seconds,
        environment: d.environment,
        layout: { ...fresh.layout, x: d.layout.x, y: d.layout.y },
      };
    });
  const sourceType = (t: SourceType) => {
    const first = (kinds: string[]) => connections.find((c) => kinds.includes(c.kind))?.name ?? "";
    if (t === "http") setSource({ type: "http", connection: first(HTTP_KINDS), path: "/" });
    else if (t === "sql") setSource({ type: "sql", connection: first(SQL_KINDS), statement: "", max_rows: 100 });
    else if (t === "workflow") setSource({ type: "workflow", workflow: workflows[0]?.slug ?? "" });
    else setSource({ type: "metric", name: ROW_KINDS.includes(draft.kind) ? "runs_per_day" : "runs_failed", days: 7 });
  };
  const apply = () => {
    const key = draft.key || uniqueKey(draft.title, existingKeys);
    const { snapshot: _s, ...rest } = draft;
    onApply(widget?.snapshot ? { ...rest, key, snapshot: widget.snapshot } : { ...rest, key });
    onClose();
  };

  const sampleText = sample.trim();
  const readable = draft.source.type === "metric"; // the server computes an internal indicator: no sample needed
  useEffect(() => {
    if (STATIC_KINDS.includes(draft.kind) || (!sampleText && !readable)) {
      setPreview({});
      return;
    }
    let parsed: unknown = null;
    if (sampleText) {
      try {
        parsed = JSON.parse(sampleText);
      } catch {
        setPreview({ problem: "La réponse d'exemple n'est pas du JSON valide." });
        return;
      }
    }
    let live = true;
    const timer = window.setTimeout(() => {
      callPreview(draft.kind, draft.source, draft.display, parsed)
        .then((r) => {
          if (live && r)
            setPreview(r.data !== undefined ? { data: r.data } : { problem: r.problem ?? (r.problems ? Object.values(r.problems)[0] : "Aperçu impossible.") });
        })
        .catch((e: unknown) => {
          if (live) setPreview({ problem: firstProblem(e) });
        });
    }, 400);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [sampleText, readable, draft.kind, draft.source, draft.display]);

  // the columns the rows have, to pick them from a list: asked to the server as a table (all columns), whatever the kind shows
  useEffect(() => {
    if (!ROW_KINDS.includes(draft.kind) || (!sampleText && !readable)) return;
    let sampleJson: unknown = null;
    try {
      sampleJson = sampleText ? JSON.parse(sampleText) : null;
    } catch {
      return;
    }
    let live = true;
    const timer = window.setTimeout(() => {
      callPreview("table", draft.source, {}, sampleJson)
        .then((r) => {
          const cols = (r?.data as { columns?: unknown } | undefined)?.columns;
          if (live && Array.isArray(cols)) setColumns(cols.filter((c): c is string => typeof c === "string"));
        })
        .catch(() => undefined);
    }, 500);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [sampleText, readable, draft.kind, draft.source]);
  const known = columns.length ? columns : columnsOf(widget?.snapshot?.data);

  const s = draft.source;
  const conns = (kinds: string[], current: string) => {
    const list = connections.filter((c) => kinds.includes(c.kind)).map((c) => c.name);
    return current && !list.includes(current) ? [current, ...list] : list;
  };
  const tabs = [
    { id: "source", label: "Source", icon: "link" as const },
    { id: "display", label: "Affichage", icon: "chart" as const },
    { id: "refresh", label: "Actualisation", icon: "clock" as const },
  ];
  const panes: Record<Tab, ReactNode> = {
    source: (
      <div className="sv-card">
        <Field id="wo-title" label="Titre du widget">
          <input id="wo-title" value={draft.title} maxLength={120} onChange={(e) => patch({ title: e.target.value })} />
        </Field>
        <Field id="wo-kind" label="Type de widget">
          <select id="wo-kind" value={draft.kind} onChange={(e) => kind(e.target.value as WidgetKind)}>
            {WIDGET_KINDS.map((k) => (
              <option key={k} value={k}>
                {KIND_LABELS[k]}
              </option>
            ))}
          </select>
        </Field>
        {s.type === "static" ? (
          <p className="hint">Aucune source : ce widget n'a rien à lire, il affiche ce que vous réglez dans l'onglet « Affichage ».</p>
        ) : (
          <Field id="wo-stype" label="D'où viennent les données">
            <select id="wo-stype" value={s.type} onChange={(e) => sourceType(e.target.value as SourceType)}>
              {(Object.keys(SOURCE_LABELS) as Exclude<SourceType, "static">[]).map((t) => (
                <option key={t} value={t}>
                  {SOURCE_LABELS[t]}
                </option>
              ))}
            </select>
          </Field>
        )}
        {s.type === "http" && (
          <>
            <Field id="wo-conn" label="Connexion">
              <select id="wo-conn" value={s.connection} onChange={(e) => setSource({ ...s, connection: e.target.value })}>
                <option value="">— choisir —</option>
                {conns(HTTP_KINDS, s.connection).map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </Field>
            <Field id="wo-path" label="Chemin" help="Commence par « / » : l'adresse de base vient de la connexion.">
              <input id="wo-path" value={s.path} maxLength={300} onChange={(e) => setSource({ ...s, path: e.target.value })} />
            </Field>
            <Field id="wo-vp" label="Où lire dans la réponse" help="Vide : toute la réponse (ex. data.rows).">
              <input id="wo-vp" value={s.value_path ?? ""} maxLength={300} onChange={(e) => setSource({ ...s, value_path: e.target.value || undefined })} />
            </Field>
          </>
        )}
        {s.type === "sql" && (
          <>
            <Field id="wo-conn" label="Connexion">
              <select id="wo-conn" value={s.connection} onChange={(e) => setSource({ ...s, connection: e.target.value })}>
                <option value="">— choisir —</option>
                {conns(SQL_KINDS, s.connection).map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </Field>
            <Field
              id="wo-sql"
              label="Requête SELECT"
              help="Lecture seule, une seule instruction. Les valeurs sont celles que vous écrivez ici : aucun visiteur n'en fournit."
            >
              <textarea
                id="wo-sql"
                className="mono"
                rows={6}
                spellCheck={false}
                maxLength={2000}
                value={s.statement}
                onChange={(e) => setSource({ ...s, statement: e.target.value })}
              />
            </Field>
            <Field id="wo-rows" label="Lignes au plus">
              <input
                id="wo-rows"
                type="number"
                min={1}
                max={200}
                value={s.max_rows ?? 100}
                onChange={(e) => setSource({ ...s, max_rows: Number(e.target.value) || undefined })}
              />
            </Field>
          </>
        )}
        {s.type === "workflow" && (
          <>
            <Field id="wo-wf" label="Workflow" help="Le dernier résultat réussi de ce workflow (rien n'est lancé par l'affichage).">
              <select id="wo-wf" value={s.workflow} onChange={(e) => setSource({ ...s, workflow: e.target.value })}>
                <option value="">— choisir —</option>
                {workflows.map((w) => (
                  <option key={w.slug} value={w.slug}>
                    {w.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field id="wo-vp" label="Où lire dans le résultat" help="Vide : tout le résultat (ex. rows).">
              <input id="wo-vp" value={s.value_path ?? ""} maxLength={300} onChange={(e) => setSource({ ...s, value_path: e.target.value || undefined })} />
            </Field>
          </>
        )}
        {s.type === "metric" && (
          <>
            <Field id="wo-metric" label="Indicateur">
              <select id="wo-metric" value={s.name} onChange={(e) => setSource({ ...s, name: e.target.value as MetricName })}>
                {METRICS.filter((m) => SCALAR_METRICS.includes(m) === FIGURE_KINDS.includes(draft.kind)).map((m) => (
                  <option key={m} value={m}>
                    {METRIC_LABELS[m]}
                  </option>
                ))}
              </select>
            </Field>
            <p className="hint" data-testid="metric-origin">
              Calculé par le serveur à partir des exécutions de workflows de cet espace, en environnement « {ENVIRONMENT_LABELS[draft.environment]} » (à changer
              dans l'onglet Actualisation) : aucune connexion n'est utilisée.
            </p>
            <Field id="wo-days" label="Sur les derniers jours">
              <input
                id="wo-days"
                type="number"
                min={1}
                max={90}
                value={s.days ?? 7}
                onChange={(e) => setSource({ ...s, days: Math.min(90, Math.max(1, Number(e.target.value) || 7)) })}
              />
            </Field>
          </>
        )}
      </div>
    ),
    display: (
      <div className="sv-card">
        {draft.kind === "kpi" && <KpiSettings display={draft.display as KpiDisplay} onChange={setDisplay} />}
        {draft.kind === "gauge" && <GaugeSettings display={draft.display as GaugeDisplay} onChange={setDisplay} />}
        {draft.kind === "list" && <ListSettings display={draft.display as ListDisplay} columns={known} onChange={setDisplay} />}
        {draft.kind === "status" && <StatusSettings display={draft.display as StatusDisplay} columns={known} onChange={setDisplay} />}
        {draft.kind === "text" && <TextSettings display={draft.display as { text?: string }} onChange={setDisplay} />}
        {draft.kind === "clock" && <ClockSettings display={draft.display as { timezone?: string }} onChange={setDisplay} />}
        {draft.kind === "chart" && <ChartSettings display={draft.display as ChartDisplay} onChange={setDisplay} />}
        {draft.kind === "table" && (
          <>
            <Field
              id="wo-cols"
              label="Colonnes (séparées par des virgules)"
              help="Vide : toutes les colonnes (8 au plus). Pour lire dans un objet de la ligne, notez le chemin : cve.id."
            >
              <input
                id="wo-cols"
                value={((draft.display as TableDisplay).columns ?? []).join(", ")}
                onChange={(e) => setDisplay({ columns: names(e.target.value).slice(0, 8) })}
              />
            </Field>
            <Field id="wo-max" label="Lignes au plus">
              <input
                id="wo-max"
                type="number"
                min={1}
                max={100}
                value={(draft.display as TableDisplay).max_rows ?? 10}
                onChange={(e) => setDisplay({ max_rows: Math.min(100, Math.max(1, Number(e.target.value) || 10)) })}
              />
            </Field>
          </>
        )}
      </div>
    ),
    refresh: (
      <div className="sv-card">
        <Field id="wo-every" label="Actualiser toutes les" help="Le serveur lit la source à cette cadence, quel que soit le nombre de visiteurs.">
          <select id="wo-every" value={draft.refresh_seconds} onChange={(e) => patch({ refresh_seconds: Number(e.target.value) })}>
            {REFRESH_PRESETS.some(([n]) => n === draft.refresh_seconds) ? null : <option value={draft.refresh_seconds}>{draft.refresh_seconds} s</option>}
            {REFRESH_PRESETS.map(([n, label]) => (
              <option key={n} value={n}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field id="wo-env" label="Environnement" help="Détermine les connexions utilisées.">
          <select id="wo-env" value={draft.environment} onChange={(e) => patch({ environment: e.target.value as Environment })}>
            {(environments.includes(draft.environment) ? environments : [draft.environment, ...environments]).map((e) => (
              <option key={e} value={e}>
                {ENVIRONMENT_LABELS[e]}
                {environments.includes(e) ? "" : " (absent de l'espace)"}
              </option>
            ))}
          </select>
        </Field>
        <Field id="wo-w" label="Largeur" help="En colonnes, sur 12. Le glisser-déposer du tableau règle aussi la taille.">
          <input
            id="wo-w"
            type="number"
            min={1}
            max={12}
            value={draft.layout.w}
            onChange={(e) => patch({ layout: inGrid({ ...draft.layout, w: Number(e.target.value) || 1 }) })}
          />
        </Field>
        <Field id="wo-h" label="Hauteur" help="En rangées de 64 px.">
          <input
            id="wo-h"
            type="number"
            min={1}
            max={12}
            value={draft.layout.h}
            onChange={(e) => patch({ layout: inGrid({ ...draft.layout, h: Number(e.target.value) || 1 }) })}
          />
        </Field>
      </div>
    ),
  };
  if (stage === "gallery")
    return (
      <Overlay
        variant="modal"
        wide
        title="Nouveau widget : choisir un modèle"
        onClose={onClose}
        footer={
          <button type="button" onClick={onClose}>
            Annuler
          </button>
        }
      >
        <WidgetGallery
          onPick={(w) => {
            setDraft(inWorkspace(w));
            setStage("edit");
          }}
        />
      </Overlay>
    );
  // the preview is drawn at the real size of the widget: rows of 64 px (16 px apart), about 84 px per column
  const { w: cols, h: rows } = draft.layout;
  const frame = { width: `min(100%, ${cols * 84 + (cols - 1) * 16}px)`, height: `${rows * 64 + (rows - 1) * 16}px` };
  const shown: Widget = {
    ...draft,
    snapshot: { status: "ok", data: preview.data ?? null, fetched_at: null, error: "", stale: false },
  };
  return (
    <Overlay
      variant="modal"
      wide
      title={widget ? `Widget — « ${widget.title || widget.key} »` : "Nouveau widget"}
      onClose={onClose}
      footer={
        <>
          {gallery && !widget && (
            <button type="button" onClick={() => setStage("gallery")}>
              ← Modèles
            </button>
          )}
          <button type="button" onClick={onClose}>
            Annuler
          </button>
          <button type="button" className="primary" onClick={apply} disabled={Boolean(problem)}>
            Appliquer
          </button>
        </>
      }
    >
      <div className="sv-top">
        <div className="cc-tabs">
          <ModeTabs label="Réglages du widget" active={tab} onChange={(t) => setTab(t as Tab)} tabs={tabs} />
        </div>
        <HelpTip label="Aide : widget">
          Le serveur lit la source en arrière-plan et garde le dernier résultat : les visiteurs ne déclenchent aucun appel. Rien n'est modifié avant « Appliquer
          ».
        </HelpTip>
        {problem && (
          <span role="alert" className="field-error sv-bad">
            <FormIcon name="warn" size={14} /> {problem}
          </span>
        )}
      </div>
      <div className="sv-cols">
        <div className="sv-form">{panes[tab]}</div>
        <section className="sv-card" aria-label="Aperçu">
          <h3>
            <FormIcon name="eye" size={16} /> Aperçu
          </h3>
          {!STATIC_KINDS.includes(draft.kind) && (
            <div className="field">
              <label htmlFor="wo-sample">Réponse d'exemple (JSON)</label>
              <textarea
                id="wo-sample"
                className="mono"
                rows={5}
                spellCheck={false}
                value={sample}
                onChange={(e) => setSample(e.target.value)}
                placeholder='{ "data": { "rows": [ { "mois": "Jan", "ventes": 3 } ] } }'
              />
              <p className="hint">
                {readable
                  ? "Un indicateur interne est calculé pour de vrai ; collez une réponse pour essayer un autre jeu de données."
                  : "Collez ce que la source renverrait : le serveur la lit avec ces réglages, sans appeler la source."}
              </p>
            </div>
          )}
          <div className="wo-preview" aria-live="polite">
            {preview.problem && (
              <p role="alert" className="field-error">
                {preview.problem}
              </p>
            )}
            {!preview.problem && (STATIC_KINDS.includes(draft.kind) || preview.data !== undefined) && (
              <div className="wo-frame">
                <div style={frame} data-testid="preview-frame">
                  <WidgetCard widget={shown} />
                </div>
              </div>
            )}
          </div>
        </section>
      </div>
    </Overlay>
  );
}
