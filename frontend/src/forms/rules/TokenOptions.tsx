import { CHOICE_TYPES, type FormField } from "../types";

/** The choices of the « Insérer {champ} » lists: each field gives its value; a list also offers the LABEL of the option chosen (`{champ.label}`). */
export function TokenOptions({ fields }: { fields: Pick<FormField, "key" | "label" | "type">[] }) {
  return (
    <>
      {fields.flatMap((f) => {
        const name = f.label || f.key;
        const value = (
          <option key={f.key} value={f.key}>
            {name}
          </option>
        );
        return CHOICE_TYPES.includes(f.type)
          ? [
              value,
              <option key={`${f.key}.label`} value={`${f.key}.label`}>
                {name} — libellé choisi
              </option>,
            ]
          : [value];
      })}
    </>
  );
}
