import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { api, type ApiError } from "../api";
import { Markdown } from "../components/Markdown";
import { useApp } from "../context";
import { DefinitionForm } from "../forms/DefinitionForm";
import { IconLabel } from "../forms/FormIcon";
import { validateDefinition, visibleState } from "../forms/logic";
import type { FormDefinition } from "../forms/types";
import { errorText } from "../lib";

interface Pending {
  turn: number;
  node: string;
  title: string;
  intro: string;
  definition: FormDefinition;
  prefill: Record<string, unknown>;
}
interface AskState {
  pending: Pending | null;
  can_back: boolean;
  history: { turn: number; node: string; title: string; answers: Record<string, unknown> }[];
}

/** La question posée par une étape « Formulaire » : le formulaire s'affiche ici, pour la personne qui a lancé l'exécution ; la suite du workflow
 * s'exécute après sa réponse et la question suivante apparaît d'elle-même. « Retour » revient à la question précédente (ses réponses reviennent
 * dans le formulaire). Aucune réponse n'est perdue si l'on quitte la page : la question reste posée. */
export function useAskState(runId: string, active: boolean) {
  const { workspace } = useApp();
  return useQuery({
    queryKey: ["ask", workspace.slug, runId],
    queryFn: () => api<AskState>(`/workspaces/${workspace.slug}/workflow-runs/${runId}/ask/`),
    enabled: active,
    retry: false,
    refetchInterval: active ? 2500 : false,
  });
}

export function AskPanel({ runId, active, waiting }: { runId: string; active: boolean; waiting?: ReactNode }) {
  const { workspace } = useApp();
  const qc = useQueryClient();
  const url = `/workspaces/${workspace.slug}/workflow-runs/${runId}/ask/`;
  const q = useAskState(runId, active);
  const pending = q.data?.pending ?? null;
  // Ce que la personne a saisi, pour LA question affichée : une autre question (autre numéro) repart de son préremplissage. L'interrogation régulière du
  // serveur ne remplace donc jamais une saisie en cours.
  const [draft, setDraft] = useState<{ turn: number; values: Record<string, unknown>; errors: Record<string, string>; problem: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const turn = pending?.turn;
  const mine = draft && draft.turn === turn ? draft : null;
  const values = mine?.values ?? pending?.prefill ?? {};
  const errors = mine?.errors ?? {};
  const problem = mine?.problem ?? "";
  const patch = (p: Partial<{ values: Record<string, unknown>; errors: Record<string, string>; problem: string }>) =>
    turn !== undefined && setDraft({ turn, values, errors, problem, ...p });
  if (!active || q.isError || !q.data) return null;
  const refresh = () => qc.invalidateQueries({ queryKey: ["ask", workspace.slug, runId] }).then(() => qc.invalidateQueries({ queryKey: ["catalog-run"] }));
  const call = async (path: string, json?: unknown) => {
    setBusy(true);
    patch({ problem: "" });
    try {
      await api(path, json === undefined ? { method: "POST" } : { json });
      await refresh();
    } catch (e) {
      patch({ problem: errorText(e as ApiError) });
      await refresh();
    } finally {
      setBusy(false);
    }
  };
  if (!pending) {
    return (
      waiting ?? (
        <p className="hint" role="status">
          Le traitement se poursuit… la question suivante s'affichera ici si besoin.
        </p>
      )
    );
  }
  const submit = () => {
    const found = validateDefinition(pending.definition, values);
    patch({ errors: found });
    if (Object.keys(found).length === 0) void call(url, { turn: pending.turn, answers: visibleState(pending.definition, values).kept });
  };
  return (
    <section className="card ask-panel" aria-labelledby="ask-title">
      <h2 id="ask-title">{pending.title || "Une question vous est posée"}</h2>
      {pending.intro && <Markdown source={pending.intro} />}
      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <DefinitionForm definition={pending.definition} values={values} onChange={(v) => patch({ values: v })} errors={errors} disabled={busy}>
          {(s) => (
            <>
              <button type="submit" className="primary" disabled={busy || s.blocked}>
                <IconLabel icon="play">{s.label ?? "Continuer"}</IconLabel>
              </button>
              {q.data?.can_back && (
                <button type="button" disabled={busy} onClick={() => void call(`${url}back/`)}>
                  <IconLabel icon="back">Retour</IconLabel>
                </button>
              )}
            </>
          )}
        </DefinitionForm>
      </form>
      {problem && (
        <p role="alert" className="field-error">
          {problem}
        </p>
      )}
      {q.data.history.length > 0 && (
        <details className="ask-history">
          <summary>Vos réponses précédentes ({q.data.history.length})</summary>
          <ol>
            {q.data.history.map((h) => (
              <li key={h.turn}>
                <strong>{h.title || h.node}</strong> : <code>{JSON.stringify(h.answers)}</code>
              </li>
            ))}
          </ol>
        </details>
      )}
    </section>
  );
}
