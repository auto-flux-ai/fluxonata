import { useState } from "react";
import { HelpTip } from "../components/HelpTip";
import { Overlay } from "../components/Overlay";
import { slotKind, type SlotDecl } from "./controls";
import { FormIcon } from "./FormIcon";
import type { FormField } from "./types";

/** the sub-fields whose value a slot may take */
const SIBLING_TYPES = ["text", "textarea", "number", "email", "date", "select", "radio", "combobox"];

interface Props {
  /** the nested control (a sub-field of another control) */
  field: FormField;
  /** the slots of the control that contains it */
  slots: Record<string, SlotDecl>;
  /** the other sub-fields of that control: a slot that offers a value may take the value of one of them (`@key`) */
  siblings?: FormField[];
  onApply: (next: FormField) => void;
  onClose: () => void;
}

/** « Lier les emplacements » of a control nested in another control, in a window centred on the screen: each slot of the nested control takes the
 * slot of the control that contains it (a list for a list, a value for a value). The form that uses the outer control links ITS slots to a field or
 * a service; nothing is called from here. Nothing changes until « Appliquer ». */
export function NestedLinkOverlay({ field, slots, siblings = [], onApply, onClose }: Props) {
  const inner = field.control?.spec.slots ?? {};
  const [map, setMap] = useState<Record<string, string>>(field.slot_map ?? {});
  const names = Object.keys(inner);
  const neighbours = siblings.filter((f) => f.key !== field.key && SIBLING_TYPES.includes(f.type));
  const exists = (target: string) => (target.startsWith("@") ? neighbours.some((f) => f.key === target.slice(1)) : slots[target] !== undefined);
  const done = names.every((n) => map[n] !== undefined && map[n] !== "" && exists(map[n] as string));
  return (
    <Overlay
      variant="modal"
      title={`Lier les emplacements — « ${field.label || field.key} »`}
      onClose={onClose}
      footer={
        <>
          <button type="button" onClick={onClose}>
            Annuler
          </button>
          <button
            type="button"
            className="primary"
            disabled={!done}
            onClick={() => {
              onApply({ ...field, slot_map: Object.fromEntries(names.map((n) => [n, map[n] as string])) });
              onClose();
            }}
          >
            Appliquer
          </button>
        </>
      }
    >
      <div className="sv-top">
        <HelpTip label="Aide : lier les emplacements">
          Ce contrôle n'appelle aucun service : chacun de ses emplacements est alimenté par un emplacement du contrôle qui le contient. C'est le formulaire qui
          relie ceux-là à un champ ou à un service.
        </HelpTip>
        {!done && (
          <span role="alert" className="field-error sv-bad">
            <FormIcon name="warn" size={14} /> Reliez chaque emplacement
          </span>
        )}
      </div>
      {names.map((name) => {
        const kind = slotKind(inner, name);
        const to = map[name] ?? "";
        const fits = Object.entries(slots).filter(([n]) => slotKind(slots, n) === kind);
        const near = kind === "value" ? neighbours : [];
        return (
          <div className="field" key={name}>
            <label htmlFor={`fp-map-${name}`}>
              {inner[name]?.label || name} ({kind === "value" ? "une valeur" : "une liste"}) →
            </label>
            <select id={`fp-map-${name}`} value={to} aria-invalid={!to || undefined} onChange={(e) => setMap((m) => ({ ...m, [name]: e.target.value }))}>
              <option value="">(à choisir)</option>
              {fits.map(([n, s]) => (
                <option key={n} value={n}>
                  Emplacement « {s.label || n} » de ce contrôle
                </option>
              ))}
              {near.map((f) => (
                <option key={`@${f.key}`} value={`@${f.key}`}>
                  Valeur du sous-champ « {f.label || f.key} »
                </option>
              ))}
            </select>
            {fits.length === 0 && near.length === 0 && (
              <p className="field-error" role="alert">
                <FormIcon name="warn" size={14} /> Ce contrôle n'a aucun emplacement {kind === "value" ? "« valeur »" : "« liste »"} : déclarez-en un dans
                l'onglet « Emplacements ».
              </p>
            )}
          </div>
        );
      })}
    </Overlay>
  );
}
