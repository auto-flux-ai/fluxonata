import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { Markdown } from "../../components/Markdown";
import { useApp } from "../../context";
import { AskPanel } from "../AskPanel";

interface RunState {
  id: string;
  status: string;
  status_label: string;
  outputs: Record<string, unknown> | null;
  error: string;
  current_step: string;
  awaiting_form?: boolean;
}
const OVER = ["succeeded", "failed", "cancelled"];

/** « Traitement en cours » : ce que la personne voit entre deux questions (étapes techniques). Dit laquelle quand on la connaît. */
export function Processing({ step }: { step?: string }) {
  return (
    <div className="processing" role="status" aria-live="polite">
      <span className="processing-ring" aria-hidden="true" />
      <div>
        <p>
          <strong>Traitement en cours…</strong>
        </p>
        <p className="processing-step">{step ? `Étape : ${step}. ` : ""}La question suivante s'affichera dès que c'est prêt, vous n'avez rien à faire.</p>
      </div>
    </div>
  );
}

const text = (v: unknown): string => (typeof v === "string" ? v : JSON.stringify(v, null, 2));

/** Un parcours guidé suivi dans la page du catalogue : les questions s'affichent ici l'une après l'autre (jamais l'éditeur de workflow), un « traitement en
 * cours » les sépare, puis le résultat ou l'erreur. La personne peut quitter la page : la question reste posée (Mes exécutions, « À compléter »). */
export function GuidedRun({ runId, onRestart }: { runId: string; onRestart: () => void }) {
  const { workspace } = useApp();
  const q = useQuery({
    queryKey: ["catalog-run", workspace.slug, runId],
    queryFn: () => api<RunState>(`/workspaces/${workspace.slug}/catalog-runs/${runId}/`),
    refetchInterval: (query) => (query.state.data && OVER.includes(query.state.data.status) ? false : 1500),
    retry: false,
  });
  const r = q.data;
  if (q.isError)
    return (
      <p role="alert" className="field-error">
        Cette exécution est introuvable.{" "}
        <button type="button" onClick={onRestart}>
          Recommencer
        </button>
      </p>
    );
  if (!r) return <Processing />;
  if (r.status === "succeeded") {
    const outputs = Object.entries(r.outputs ?? {});
    return (
      <section className="card guided-done" aria-labelledby="gd-title">
        <h2 id="gd-title">Terminé</h2>
        {outputs.length === 0 ? (
          <p className="hint">Le parcours est terminé.</p>
        ) : (
          <dl className="facts">
            {outputs.map(([k, v]) => (
              <div key={k} className="fact">
                <dt>{k}</dt>
                <dd>{typeof v === "string" ? <Markdown source={v} /> : <pre className="mono">{text(v)}</pre>}</dd>
              </div>
            ))}
          </dl>
        )}
        <p>
          <button type="button" className="primary" onClick={onRestart}>
            Recommencer un parcours
          </button>{" "}
          <Link to={`/executions/${r.id}`}>Voir le détail dans Mes exécutions</Link>
        </p>
      </section>
    );
  }
  if (r.status === "failed" || r.status === "cancelled") {
    return (
      <section className="card guided-done" aria-labelledby="gd-title">
        <h2 id="gd-title">{r.status === "cancelled" ? "Parcours annulé" : "Le parcours s'est arrêté"}</h2>
        {r.error && (
          <p role="alert" className="field-error">
            {r.error}
          </p>
        )}
        <p>
          <button type="button" className="primary" onClick={onRestart}>
            Recommencer
          </button>{" "}
          <Link to={`/executions/${r.id}`}>Voir le détail</Link>
        </p>
      </section>
    );
  }
  return <AskPanel runId={runId} active waiting={<Processing step={r.current_step} />} />;
}
