import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ApiError } from "../api";
import { useApp } from "../context";
import { errorText } from "../lib";
import { Overlay } from "./Overlay";

interface Item {
  slug: string;
  version: string;
}
interface Plan {
  root: { slug: string; version: string; name: string };
  workflows: Item[];
  actions: Item[];
  forms: Item[];
  needs: { connections: string[]; skills: string[]; roles: string[] };
  warnings: string[];
  package: string;
  sent: boolean;
  remote: { items: { kind: string; slug: string; version: string; status: string }[]; requires: { missing_connections?: string[] }; stored: boolean };
}
const SAYS: Record<string, string> = {
  new: "nouveau",
  identical: "déjà présent, identique",
  conflict: "conflit : même version, contenu différent",
  invalid: "invalide",
};

/** Envoie un workflow publié, avec ses dépendances, vers un autre serveur. On voit d'abord ce qui partirait et ce que la cible en dirait
 *  (rien n'est gardé) ; l'envoi met ensuite la demande en attente d'approbation côté cible : rien ne s'applique sans elle. */
export function PublishToServer({ slug, name, onClose }: { slug: string; name: string; onClose: () => void }) {
  const { workspace } = useApp();
  const targets = useQuery({
    queryKey: ["deploy-targets", workspace.slug],
    queryFn: () => api<{ results: { id: number; name: string }[] }>(`/workspaces/${workspace.slug}/deploy/targets/`),
  });
  const [target, setTarget] = useState("");
  const list = targets.data?.results ?? [];
  const chosen = target || String(list[0]?.id ?? "");
  const run = useMutation<Plan, ApiError, "plan" | "send">({
    mutationFn: (mode) => api<Plan>(`/workspaces/${workspace.slug}/workflows/${slug}/publish-to/`, { json: { target: Number(chosen), mode } }),
  });
  const plan = run.data;
  const missing = plan?.remote.requires.missing_connections ?? [];
  const conflicts = plan?.remote.items.filter((i) => i.status === "conflict" || i.status === "invalid") ?? [];
  return (
    <Overlay
      variant="modal"
      title={`Publier « ${name} » vers un autre serveur`}
      onClose={onClose}
      wide
      footer={
        <>
          <button type="button" onClick={onClose}>
            {plan?.sent ? "Fermer" : "Annuler"}
          </button>
          {!plan?.sent && (
            <button type="button" onClick={() => run.mutate("plan")} disabled={!chosen || run.isPending}>
              Vérifier
            </button>
          )}
          {plan && !plan.sent && (
            <button type="button" className="primary" onClick={() => run.mutate("send")} disabled={run.isPending || conflicts.length > 0}>
              Envoyer pour approbation
            </button>
          )}
        </>
      }
    >
      {list.length === 0 ? (
        <p className="hint">Aucun serveur cible n'est configuré (Plate-forme → Publication).</p>
      ) : (
        <div className="field">
          <label htmlFor="pub-target">Serveur cible</label>
          <select
            id="pub-target"
            value={chosen}
            onChange={(e) => {
              setTarget(e.target.value);
              run.reset();
            }}
          >
            {list.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
        </div>
      )}
      {run.isError && (
        <p role="alert" className="field-error">
          {errorText(run.error)}
        </p>
      )}
      {plan?.sent && (
        <p role="status">
          <strong>Envoyé.</strong> Un administrateur du serveur cible doit maintenant approuver la publication.
        </p>
      )}
      {plan && (
        <>
          <p>
            Version <strong>{plan.root.version}</strong> envoyée avec {plan.workflows.length} workflow(s), {plan.actions.length} action(s) et{" "}
            {plan.forms.length} formulaire(s).
          </p>
          <ul>
            {plan.remote.items.map((i) => (
              <li key={`${i.kind}-${i.slug}-${i.version}`}>
                {i.kind}{" "}
                <code>
                  {i.slug} {i.version}
                </code>{" "}
                : {SAYS[i.status] ?? i.status}
              </li>
            ))}
          </ul>
          {plan.warnings.map((w) => (
            <p key={w} className="hint">
              {w}
            </p>
          ))}
          {missing.length > 0 && (
            <p role="alert" className="field-error">
              Connexion(s) à créer sur le serveur cible avant de lancer : {missing.join(", ")}. Aucun secret n'est transmis.
            </p>
          )}
          {plan.needs.skills.length + plan.needs.roles.length > 0 && (
            <p className="hint">Doivent aussi exister sur la cible : {[...plan.needs.skills, ...plan.needs.roles].join(", ")}.</p>
          )}
          {conflicts.length > 0 && (
            <p role="alert" className="field-error">
              La cible a déjà une version différente de certains éléments : changez de numéro de version avant d'envoyer.
            </p>
          )}
        </>
      )}
    </Overlay>
  );
}
