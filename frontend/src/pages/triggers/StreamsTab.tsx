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

interface Stream {
  id: number;
  name: string;
  workflow: string;
  environment: string;
  protocol: "sse" | "websocket";
  request: { url?: string };
  enabled: boolean;
  connected: boolean;
  last_event_at: string | null;
  last_note: string;
  reconnects: number;
  received_total: number;
  fired_total: number;
  filtered_total: number;
  dropped_total: number;
  last_preview: PreviewRow[] | null;
  preview_requested: boolean;
}
interface Conn {
  name: string;
  label: string;
  kind: string;
}
const KINDS = ["http_bearer", "api_key", "basic", "oauth2_client", "oauth2_code"];
const EMPTY = { name: "", protocol: "sse", url: "", connection: "", workflow: "", environment: "test", id_path: "id", max_runs_per_hour: 60, subscribe: "" };

/** Flux continus (SSE, WebSocket) : une connexion maintenue par un worker, un workflow par message retenu. */
export function StreamsTab() {
  const { can, workspace } = useApp();
  const edit = can("publish");
  const wfs = useQuery({ queryKey: ["workflows", workspace.slug], queryFn: () => apiAll<WorkflowSummary>(`/workspaces/${workspace.slug}/workflows/`) });
  const q = useWsQuery<{ results: Stream[] }>("streams", "/stream-triggers/", { refetchInterval: 4000 });
  const rows = q.data?.results ?? [];
  const conns = (useWsQuery<{ results: Conn[] }>("connections", "/connections/").data?.results ?? []).filter((c) => KINDS.includes(c.kind));
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(EMPTY);
  const [flt, setFlt] = useState<Filter>(EMPTY_FILTER);
  const [shown, setShown] = useState<number | null>(null);
  const add = useWsMutation<Record<string, unknown>, Stream>("POST", "/stream-triggers/", ["streams"]);
  const toggle = useWsMutation<{ id: number; enabled: boolean }>("PATCH", (i) => `/stream-triggers/${i.id}/`, ["streams"]);
  const test = useWsMutation<{ id: number }>("POST", (i) => `/stream-triggers/${i.id}/preview/`, ["streams"]);
  const del = useWsMutation<{ id: number }>("DELETE", (i) => `/stream-triggers/${i.id}/`, ["streams"]);
  const publishable = (wfs.data?.results ?? []).filter((w) => w.latest_version);
  const submit = () =>
    add.mutate({
      name: f.name,
      protocol: f.protocol,
      workflow: f.workflow,
      environment: f.environment,
      id_path: f.id_path,
      max_runs_per_hour: f.max_runs_per_hour,
      item_filter: flt,
      request: {
        url: f.url,
        ...(f.connection ? { connection: f.connection } : {}),
        ...(f.protocol === "websocket" && f.subscribe.trim()
          ? {
              subscribe: f.subscribe
                .split("\n")
                .map((s) => s.trim())
                .filter(Boolean),
            }
          : {}),
      },
    });
  const state = (r: Stream) =>
    !r.enabled ? <Badge tone="draft">⏸ Arrêté</Badge> : r.connected ? <Badge tone="ok">● Connecté</Badge> : <Badge tone="warn">↻ Reconnexion</Badge>;
  const current = rows.find((r) => r.id === shown);
  return (
    <>
      <p className="help-row">
        <HelpTip caption="À savoir">
          Garde une connexion ouverte avec un service qui <strong>pousse</strong> ses messages (SSE ou WebSocket) et lance le workflow pour chaque message que
          le filtre retient. La connexion est tenue par un worker, relancée avec attente progressive en cas de coupure. Le message arrive dans <code>item</code>{" "}
          (data, event, id, received_at et champs JSON).
        </HelpTip>
      </p>
      <section className="adm-card">
        <div className="adm-filters">
          <span className="lst-count" role="status">
            {rows.length} flux continu(s)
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
              <IconLabel icon="plus">Nouveau flux continu</IconLabel>
            </button>
          )}
        </div>
        <div className="table-wrap">
          <table className="adm-table">
            <caption className="sr-only">Flux continus</caption>
            <thead>
              <tr>
                <th scope="col">Nom</th>
                <th scope="col">État</th>
                <th scope="col">Workflow</th>
                <th scope="col">Reçus / lancés / écartés / perdus</th>
                <th scope="col">Dernier message</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>
                    {r.name}
                    <br />
                    <span className="hint">
                      {r.protocol === "sse" ? "SSE" : "WebSocket"} · {r.request.url}
                    </span>
                  </td>
                  <td>
                    {state(r)}
                    <br />
                    <span className="hint">{r.last_note}</span>
                  </td>
                  <td>
                    {r.workflow} ({r.environment})
                  </td>
                  <td>
                    {r.received_total} / {r.fired_total} / {r.filtered_total} / {r.dropped_total}
                  </td>
                  <td>{r.last_event_at ? formatDate(r.last_event_at) : "—"}</td>
                  <td>
                    {edit && (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            test.mutate({ id: r.id });
                            setShown(r.id);
                          }}
                        >
                          Essayer (sans rien lancer)
                        </button>{" "}
                        <button type="button" onClick={() => toggle.mutate({ id: r.id, enabled: !r.enabled })}>
                          {r.enabled ? "Arrêter" : "Démarrer"}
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
              {rows.length === 0 && <EmptyRow cols={6}>Aucun flux continu.</EmptyRow>}
            </tbody>
          </table>
        </div>
      </section>
      {current && (
        <Overlay
          title={`Essai : ${current.name}`}
          description="Le worker se connecte et lit jusqu'à 10 messages (20 secondes au plus)."
          onClose={() => setShown(null)}
          footer={
            <button type="button" className="primary" onClick={() => setShown(null)}>
              Fermer
            </button>
          }
        >
          {current.preview_requested ? <p role="status">Essai en cours…</p> : <PreviewTable rows={current.last_preview} />}
        </Overlay>
      )}
      {edit && open && (
        <Overlay
          title="Nouveau flux continu"
          description="Quel service écouter, quels messages retenir, et quoi lancer."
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
            <p role="status">✔ Flux créé : un worker ouvre la connexion dans quelques secondes.</p>
          ) : (
            <div>
              <div className="field">
                <label htmlFor="st-n">Nom</label>
                <input id="st-n" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="st-p">Protocole</label>
                <select id="st-p" value={f.protocol} onChange={(e) => setF({ ...f, protocol: e.target.value })}>
                  <option value="sse">SSE (https://…)</option>
                  <option value="websocket">WebSocket (wss://…)</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="st-u">Adresse</label>
                <input
                  id="st-u"
                  value={f.url}
                  placeholder={f.protocol === "sse" ? "https://exemple.fr/evenements" : "wss://exemple.fr/flux"}
                  onChange={(e) => setF({ ...f, url: e.target.value })}
                />
              </div>
              <div className="field">
                <label htmlFor="st-c">Connexion (authentification, facultatif)</label>
                <select id="st-c" value={f.connection} onChange={(e) => setF({ ...f, connection: e.target.value })}>
                  <option value="">Aucune</option>
                  {conns.map((c) => (
                    <option key={c.name} value={c.name}>
                      {c.label || c.name}
                    </option>
                  ))}
                </select>
              </div>
              {f.protocol === "websocket" && (
                <div className="field">
                  <label htmlFor="st-s">Messages d'abonnement envoyés à la connexion (un par ligne)</label>
                  <textarea id="st-s" rows={3} value={f.subscribe} onChange={(e) => setF({ ...f, subscribe: e.target.value })} />
                </div>
              )}
              <div className="field">
                <label htmlFor="st-w">Workflow à lancer</label>
                <select id="st-w" value={f.workflow} onChange={(e) => setF({ ...f, workflow: e.target.value })}>
                  <option value="">Choisir…</option>
                  {publishable.map((w) => (
                    <option key={w.slug} value={w.slug}>
                      {w.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="st-e">Environnement</label>
                <select id="st-e" value={f.environment} onChange={(e) => setF({ ...f, environment: e.target.value })}>
                  <option value="test">Recette</option>
                  <option value="prod">Production</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="st-i">Identifiant d'un message (pour ignorer les doublons)</label>
                <input id="st-i" value={f.id_path} onChange={(e) => setF({ ...f, id_path: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="st-c2">Plafond d'exécutions par heure</label>
                <input
                  id="st-c2"
                  type="number"
                  min={1}
                  max={1000}
                  value={f.max_runs_per_hour}
                  onChange={(e) => setF({ ...f, max_runs_per_hour: Number(e.target.value) })}
                />
              </div>
              <FilterEditor value={flt} onChange={setFlt} idPrefix="st-f" />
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
