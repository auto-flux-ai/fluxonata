/** Free placement on a 12-column grid (same rules as the server's `schema.arrange`): pure functions, no DOM. */
export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}
export const COLS = 12;
export const MAX_ROW = 99;
export const MAX_H = 12;
/** Row height and gap in pixels (css `.dash-grid`). */
export const ROW = 64;
export const GAP = 16;

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));
export const overlaps = (a: Rect, b: Rect) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** A rectangle forced into the grid. */
export function inGrid(r: Rect): Rect {
  const w = clamp(Math.round(r.w), 1, COLS);
  const h = clamp(Math.round(r.h), 1, MAX_H);
  return { x: clamp(Math.round(r.x), 0, COLS - w), y: clamp(Math.round(r.y), 0, MAX_ROW), w, h };
}

/** Pushes down whatever collides with `layouts[moved]`, then what that collides with in turn (the moved one never moves). */
function settle(layouts: Rect[], moved: number): Rect[] {
  const next = layouts.map((r) => ({ ...r }));
  const queue = [moved];
  let guard = 0;
  while (queue.length && guard++ < 5000) {
    const i = queue.shift() as number;
    const a = next[i] as Rect;
    next.forEach((b, j) => {
      if (j === i || !overlaps(a, b)) return;
      b.y = a.y + a.h;
      queue.push(j);
    });
  }
  return next;
}

/** Moves widget `i` to (x, y); colliding widgets are pushed down. */
export function moveTo(layouts: Rect[], i: number, x: number, y: number): Rect[] {
  const cur = layouts[i] as Rect;
  const next = layouts.map((r) => ({ ...r }));
  next[i] = inGrid({ ...cur, x, y });
  return settle(next, i);
}

/** Resizes widget `i` (width/height in cells); colliding widgets are pushed down. */
export function resizeTo(layouts: Rect[], i: number, w: number, h: number): Rect[] {
  const cur = layouts[i] as Rect;
  const next = layouts.map((r) => ({ ...r }));
  next[i] = inGrid({ ...cur, w, h });
  return settle(next, i);
}

/** First free place for a `w` x `h` widget, row by row. */
export function firstFree(layouts: Rect[], w: number, h: number): Rect {
  for (let y = 0; y <= MAX_ROW; y++)
    for (let x = 0; x + w <= COLS; x++) {
      const r = { x, y, w, h };
      if (!layouts.some((o) => overlaps(r, o))) return r;
    }
  return { x: 0, y: MAX_ROW, w, h };
}

/** Removes the empty rows above each widget (a tidy-up on request, never automatic: the user places where they want). */
export function compact(layouts: Rect[]): Rect[] {
  const order = layouts.map((_, i) => i).sort((a, b) => (layouts[a] as Rect).y - (layouts[b] as Rect).y || (layouts[a] as Rect).x - (layouts[b] as Rect).x);
  const next = layouts.map((r) => ({ ...r }));
  const done: Rect[] = [];
  for (const i of order) {
    const r = next[i] as Rect;
    while (r.y > 0 && !done.some((o) => overlaps({ ...r, y: r.y - 1 }, o))) r.y -= 1;
    done.push(r);
  }
  return next;
}

/** Reading order (top to bottom, then left to right): the DOM order, so that a phone's single column and screen readers follow the page. */
export const readingOrder = (layouts: Rect[]): number[] =>
  layouts.map((_, i) => i).sort((a, b) => (layouts[a] as Rect).y - (layouts[b] as Rect).y || (layouts[a] as Rect).x - (layouts[b] as Rect).x || a - b);

/** Number of rows the grid needs. */
export const rowsOf = (layouts: Rect[]) => layouts.reduce((m, r) => Math.max(m, r.y + r.h), 0);
