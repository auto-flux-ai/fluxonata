/** Code source de la plateforme (AGPL-3.0, article 13) : un lien visible pour toute personne qui utilise l'application par le réseau.
 *  Une version modifiée doit pointer vers SES sources : l'opérateur règle `VITE_SOURCE_URL` à la construction de l'interface. */
export const DEFAULT_SOURCE_URL = "https://github.com/auto-flux-ai/fluxonata";

export function SourceLink({ url }: { url?: string }) {
  const href = url || (import.meta.env.VITE_SOURCE_URL as string | undefined) || DEFAULT_SOURCE_URL;
  return (
    <p className="nav-source">
      <a href={href} target="_blank" rel="noopener noreferrer" title="Code source de Fluxonata (licence AGPL-3.0)">
        <span aria-hidden="true">&lt;/&gt;</span>
        <span className="nav-label"> Code source (AGPL-3.0)</span>
        <span className="sr-only"> (s'ouvre dans un nouvel onglet)</span>
      </a>
    </p>
  );
}
