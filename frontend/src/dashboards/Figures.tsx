import { cell, formatNumber, formatValue, num, TONE_ICON } from "./format";
import type { FigureData, GaugeDisplay, KpiDisplay, Tone, Widget } from "./types";
import { TONE_LABELS } from "./types";

const historyOf = (d: FigureData): number[] => (Array.isArray(d.history) ? d.history.filter(num) : []);

/** The change between the last two readings, with the words a screen reader needs (the arrow alone says nothing). */
export function Delta({ history, good, unit, decimals }: { history: number[]; good: "up" | "down"; unit?: string; decimals?: number }) {
  if (history.length < 2) return null;
  const prev = history[history.length - 2] as number;
  const cur = history[history.length - 1] as number;
  const diff = cur - prev;
  const flat = diff === 0;
  const better = diff > 0 === (good === "up");
  const pct = prev !== 0 ? (diff / Math.abs(prev)) * 100 : null;
  const sign = diff > 0 ? "+" : diff < 0 ? "−" : "";
  const text = pct !== null ? `${sign}${formatNumber(Math.abs(pct), 1)} %` : `${sign}${formatValue(Math.abs(diff), { decimals, unit })}`;
  const cls = flat ? "flat" : better ? "good" : "worse";
  const words = flat ? "stable" : `${diff > 0 ? "en hausse" : "en baisse"}, ${better ? "favorable" : "défavorable"}`;
  return (
    <p className={`dw-delta ${cls}`} data-testid="kpi-delta">
      <span aria-hidden="true">{flat ? "▬" : diff > 0 ? "▲" : "▼"}</span> {text}
      <span className="sr-only"> depuis la lecture précédente : {words}</span>
    </p>
  );
}

/** The last readings as a small curve (decoration: the figures are in the text next to it). */
export function Sparkline({ history }: { history: number[] }) {
  if (history.length < 2) return null;
  const lo = Math.min(...history);
  const hi = Math.max(...history);
  const span = hi - lo || 1;
  const pts = history.map((v, i) => `${((i / (history.length - 1)) * 100).toFixed(1)},${(26 - ((v - lo) / span) * 24).toFixed(1)}`).join(" ");
  return (
    <svg
      className="dw-spark"
      viewBox="0 0 100 28"
      preserveAspectRatio="none"
      role="img"
      aria-label={`Les ${history.length} dernières lectures, de ${formatNumber(history[0] as number, 1)} à ${formatNumber(history[history.length - 1] as number, 1)}`}
    >
      <polyline points={pts} fill="none" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

function ToneLine({ tone }: { tone?: Tone | null }) {
  if (!tone) return null;
  return (
    <p className="dw-tone">
      <span aria-hidden="true">{TONE_ICON[tone]}</span> {TONE_LABELS[tone]}
    </p>
  );
}

export function Kpi({ widget, data }: { widget: Widget; data: unknown }) {
  const d = widget.display as KpiDisplay;
  const f = (data ?? {}) as FigureData;
  const history = historyOf(f);
  return (
    <div className={`dw-kpi${f.tone ? ` tone-${f.tone}` : ""}`}>
      <p className="dw-kpi-value" data-testid="kpi-value">
        {formatValue(f.value, d)}
      </p>
      {d.label && <p className="dw-kpi-label">{d.label}</p>}
      {d.trend && <Delta history={history} good={d.good ?? "up"} unit={d.unit} decimals={d.decimals} />}
      <ToneLine tone={f.tone} />
      {d.sparkline && <Sparkline history={history} />}
    </div>
  );
}

const RADIUS = 42;
const CIRC = 2 * Math.PI * RADIUS;

/** A value against its maximum, as a ring or a bar: role « meter », the tone written as well as coloured. */
export function Gauge({ widget, data }: { widget: Widget; data: unknown }) {
  const d = widget.display as GaugeDisplay;
  const f = (data ?? {}) as FigureData;
  const max = d.max && d.max > 0 ? d.max : 100;
  const known = num(f.value);
  const ratio = known ? Math.min(1, Math.max(0, (f.value as number) / max)) : 0;
  const percent = Math.round(ratio * 100);
  const name = d.label || widget.title;
  const meter = known ? { role: "meter", "aria-valuenow": f.value as number, "aria-valuemin": 0, "aria-valuemax": max, "aria-label": name } : {};
  const history = historyOf(f);
  return (
    <div className={`dw-gauge dw-gauge-${d.style === "bar" ? "bar" : "ring"}${f.tone ? ` tone-${f.tone}` : ""}`}>
      {d.style === "bar" ? (
        <div className="dw-bar-wrap" {...meter}>
          <p className="dw-kpi-value" data-testid="gauge-value">
            {formatValue(f.value, d)}
            {known && <span className="dw-of"> sur {cell(max)}</span>}
          </p>
          <div className="dw-bar" aria-hidden="true">
            <div className="dw-bar-fill" style={{ width: `${percent}%` }} />
          </div>
        </div>
      ) : (
        <div className="dw-ring-wrap" {...meter}>
          <svg viewBox="0 0 100 100" className="dw-ring" aria-hidden="true">
            <circle cx="50" cy="50" r={RADIUS} className="dw-ring-track" fill="none" strokeWidth="10" />
            <circle
              cx="50"
              cy="50"
              r={RADIUS}
              className="dw-ring-fill"
              fill="none"
              strokeWidth="10"
              strokeLinecap="round"
              strokeDasharray={`${(ratio * CIRC).toFixed(2)} ${CIRC.toFixed(2)}`}
              transform="rotate(-90 50 50)"
            />
          </svg>
          <p className="dw-ring-text" data-testid="gauge-value">
            {formatValue(f.value, d)}
          </p>
        </div>
      )}
      {known && (
        <p className="dw-kpi-label" data-testid="gauge-percent">
          {percent} % de {cell(max)}
        </p>
      )}
      {d.label && <p className="dw-kpi-label">{d.label}</p>}
      {d.trend && <Delta history={history} good={d.good ?? "up"} unit={d.unit} decimals={d.decimals} />}
      <ToneLine tone={f.tone} />
      {d.sparkline && <Sparkline history={history} />}
    </div>
  );
}
