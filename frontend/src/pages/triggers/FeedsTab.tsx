import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { apiAll, type WorkflowSummary } from "../../api";
import { Badge, EmptyRow } from "../../components/AdminUi";
import { HelpTip } from "../../components/HelpTip";
import { Overlay } from "../../components/Overlay";
import { RowIcon } from "../../components/RowIcon";
import { useApp } from "../../context";
import { IconLabel } from "../../forms/FormIcon";
import { formatDate } from "../../i18n";
import { errorText, useWsMutation, useWsQuery } from "../../lib";
import { EMPTY_FILTER, type Filter, FilterEditor } from "./FilterEditor";
import { PreviewTable, type PreviewRow } from "./PreviewTable";

interface Feed {
  id: number;
  name: string;
  workflow: string;
  environment: string;
  source: string;
  request: { url?: string };
  interval_seconds: number;
  mode: string;
  enabled: boolean;
  item_filter: Filter;
  max_runs_per_hour: number;
  fired_total: number;
  filtered_total: number;
  last_poll_at: string | null;
  last_ok: boolean | null;
  last_note: string;
  last_preview: PreviewRow[] | null;
}
const EVERY: [string, number][] = [
  ["Toutes les 5 minutes", 300],
  ["Toutes les 15 minutes", 900],
  ["Toutes les heures", 3600],
  ["Une fois par jour", 86400],
];
const EMPTY = { name: "", url: "", workflow: "", environment: "test", interval_seconds: 900, mode: "per_item", fire_existing: false, max_runs_per_hour: 60 };

/** Flux RSS / Atom : un workflow par nouvel article retenu par le filtre. */
export function FeedsTab() {
  const { can, workspace } = useApp();
  const edit = can("publish");
  const wfs = useQuery({ queryKey: ["workflows", workspace.slug], queryFn: () => apiAll<WorkflowSummary>(`/workspaces/${workspace.slug}/workflows/`) });
  const q = useWsQuery<{ results: Feed[] }>("polls", "/poll-triggers/", { refetchInterval: 5000 });
  const feeds = (q.data?.results ?? []).filter((r) => r.source === "feed");
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(EMPTY);
  const [flt, setFlt] = useState<Filter>(EMPTY_FILTER);
  const [shown, setShown] = useState<number | null>(null);
  const add = useWsMutation<Record<string, unknown>, Feed>("POST", "/poll-triggers/", ["polls"]);
  const toggle = useWsMutation<{ id: number; enabled: boolean }>("PATCH", (i) => `/poll-triggers/${i.id}/`, ["polls"]);
  const now = useWsMutation<{ id: number; preview: boolean }>("POST", (i) => `/poll-triggers/${i.id}/poll-now/`, ["polls"]);
  const del = useWsMutation<{ id: number }>("DELETE", (i) => `/poll-triggers/${i.id}/`, ["polls"]);
  const publishable = (wfs.data?.results ?? []).filter((w) => w.latest_version);
  const submit = () =>
    add.mutate({
      source: "feed",
      name: f.name,
      workflow: f.workflow,
      environment: f.environment,
      interval_seconds: f.interval_seconds,
      request: { url: f.url },
      mode: f.mode,
      fire_existing: f.fire_existing,
      item_filter: flt,
      max_runs_per_hour: f.max_runs_per_hour,
    });
  const current = feeds.find((r) => r.id === shown);
  return (
    <>
      <p className="help-row">
        <HelpTip caption="À savoir">
          Lit un flux <strong>RSS</strong> ou <strong>Atom</strong> à intervalle régulier et lance le workflow pour chaque nouvel article que le filtre retient.
          Le workflow reçoit l'article dans <code>item</code> (titre, lien, résumé, contenu, date, auteur, catégories). Le premier relevé mémorise l'existant.
        </HelpTip>
      </p>
      <section className="adm-card">
        <div className="adm-filters">
          <span className="lst-count" role="status">
            {feeds.length} flux
          </span>
          <span style={{ flex: 1 }} />
          {edit && (
            <button
              type="button"
              className="primary"
              aria-haspopup="dialog"
              onClick={() => {
                add.reset();
                setF(EMPTY);
                setFlt(EMPTY_FILTER);
                setOpen(true);
              }}
            >
              <IconLabel icon="plus">Nouveau flux RSS / Atom</IconLabel>
            </button>
          )}
        </div>
        <div className="table-wrap">
          <table className="adm-table">
            <caption className="sr-only">Flux RSS et Atom</caption>
            <thead>
              <tr>
                <th scope="col">Nom</th>
                <th scope="col">Flux</th>
                <th scope="col">Workflow</th>
                <th scope="col">Dernier relevé</th>
                <th scope="col">Lancés / écartés</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {feeds.map((r) => (
                <tr key={r.id}>
                  <td>
                    {r.name}
                    {!r.enabled && (
                      <>
                        {" "}
                        <Badge tone="draft">⏸ Désactivé</Badge>
                      </>
                    )}
                  </td>
                  <td>{r.request.url}</td>
                  <td>
                    {r.workflow} ({r.environment})
                  </td>
                  <td>
                    {r.last_poll_at ? (
                      <>
                        {r.last_ok ? "✔" : "✖"} {r.last_note}
                        <br />
                        <span className="hint">{formatDate(r.last_poll_at)}</span>
                      </>
                    ) : (
                      <span className="hint">{r.last_note || "Pas encore relevé"}</span>
                    )}
                  </td>
                  <td>
                    {r.fired_total} / {r.filtered_total}
                  </td>
                  <td>
                    {edit && (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            now.mutate({ id: r.id, preview: true });
                            setShown(r.id);
                          }}
                        >
                          Essayer (sans rien lancer)
                        </button>{" "}
                        <button type="button" onClick={() => toggle.mutate({ id: r.id, enabled: !r.enabled })}>
                          {r.enabled ? "Désactiver" : "Activer"}
                        </button>{" "}
                        <button
                          type="button"
                          className="icon-btn danger-icon"
                          onClick={() => del.mutate({ id: r.id })}
                          aria-label={`Supprimer le flux ${r.name}`}
                          title="Supprimer"
                        >
                          <RowIcon name="trash" />
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
              {feeds.length === 0 && <EmptyRow cols={6}>Aucun flux RSS / Atom.</EmptyRow>}
            </tbody>
          </table>
        </div>
      </section>
      {current && (
        <Overlay
          title={`Essai : ${current.name}`}
          description="Les articles du flux et le verdict du filtre. Le relevé a lieu dans quelques secondes."
          onClose={() => setShown(null)}
          footer={
            <button type="button" className="primary" onClick={() => setShown(null)}>
              Fermer
            </button>
          }
        >
          <PreviewTable rows={current.last_preview} />
        </Overlay>
      )}
      {edit && open && (
        <Overlay
          title="Nouveau flux RSS / Atom"
          description="Quel flux lire, quels articles retenir, et quoi lancer."
          onClose={() => setOpen(false)}
          footer={
            add.data ? (
              <button type="button" className="primary" onClick={() => setOpen(false)}>
                Fermer
              </button>
            ) : (
              <>
                <button type="button" onClick={() => setOpen(false)}>
                  Annuler
                </button>
                <button type="button" className="primary" onClick={submit} disabled={add.isPending}>
                  Créer
                </button>
              </>
            )
          }
        >
          {add.data ? (
            <p role="status">✔ Flux créé : le premier relevé aura lieu dans quelques secondes.</p>
          ) : (
            <div>
              <div className="field">
                <label htmlFor="fd-n">Nom</label>
                <input id="fd-n" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="fd-u">Adresse du flux</label>
                <input id="fd-u" value={f.url} placeholder="https://exemple.fr/rss.xml" onChange={(e) => setF({ ...f, url: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="fd-w">Workflow à lancer</label>
                <select id="fd-w" value={f.workflow} onChange={(e) => setF({ ...f, workflow: e.target.value })}>
                  <option value="">Choisir…</option>
                  {publishable.map((w) => (
                    <option key={w.slug} value={w.slug}>
                      {w.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="fd-m">Lancement</label>
                <select id="fd-m" value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value })}>
                  <option value="per_item">Une exécution par article retenu (entrée « item »)</option>
                  <option value="batch">Une exécution pour tous (entrée « items »)</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="fd-i">Fréquence</label>
                <select id="fd-i" value={f.interval_seconds} onChange={(e) => setF({ ...f, interval_seconds: Number(e.target.value) })}>
                  {EVERY.map(([l, s]) => (
                    <option key={s} value={s}>
                      {l}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="fd-e">Environnement</label>
                <select id="fd-e" value={f.environment} onChange={(e) => setF({ ...f, environment: e.target.value })}>
                  <option value="test">Recette</option>
                  <option value="prod">Production</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="fd-c">Plafond d'exécutions par heure</label>
                <input
                  id="fd-c"
                  type="number"
                  min={1}
                  max={1000}
                  value={f.max_runs_per_hour}
                  onChange={(e) => setF({ ...f, max_runs_per_hour: Number(e.target.value) })}
                />
              </div>
              <div className="field field-inline">
                <input id="fd-x" type="checkbox" checked={f.fire_existing} onChange={(e) => setF({ ...f, fire_existing: e.target.checked })} />
                <label htmlFor="fd-x">Lancer aussi pour les articles déjà présents au premier relevé</label>
              </div>
              <FilterEditor value={flt} onChange={setFlt} idPrefix="fd-f" />
              {add.error && (
                <p role="alert" className="field-error">
                  Erreur : {errorText(add.error)}
                </p>
              )}
            </div>
          )}
        </Overlay>
      )}
    </>
  );
}
