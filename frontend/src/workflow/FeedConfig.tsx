import { HelpTip } from "../components/HelpTip";
import { EMPTY_FILTER, type Filter, FilterEditor } from "../pages/triggers/FilterEditor";
import type { GraphNode } from "./types";

/** « Flux RSS / Atom » : lit un flux et rend ses éléments, retenus par un filtre évolutif. Sans mémoire : pour réagir aux NOUVEAUX éléments, utilisez un déclencheur « Flux RSS / Atom ». */
export function FeedConfig({ node, onUpdate }: { node: GraphNode; onUpdate: (patch: Partial<GraphNode>) => void }) {
  const filter = (node.item_filter as Filter | undefined) ?? EMPTY_FILTER;
  return (
    <>
      <div className="field">
        <HelpTip>
          RSS 0.9x, 1.0 ou 2.0, ou Atom 1.0, en http(s). L'adresse peut contenir des expressions, ex. <code>{"{{ inputs.flux }}"}</code>. Un serveur du réseau
          interne n'est joignable que si l'opérateur l'a autorisé.
        </HelpTip>
        <label htmlFor="fd-url">Adresse du flux</label>
        <input id="fd-url" value={node.url ?? ""} placeholder="https://exemple.fr/rss.xml" onChange={(e) => onUpdate({ url: e.target.value })} />
      </div>
      <div className="field">
        <HelpTip>Les éléments les plus récents d'abord (200 au plus dans un flux).</HelpTip>
        <label htmlFor="fd-max">Nombre d'éléments rendus au plus</label>
        <input id="fd-max" type="number" min={1} max={200} value={node.max_items ?? 50} onChange={(e) => onUpdate({ max_items: Number(e.target.value) })} />
      </div>
      <div className="field field-inline">
        <input id="fd-only" type="checkbox" checked={node.only_matching !== false} onChange={(e) => onUpdate({ only_matching: e.target.checked })} />
        <label htmlFor="fd-only">Ne rendre que les éléments retenus par le filtre</label>
      </div>
      <FilterEditor value={filter} onChange={(f) => onUpdate({ item_filter: f.rule || f.scoring?.length ? f : undefined })} idPrefix={`fd-${node.id}`} />
      <p className="hint">
        Sorties : <code>steps.{node.id}.output.items</code> (chacun avec <code>title</code>, <code>link</code>, <code>summary</code>, <code>published</code>,{" "}
        <code>categories</code>, <code>passed</code> et <code>why</code>), <code>.count</code>, <code>.read</code>, <code>.filtered</code>, <code>.title</code>.
      </p>
      <div className="field">
        <HelpTip>Lecture seule : le flux est simplement téléchargé.</HelpTip>
        <label htmlFor="fd-mode">Mode</label>
        <select id="fd-mode" value={node.mode ?? "test"} onChange={(e) => onUpdate({ mode: e.target.value as "test" | "reel" })}>
          <option value="test">Test : le flux n'est pas lu (sortie simulée)</option>
          <option value="reel">Réel : le flux est lu</option>
        </select>
      </div>
    </>
  );
}
