import { type ReactNode, useState } from "react";
import { CHART_KINDS, MAX_SERIES } from "../forms/charts/model";
import type { ChartKind } from "../forms/charts/model";
import type { ChartDisplay, ClockDisplay, GaugeDisplay, KpiDisplay, ListDisplay, StatusDisplay, TextDisplay, Threshold, Tone } from "./types";
import { TONE_LABELS } from "./types";

export const names = (t: string) =>
  t
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

export function Field({ id, label, children, help }: { id: string; label: string; children: ReactNode; help?: string }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {help && <p className="hint">{help}</p>}
    </div>
  );
}

export function KpiSettings({ display, onChange }: { display: KpiDisplay; onChange: (p: object) => void }) {
  const th = display.thresholds ?? [];
  const set = (i: number, p: Partial<Threshold>) => onChange({ thresholds: th.map((t, j) => (j === i ? { ...t, ...p } : t)) });
  return (
    <>
      <Field id="wo-label" label="Légende">
        <input id="wo-label" value={display.label ?? ""} maxLength={80} onChange={(e) => onChange({ label: e.target.value })} />
      </Field>
      <Field id="wo-unit" label="Unité (facultative)">
        <input
          id="wo-unit"
          value={display.unit ?? ""}
          maxLength={12}
          onChange={(e) => onChange({ unit: e.target.value || undefined })}
          placeholder="%, €, ms…"
        />
      </Field>
      <Field id="wo-dec" label="Décimales">
        <select id="wo-dec" value={display.decimals ?? 0} onChange={(e) => onChange({ decimals: Number(e.target.value) })}>
          {[0, 1, 2, 3, 4].map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
      </Field>
      <label className="check">
        <input type="checkbox" checked={Boolean(display.trend)} onChange={(e) => onChange({ trend: e.target.checked || undefined })} /> Afficher l'évolution (▲
        ▼ depuis la lecture précédente)
      </label>
      <label className="check">
        <input type="checkbox" checked={Boolean(display.sparkline)} onChange={(e) => onChange({ sparkline: e.target.checked || undefined })} /> Afficher la
        courbe des dernières lectures
      </label>
      {(display.trend || display.sparkline) && (
        <Field id="wo-good" label="Une hausse est" help="Colore l'évolution : une hausse du nombre d'échecs est une mauvaise nouvelle.">
          <select id="wo-good" value={display.good ?? "up"} onChange={(e) => onChange({ good: e.target.value === "down" ? "down" : undefined })}>
            <option value="up">Une bonne nouvelle</option>
            <option value="down">Une mauvaise nouvelle</option>
          </select>
        </Field>
      )}
      <fieldset className="wo-thresholds">
        <legend>Seuils (3 au plus, le premier qui correspond gagne)</legend>
        {th.map((t, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: les seuils n'ont pas d'identifiant : leur rang est leur identité (2026-12-14)}
          <div key={`${t.when}-${t.tone}-${i}`}>
            <select aria-label={`Seuil ${i + 1} : condition`} value={t.when} onChange={(e) => set(i, { when: e.target.value as Threshold["when"] })}>
              <option value="gte">≥</option>
              <option value="gt">&gt;</option>
              <option value="lte">≤</option>
              <option value="lt">&lt;</option>
            </select>
            <input
              aria-label={`Seuil ${i + 1} : valeur`}
              type="number"
              value={Number.isFinite(t.value) ? t.value : ""}
              onChange={(e) => set(i, { value: e.target.value === "" ? Number.NaN : Number(e.target.value) })}
            />
            <select aria-label={`Seuil ${i + 1} : ton`} value={t.tone} onChange={(e) => set(i, { tone: e.target.value as Threshold["tone"] })}>
              {(Object.keys(TONE_LABELS) as Threshold["tone"][]).map((k) => (
                <option key={k} value={k}>
                  {TONE_LABELS[k]}
                </option>
              ))}
            </select>
            <button type="button" onClick={() => onChange({ thresholds: th.filter((_, j) => j !== i) })} aria-label={`Retirer le seuil ${i + 1}`}>
              Retirer
            </button>
          </div>
        ))}
        {th.length < 3 && (
          <button type="button" onClick={() => onChange({ thresholds: [...th, { when: "gte", value: 0, tone: "warn" }] })}>
            Ajouter un seuil
          </button>
        )}
      </fieldset>
    </>
  );
}

export function ChartSettings({ display, onChange }: { display: ChartDisplay; onChange: (p: object) => void }) {
  const single = display.kind === "scatter" || display.kind === "pie";
  return (
    <>
      <Field id="wo-ckind" label="Type de graphique">
        <select
          id="wo-ckind"
          value={display.kind}
          onChange={(e) => {
            const k = e.target.value as ChartKind;
            onChange({
              kind: k,
              donut: k === "pie" ? display.donut : undefined,
              stacked: k === "bar" ? display.stacked : undefined,
              ...(k === "scatter" || k === "pie" ? { y: (display.y ?? []).slice(0, 1) } : {}),
            });
          }}
        >
          {CHART_KINDS.map((k) => (
            <option key={k.kind} value={k.kind}>
              {k.label}
            </option>
          ))}
        </select>
      </Field>
      <Field id="wo-cx" label={display.kind === "scatter" ? "Colonne de la position horizontale" : "Colonne des catégories"}>
        <input
          id="wo-cx"
          value={display.x ?? ""}
          maxLength={64}
          onChange={(e) => onChange({ x: e.target.value || undefined })}
          placeholder="la première colonne par défaut"
        />
      </Field>
      <Field id="wo-cy" label={single ? "Colonne tracée" : "Colonnes tracées (séparées par des virgules)"}>
        <input
          id="wo-cy"
          value={(display.y ?? []).join(", ")}
          onChange={(e) => onChange({ y: names(e.target.value).slice(0, single ? 1 : MAX_SERIES) })}
          placeholder="les colonnes de nombres par défaut"
        />
      </Field>
      <Field id="wo-cunit" label="Unité (facultative)">
        <input id="wo-cunit" value={display.unit ?? ""} maxLength={12} onChange={(e) => onChange({ unit: e.target.value || undefined })} />
      </Field>
      {display.kind === "pie" && (
        <label className="check">
          <input type="checkbox" checked={Boolean(display.donut)} onChange={(e) => onChange({ donut: e.target.checked || undefined })} /> En anneau
        </label>
      )}
      {display.kind === "bar" && (
        <label className="check">
          <input type="checkbox" checked={Boolean(display.stacked)} onChange={(e) => onChange({ stacked: e.target.checked || undefined })} /> Barres empilées
        </label>
      )}
    </>
  );
}

/** A column of the rows: a list when the columns are known (from the preview or the last reading), a text field otherwise. */
const PATH_OPTION = "__path__";

export function ColumnField({
  id,
  label,
  value,
  columns,
  optional,
  onChange,
  help,
}: {
  id: string;
  label: string;
  value: string | undefined;
  columns: string[];
  optional?: boolean;
  onChange: (v: string | undefined) => void;
  help?: string;
}) {
  const known = columns.length > 0;
  // a path through an object of the row (« cve.id ») is not a column of the list: it is typed
  const [typed, setTyped] = useState(() => Boolean(value?.includes(".") && !columns.includes(value)));
  const tip = help ?? "Pour lire dans un objet de la ligne, notez le chemin : cve.id";
  return (
    <Field id={id} label={label} help={tip}>
      {known && !typed ? (
        <select id={id} value={value ?? ""} onChange={(e) => (e.target.value === PATH_OPTION ? setTyped(true) : onChange(e.target.value || undefined))}>
          <option value="">{optional ? "— aucune —" : "— choisir —"}</option>
          {value && !columns.includes(value) && <option value={value}>{value}</option>}
          {columns.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
          <option value={PATH_OPTION}>Autre chemin (ex. cve.id)…</option>
        </select>
      ) : (
        <span className="wo-path">
          <input id={id} value={value ?? ""} maxLength={64} onChange={(e) => onChange(e.target.value || undefined)} placeholder="nom ou chemin (cve.id)" />
          {known && (
            <button type="button" className="btn-s" onClick={() => setTyped(false)}>
              Choisir dans la liste
            </button>
          )}
        </span>
      )}
    </Field>
  );
}

export function GaugeSettings({ display, onChange }: { display: GaugeDisplay; onChange: (p: object) => void }) {
  return (
    <>
      <Field id="wo-gstyle" label="Forme">
        <select id="wo-gstyle" value={display.style ?? "ring"} onChange={(e) => onChange({ style: e.target.value })}>
          <option value="ring">Anneau</option>
          <option value="bar">Barre de progression</option>
        </select>
      </Field>
      <Field id="wo-gmax" label="Valeur qui remplit la jauge" help="100 pour un pourcentage ; l'objectif pour une quantité.">
        <input
          id="wo-gmax"
          type="number"
          min={0}
          step="any"
          value={display.max ?? 100}
          onChange={(e) => onChange({ max: Number(e.target.value) > 0 ? Number(e.target.value) : undefined })}
        />
      </Field>
      <KpiSettings display={display} onChange={onChange} />
    </>
  );
}

/** « text → tone » rows: the colour a badge or a tile takes for a given text (10 at most). `noun` names a row for the screen readers. */
function ToneMap({
  legend,
  noun,
  removeNoun,
  addLabel,
  tones,
  onChange,
}: {
  legend: string;
  noun: string;
  removeNoun: string;
  addLabel: string;
  tones: [string, Tone][];
  onChange: (next: [string, Tone][]) => void;
}) {
  return (
    <fieldset className="wo-thresholds">
      <legend>{legend}</legend>
      {tones.map(([text, tone], i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: le texte est modifiable : le rang est l'identité de la ligne (2026-12-14)
        <div key={i}>
          <input
            aria-label={`${noun} ${i + 1} : texte`}
            value={text}
            maxLength={40}
            onChange={(e) => onChange(tones.map(([t, v], j) => (j === i ? [e.target.value, v] : [t, v])))}
          />
          <select
            aria-label={`${noun} ${i + 1} : ton`}
            value={tone}
            onChange={(e) => onChange(tones.map(([t, v], j) => (j === i ? [t, e.target.value as Tone] : [t, v])))}
          >
            {(Object.keys(TONE_LABELS) as Tone[]).map((k) => (
              <option key={k} value={k}>
                {TONE_LABELS[k]}
              </option>
            ))}
          </select>
          <button type="button" onClick={() => onChange(tones.filter((_, j) => j !== i))} aria-label={`Retirer ${removeNoun} ${i + 1}`}>
            Retirer
          </button>
        </div>
      ))}
      {tones.length < 10 && (
        <button type="button" onClick={() => onChange([...tones, ["", "ok"]])}>
          {addLabel}
        </button>
      )}
    </fieldset>
  );
}

export function ListSettings({ display, columns, onChange }: { display: ListDisplay; columns: string[]; onChange: (p: object) => void }) {
  const tones = Object.entries(display.badge_tones ?? {});
  const setTones = (next: [string, Tone][]) => onChange({ badge_tones: next.length ? Object.fromEntries(next) : undefined });
  return (
    <>
      <ColumnField id="wo-ltitle" label="Colonne du titre" value={display.title} columns={columns} onChange={(v) => onChange({ title: v })} />
      <ColumnField id="wo-lsub" label="Colonne du sous-titre" value={display.subtitle} columns={columns} optional onChange={(v) => onChange({ subtitle: v })} />
      <ColumnField id="wo-lvalue" label="Colonne de la valeur" value={display.value} columns={columns} optional onChange={(v) => onChange({ value: v })} />
      <ColumnField id="wo-lbadge" label="Colonne du badge (statut)" value={display.badge} columns={columns} optional onChange={(v) => onChange({ badge: v })} />
      <ColumnField
        id="wo-lprog"
        label="Colonne de progression (0 à 100)"
        value={display.progress}
        columns={columns}
        optional
        onChange={(v) => onChange({ progress: v })}
      />
      <Field id="wo-lmax" label="Lignes au plus">
        <input
          id="wo-lmax"
          type="number"
          min={1}
          max={20}
          value={display.max_rows ?? 8}
          onChange={(e) => onChange({ max_rows: Math.min(20, Math.max(1, Number(e.target.value) || 8)) })}
        />
      </Field>
      {display.badge && (
        <ToneMap
          legend="Couleur du badge selon le texte (10 au plus)"
          noun="Badge"
          removeNoun="le badge"
          addLabel="Ajouter une couleur de badge"
          tones={tones}
          onChange={setTones}
        />
      )}
    </>
  );
}

export function StatusSettings({ display, columns, onChange }: { display: StatusDisplay; columns: string[]; onChange: (p: object) => void }) {
  const tones = Object.entries(display.tones ?? {});
  const setTones = (next: [string, Tone][]) => onChange({ tones: next.length ? Object.fromEntries(next) : undefined });
  return (
    <>
      <ColumnField
        id="wo-slabel"
        label="Colonne du nom (une case par ligne)"
        value={display.label}
        columns={columns}
        onChange={(v) => onChange({ label: v })}
      />
      <ColumnField id="wo-sstatus" label="Colonne de l'état" value={display.status} columns={columns} onChange={(v) => onChange({ status: v })} />
      <ColumnField
        id="wo-sdetail"
        label="Colonne du détail (au survol)"
        value={display.detail}
        columns={columns}
        optional
        onChange={(v) => onChange({ detail: v })}
      />
      <Field id="wo-smax" label="Cases au plus">
        <input
          id="wo-smax"
          type="number"
          min={1}
          max={60}
          value={display.max_rows ?? 40}
          onChange={(e) => onChange({ max_rows: Math.min(60, Math.max(1, Number(e.target.value) || 40)) })}
        />
      </Field>
      <p className="hint">Les états OK, UP, healthy… sont verts, WARN, degraded… orange, BAD, down, failed… rouges. Les autres textes se règlent ci-dessous.</p>
      <ToneMap
        legend="Couleur selon l'état (10 au plus)"
        noun="État"
        removeNoun="l'état"
        addLabel="Ajouter une couleur d'état"
        tones={tones}
        onChange={setTones}
      />
    </>
  );
}

export function TextSettings({ display, onChange }: { display: TextDisplay; onChange: (p: object) => void }) {
  return (
    <>
      <Field id="wo-text" label="Texte" help="Du texte simple (1 000 caractères au plus) : les retours à la ligne sont conservés.">
        <textarea id="wo-text" rows={6} maxLength={1000} value={display.text ?? ""} onChange={(e) => onChange({ text: e.target.value })} />
      </Field>
      <Field id="wo-ttone" label="Ton">
        <select id="wo-ttone" value={display.tone ?? ""} onChange={(e) => onChange({ tone: e.target.value || undefined })}>
          <option value="">Neutre</option>
          {(Object.keys(TONE_LABELS) as Tone[]).map((k) => (
            <option key={k} value={k}>
              {TONE_LABELS[k]}
            </option>
          ))}
        </select>
      </Field>
    </>
  );
}

const ZONES = [
  "Europe/Paris",
  "UTC",
  "Europe/London",
  "America/New_York",
  "America/Los_Angeles",
  "Asia/Tokyo",
  "Asia/Kolkata",
  "Australia/Sydney",
  "Indian/Reunion",
  "America/Martinique",
];

export function ClockSettings({ display, onChange }: { display: ClockDisplay; onChange: (p: object) => void }) {
  const tz = display.timezone ?? "Europe/Paris";
  return (
    <>
      <Field id="wo-tz" label="Fuseau horaire" help="Nom IANA : Europe/Paris, UTC, America/New_York…">
        <input id="wo-tz" list="wo-tz-list" value={tz} maxLength={60} onChange={(e) => onChange({ timezone: e.target.value })} />
        <datalist id="wo-tz-list">
          {ZONES.map((z) => (
            <option key={z} value={z} />
          ))}
        </datalist>
      </Field>
      <Field id="wo-cfmt" label="Affichage">
        <select id="wo-cfmt" value={display.format ?? "datetime"} onChange={(e) => onChange({ format: e.target.value })}>
          <option value="time">Heure (hh:mm:ss)</option>
          <option value="datetime">Date et heure</option>
          <option value="date">Date</option>
        </select>
      </Field>
      <Field id="wo-clabel" label="Légende (facultative)">
        <input id="wo-clabel" value={display.label ?? ""} maxLength={120} onChange={(e) => onChange({ label: e.target.value || undefined })} />
      </Field>
    </>
  );
}
