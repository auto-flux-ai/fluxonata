import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { HelpTip } from "../components/HelpTip";
import { useApp } from "../context";
import { JsonField } from "./HttpConfig";
import type { GraphNode } from "./types";

interface FormCard {
  slug: string;
  name: string;
  is_template?: boolean;
  latest_version?: { version: string } | null;
}

/** « Formulaire » : pose un formulaire de la bibliothèque à la personne qui a lancé le workflow, dans la page de l'exécution, puis continue avec ses réponses. */
export function AskConfig({ node, onUpdate }: { node: GraphNode; onUpdate: (patch: Partial<GraphNode>) => void }) {
  const { workspace } = useApp();
  const forms = useQuery({
    queryKey: ["form-library", workspace.slug],
    queryFn: () => api<{ results: FormCard[] }>(`/workspaces/${workspace.slug}/form-library/`),
  });
  const usable = (forms.data?.results ?? []).filter((f) => !f.is_template && f.latest_version);
  const form = node.form as unknown as { ref?: { form?: string; version?: string } } | undefined; // pour cette étape, `form` est une référence (pas le schéma de réponse d'une attente)
  const chosen = form?.ref?.form ?? "";
  return (
    <>
      <div className="field">
        <HelpTip>
          Un formulaire <strong>publié</strong> de la bibliothèque (Bibliothèques → Formulaires). Sa version est figée à la publication du workflow. Les listes
          alimentées par un service ne sont pas prises en charge ici : utilisez des choix fixes.
        </HelpTip>
        <label htmlFor="ask-form">Formulaire à afficher</label>
        <select
          id="ask-form"
          value={chosen}
          onChange={(e) => onUpdate({ form: (e.target.value ? { ref: { form: e.target.value } } : undefined) as unknown as GraphNode["form"] })}
        >
          <option value="">Choisir…</option>
          {usable.map((f) => (
            <option key={f.slug} value={f.slug}>
              {f.name} (v{f.latest_version?.version})
            </option>
          ))}
          {chosen && !usable.some((f) => f.slug === chosen) && <option value={chosen}>{chosen}</option>}
        </select>
        {form?.ref?.version && <p className="hint">Version figée : {form.ref.version}</p>}
      </div>
      <div className="field">
        <label htmlFor="ask-title">Titre de la question</label>
        <input id="ask-title" value={node.title ?? ""} placeholder="Quel est le symptôme observé ?" onChange={(e) => onUpdate({ title: e.target.value })} />
      </div>
      <div className="field">
        <HelpTip>
          Markdown, avec des expressions : on peut y afficher le résultat des étapes précédentes, ex.{" "}
          <code>{"Le contrôle réseau a répondu : **{{ steps.diag.output.status }}**"}</code>.
        </HelpTip>
        <label htmlFor="ask-intro">Texte d'introduction (facultatif)</label>
        <textarea id="ask-intro" rows={4} value={node.intro ?? ""} onChange={(e) => onUpdate({ intro: e.target.value })} />
      </div>
      <JsonField
        id="ask-prefill"
        label="Préremplissage (JSON, facultatif)"
        value={node.prefill}
        rows={4}
        onChange={(v) => onUpdate({ prefill: v as Record<string, unknown> | undefined })}
        hint={'ex. {"hote": "{{ steps.diag.output.host }}"} : la clé est celle du champ du formulaire'}
      />
      <div className="field field-inline">
        <HelpTip>
          La personne revient à la question précédente : les étapes qui suivent sont recalculées et les réponses déjà données reviennent dans le formulaire. Les
          effets d'une étape technique déjà exécutée ne sont pas annulés : placez après une question des lectures ou des contrôles qui peuvent être refaits.
        </HelpTip>
        <input
          id="ask-back"
          type="checkbox"
          checked={node.allow_back !== false}
          onChange={(e) => onUpdate({ allow_back: e.target.checked ? undefined : false })}
        />
        <label htmlFor="ask-back">Permettre le retour en arrière à cette question</label>
      </div>
      <p className="hint">
        Sorties : <code>steps.{node.id}.output.answers.&lt;champ&gt;</code> (les réponses), <code>.answered_by</code>, <code>.answered_at</code>,{" "}
        <code>.turn</code>. Seule la personne qui a lancé le workflow répond, depuis la page de l'exécution ; la question reste posée tant qu'elle n'a pas
        répondu.
      </p>
    </>
  );
}
