import { TONE_ICON } from "./format";
import type { StatusDisplay, Tone, Widget } from "./types";
import { TONE_LABELS } from "./types";

/** The words an API commonly uses for a state, when the widget does not map them itself. */
const KNOWN: Record<Tone, string[]> = {
  ok: ["ok", "up", "success", "succeeded", "healthy", "online", "available", "true", "passing", "200"],
  warn: ["warn", "warning", "degraded", "slow", "attention", "pending", "unstable", "maintenance"],
  bad: ["bad", "down", "error", "failed", "failure", "critical", "offline", "unavailable", "false", "500"],
};

/** The tone of a state: the widget's own mapping first (case does not matter), then the usual words; none otherwise (a neutral tile). */
export function toneOfState(state: unknown, tones: Record<string, Tone> | undefined): Tone | null {
  const text = String(state ?? "")
    .trim()
    .toLowerCase();
  for (const [k, v] of Object.entries(tones ?? {})) if (k.trim().toLowerCase() === text) return v;
  for (const tone of ["ok", "warn", "bad"] as const) if (KNOWN[tone].includes(text)) return tone;
  return null;
}

/** One tile per row (name + state, the state written and iconified, never by colour alone), with a count per tone above. */
export function StatusGrid({ widget, data }: { widget: Widget; data: unknown }) {
  const d = widget.display as StatusDisplay;
  const rows = ((data ?? {}) as { rows?: Record<string, unknown>[] }).rows;
  const list = (Array.isArray(rows) ? rows : []).slice(0, d.max_rows ?? 40);
  if (!d.label || !d.status) return <p className="hint">Indiquez les colonnes du nom et de l'état.</p>;
  if (list.length === 0) return <p className="hint">Aucune case à afficher.</p>;
  const tiles = list.map((r, i) => ({ r, i, tone: toneOfState(r[d.status as string], d.tones) }));
  const count = (t: Tone | null) => tiles.filter((x) => x.tone === t).length;
  const parts = (["bad", "warn", "ok"] as const).filter((t) => count(t) > 0).map((t) => `${count(t)} ${TONE_LABELS[t].toLowerCase()}`);
  const unknown = count(null);
  if (unknown > 0) parts.push(`${unknown} sans état connu`);
  return (
    <div className="ds">
      <p className="ds-sum">{parts.join(" · ")}</p>
      <ul className="ds-grid" aria-label={`Mosaïque : ${widget.title}`}>
        {tiles.map(({ r, i, tone }) => {
          const detail = d.detail ? r[d.detail] : undefined;
          return (
            <li key={i} className={`ds-tile tone-${tone ?? "none"}`} title={detail === undefined || detail === null ? undefined : String(detail)}>
              <span className="ds-name">{String(r[d.label as string] ?? "—")}</span>
              <span className="ds-state">
                {tone && <span aria-hidden="true">{TONE_ICON[tone]} </span>}
                {String(r[d.status as string] ?? "—")}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
