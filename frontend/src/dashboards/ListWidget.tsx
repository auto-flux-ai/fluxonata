import { cell, emptyHint, num, TONE_ICON } from "./format";
import type { ListDisplay, Tone, Widget } from "./types";
import { TONE_LABELS } from "./types";

/** Rows as a list: title, sub-title, value, a status badge (tone written, not only coloured) and a progress bar per row. */
export function ListWidget({ widget, data }: { widget: Widget; data: unknown }) {
  const d = widget.display as ListDisplay;
  const rows = ((data ?? {}) as { rows?: Record<string, unknown>[] }).rows;
  const list = (Array.isArray(rows) ? rows : []).slice(0, d.max_rows ?? 8);
  if (!d.title) return <p className="hint">Aucune ligne.</p>;
  if (!list.length) return <p className="hint">{emptyHint(widget, "Aucune ligne.")}</p>;
  const seen = new Map<string, number>();
  return (
    <ul className="dw-list" aria-label={`Liste : ${widget.title}`}>
      {list.map((r) => {
        const title = cell(r[d.title as string]);
        const n = (seen.get(title) ?? 0) + 1;
        seen.set(title, n);
        const badge = d.badge ? r[d.badge] : undefined;
        const tone: Tone | undefined = badge !== undefined && badge !== null ? d.badge_tones?.[String(badge)] : undefined;
        const raw = d.progress ? r[d.progress] : undefined;
        const progress = raw === null || raw === undefined || raw === "" ? Number.NaN : Number(raw); // « null » is no progress, not 0 %
        return (
          <li key={`${title}#${n}`}>
            <div className="dw-li-main">
              <span className="dw-li-title">{title}</span>
              {d.subtitle && <span className="dw-li-sub">{cell(r[d.subtitle])}</span>}
            </div>
            {d.value && <span className="dw-li-value">{cell(r[d.value])}</span>}
            {d.badge && badge !== undefined && badge !== null && badge !== "" && (
              <span className={`dw-badge${tone ? ` tone-${tone}` : ""}`}>
                {tone && <span aria-hidden="true">{TONE_ICON[tone]} </span>}
                {String(badge)}
                {tone && <span className="sr-only"> ({TONE_LABELS[tone]})</span>}
              </span>
            )}
            {num(progress) && (
              <progress className="dw-li-progress" max={100} value={Math.min(100, Math.max(0, progress))} aria-label={`${title} : ${Math.round(progress)} %`} />
            )}
          </li>
        );
      })}
    </ul>
  );
}
