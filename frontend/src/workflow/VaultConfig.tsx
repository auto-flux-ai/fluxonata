import { useWsQuery } from "../lib";
import type { GraphNode } from "./types";
import { HelpTip } from "../components/HelpTip";

interface VaultRow {
  name: string;
  mount: string;
  own_prefix: string;
  grants: string[];
  operations?: string[];
}

/** « Coffre » : cherche une entrée dans un coffre HashiCorp Vault, ou lit une entrée. Aucune valeur secrète n'entre dans la sortie : des références, à placer dans une requête HTTP. */
export function VaultConfig({ node, onUpdate }: { node: GraphNode; onUpdate: (patch: Partial<GraphNode>) => void }) {
  const vaults = useWsQuery<{ results: VaultRow[] }>("vaults", "/vaults/").data?.results ?? [];
  const cur = vaults.find((v) => v.name === node.vault);
  const op = node.operation ?? "search";
  const pairs = (m?: Record<string, string>) =>
    Object.entries(m ?? {})
      .map(([k, v]) => `${k}=${v}`)
      .join("\n");
  const parsePairs = (text: string): Record<string, string> | undefined => {
    const out: Record<string, string> = {};
    for (const line of text.split("\n")) {
      const at = line.indexOf("=");
      if (at > 0) out[line.slice(0, at).trim()] = line.slice(at + 1).trim();
    }
    return Object.keys(out).length ? out : undefined;
  };
  const keys = Array.isArray(node.keys) ? node.keys.join(", ") : "";
  return (
    <>
      <div className="field">
        <HelpTip>
          {cur
            ? `Zone de l'espace : ${cur.mount}/${cur.own_prefix}${cur.grants.length ? ` ; autorisations supplémentaires : ${cur.grants.join(", ")}` : ""}.`
            : "Les coffres sont déclarés par un administrateur de la plate-forme (Plate-forme → Coffre externe)."}
        </HelpTip>
        <label htmlFor="vl-vault">Coffre</label>
        <select id="vl-vault" value={node.vault ?? ""} onChange={(e) => onUpdate({ vault: e.target.value, mount: undefined })}>
          <option value="">Choisir…</option>
          {vaults.map((v) => (
            <option key={v.name} value={v.name}>
              {v.name}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="vl-op">Opération</label>
        <select id="vl-op" value={op} onChange={(e) => onUpdate({ operation: e.target.value })}>
          <option value="search">Rechercher des entrées (par le nom)</option>
          <option value="read">Lire une entrée</option>
          <option value="metadata">Lire les métadonnées d'une entrée (versions, dates)</option>
          <option value="check">Vérifier les droits de l'AppRole</option>
          <option value="set_metadata">Ajouter ou retirer des métadonnées d'une entrée</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="vl-mount">Point de montage (KV v2)</label>
        <input id="vl-mount" value={node.mount ?? ""} placeholder={cur?.mount ?? "secret"} onChange={(e) => onUpdate({ mount: e.target.value || undefined })} />
      </div>
      {op === "search" ? (
        <>
          <div className="field">
            <label htmlFor="vl-prefix">Dossier où chercher</label>
            <input
              id="vl-prefix"
              value={node.prefix ?? ""}
              placeholder={cur?.own_prefix ?? "fluxonata/mon-espace"}
              onChange={(e) => onUpdate({ prefix: e.target.value })}
            />
          </div>
          <div className="field">
            <HelpTip>
              Vault ne cherche que dans les <strong>noms</strong> des entrées, pas dans leur contenu. Sans texte, toutes les entrées du dossier (4 niveaux, 200
              au plus).
            </HelpTip>
            <label htmlFor="vl-contains">Le nom contient</label>
            <input id="vl-contains" value={node.contains ?? ""} placeholder="serveur-web" onChange={(e) => onUpdate({ contains: e.target.value })} />
          </div>
          <div className="field">
            <HelpTip>
              Une paire « clé=valeur » par ligne (ET, valeur exacte et sensible à la casse). Lues dans les métadonnées KV v2, jamais dans les valeurs.
            </HelpTip>
            <label htmlFor="vl-meta">Métadonnées égales à (facultatif)</label>
            <textarea
              id="vl-meta"
              rows={2}
              className="mono"
              value={pairs(node.metadata)}
              placeholder="GW=true"
              onChange={(e) => onUpdate({ metadata: parsePairs(e.target.value) })}
            />
          </div>
          <div className="field">
            <label htmlFor="vl-depth">Profondeur (1 à 10, facultatif)</label>
            <input
              id="vl-depth"
              type="number"
              min={1}
              max={10}
              value={node.max_depth ?? ""}
              placeholder="4 (comme avant)"
              onChange={(e) =>
                onUpdate(e.target.value ? { recursive: true, max_depth: Number(e.target.value) } : { recursive: undefined, max_depth: undefined })
              }
            />
          </div>
          <div className="adm-rule">
            <input
              id="vl-incl"
              type="checkbox"
              checked={node.include_metadata === true}
              onChange={(e) => onUpdate({ include_metadata: e.target.checked || undefined })}
            />
            <label htmlFor="vl-incl">Joindre les métadonnées à chaque entrée</label>
          </div>
        </>
      ) : op === "check" ? (
        <div className="field">
          <label htmlFor="vl-chk">Dossier ou entrée à vérifier</label>
          <input id="vl-chk" value={node.prefix ?? ""} placeholder="(racine du point de montage)" onChange={(e) => onUpdate({ prefix: e.target.value })} />
        </div>
      ) : (
        <>
          <div className="field">
            <label htmlFor="vl-path">Chemin de l'entrée</label>
            <input id="vl-path" value={node.path ?? ""} placeholder="fluxonata/mon-espace/app/db" onChange={(e) => onUpdate({ path: e.target.value })} />
          </div>
          {op === "set_metadata" && (
            <>
              <div className="field">
                <HelpTip>
                  Une paire « clé=valeur » par ligne ; une clé déjà présente est remplacée, les autres métadonnées restent. Seules les métadonnées sont
                  modifiées, jamais les valeurs du secret. Il faut le droit d'écrire sur le chemin ; en mode test, rien n'est écrit.
                </HelpTip>
                <label htmlFor="vl-set">Métadonnées à poser</label>
                <textarea
                  id="vl-set"
                  rows={3}
                  className="mono"
                  value={pairs(node.metadata_set)}
                  placeholder="GW=true"
                  onChange={(e) => onUpdate({ metadata_set: parsePairs(e.target.value) })}
                />
              </div>
              <div className="field">
                <label htmlFor="vl-rm">Clés à retirer (séparées par des virgules)</label>
                <input
                  id="vl-rm"
                  value={Array.isArray(node.metadata_remove) ? node.metadata_remove.join(", ") : ""}
                  placeholder="ancienne-cle"
                  onChange={(e) => {
                    const l = e.target.value
                      .split(",")
                      .map((k) => k.trim())
                      .filter(Boolean);
                    onUpdate({ metadata_remove: l.length ? l : undefined });
                  }}
                />
              </div>
            </>
          )}
          {op === "read" && (
            <>
              <div className="field">
                <HelpTip>Séparées par des virgules. Vide : toutes les clés de l'entrée (20 au plus).</HelpTip>
                <label htmlFor="vl-keys">Clés à décrire (facultatif)</label>
                <input
                  id="vl-keys"
                  value={keys}
                  placeholder="username, password"
                  onChange={(e) => {
                    const l = e.target.value
                      .split(",")
                      .map((k) => k.trim())
                      .filter(Boolean);
                    onUpdate({ keys: l.length ? l : undefined });
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor="vl-ver">Version (facultatif)</label>
                <input id="vl-ver" value={node.version ?? ""} placeholder="la dernière" onChange={(e) => onUpdate({ version: e.target.value || undefined })} />
              </div>
            </>
          )}
        </>
      )}
      <p className="hint">
        {op === "read" ? (
          <>
            Les valeurs ne sont <strong>jamais</strong> dans la sortie : <code>steps.{node.id}.output.refs.&lt;clé&gt;</code> est une référence, à placer dans
            l'en-tête, le chemin, les paramètres ou le corps d'une étape « Requête HTTP » : elle y est remplacée par la valeur au dernier moment, puis masquée.
            Un certificat (public) est lisible dans <code>items.&lt;clé&gt;.pem</code> avec son sujet, sa validité et son empreinte.
          </>
        ) : (
          <>
            Sorties : <code>steps.{node.id}.output.entries</code> (chemins et noms) et <code>.count</code>. Aucune valeur n'est lue.
          </>
        )}
      </p>
      <div className="field">
        <HelpTip>Lecture seule : rien n'est jamais écrit dans le coffre.</HelpTip>
        <label htmlFor="vl-mode">Mode</label>
        <select id="vl-mode" value={node.mode ?? "test"} onChange={(e) => onUpdate({ mode: e.target.value as "test" | "reel" })}>
          <option value="test">Test : le coffre n'est pas contacté (sortie simulée)</option>
          <option value="reel">Réel : le coffre est interrogé</option>
        </select>
      </div>
    </>
  );
}
