import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api, type WorkflowSummary } from "../../api";
import { defaultsFor, SchemaForm, validateValues } from "../../components/SchemaForm";
import { useApp } from "../../context";
import { errorText } from "../../lib";
import { DEFAULT_SPEC, describeSchedule, EVERY_MINUTES, FREQUENCIES, type Freq, type Spec, timezones, toCron, WEEK } from "./scheduleSpec";

export const SCHEDULE_FORM_ID = "sched-form";

export interface SchedulePayload {
  name: string;
  workflow: string;
  cron: string;
  timezone: string;
  environment: string;
  inputs: Record<string, unknown>;
  overlap_policy: string;
  missed_policy: string;
}

/** Les prochains passages calculés par le serveur : la preuve que la fréquence choisie fait bien ce que la phrase annonce. */
function Upcoming({ cron, timezone }: { cron: string; timezone: string }) {
  const { workspace } = useApp();
  const q = useQuery({
    queryKey: ["cron-preview", workspace.slug, cron, timezone],
    queryFn: () => api<{ local: string[] }>(`/workspaces/${workspace.slug}/schedules/preview/`, { json: { cron, timezone } }),
    enabled: cron.trim() !== "",
    retry: false,
    staleTime: 60_000,
  });
  if (q.isError)
    return (
      <p role="alert" className="field-error">
        Cette fréquence n'est pas valide : {errorText(q.error)}
      </p>
    );
  if (!q.data) return null;
  return (
    <p className="hint" aria-live="polite">
      Prochains lancements : {q.data.local.slice(0, 3).join(" · ")}
      {q.data.local.length > 3 ? " …" : ""}
    </p>
  );
}

/** Création d'une planification pensée pour quelqu'un qui ne connaît pas la syntaxe cron : on dit « quand », la plateforme écrit l'expression. */
export function ScheduleForm({
  workflows,
  initialWorkflow,
  error,
  onSubmit,
}: {
  workflows: WorkflowSummary[];
  initialWorkflow: string;
  error?: unknown;
  onSubmit: (p: SchedulePayload) => void;
}) {
  const [name, setName] = useState("");
  const [workflow, setWorkflow] = useState(initialWorkflow);
  const [spec, setSpec] = useState<Spec>(DEFAULT_SPEC);
  const [timezone, setTimezone] = useState("Europe/Paris");
  const [environment, setEnvironment] = useState("test");
  const [overlap, setOverlap] = useState("skip");
  const [missed, setMissed] = useState("skip");
  const [inputs, setInputs] = useState<Record<string, unknown>>(() => defaultsForWorkflow(workflows, initialWorkflow));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const zones = useMemo(() => timezones(timezone), [timezone]);
  const chosen = workflows.find((w) => w.slug === workflow);
  const schema = chosen?.latest_version?.input_schema;
  const hasInputs = Object.keys(schema?.properties ?? {}).length > 0;
  const cron = toCron(spec);
  const noDay = spec.freq === "weekly" && spec.days.length === 0;
  const set = (patch: Partial<Spec>) => setSpec({ ...spec, ...patch });

  const pick = (slug: string) => {
    setWorkflow(slug);
    setInputs(defaultsForWorkflow(workflows, slug));
    setErrors({});
    if (!name.trim()) setName(workflows.find((w) => w.slug === slug)?.name ?? "");
  };
  const toggleDay = (d: number) => set({ days: spec.days.includes(d) ? spec.days.filter((x) => x !== d) : [...spec.days, d] });
  const setFreq = (freq: Freq) => setSpec(freq === "custom" ? { ...spec, freq, custom: toCron(spec) } : { ...spec, freq });

  return (
    <form
      id={SCHEDULE_FORM_ID}
      onSubmit={(e) => {
        e.preventDefault();
        if (noDay) return;
        const problems = schema ? validateValues(schema, inputs) : {};
        setErrors(problems);
        if (Object.keys(problems).length > 0) return;
        onSubmit({ name: name.trim(), workflow, cron, timezone, environment, inputs, overlap_policy: overlap, missed_policy: missed });
      }}
    >
      <div className="field">
        <label htmlFor="s-w">Quel workflow lancer ?</label>
        <select id="s-w" value={workflow} onChange={(e) => pick(e.target.value)} required>
          <option value="">Choisir…</option>
          {workflows.map((w) => (
            <option key={w.slug} value={w.slug}>
              {w.name}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="s-n">Nom de la planification</label>
        <input id="s-n" value={name} placeholder="Ex. : Rapport du matin" onChange={(e) => setName(e.target.value)} required />
      </div>

      <fieldset className="field">
        <legend>Quand ?</legend>
        <div className="field">
          <label htmlFor="s-f">Fréquence</label>
          <select id="s-f" value={spec.freq} onChange={(e) => setFreq(e.target.value as Freq)}>
            {FREQUENCIES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </div>
        {spec.freq === "minutes" && (
          <div className="field">
            <label htmlFor="s-every">Toutes les</label>
            <select id="s-every" value={spec.every} onChange={(e) => set({ every: Number(e.target.value) })}>
              {(EVERY_MINUTES.includes(spec.every) ? EVERY_MINUTES : [...EVERY_MINUTES, spec.every].sort((a, b) => a - b)).map((n) => (
                <option key={n} value={n}>
                  {n} minutes
                </option>
              ))}
            </select>
          </div>
        )}
        {spec.freq === "hourly" && (
          <div className="field">
            <label htmlFor="s-min">À la minute</label>
            <input id="s-min" type="number" min={0} max={59} value={spec.minute} onChange={(e) => set({ minute: Number(e.target.value) })} />
          </div>
        )}
        {spec.freq === "weekly" && (
          <fieldset className="bare field">
            <legend>Les jours</legend>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 12 }}>
              {WEEK.map((d) => (
                <label key={d.cron} className="field-inline">
                  <input type="checkbox" checked={spec.days.includes(d.cron)} onChange={() => toggleDay(d.cron)} />
                  {d.short}
                </label>
              ))}
            </div>
            <p>
              <button type="button" className="linklike" onClick={() => set({ days: [1, 2, 3, 4, 5] })}>
                Du lundi au vendredi
              </button>
              {" · "}
              <button type="button" className="linklike" onClick={() => set({ days: [1, 2, 3, 4, 5, 6, 0] })}>
                Tous les jours
              </button>
            </p>
            {noDay && (
              <p role="alert" className="field-error">
                Choisissez au moins un jour.
              </p>
            )}
          </fieldset>
        )}
        {spec.freq === "monthly" && (
          <div className="field">
            <label htmlFor="s-dom">Le jour du mois</label>
            <input id="s-dom" type="number" min={1} max={31} value={spec.monthDay} onChange={(e) => set({ monthDay: Number(e.target.value) })} />
          </div>
        )}
        {(spec.freq === "daily" || spec.freq === "weekly" || spec.freq === "monthly") && (
          <div className="field">
            <label htmlFor="s-time">À</label>
            <input id="s-time" type="time" value={spec.time} onChange={(e) => set({ time: e.target.value })} required />
          </div>
        )}
        {spec.freq === "custom" && (
          <div className="field">
            <label htmlFor="s-c">Expression cron (minute heure jour mois jour-de-semaine)</label>
            <input id="s-c" className="mono" value={spec.custom} onChange={(e) => set({ custom: e.target.value })} required />
          </div>
        )}
        <div className="field">
          <label htmlFor="s-t">Fuseau horaire</label>
          <select id="s-t" value={timezone} onChange={(e) => setTimezone(e.target.value)}>
            {zones.map((z) => (
              <option key={z} value={z}>
                {z}
              </option>
            ))}
          </select>
        </div>
        <p className="hint">
          <strong>{describeSchedule(spec, timezone)}</strong>
        </p>
        {!noDay && <Upcoming cron={cron} timezone={timezone} />}
      </fieldset>

      <div className="field">
        <label htmlFor="s-e">Où le lancer ?</label>
        <select id="s-e" value={environment} onChange={(e) => setEnvironment(e.target.value)}>
          <option value="test">Recette (pour essayer, sans toucher à la production)</option>
          <option value="prod">Production (les effets sont réels)</option>
        </select>
      </div>

      {workflow !== "" && (
        <fieldset className="field">
          <legend>Valeurs transmises au workflow</legend>
          {hasInputs && schema ? (
            <SchemaForm schema={schema} values={inputs} onChange={setInputs} errors={errors} />
          ) : (
            <p className="hint">Ce workflow n'attend aucune valeur.</p>
          )}
        </fieldset>
      )}

      <details>
        <summary>Options avancées</summary>
        <div className="field">
          <label htmlFor="s-o">Si le lancement précédent n'est pas terminé</label>
          <select id="s-o" value={overlap} onChange={(e) => setOverlap(e.target.value)}>
            <option value="skip">Sauter ce passage (recommandé)</option>
            <option value="allow">Lancer quand même, en parallèle</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="s-m">Si la plateforme était arrêtée à l'heure prévue</label>
          <select id="s-m" value={missed} onChange={(e) => setMissed(e.target.value)}>
            <option value="skip">Ne pas rattraper</option>
            <option value="run_once">Lancer une fois dès le redémarrage</option>
          </select>
        </div>
        {spec.freq !== "custom" && (
          <p className="hint">
            Expression générée : <code>{cron}</code>{" "}
            <button type="button" className="linklike" onClick={() => setSpec({ ...spec, freq: "custom", custom: cron })}>
              La modifier à la main
            </button>
          </p>
        )}
      </details>
      {error ? (
        <p role="alert" className="field-error">
          Erreur : {errorText(error)}
        </p>
      ) : null}
    </form>
  );
}

function defaultsForWorkflow(workflows: WorkflowSummary[], slug: string): Record<string, unknown> {
  const schema = workflows.find((w) => w.slug === slug)?.latest_version?.input_schema;
  return schema ? defaultsFor(schema) : {};
}
