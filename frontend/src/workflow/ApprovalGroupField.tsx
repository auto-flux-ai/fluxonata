import { useWsQuery } from "../lib";

interface Choice {
  name: string;
  description: string;
  approvers: number;
}

/** Le groupe qui peut décider l'étape : un groupe de l'espace, dont les membres ayant un rôle d'approbation décident. Obligatoire pour publier. */
export function ApprovalGroupField({ value, onChange }: { value: string | undefined; onChange: (v: string) => void }) {
  const q = useWsQuery<{ results: Choice[] }>("approval-groups", "/approval-groups/");
  const choices = q.data?.results ?? [];
  const current = choices.find((c) => c.name === value);
  return (
    <div className="field">
      <label htmlFor="ap-group">Groupe d'approbation</label>
      <select id="ap-group" value={value ?? ""} onChange={(e) => onChange(e.target.value)}>
        <option value="">— Choisir un groupe —</option>
        {value && !current && <option value={value}>{value} (introuvable)</option>}
        {choices.map((c) => (
          <option key={c.name} value={c.name}>
            {c.name} ({c.approvers} approbateur{c.approvers > 1 ? "s" : ""})
          </option>
        ))}
      </select>
      {!value && (
        <p role="alert" className="field-error">
          Obligatoire : indiquez qui peut décider cette demande.
        </p>
      )}
      {value && !current && q.isSuccess && (
        <p role="alert" className="field-error">
          Ce groupe n'existe pas dans l'espace.
        </p>
      )}
      {current && current.approvers === 0 && (
        <p role="alert" className="field-error">
          Aucun membre de ce groupe ne peut approuver : donnez-leur un rôle d'approbation.
        </p>
      )}
      <p className="hint">
        Seuls les membres du groupe qui ont aussi un rôle permettant d'approuver peuvent décider. Les groupes se gèrent dans l'administration de l'espace.
      </p>
    </div>
  );
}
