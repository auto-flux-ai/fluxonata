// biome-ignore-all lint/suspicious/noArrayIndexKey: les marques d'un graphique (barres, points, parts, axes) sont des données positionnelles sans identifiant propre, dont l'ordre est stable pour un rendu donné — acceptée le 2026-12-13
import { useId } from "react";
import type { CSSProperties, ReactNode } from "react";
import { buildModel, CHART_KINDS, fmt } from "./model";
import type { ChartConfig, ChartModel } from "./model";
import { linear } from "./scale";
import "./charts.css";

const W = 640,
  H = 320,
  L = 56,
  R = 16,
  T = 26,
  B = 44;
const colorOf = (i: number): CSSProperties => ({ "--c": `var(--ch-${i % 8})` }) as CSSProperties;
const withUnit = (n: number, unit: string) => (unit ? `${fmt(n)} ${unit}` : fmt(n));
const range = (vals: (number | null)[][]): [number, number] => {
  const flat = vals.flat().filter((v): v is number => v !== null);
  return flat.length ? [Math.min(...flat), Math.max(...flat)] : [0, 1];
};

function Axes({ yTicks, yAt, unit }: { yTicks: number[]; yAt: (v: number) => number; unit: string }) {
  return (
    <g className="ch-axes">
      {yTicks.map((t) => (
        <g key={t}>
          <line x1={L} x2={W - R} y1={yAt(t)} y2={yAt(t)} className={t === 0 ? "ch-zero" : "ch-grid"} />
          <text x={L - 8} y={yAt(t)} dy="0.32em" textAnchor="end">
            {fmt(t)}
          </text>
        </g>
      ))}
      {unit && (
        <text x={L} y={T - 8} textAnchor="start" className="ch-unit">
          {unit}
        </text>
      )}
    </g>
  );
}

/** Category labels under the axis: one out of `every`, so they never overlap. */
function XLabels({ labels, at }: { labels: string[]; at: (i: number) => number }) {
  const every = Math.max(1, Math.ceil(labels.length / 12));
  return (
    <g className="ch-axes">
      {labels.map(
        (l, i) =>
          i % every === 0 && (
            <text key={i} x={at(i)} y={H - B + 18} textAnchor="middle">
              {l.length > 14 ? `${l.slice(0, 13)}…` : l}
            </text>
          ),
      )}
    </g>
  );
}

function Bars({ m }: { m: ChartModel }) {
  const n = m.labels.length;
  const totals = m.stacked ? m.labels.map((_, i) => m.series.reduce((s, x) => s + Math.max(0, x.values[i] ?? 0), 0)) : [];
  const [lo, hi] = m.stacked ? [0, Math.max(...totals, 0)] : range(m.series.map((s) => s.values));
  const y = linear(lo, hi, H - B, T, { zero: true });
  const band = (W - L - R) / n;
  const slot = m.stacked ? band * 0.7 : (band * 0.8) / m.series.length;
  return (
    <>
      <Axes yTicks={y.ticks} yAt={y.at} unit={m.unit} />
      {m.labels.map((label, i) => {
        let acc = 0;
        return m.series.map((s, k) => {
          const v = s.values[i];
          if (v === null || v === undefined) return null;
          const from = m.stacked ? acc : 0;
          if (m.stacked) acc += Math.max(0, v);
          const top = y.at(m.stacked ? acc : Math.max(0, v)),
            bottom = y.at(m.stacked ? from : Math.min(0, v));
          const x = L + band * i + (band - (m.stacked ? slot : slot * m.series.length)) / 2 + (m.stacked ? 0 : slot * k);
          return (
            <rect
              key={`${i}-${k}`}
              x={x}
              y={Math.min(top, bottom)}
              width={Math.max(1, slot - 1)}
              height={Math.abs(bottom - top)}
              style={colorOf(k)}
              className="ch-mark"
            >
              <title>{`${label} · ${s.name} : ${withUnit(v, m.unit)}`}</title>
            </rect>
          );
        });
      })}
      <XLabels labels={m.labels} at={(i) => L + band * i + band / 2} />
    </>
  );
}

function Lines({ m }: { m: ChartModel }) {
  const n = m.labels.length;
  const [lo, hi] = range(m.series.map((s) => s.values));
  const y = linear(lo, hi, H - B, T, { zero: lo >= 0 });
  const at = (i: number) => (n === 1 ? (L + W - R) / 2 : L + ((W - L - R) * i) / (n - 1));
  return (
    <>
      <Axes yTicks={y.ticks} yAt={y.at} unit={m.unit} />
      {m.series.map((s, k) => {
        const pts = s.values.map((v, i) => (v === null ? null : ([at(i), y.at(v)] as const)));
        const path = pts.map((p, i) => (p ? `${i > 0 && pts[i - 1] ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}` : "")).join("");
        return (
          <g key={s.name} style={colorOf(k)}>
            <path d={path} className="ch-line" />
            {pts.map(
              (p, i) =>
                p && (
                  <circle key={i} cx={p[0]} cy={p[1]} r={3.5} className="ch-mark">
                    <title>{`${m.labels[i]} · ${s.name} : ${withUnit(s.values[i] as number, m.unit)}`}</title>
                  </circle>
                ),
            )}
          </g>
        );
      })}
      <XLabels labels={m.labels} at={at} />
    </>
  );
}

function Scatter({ m }: { m: ChartModel }) {
  const pts = m.points[0] ?? [];
  const xs = linear(Math.min(...pts.map((p) => p.x)), Math.max(...pts.map((p) => p.x)), L + 8, W - R - 8);
  const ys = linear(Math.min(...pts.map((p) => p.y)), Math.max(...pts.map((p) => p.y)), H - B, T);
  return (
    <>
      <Axes yTicks={ys.ticks} yAt={ys.at} unit={m.unit} />
      <g className="ch-axes">
        {xs.ticks.map((t) => (
          <text key={t} x={xs.at(t)} y={H - B + 18} textAnchor="middle">
            {fmt(t)}
          </text>
        ))}
      </g>
      <g style={colorOf(0)}>
        {pts.map((p, i) => (
          <circle key={i} cx={xs.at(p.x)} cy={ys.at(p.y)} r={4} className="ch-mark ch-dot">
            <title>{`${fmt(p.x)} ; ${withUnit(p.y, m.unit)}`}</title>
          </circle>
        ))}
      </g>
    </>
  );
}

const polar = (cx: number, cy: number, r: number, a: number): [number, number] => [cx + r * Math.sin(a), cy - r * Math.cos(a)];

function Pie({ m }: { m: ChartModel }) {
  const values = (m.series[0]?.values ?? []).map((v) => (v !== null && v > 0 ? v : 0));
  const total = values.reduce((a, b) => a + b, 0);
  const cx = W / 2,
    cy = H / 2,
    r = Math.min(W, H) / 2 - 16,
    inner = m.donut ? r * 0.55 : 0;
  let from = 0;
  return (
    <>
      {values.map((v, i) => {
        if (v === 0) return null;
        const a0 = from,
          a1 = from + (v / total) * Math.PI * 2;
        from = a1;
        const full = v === total;
        const [x0, y0] = polar(cx, cy, r, a0),
          [x1, y1] = polar(cx, cy, r, full ? a0 + Math.PI : a1);
        const [i0, j0] = polar(cx, cy, inner, a1),
          [i1, j1] = polar(cx, cy, inner, a0);
        const big = a1 - a0 > Math.PI ? 1 : 0;
        const d = full
          ? `M${cx} ${cy - r}A${r} ${r} 0 1 1 ${cx} ${cy + r}A${r} ${r} 0 1 1 ${cx} ${cy - r}${inner ? `M${cx} ${cy - inner}A${inner} ${inner} 0 1 0 ${cx} ${cy + inner}A${inner} ${inner} 0 1 0 ${cx} ${cy - inner}` : ""}Z`
          : `M${x0} ${y0}A${r} ${r} 0 ${big} 1 ${x1} ${y1}${inner ? `L${i0} ${j0}A${inner} ${inner} 0 ${big} 0 ${i1} ${j1}` : `L${cx} ${cy}`}Z`;
        return (
          <path key={i} d={d} fillRule="evenodd" style={colorOf(i)} className="ch-mark ch-slice">
            <title>{`${m.labels[i]} : ${withUnit(v, m.unit)} (${fmt(Math.round((v / total) * 1000) / 10)} %)`}</title>
          </path>
        );
      })}
    </>
  );
}

function Radar({ m }: { m: ChartModel }) {
  const n = m.labels.length;
  const [, hi] = range(m.series.map((s) => s.values));
  const scale = linear(0, hi, 0, 1, { zero: true, count: 4 });
  const cx = W / 2,
    cy = H / 2 + 6,
    r = H / 2 - 34;
  const angle = (i: number) => (Math.PI * 2 * i) / n;
  const ring = (t: number) =>
    m.labels
      .map((_, i) =>
        polar(cx, cy, r * scale.at(t), angle(i))
          .map((c) => c.toFixed(1))
          .join(","),
      )
      .join(" ");
  return (
    <>
      <g className="ch-axes">
        {scale.ticks
          .filter((t) => t > 0)
          .map((t) => (
            <polygon key={t} points={ring(t)} className="ch-grid" fill="none" />
          ))}
        {m.labels.map((l, i) => {
          const [x, y] = polar(cx, cy, r + 14, angle(i)),
            [ax, ay] = polar(cx, cy, r, angle(i));
          return (
            <g key={i}>
              <line x1={cx} y1={cy} x2={ax} y2={ay} className="ch-grid" />
              <text x={x} y={y} dy="0.32em" textAnchor={Math.abs(x - cx) < 6 ? "middle" : x > cx ? "start" : "end"}>
                {l.length > 14 ? `${l.slice(0, 13)}…` : l}
              </text>
            </g>
          );
        })}
      </g>
      {m.series.map((s, k) => (
        <polygon
          key={s.name}
          style={colorOf(k)}
          className="ch-area"
          points={s.values
            .map((v, i) =>
              polar(cx, cy, r * scale.at(v ?? 0), angle(i))
                .map((c) => c.toFixed(1))
                .join(","),
            )
            .join(" ")}
        >
          <title>{`${s.name} : ${s.values.map((v, i) => `${m.labels[i]} ${v === null ? "—" : withUnit(v, m.unit)}`).join(" ; ")}`}</title>
        </polygon>
      ))}
    </>
  );
}

const DRAW: Record<ChartModel["kind"], (p: { m: ChartModel }) => ReactNode> = { bar: Bars, line: Lines, scatter: Scatter, pie: Pie, radar: Radar };

function Legend({ m }: { m: ChartModel }) {
  const entries = m.kind === "pie" ? m.labels.map((l, i) => ({ name: l, i })) : m.kind === "scatter" ? [] : m.series.map((s, i) => ({ name: s.name, i }));
  if (entries.length === 0 || (entries.length === 1 && m.kind !== "pie")) return null;
  return (
    <ul className="ch-legend">
      {entries.slice(0, 40).map((e) => (
        <li key={e.i} style={colorOf(e.i)}>
          <span className="ch-key" aria-hidden="true" />
          {e.name}
        </li>
      ))}
    </ul>
  );
}

/** The same numbers as a table: for the people who read the page with a screen reader, and anyone who wants the exact values. */
function DataTable({ m }: { m: ChartModel }) {
  const rows =
    m.kind === "scatter"
      ? (m.points[0] ?? []).map((p, i) => [String(i + 1), fmt(p.x), fmt(p.y)])
      : m.labels.map((l, i) => [l, ...m.series.map((s) => (s.values[i] === null || s.values[i] === undefined ? "—" : fmt(s.values[i] as number)))]);
  const head = m.kind === "scatter" ? ["Point", "x", m.series[0]?.name ?? "y"] : ["Catégorie", ...m.series.map((s) => s.name)];
  return (
    <details className="ch-data">
      <summary>Voir les données</summary>
      <div className="ch-scroll">
        <table>
          <thead>
            <tr>
              {head.map((h, i) => (
                <th key={i} scope="col">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 200).map((r, i) => (
              <tr key={i}>
                {r.map((c, j) =>
                  j === 0 ? (
                    <th key={j} scope="row">
                      {c}
                    </th>
                  ) : (
                    <td key={j}>{c}</td>
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function summary(m: ChartModel, kind: string): string {
  const count =
    m.kind === "scatter" ? `${m.points[0]?.length ?? 0} points` : `${m.labels.length} catégories, ${m.series.length} série${m.series.length > 1 ? "s" : ""}`;
  return `${kind} : ${count}.`;
}

interface Props {
  config: ChartConfig /** what the workflow computed (rows); the form's own rows are used when absent */;
  data?: unknown;
  title?: string;
  description?: string;
  /** the title is already shown around the chart (a dashboard widget): it still names the figure for screen readers */
  quiet?: boolean;
}

/** A chart block of a form: drawn as plain SVG from bounded numbers, with a legend and the same figures as a table. No script, no markup from the data. */
export function Chart({ config, data, title, description, quiet }: Props) {
  const id = useId();
  const built = buildModel(config, data);
  if (!built.ok)
    return (
      <p className="hint ch-empty" role="status">
        {title ? `${title} : ` : ""}
        {built.reason}
      </p>
    );
  const m = built.model;
  const Draw = DRAW[m.kind];
  const kind = CHART_KINDS.find((k) => k.kind === m.kind)?.label ?? "Graphique";
  return (
    <figure className="ch" aria-labelledby={title ? `${id}-t` : undefined}>
      {title && (
        <figcaption id={`${id}-t`} className={quiet ? "sr-only" : "ch-title"}>
          {title}
        </figcaption>
      )}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-labelledby={`${id}-d`} className={`ch-svg ch-${m.kind}`} preserveAspectRatio="xMidYMid meet">
        <title id={`${id}-d`}>{`${summary(m, kind)}${description ? ` ${description}` : ""}`}</title>
        <Draw m={m} />
      </svg>
      <Legend m={m} />
      {m.truncated && (
        <p className="hint">Seules les {m.labels.length || m.points[0]?.length || 0} premières lignes ou les 8 premières séries sont affichées.</p>
      )}
      <DataTable m={m} />
    </figure>
  );
}
