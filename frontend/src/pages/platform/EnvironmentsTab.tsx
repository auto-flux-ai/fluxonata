import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ApiError } from "../../api";
import { Badge } from "../../components/AdminUi";
import { HelpTip } from "../../components/HelpTip";
import { errorText } from "../../lib";

interface Env {
  kind: string;
  name: string;
  active: boolean;
  busy_runs: number;
}

/** Les environnements ouverts sur CE serveur. Un serveur de production n'en garde qu'un : les autres disparaissent de l'interface et de toute
 * création de lancement, les exécutions déjà faites restent lisibles. Administrateurs de la plate-forme seulement ; le serveur revérifie
 * (au moins un environnement ouvert, aucune exécution en cours dans celui qu'on ferme) et trace chaque changement. */
export function EnvironmentsTab() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["platform", "environments"], queryFn: () => api<{ results: Env[] }>("/platform/environments/") });
  const [draft, setDraft] = useState<string[] | null>(null);
  const rows = list.data?.results ?? [];
  const saved = rows.filter((r) => r.active).map((r) => r.kind);
  const chosen = draft ?? saved;
  const dirty = draft !== null && draft.slice().sort().join() !== saved.slice().sort().join();
  const save = useMutation<unknown, ApiError>({
    mutationFn: () => api("/platform/environments/", { method: "PUT", json: { active: chosen } }),
    onSuccess: () => {
      setDraft(null);
      // l'interface entière (liste des environnements, bandeau) suit : on recharge ce que le serveur annonce
      void qc.invalidateQueries();
    },
  });
  const toggle = (kind: string) => setDraft(chosen.includes(kind) ? chosen.filter((k) => k !== kind) : [...chosen, kind]);
  return (
    <>
      <div className="toolbar-row">
        <span style={{ flex: 1 }}>
          <HelpTip caption="À savoir">
            Sur un serveur de production, ne laissez que « Production » : les environnements de développement et de recette disparaissent de l'interface, et le
            bandeau d'avertissement ainsi que les couleurs d'alerte de la production ne s'affichent plus. Les exécutions déjà faites dans un environnement fermé
            restent consultables. Un environnement ne se ferme pas tant que des exécutions y sont en cours.
          </HelpTip>
        </span>
      </div>
      <section className="adm-card">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <fieldset className="field">
            <legend>Environnements ouverts sur ce serveur</legend>
            {rows.map((r) => (
              <div key={r.kind} className="field field-inline">
                <input id={`env-${r.kind}`} type="checkbox" checked={chosen.includes(r.kind)} onChange={() => toggle(r.kind)} />
                <label htmlFor={`env-${r.kind}`}>{r.name}</label>
                {r.busy_runs > 0 && <Badge tone="muted">{r.busy_runs} exécution(s) en cours</Badge>}
              </div>
            ))}
          </fieldset>
          {chosen.length === 0 && (
            <p role="alert" className="field-error">
              Gardez au moins un environnement ouvert.
            </p>
          )}
          {chosen.length === 1 && <p className="hint">Un seul environnement ouvert : l'interface n'affichera plus de bandeau d'avertissement.</p>}
          {save.error && (
            <p role="alert" className="field-error">
              Erreur : {errorText(save.error)}
            </p>
          )}
          <div className="actions">
            <button type="submit" className="primary" disabled={!dirty || chosen.length === 0 || save.isPending}>
              Enregistrer
            </button>
            {dirty && (
              <button
                type="button"
                onClick={() => {
                  save.reset();
                  setDraft(null);
                }}
              >
                Annuler les changements
              </button>
            )}
          </div>
        </form>
      </section>
    </>
  );
}
