import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ApiError } from "../../api";
import { Badge, Section } from "../../components/AdminUi";
import { Overlay } from "../../components/Overlay";
import { formatDate } from "../../i18n";
import { errorText } from "../../lib";
import { Kpi } from "../OpsCharts";
import { MailBodyEditor } from "./MailBodyEditor";

interface Cfg {
  enabled: boolean;
  host: string;
  port: number;
  tls: "ssl" | "starttls";
  username: string;
  has_secret: boolean;
  from_address: string;
  from_name: string;
  subject_template: string;
  body_template: string;
  tokens: string[];
  configured: boolean;
  queue: { pending: number; sent: number; failed: number };
  last_test: { status: string; error: string; at: string } | null;
  last_failure: { to: string; error: string; at: string } | null;
}

const TEST_LABEL: Record<string, string> = { pending: "en attente d'envoi…", sent: "✔ envoyé", failed: "✖ échec" };
const KEY = ["platform", "mail"];

function useSave() {
  const qc = useQueryClient();
  return useMutation<Cfg, ApiError, Record<string, unknown>>({
    mutationFn: (json) => api<Cfg>("/platform/mail/", { method: "PUT", json }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      void qc.invalidateQueries({ queryKey: ["platform", "audit"] });
    },
  });
}

/** Réglage du serveur SMTP, dans une fenêtre : connexion, authentification, expéditeur. Le mot de passe n'est jamais réaffiché. */
function ServerDialog({ cfg, onClose }: { cfg: Cfg; onClose: () => void }) {
  const save = useSave();
  const [f, setF] = useState({
    host: cfg.host,
    port: cfg.port,
    tls: cfg.tls,
    username: cfg.username,
    secret: "",
    from_address: cfg.from_address,
    from_name: cfg.from_name,
  });
  const set = (patch: Partial<typeof f>) => setF({ ...f, ...patch });
  return (
    <Overlay
      variant="modal"
      wide
      title="Serveur d'envoi (SMTP)"
      description="Un seul serveur pour toute la plate-forme. Le mot de passe est chiffré et jamais réaffiché."
      onClose={onClose}
      footer={
        <>
          <button type="button" onClick={onClose}>
            Annuler
          </button>
          <button type="submit" form="mail-server" className="primary" disabled={save.isPending}>
            Enregistrer
          </button>
        </>
      }
    >
      <form
        id="mail-server"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate({ ...f, secret: f.secret || undefined }, { onSuccess: onClose });
        }}
      >
        <fieldset className="mail-group">
          <legend>Connexion</legend>
          <div className="mail-row mail-row-conn">
            <div className="field">
              <label htmlFor="ml-host">Serveur SMTP</label>
              <input id="ml-host" value={f.host} placeholder="smtp.exemple.org" onChange={(e) => set({ host: e.target.value })} autoComplete="off" required />
            </div>
            <div className="field">
              <label htmlFor="ml-tls">Sécurisation</label>
              <select
                id="ml-tls"
                value={f.tls}
                onChange={(e) => set({ tls: e.target.value as "ssl" | "starttls", port: e.target.value === "ssl" ? 465 : 587 })}
              >
                <option value="starttls">STARTTLS</option>
                <option value="ssl">TLS direct</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="ml-port">Port</label>
              <input id="ml-port" type="number" min={1} max={65535} value={f.port} onChange={(e) => set({ port: Number(e.target.value) })} />
            </div>
          </div>
          <p className="hint">
            Pour un serveur du réseau interne, l'opérateur doit aussi l'autoriser dans l'onglet Réseau. Le certificat est toujours vérifié.
          </p>
        </fieldset>
        <fieldset className="mail-group">
          <legend>Authentification</legend>
          <div className="mail-row">
            <div className="field">
              <label htmlFor="ml-user">Identifiant</label>
              <input id="ml-user" value={f.username} onChange={(e) => set({ username: e.target.value })} autoComplete="off" required />
            </div>
            <div className="field">
              <label htmlFor="ml-pw">Mot de passe</label>
              <input
                id="ml-pw"
                type="password"
                value={f.secret}
                placeholder={cfg.has_secret ? "••••••••  (inchangé)" : ""}
                onChange={(e) => set({ secret: e.target.value })}
                autoComplete="new-password"
                required={!cfg.has_secret}
              />
              <p className="hint">{cfg.has_secret ? "Enregistré. Laissez vide pour le conserver." : "Requis."}</p>
            </div>
          </div>
        </fieldset>
        <fieldset className="mail-group">
          <legend>Expéditeur</legend>
          <div className="mail-row">
            <div className="field">
              <label htmlFor="ml-from">Adresse</label>
              <input
                id="ml-from"
                type="email"
                value={f.from_address}
                placeholder="fluxonata@exemple.org"
                onChange={(e) => set({ from_address: e.target.value })}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="ml-name">Nom affiché (facultatif)</label>
              <input id="ml-name" value={f.from_name} maxLength={100} onChange={(e) => set({ from_name: e.target.value })} />
            </div>
          </div>
        </fieldset>
        {save.error && (
          <p role="alert" className="field-error">
            Erreur : {errorText(save.error)}
          </p>
        )}
      </form>
    </Overlay>
  );
}

/** Essai d'envoi, dans une fenêtre : le message part par la file d'envoi, le résultat s'affiche ici dès qu'il est connu. */
function TestDialog({ cfg, onClose }: { cfg: Cfg; onClose: () => void }) {
  const [to, setTo] = useState("");
  const test = useMutation<unknown, ApiError>({ mutationFn: () => api("/platform/mail/test/", { method: "POST", json: { to } }) });
  const last = test.isSuccess ? cfg.last_test : null;
  return (
    <Overlay
      variant="modal"
      title="Essai d'envoi"
      description="Envoie un message d'essai avec les réglages enregistrés. Il passe par la file d'envoi, comme les vraies notifications : il part en quelques secondes."
      onClose={onClose}
      footer={
        <>
          <button type="button" onClick={onClose}>
            Fermer
          </button>
          <button type="submit" form="mail-test" className="primary" disabled={!to || test.isPending}>
            Envoyer l'essai
          </button>
        </>
      }
    >
      <form
        id="mail-test"
        onSubmit={(e) => {
          e.preventDefault();
          test.reset();
          test.mutate();
        }}
      >
        <div className="field">
          <label htmlFor="ml-to">Adresse de destination</label>
          <input id="ml-to" type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder="vous@exemple.org" required />
        </div>
        {test.error && (
          <p role="alert" className="field-error">
            Erreur : {errorText(test.error)}
          </p>
        )}
        {test.isSuccess && (
          <p role="status" className={last?.status === "failed" ? "field-error" : "ok-text"}>
            {last ? `Essai : ${TEST_LABEL[last.status] ?? last.status}${last.error ? ` — ${last.error}` : ""}` : "✔ Mis en file d'envoi."}
          </p>
        )}
        {!test.isSuccess && cfg.last_test && (
          <p className="hint">
            Dernier essai ({formatDate(cfg.last_test.at)}) : {TEST_LABEL[cfg.last_test.status] ?? cfg.last_test.status}
            {cfg.last_test.error ? ` — ${cfg.last_test.error}` : ""}
          </p>
        )}
      </form>
    </Overlay>
  );
}

/** Notifications par e-mail des approbateurs : un seul serveur SMTP pour toute la plate-forme. */
export function MailTab() {
  const cfg = useQuery({ queryKey: KEY, queryFn: () => api<Cfg>("/platform/mail/"), refetchInterval: 5000 });
  const save = useSave();
  const [server, setServer] = useState(false);
  const [test, setTest] = useState(false);
  const [draft, setDraft] = useState<{ subject: string; body: string } | null>(null);
  const [saved, setSaved] = useState(false);
  const c = cfg.data;
  if (!c) return <p className="hint">{cfg.isError ? "Impossible de charger les réglages." : "Chargement…"}</p>;
  const subject = draft?.subject ?? c.subject_template;
  const body = draft?.body ?? c.body_template;
  const dirty = subject !== c.subject_template || body !== c.body_template;
  const edit = (patch: Partial<{ subject: string; body: string }>) => {
    setSaved(false);
    setDraft({ subject, body, ...patch });
  };
  return (
    <>
      <ul className="kpis" aria-label="État des notifications par e-mail">
        <Kpi label="Notifications" value={c.enabled ? "Activées" : c.configured ? "Désactivées" : "Non configurées"} tone={c.enabled ? "ok" : undefined} />
        <Kpi label="En attente d'envoi" value={c.queue.pending} />
        <Kpi label="Envoyés" value={c.queue.sent} tone="info" />
        <Kpi
          label="En échec"
          value={c.queue.failed}
          tone={c.queue.failed ? "bad" : undefined}
          hint={c.last_failure ? `${c.last_failure.to} : ${c.last_failure.error}` : undefined}
        />
      </ul>

      <div className="mail-top">
        <Section
          title="Serveur d'envoi"
          hint="Un seul serveur SMTP pour toute la plate-forme, réglé par un administrateur de la plate-forme. Les e-mails sont envoyés par un processus de fond, jamais par l'interface."
          actions={
            <>
              <button type="button" disabled={!c.configured} onClick={() => setTest(true)}>
                Envoyer un e-mail d'essai
              </button>
              <button type="button" className="primary" onClick={() => setServer(true)}>
                {c.configured ? "Modifier" : "Configurer"}
              </button>
            </>
          }
        >
          {c.host ? (
            <dl className="mail-summary">
              <div>
                <dt>Serveur</dt>
                <dd>
                  {c.host}:{c.port} <Badge tone="muted">{c.tls === "ssl" ? "TLS direct" : "STARTTLS"}</Badge>
                </dd>
              </div>
              <div>
                <dt>Identifiant</dt>
                <dd>{c.username || "—"}</dd>
              </div>
              <div>
                <dt>Mot de passe</dt>
                <dd>{c.has_secret ? "••••••••  (enregistré)" : "—"}</dd>
              </div>
              <div>
                <dt>Expéditeur</dt>
                <dd>{c.from_name ? `${c.from_name} <${c.from_address}>` : c.from_address || "—"}</dd>
              </div>
            </dl>
          ) : (
            <p className="hint">Aucun serveur configuré. Cliquez sur « Configurer » pour renseigner le serveur SMTP.</p>
          )}
          {c.last_test && (
            <p className="hint" role="status">
              Dernier essai ({formatDate(c.last_test.at)}) : {TEST_LABEL[c.last_test.status] ?? c.last_test.status}
              {c.last_test.error ? ` — ${c.last_test.error}` : ""}
            </p>
          )}
        </Section>

        <Section
          title="Notifications"
          hint="À chaque demande d'approbation, un message est envoyé à chaque membre du groupe d'approbation qui peut approuver et qui a une adresse e-mail (sauf au demandeur s'il ne peut pas décider sa propre demande)."
        >
          <div className="adm-rule">
            <input
              id="ml-on"
              className="adm-switch"
              type="checkbox"
              checked={c.enabled}
              disabled={save.isPending}
              onChange={(e) => save.mutate({ enabled: e.target.checked })}
            />
            <div>
              <label htmlFor="ml-on">Prévenir les approbateurs par e-mail</label>
              <p className="hint">
                {c.enabled
                  ? "Actif : chaque demande d'approbation envoie un message."
                  : c.configured
                    ? "Désactivé : aucun e-mail n'est envoyé."
                    : "Configurez d'abord le serveur d'envoi."}
              </p>
            </div>
          </div>
          {save.error && (
            <p role="alert" className="field-error">
              Erreur : {errorText(save.error)}
            </p>
          )}
        </Section>
      </div>

      <Section
        title="Message envoyé aux approbateurs"
        hint="Écrivez le message en Markdown : l'aperçu à droite montre ce que recevra la personne (mis en forme, avec une version texte pour les messageries simples)."
      >
        <MailBodyEditor subject={subject} onSubject={(v) => edit({ subject: v })} body={body} onBody={(v) => edit({ body: v })} tokens={c.tokens} />
        <div className="mail-msgbar">
          <span className="hint" role="status">
            {save.isPending ? "Enregistrement…" : saved && !dirty ? "✔ Message enregistré." : dirty ? "Modifications non enregistrées" : "Aucune modification"}
          </span>
          {dirty && (
            <button
              type="button"
              onClick={() => {
                setDraft(null);
                setSaved(false);
              }}
            >
              Annuler les modifications
            </button>
          )}
          <button
            type="button"
            className="primary"
            disabled={!dirty || save.isPending}
            onClick={() =>
              save.mutate(
                { subject_template: subject, body_template: body },
                {
                  onSuccess: () => {
                    setDraft(null);
                    setSaved(true);
                  },
                },
              )
            }
          >
            Enregistrer le message
          </button>
        </div>
      </Section>

      {server && <ServerDialog cfg={c} onClose={() => setServer(false)} />}
      {test && <TestDialog cfg={c} onClose={() => setTest(false)} />}
    </>
  );
}
