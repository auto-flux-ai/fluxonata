import type { GraphNode } from "./types";

interface Props {
  /** L'étape a déjà un lien « En cas d'erreur ». */
  hasErrorLink: boolean;
  /** Étapes vers lesquelles un nouveau lien est possible (ni déjà reliées, ni source d'un cycle). */
  targets: GraphNode[];
  /** Le lien normal et le lien d'erreur ne peuvent pas aller vers la même étape : faut-il l'expliquer ? */
  hasLinkedSteps: boolean;
  /** Crée le lien « En cas d'erreur » vers l'étape choisie. */
  onAdd: (to: string) => void;
}

/** « Étapes suivantes » : ce qui se passe quand l'étape échoue, et le moyen direct d'ajouter son traitement d'erreur (sans créer d'abord un lien normal puis le requalifier). */
export function ErrorLinkSection({ hasErrorLink, targets, hasLinkedSteps, onAdd }: Props) {
  return (
    <div className="error-link">
      <p className="hint">
        {hasErrorLink
          ? "Traitement d'erreur défini : si cette étape échoue, le workflow continue par l'étape reliée « En cas d'erreur »."
          : "Sans traitement d'erreur, l'échec de cette étape arrête le workflow."}
        {hasLinkedSteps && " Le menu de chaque connexion permet de choisir son type : « Ensuite » ou « En cas d'erreur »."}
      </p>
      {!hasErrorLink && targets.length > 0 && (
        <div className="edge-row">
          <label htmlFor="add-error-edge">Ajouter un traitement d'erreur</label>
          <select id="add-error-edge" value="" onChange={(e) => e.target.value && onAdd(e.target.value)}>
            <option value="">Choisir l'étape qui traite l'erreur…</option>
            {targets.map((n) => (
              <option key={n.id} value={n.id}>
                {n.name}
              </option>
            ))}
          </select>
        </div>
      )}
      {!hasErrorLink && targets.length === 0 && hasLinkedSteps && (
        <p className="hint">
          Une étape n'a qu'un lien vers une même étape : pour traiter l'erreur dans une étape déjà reliée, passez par une étape « Jonction ».
        </p>
      )}
    </div>
  );
}
