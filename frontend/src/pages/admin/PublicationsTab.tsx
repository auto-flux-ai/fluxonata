import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type ApiError } from "../../api";
import { Badge } from "../../components/AdminUi";
import { useApp } from "../../context";
import { errorText } from "../../lib";

interface Req {
  id: number;
  status: "pending" | "applied" | "rejected" | "failed";
  source: string;
  workflow: string;
  version: string;
  package: string;
  items: { kind: string; slug: string; version: string; status: string }[];
  requires: { missing_connections?: string[]; skills?: string[]; roles?: string[] };
  note: string;
  decided_by: string;
  created_at: string;
}
const STATUS: Record<Req["status"], string> = { pending: "En attente", applied: "Appliquée", rejected: "Refusée", failed: "Échec" };

/** Les workflows reçus d'un autre serveur : on lit ce qui arrive (éléments nouveaux, connexions manquantes), puis on approuve ou on refuse.
 *  Rien ne s'applique avant l'approbation. */
export function PublicationsTab() {
  const { workspace } = useApp();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["deploy-requests", workspace.slug],
    queryFn: () => api<{ enabled: boolean; results: Req[] }>(`/workspaces/${workspace.slug}/deploy/requests/`),
  });
  const act = useMutation<unknown, ApiError, { id: number; verb: "approve" | "reject" }>({
    mutationFn: ({ id, verb }) => api(`/workspaces/${workspace.slug}/deploy/requests/${id}/${verb}/`, { method: "POST" }),
    onSettled: () => void qc.invalidateQueries({ queryKey: ["deploy-requests", workspace.slug] }),
  });
  if (q.data && !q.data.enabled) return <p className="hint">La réception de workflows est fermée sur ce serveur (Plate-forme → Publication).</p>;
  const rows = q.data?.results ?? [];
  return (
    <section className="adm-card">
      {rows.length === 0 && <p className="hint">Aucune publication reçue.</p>}
      {act.error && (
        <p role="alert" className="field-error">
          Erreur : {errorText(act.error)}
        </p>
      )}
      <ul>
        {rows.map((r) => (
          <li key={r.id}>
            <strong>
              {r.workflow} {r.version}
            </strong>{" "}
            reçu de « {r.source || "inconnu"} »{" "}
            <Badge tone={r.status === "applied" ? "ok" : r.status === "pending" ? "warn" : "muted"}>{STATUS[r.status]}</Badge>
            <ul>
              {r.items.map((i) => (
                <li key={`${i.kind}-${i.slug}-${i.version}`}>
                  {i.kind}{" "}
                  <code>
                    {i.slug} {i.version}
                  </code>{" "}
                  : {i.status === "new" ? "nouveau" : i.status === "identical" ? "déjà présent" : i.status}
                </li>
              ))}
            </ul>
            {(r.requires.missing_connections?.length ?? 0) > 0 && (
              <p className="hint">Connexions à créer ici avant de lancer : {r.requires.missing_connections?.join(", ")}.</p>
            )}
            {r.note && <p className="hint">{r.note}</p>}
            {r.status === "pending" && (
              <p>
                <button type="button" className="primary" disabled={act.isPending} onClick={() => act.mutate({ id: r.id, verb: "approve" })}>
                  Approuver et appliquer
                </button>{" "}
                <button type="button" disabled={act.isPending} onClick={() => act.mutate({ id: r.id, verb: "reject" })}>
                  Refuser
                </button>
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
