import { useState } from "react";

/** Durées proposées (secondes) : « Illimitée » est la valeur vide, comme côté serveur (aucune expiration). */
export const TTL_PRESETS: [string, number][] = [
  ["15 minutes", 900],
  ["1 heure", 3600],
  ["6 heures", 21600],
  ["24 heures", 86400],
  ["7 jours", 604800],
  ["30 jours", 2592000],
  ["1 an", 31536000],
];
const CUSTOM = "custom";
const UNLIMITED = "";

/** Choix d'une durée de vie : illimitée, une durée usuelle ou un nombre de secondes. `value` est "" (illimitée), un nombre de secondes ou, tant qu'on le saisit, un texte. */
export function TtlField({
  id,
  label,
  value,
  onChange,
  unlimitedLabel = "Illimitée (jusqu'à remplacement ou suppression)",
}: {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  unlimitedLabel?: string;
}) {
  const preset = TTL_PRESETS.find(([, s]) => String(s) === value.trim());
  const [custom, setCustom] = useState(value.trim() !== "" && !preset);
  const mode = custom ? CUSTOM : value.trim() === "" ? UNLIMITED : preset ? String(preset[1]) : CUSTOM;
  return (
    <>
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        value={mode}
        onChange={(e) => {
          const v = e.target.value;
          setCustom(v === CUSTOM);
          if (v !== CUSTOM) onChange(v);
        }}
      >
        <option value={UNLIMITED}>{unlimitedLabel}</option>
        {TTL_PRESETS.map(([name, s]) => (
          <option key={s} value={String(s)}>
            {name}
          </option>
        ))}
        <option value={CUSTOM}>Personnalisée (en secondes)…</option>
      </select>
      {mode === CUSTOM && (
        <input
          aria-label={`${label} : nombre de secondes`}
          inputMode="numeric"
          value={value}
          placeholder="ex. 7200"
          onChange={(e) => onChange(e.target.value)}
        />
      )}
    </>
  );
}
