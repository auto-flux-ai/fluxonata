import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ModeTabs } from "../forms/ModeTabs";
import { PageHeader } from "../components/PageHeader";
import { RowIcon } from "../components/RowIcon";
import { useApp } from "../context";
import { relativeDate } from "../i18n";
import { firstProblem, useDashboard, useDashboardActions, useDashboards } from "../dashboards/api";
import { compact, firstFree, resizeTo, type Rect } from "../dashboards/grid";
import { uniqueKey } from "../dashboards/keys";
import { DashboardGrid } from "../dashboards/DashboardGrid";
import type { Dashboard, DashboardBody, DashboardSummary, Environment, Widget } from "../dashboards/types";
import { WidgetCard } from "../dashboards/WidgetCard";
import { WidgetOverlay, type ConnectionInfo, type WorkflowInfo } from "../dashboards/WidgetOverlay";
import { useWsQuery } from "../lib";
import { NotFoundPage } from "./NotFoundPage";

const TILE_TONE: Record<string, string> = {
  kpi: "strong",
  gauge: "strong",
  chart: "mid",
  table: "soft",
  list: "soft",
  text: "faint",
  clock: "faint",
};

/** A dashboard in miniature: its widgets as blocks on the 12 columns, so that it is recognised before it is opened. */
function Miniature({ tiles }: { tiles: DashboardSummary["tiles"] }) {
  const rows = Math.max(4, ...tiles.map((t) => t.y + t.h));
  return (
    <svg className="dash-mini" viewBox={`0 0 12 ${rows}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true" focusable="false">
      {tiles.map((t, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: les blocs n'ont pas d'identité, seulement une place
        <rect key={i} className={`dash-tile ${TILE_TONE[t.kind] ?? "soft"}`} x={t.x + 0.08} y={t.y + 0.08} width={t.w - 0.16} height={t.h - 0.16} rx={0.25} />
      ))}
      {tiles.length === 0 && (
        <text x="6" y={rows / 2} textAnchor="middle" className="dash-mini-empty">
          vide
        </text>
      )}
    </svg>
  );
}

/** The list of the workspace's dashboards, the form that creates one and the removal of one. */
export function DashboardsPage() {
  const { can } = useApp();
  const list = useDashboards();
  const { create, remove } = useDashboardActions();
  const go = useNavigate();
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const nameInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (creating) nameInput.current?.focus(); // the person has just asked for the form: the cursor goes to its field
  }, [creating]);
  const [error, setError] = useState("");
  const [removing, setRemoving] = useState<{ slug: string; name: string } | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      const d = await create(name.trim());
      go(`/dashboards/${d.slug}`);
    } catch (err) {
      setError(firstProblem(err));
    }
  };
  const rows = list.data?.results ?? [];
  return (
    <>
      <PageHeader
        title="Tableaux de bord"
        description="Des chiffres, des graphiques et des tableaux lus depuis un workflow, une API, une base de données ou les exécutions, partagés par tout l'espace."
        actions={
          can("publish") && !creating ? (
            <button type="button" className="primary" onClick={() => setCreating(true)}>
              Nouveau tableau de bord
            </button>
          ) : undefined
        }
      />
      {can("publish") && creating && (
        <form onSubmit={(e) => void submit(e)} className="dash-new" aria-label="Nouveau tableau de bord">
          <div className="field">
            <label htmlFor="dash-name">Nom du tableau</label>
            <input id="dash-name" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} required ref={nameInput} />
          </div>
          <button type="submit" className="primary" disabled={!name.trim()}>
            Créer le tableau de bord
          </button>
          <button
            type="button"
            onClick={() => {
              setCreating(false);
              setName("");
              setError("");
            }}
          >
            Annuler
          </button>
        </form>
      )}
      {error && (
        <p role="alert" className="field-error">
          {error}
        </p>
      )}
      {list.isLoading && (
        <p className="hint" role="status">
          Chargement…
        </p>
      )}
      {list.data && rows.length === 0 && (
        <div className="dash-empty">
          <p>
            <strong>Aucun tableau de bord pour l'instant.</strong>
          </p>
          <p className="hint">Un tableau rassemble des widgets (indicateurs, graphiques, listes) que tout l'espace consulte au même endroit.</p>
        </div>
      )}
      {rows.length > 0 && (
        <ul className="dash-list" aria-label="Tableaux de bord">
          {rows.map((d) => (
            <li key={d.slug} className="dash-item">
              <Link className="dash-thumb" to={`/dashboards/${d.slug}`} tabIndex={-1} aria-hidden="true">
                <Miniature tiles={d.tiles} />
              </Link>
              <div className="dash-item-main">
                <Link className="dash-item-title" to={`/dashboards/${d.slug}`}>
                  {d.name}
                </Link>
                {d.description && <p className="dash-item-desc">{d.description}</p>}
                <p className="dash-item-meta">
                  <span>
                    {d.widgets_count} widget{d.widgets_count > 1 ? "s" : ""}
                  </span>
                  <span aria-hidden="true">·</span>
                  <span title={d.updated_at}>modifié {relativeDate(d.updated_at)}</span>
                </p>
                <p className="dash-item-badges">
                  {d.is_home && <span className="chip chip-ok">Accueil</span>}
                  {d.for_catalog && d.published && <span className="chip">Catalogue</span>}
                  {!d.published && (
                    <span className="chip" title="Visible des éditeurs seulement">
                      Brouillon
                    </span>
                  )}
                </p>
              </div>
              <div className="dash-item-actions">
                <Link className="btn-s" to={`/dashboards/${d.slug}`}>
                  Ouvrir
                </Link>
                {can("publish") && (
                  <button
                    type="button"
                    className="btn-s quiet"
                    onClick={() => setRemoving({ slug: d.slug, name: d.name })}
                    aria-label={`Supprimer le tableau « ${d.name} »`}
                  >
                    Supprimer
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {removing && (
        <ConfirmDialog
          title={`Supprimer « ${removing.name} » ?`}
          confirmLabel="Supprimer le tableau"
          onCancel={() => setRemoving(null)}
          onConfirm={() => {
            void remove(removing.slug)
              .then(() => setRemoving(null))
              .catch((e: unknown) => {
                setRemoving(null);
                setError(firstProblem(e));
              });
          }}
        >
          Le tableau et tous ses widgets seront supprimés pour tout l'espace. Cette action est définitive.
        </ConfirmDialog>
      )}
    </>
  );
}

interface Draft {
  name: string;
  description: string;
  is_home: boolean;
  published: boolean;
  for_catalog: boolean;
  widgets: Widget[];
}
const body = (d: Draft): DashboardBody => ({ ...d, widgets: d.widgets.map(({ snapshot: _s, ...w }) => w) });

/** One dashboard: read by everyone, customised (explicit « Enregistrer », no autosave) by who may edit it. */
export function DashboardPage() {
  const { slug = "" } = useParams();
  const { workspace } = useApp();
  const go = useNavigate();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [open, setOpen] = useState<{ index: number | null } | null>(null);
  const [tab, setTab] = useState<"design" | "info">("design"); // the settings are one tab, the layout of the widgets the other: neither takes the space of the other
  const [removing, setRemoving] = useState<number | "all" | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const editing = draft !== null;
  const q = useDashboard(slug, !editing);
  const actions = useDashboardActions();
  const conns = useWsQuery<{ results: ConnectionInfo[] }>("connections", "/connections/", { enabled: editing });
  const wfs = useWsQuery<{ results: WorkflowInfo[] }>("dash-workflows", "/workflows/", { enabled: editing });
  if (q.isError) return <NotFoundPage />;
  const d: Dashboard | undefined = q.data;
  if (!d)
    return (
      <p className="hint" role="status">
        Chargement…
      </p>
    );
  const shown = draft?.widgets ?? d.widgets;
  const start = () => {
    setError("");
    setTab("design");
    setDraft({ name: d.name, description: d.description, is_home: d.is_home, published: d.published, for_catalog: d.for_catalog, widgets: d.widgets });
  };
  const put = (p: Partial<Draft>) => setDraft((x) => (x ? { ...x, ...p } : x));
  const relayout = (layouts: Rect[]) => draft && put({ widgets: draft.widgets.map((w, i) => ({ ...w, layout: layouts[i] as Rect })) });
  const duplicate = (i: number) => {
    if (!draft) return;
    const src = draft.widgets[i] as Widget;
    const title = `${src.title} (copie)`.slice(0, 120);
    const at = firstFree(
      draft.widgets.map((x) => x.layout),
      src.layout.w,
      src.layout.h,
    );
    put({
      widgets: [
        ...draft.widgets,
        {
          ...src,
          key: uniqueKey(
            title,
            draft.widgets.map((x) => x.key),
          ),
          title,
          layout: at,
        },
      ],
    });
  };
  const apply = (w: Widget) => {
    if (!draft || !open) return;
    if (open.index === null) {
      const at = firstFree(
        draft.widgets.map((x) => x.layout),
        w.layout.w,
        w.layout.h,
      );
      put({ widgets: [...draft.widgets, { ...w, layout: at }] });
      return;
    }
    const widgets = draft.widgets.map((x, i) => (i === open.index ? w : x));
    put({
      widgets: widgets.map((x, i) => ({
        ...x,
        layout: resizeTo(
          widgets.map((y) => y.layout),
          open.index as number,
          w.layout.w,
          w.layout.h,
        )[i] as Rect,
      })),
    });
  };
  const save = async () => {
    if (!draft) return;
    setSaving(true);
    setError("");
    try {
      await actions.save(slug, body(draft));
      setDraft(null);
    } catch (e) {
      setError(firstProblem(e));
    } finally {
      setSaving(false);
    }
  };
  const editing_widget = open && open.index !== null ? (draft?.widgets[open.index] ?? null) : null;
  return (
    <>
      <p>
        <Link to="/dashboards">← Tableaux de bord</Link>
      </p>
      {draft ? (
        <section className="adm-card dash-form" aria-label="Réglages du tableau">
          <div className="dash-bar">
            <ModeTabs
              label="Parties du tableau"
              active={tab}
              onChange={(t) => setTab(t as "design" | "info")}
              tabs={[
                { id: "design", label: "Design", icon: "design" },
                { id: "info", label: "Informations", icon: "info" },
              ]}
            />
            <span style={{ flex: 1 }} />
            <div className="dash-actions">
              <button type="button" className="primary" onClick={() => void save()} disabled={saving || !draft.name.trim()}>
                Enregistrer
              </button>
              <button
                type="button"
                onClick={() => {
                  setDraft(null);
                  setError("");
                }}
              >
                Annuler
              </button>
              <button type="button" className="danger" onClick={() => setRemoving("all")}>
                Supprimer le tableau
              </button>
            </div>
          </div>
          {tab === "info" && (
            <div className="dash-pane">
              <div className="dash-form-ident">
                <div className="field">
                  <label htmlFor="dash-title">Nom du tableau</label>
                  <input id="dash-title" value={draft.name} maxLength={120} onChange={(e) => put({ name: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="dash-desc">Description</label>
                  <input id="dash-desc" value={draft.description} maxLength={300} onChange={(e) => put({ description: e.target.value })} />
                </div>
              </div>
              <fieldset className="dash-visibility">
                <legend>Qui voit ce tableau</legend>
                <div className="dash-opt">
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={draft.published}
                      onChange={(e) => put({ published: e.target.checked, ...(e.target.checked ? {} : { is_home: false, for_catalog: false }) })}
                    />
                    <span>Publié : visible par tous les membres de l'espace</span>
                  </label>
                  <p className="hint">
                    Les lecteurs voient ce que les sources de chaque widget lisent (API, base, workflow) : relisez-les avant de publier. Un brouillon n'est vu
                    que de ceux qui peuvent modifier.
                  </p>
                </div>
                <div className="dash-opt">
                  <label className="check">
                    <input type="checkbox" checked={draft.for_catalog} disabled={!draft.published} onChange={(e) => put({ for_catalog: e.target.checked })} />
                    <span>Visible des utilisateurs du catalogue</span>
                  </label>
                  <p className="hint">
                    Les personnes dont le rôle est « Catalogue » n'ont pas accès au reste de l'espace : elles ne verront que les tableaux publiés où cette case
                    est cochée, en lecture seule, avec les chiffres que leurs sources lisent.
                  </p>
                </div>
                <div className="dash-opt">
                  <label className="check">
                    <input type="checkbox" checked={draft.is_home} disabled={!draft.published} onChange={(e) => put({ is_home: e.target.checked })} />
                    <span>Afficher sur l'accueil</span>
                  </label>
                  <p className="hint">Le tableau apparaît sous les cartes de la page d'accueil (un seul par espace).</p>
                </div>
              </fieldset>
            </div>
          )}
          {tab === "design" && (
            <div className="dash-pane dash-tools">
              <button type="button" onClick={() => setOpen({ index: null })} aria-haspopup="dialog">
                Ajouter un widget
              </button>
              {draft.widgets.length > 1 && (
                <button type="button" onClick={() => relayout(compact(draft.widgets.map((w) => w.layout)))}>
                  Compacter
                </button>
              )}
              <p className="hint">
                Glissez un widget par sa poignée ⠿ (coin haut gauche) et redimensionnez-le par ◢ ; au clavier, flèches pour déplacer et Maj + flèches pour
                redimensionner.
              </p>
            </div>
          )}
        </section>
      ) : (
        <>
          <h1>{d.name}</h1>
          {!d.published && (
            <p className="hint" role="status">
              Brouillon : ce tableau n'est visible que de ceux qui peuvent modifier. Personnalisez-le puis cochez « Publié ».
            </p>
          )}
          {d.description && <p>{d.description}</p>}
        </>
      )}
      {!editing && d.can_edit && (
        <div className="dash-edit">
          <button type="button" className="primary" onClick={start}>
            Personnaliser
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="field-error">
          {error}
        </p>
      )}
      {(!draft || tab === "design") && shown.length === 0 && (
        <p className="hint">{editing ? "Aucun widget : ajoutez-en un." : "Ce tableau de bord est vide."}</p>
      )}
      {(!draft || tab === "design") && (
        <DashboardGrid
          widgets={shown}
          onLayout={draft ? relayout : undefined}
          label={`Widgets de « ${d.name} »`}
          render={(w, i) => (
            <WidgetCard
              widget={w}
              onRefresh={editing ? undefined : (key) => actions.refreshWidget(slug, key)}
              actions={
                draft && (
                  <>
                    <button
                      type="button"
                      className="icon-btn neutral-icon dw-act"
                      onClick={() => setOpen({ index: i })}
                      aria-label={`Modifier « ${w.title} »`}
                      title="Modifier"
                    >
                      <RowIcon name="edit" />
                    </button>
                    <button
                      type="button"
                      className="icon-btn neutral-icon dw-act"
                      onClick={() => duplicate(i)}
                      aria-label={`Dupliquer « ${w.title} »`}
                      title="Dupliquer"
                    >
                      <RowIcon name="copy" />
                    </button>
                    <button type="button" className="icon-btn dw-act" onClick={() => setRemoving(i)} aria-label={`Supprimer « ${w.title} »`} title="Supprimer">
                      <RowIcon name="trash" />
                    </button>
                  </>
                )
              }
            />
          )}
        />
      )}
      {open && draft && (
        <WidgetOverlay
          widget={editing_widget}
          gallery
          existingKeys={draft.widgets.map((w) => w.key)}
          connections={conns.data?.results ?? []}
          workflows={wfs.data?.results ?? []}
          environments={workspace.environments.map((e) => e.kind as Environment)}
          onApply={apply}
          onClose={() => setOpen(null)}
        />
      )}
      {removing !== null && draft && (
        <ConfirmDialog
          title={removing === "all" ? `Supprimer « ${d.name} » ?` : `Retirer « ${draft.widgets[removing]?.title} » ?`}
          confirmLabel={removing === "all" ? "Supprimer le tableau" : "Retirer le widget"}
          onCancel={() => setRemoving(null)}
          onConfirm={() => {
            if (removing === "all") {
              void actions
                .remove(slug)
                .then(() => go("/dashboards"))
                .catch((e: unknown) => setError(firstProblem(e)));
            } else put({ widgets: draft.widgets.filter((_, i) => i !== removing) });
            setRemoving(null);
          }}
        >
          <p>
            {removing === "all"
              ? "Le tableau et ses widgets sont supprimés pour tout l'espace."
              : "Le widget disparaît de ce brouillon ; il n'est retiré du tableau qu'à l'enregistrement."}
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
