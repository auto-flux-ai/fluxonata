/** Linear scale and « nice » ticks: pure functions, no drawing. */
export interface Scale {
  min: number;
  max: number;
  ticks: number[];
  at: (v: number) => number;
}

function step(span: number, count: number): number {
  const raw = span / Math.max(1, count);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const f = raw / mag;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * mag;
}

/** Ticks covering [lo, hi] (the zero line included when `zero`), mapped onto [from, to] pixels. */
export function linear(lo: number, hi: number, from: number, to: number, opts: { zero?: boolean; count?: number } = {}): Scale {
  let a = opts.zero ? Math.min(0, lo) : lo;
  let b = opts.zero ? Math.max(0, hi) : hi;
  if (a === b) {
    a -= 1;
    b += 1;
  }
  const s = step(b - a, opts.count ?? 5);
  const min = Math.floor(a / s) * s;
  const max = Math.ceil(b / s) * s;
  const ticks: number[] = [];
  for (let v = min, i = 0; v <= max + s / 2 && i < 100; v += s, i++) ticks.push(Math.round(v / s) * s);
  return { min, max, ticks, at: (v) => from + ((v - min) / (max - min)) * (to - from) };
}
