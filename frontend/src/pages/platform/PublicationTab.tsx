import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ApiError } from "../../api";
import { Badge } from "../../components/AdminUi";
import { HelpTip } from "../../components/HelpTip";
import { errorText } from "../../lib";

interface Target {
  id: number;
  name: string;
  base_url: string;
  remote_workspace: string;
  token_set: boolean;
  enabled: boolean;
  last_test_ok: boolean | null;
  last_test_message: string;
}
interface Settings {
  send: boolean;
  receive: boolean;
  instance_public_key: string;
  targets: Target[];
}
const EMPTY = { name: "", base_url: "https://", remote_workspace: "", token: "" };

/** Publication d'un workflow d'un serveur à l'autre (ADR 0042) : les deux interrupteurs, les serveurs cibles et la clé de ce serveur.
 *  Fermée par défaut ; tout se règle ici, sans fichier. */
export function PublicationTab() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["platform", "deploy"], queryFn: () => api<Settings>("/platform/deploy/") });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["platform", "deploy"] });
  const [form, setForm] = useState(EMPTY);
  const flags = useMutation<unknown, ApiError, Partial<Pick<Settings, "send" | "receive">>>({
    mutationFn: (j) => api("/platform/deploy/", { method: "PUT", json: j }),
    onSuccess: refresh,
  });
  const add = useMutation<unknown, ApiError>({
    mutationFn: () => api("/platform/deploy/targets/", { json: form }),
    onSuccess: () => {
      setForm(EMPTY);
      refresh();
    },
  });
  const del = useMutation<unknown, ApiError, number>({ mutationFn: (id) => api(`/platform/deploy/targets/${id}/`, { method: "DELETE" }), onSuccess: refresh });
  const test = useMutation<unknown, ApiError, number>({
    mutationFn: (id) => api(`/platform/deploy/targets/${id}/test/`, { method: "POST" }),
    onSuccess: refresh,
  });
  const toggle = useMutation<unknown, ApiError, Target>({
    mutationFn: (t) =>
      api(`/platform/deploy/targets/${t.id}/`, {
        method: "PUT",
        json: { name: t.name, base_url: t.base_url, remote_workspace: t.remote_workspace, enabled: !t.enabled },
      }),
    onSuccess: refresh,
  });
  const d = q.data;
  const err = flags.error ?? add.error ?? del.error ?? test.error ?? toggle.error;
  return (
    <>
      <HelpTip caption="Comment ça marche">
        Sur le serveur de développement, activez l'<strong>envoi</strong> et déclarez le serveur de production. Sur le serveur de production, activez la{" "}
        <strong>réception</strong> : chaque publication y attend l'approbation d'un administrateur de l'espace avant de s'appliquer. Aucun secret ne voyage :
        les connexions doivent exister des deux côtés. Le serveur de production doit connaître la clé publique de celui-ci (Administration → Paquets → clés de
        confiance).
      </HelpTip>
      <section className="adm-card">
        <h3>Fonctions</h3>
        <div className="field field-inline">
          <input id="dp-send" type="checkbox" checked={d?.send ?? false} onChange={(e) => flags.mutate({ send: e.target.checked })} />
          <label htmlFor="dp-send">Envoyer des workflows vers un autre serveur</label>
        </div>
        <div className="field field-inline">
          <input id="dp-recv" type="checkbox" checked={d?.receive ?? false} onChange={(e) => flags.mutate({ receive: e.target.checked })} />
          <label htmlFor="dp-recv">Recevoir des workflows d'un autre serveur (avec approbation)</label>
        </div>
        {d && (
          <p className="hint">
            Clé publique de ce serveur (à donner au serveur cible) : <code>{d.instance_public_key}</code>
          </p>
        )}
      </section>
      <section className="adm-card">
        <h3>Serveurs cibles</h3>
        {d?.targets.length === 0 && <p className="hint">Aucun serveur cible.</p>}
        <ul>
          {d?.targets.map((t) => (
            <li key={t.id}>
              <strong>{t.name}</strong> <code>{t.base_url}</code> (espace « {t.remote_workspace} ») {!t.enabled && <Badge tone="muted">désactivé</Badge>}{" "}
              {t.last_test_ok === true && <Badge tone="ok">testé</Badge>}
              {t.last_test_ok === false && <Badge tone="bad">test en échec</Badge>}
              {t.last_test_message && <span className="hint"> {t.last_test_message}</span>}{" "}
              <button type="button" onClick={() => test.mutate(t.id)} disabled={test.isPending}>
                Tester
              </button>{" "}
              <button type="button" onClick={() => toggle.mutate(t)}>
                {t.enabled ? "Désactiver" : "Activer"}
              </button>{" "}
              <button type="button" className="danger" onClick={() => del.mutate(t.id)}>
                Supprimer
              </button>
            </li>
          ))}
        </ul>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <div className="field">
            <label htmlFor="dt-n">Nom</label>
            <input id="dt-n" value={form.name} placeholder="Production" onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          </div>
          <div className="field">
            <label htmlFor="dt-u">Adresse du serveur</label>
            <input id="dt-u" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} required />
          </div>
          <div className="field">
            <label htmlFor="dt-w">Espace sur ce serveur</label>
            <input id="dt-w" value={form.remote_workspace} onChange={(e) => setForm({ ...form, remote_workspace: e.target.value })} required />
          </div>
          <div className="field">
            <label htmlFor="dt-t">Jeton d'API (droit de publication)</label>
            <input id="dt-t" type="password" autoComplete="off" value={form.token} onChange={(e) => setForm({ ...form, token: e.target.value })} required />
          </div>
          <div className="actions">
            <button type="submit" className="primary" disabled={add.isPending}>
              Ajouter le serveur
            </button>
          </div>
        </form>
        {err && (
          <p role="alert" className="field-error">
            Erreur : {errorText(err)}
          </p>
        )}
      </section>
    </>
  );
}
