import { slotKind, type SlotDecl } from "./controls";
import type { FormField } from "./types";

/** The lists that take one value, and so may be given a default one. */
export const DEFAULTABLE = ["select", "radio", "combobox"];

type Mode = "none" | "fixed" | "from";

/**
 * « Valeur par défaut » of a drop-down list: the choice selected when the form opens. Written here, or taken from another field of the form
 * (in a control: from a slot the form plugs; a control knows no field of its parents). The person can change it afterwards.
 */
export function DefaultPicker({
  field,
  others,
  slots,
  part,
  onChange,
}: {
  field: FormField;
  others: FormField[];
  slots?: Record<string, SlotDecl>;
  part: boolean;
  onChange: (f: FormField) => void;
}) {
  const mode: Mode = field.default_from !== undefined ? "from" : field.default !== undefined ? "fixed" : "none";
  const sources = part
    ? Object.entries(slots ?? {})
        .filter(([n]) => slotKind(slots, n) === "value")
        .map(([n, s]) => ({ id: n, label: `Emplacement « ${s.label || n} »` }))
    : others
        .filter((f) => f.key !== field.key && !["heading", "paragraph", "divider", "chart", "group", "custom"].includes(f.type))
        .map((f) => ({ id: f.key, label: f.label || f.key }));
  const apply = (next: Mode, value = "") => {
    const n = { ...field };
    delete n.default;
    delete n.default_from;
    if (next === "fixed") n.default = value;
    if (next === "from") n.default_from = value || sources[0]?.id || "";
    onChange(n);
  };
  return (
    <div className="field">
      <label htmlFor="fp-default-mode">Valeur par défaut</label>
      <select id="fp-default-mode" value={mode} onChange={(e) => apply(e.target.value as Mode)}>
        <option value="none">Aucune</option>
        <option value="fixed">Une valeur écrite ici</option>
        {sources.length > 0 && <option value="from">{part ? "Reprise d'un emplacement" : "Reprise d'un autre champ"}</option>}
      </select>
      {mode === "fixed" && (
        <input
          aria-label="Valeur par défaut"
          value={field.default ?? ""}
          maxLength={300}
          placeholder="La valeur (pas le libellé) de l'option"
          onChange={(e) => apply("fixed", e.target.value)}
        />
      )}
      {mode === "from" && (
        <select
          aria-label={part ? "Emplacement de la valeur par défaut" : "Champ de la valeur par défaut"}
          value={field.default_from ?? ""}
          onChange={(e) => apply("from", e.target.value)}
        >
          {!sources.some((s) => s.id === field.default_from) && <option value={field.default_from}>{field.default_from} (introuvable)</option>}
          {sources.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </select>
      )}
      {mode !== "none" && (
        <p className="hint">
          {part && mode === "from" ? "Le formulaire qui utilise ce contrôle lie cet emplacement à un champ ou à un service. " : ""}
          Présélectionné tant que la personne n'a pas choisi elle-même ; rien n'est présélectionné si cette valeur n'est pas proposée par la liste.
        </p>
      )}
    </div>
  );
}
