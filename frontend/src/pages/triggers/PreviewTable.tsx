export interface PreviewRow {
  title: string;
  link: string;
  published: string | null;
  passed: boolean;
  score: number;
  why: string[];
}

/** Résultat d'un essai : chaque élément lu, retenu (✔) ou écarté (✖), avec les raisons du filtre. Rien n'a été lancé. */
export function PreviewTable({ rows }: { rows: PreviewRow[] | null | undefined }) {
  if (!rows || rows.length === 0) return <p className="hint">Aucun essai pour l'instant.</p>;
  const kept = rows.filter((r) => r.passed).length;
  return (
    <div>
      <p role="status">
        <strong>{kept}</strong> retenu(s) sur {rows.length} lu(s) — rien n'a été lancé.
      </p>
      <div className="table-wrap">
        <table className="adm-table">
          <caption className="sr-only">Résultat de l'essai</caption>
          <thead>
            <tr>
              <th scope="col">Verdict</th>
              <th scope="col">Élément</th>
              <th scope="col">Raisons</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: lignes d'essai sans identifiant
              <tr key={i}>
                <td>
                  {r.passed ? "✔ retenu" : "✖ écarté"}
                  {r.score ? ` (${r.score})` : ""}
                </td>
                <td>{r.title || "(sans titre)"}</td>
                <td>{r.why.join(" · ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
