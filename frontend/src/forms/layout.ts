import { canHide } from "./rules";
import { isBlock, type FieldType, type FormDefinition, type FormField, type Layout } from "./types";

/** Placement of fields on the 12-column grid of a section. A field covers `span` columns and `height` rows. The reading order of
 * a form is its layout order: row, then column. The server applies the same rules (`triggers/formengine.py`: `placed`,
 * `_check_layout`), so what the editor shows is what visibility rules and the submission see. */
export const COLS = 12;
export const MAX_HEIGHT = 8;
export const FULL: Pick<Layout, "col" | "span"> = { col: 1, span: COLS };
/** Types that are naturally taller than one row: a new field of these types starts with that height (a long text is worth two short ones). */
export const DEFAULT_HEIGHT: Partial<Record<FieldType, number>> = { textarea: 2, datagrid: 3 };

export const heightOf = (f: Pick<FormField, "layout">): number => f.layout?.height ?? 1;
const bottom = (l: Layout) => l.row + (l.height ?? 1) - 1;
const overlaps = (a: Layout, b: Layout) => a.row <= bottom(b) && b.row <= bottom(a) && a.col <= b.col + b.span - 1 && b.col <= a.col + a.span - 1;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Every field with a complete layout: a field without one takes a row of its own below the placed ones, in list order. A
 * naturally tall field with no explicit height (an older form) takes its usual height when the rows below it are free. */
export function normalize(fields: FormField[]): FormField[] {
  let last = fields.reduce((m, f) => (f.layout ? Math.max(m, bottom(f.layout)) : m), 0);
  const placed = fields.map((f) => (f.layout ? f : { ...f, layout: { row: ++last, ...FULL } }));
  return placed.map((f, i) => {
    const d = DEFAULT_HEIGHT[f.type];
    const l = f.layout as Layout;
    if (!d || l.height !== undefined) return f;
    const wanted = { ...l, height: d };
    return placed.some((o, k) => k !== i && overlaps(wanted, o.layout as Layout)) ? f : { ...f, layout: wanted };
  });
}

const compare = (a: { f: FormField; i: number }, b: { f: FormField; i: number }) => {
  const x = a.f.layout as Layout, y = b.f.layout as Layout;
  return x.row - y.row || x.col - y.col || a.i - b.i;
};

/** Fields in reading order (row, column), with their placement filled in. */
export function readingOrder(fields: FormField[]): FormField[] {
  return normalize(fields).map((f, i) => ({ f, i })).sort(compare).map((t) => t.f);
}

/** The group (a « group » block of the same list) a field sits in, if any: a group is never inside another one. */
export const groupKeys = (fields: FormField[]): Set<string> => new Set(fields.filter((f) => f.type === "group").map((f) => f.key));
export const groupOf = (f: FormField, keys: Set<string>): string | undefined => (f.type !== "group" && f.group !== undefined && keys.has(f.group) ? f.group : undefined);
/** What sits directly in the grid of the section (the groups, not their fields), and the fields of one group (the grid of its frame). */
export const topFields = (fields: FormField[]): FormField[] => { const k = groupKeys(fields); return fields.filter((f) => groupOf(f, k) === undefined); };
export const membersOf = (fields: FormField[], group: string): FormField[] => fields.filter((f) => f.type !== "group" && f.group === group);
/** Replaces one grid of a section, the section's own (`group` null) or the one of a group, and keeps the others as they are. */
export function withGrid(fields: FormField[], group: string | null, next: FormField[]): FormField[] {
  const k = groupKeys(fields);
  return [...fields.filter((f) => (groupOf(f, k) ?? null) !== group), ...next];
}
/** The fields of a section in reading order: each group is followed by its own fields (laid out in its frame the same way). */
export function sectionOrder(fields: FormField[]): FormField[] {
  return readingOrder(topFields(fields)).flatMap((f) => (f.type === "group" ? [f, ...readingOrder(membersOf(fields, f.key))] : [f]));
}

/** All the fields of a form in reading order: sections as listed, each one row by row, each group followed by its fields. */
export const orderedFields = (d: FormDefinition): FormField[] => d.sections.flatMap((s) => sectionOrder(s.fields));
export const dataFields = (d: FormDefinition): FormField[] => orderedFields(d).filter((f) => !isBlock(f.type));

/** Rows renumbered 1…n without holes: only the rows no field covers disappear, so a tall field keeps its rows together. */
function compact(fields: FormField[]): FormField[] {
  const covered = new Set<number>();
  for (const f of fields) { const l = f.layout as Layout; for (let r = l.row; r <= bottom(l); r++) covered.add(r); }
  const order = [...covered].sort((a, b) => a - b);
  return fields.map((f) => ({ ...f, layout: { ...(f.layout as Layout), row: order.indexOf((f.layout as Layout).row) + 1 } }));
}

/** The height is written when it is not the obvious one: above 1, or for a type that is tall by default (so that choosing 1 sticks). */
function finalize(fields: FormField[]): FormField[] {
  return fields.map((f) => {
    const { height, ...rest } = f.layout as Layout;
    const keep = (height ?? 1) > 1 || (DEFAULT_HEIGHT[f.type] !== undefined && height !== undefined);
    return { ...f, layout: keep ? { ...rest, height: height as number } : rest };
  });
}

export const rowCount = (fields: FormField[]): number => normalize(fields).reduce((m, f) => Math.max(m, bottom(f.layout as Layout)), 0);

/** Moves (or resizes) one field. The target is clamped to the grid. When it lands on another field, it takes a band of rows of its
 * own right there instead (the rows below shift down) and never cuts a tall field in two: nothing is ever overwritten or lost.
 * Making a field taller pushes down only what is under it. The result is in reading order. */
export function place(fields: FormField[], key: string, target: Layout): FormField[] {
  const all = normalize(fields);
  const mover = all.find((f) => f.key === key) as FormField;
  const old = mover.layout as Layout;
  const span = clamp(target.span, 1, COLS);
  const height = clamp(target.height ?? heightOf(mover), 1, MAX_HEIGHT);
  const mine: Layout = { row: Math.max(1, target.row), col: clamp(target.col, 1, COLS - span + 1), span, height };
  const others = all.filter((f) => f.key !== key);
  const clash = others.some((f) => overlaps(mine, f.layout as Layout));
  const straddles = (at: number) => others.some((f) => { const l = f.layout as Layout; return l.row < at && at <= bottom(l); });

  const grewOnly = mine.row === old.row && mine.col === old.col && mine.span === old.span && height > heightOf(mover);
  let from = mine.row, by = height; // rows from `from` down shift by `by`
  if (clash && grewOnly && !straddles(bottom(old) + 1)) { from = bottom(old) + 1; by = height - heightOf(mover); }
  else if (clash) { while (straddles(from)) from = Math.min(...others.filter((f) => (f.layout as Layout).row < from && from <= bottom(f.layout as Layout)).map((f) => bottom(f.layout as Layout) + 1)); }

  const moved = all.map((f) => {
    if (f.key === key) return { ...f, layout: { ...mine, row: clash && !grewOnly ? from : mine.row } };
    const l = f.layout as Layout;
    return clash && l.row >= from ? { ...f, layout: { ...l, row: l.row + by } } : f;
  });
  return finalize(readingOrder(compact(moved)));
}

/** A new field on a row of its own, at the bottom of the section (with the height its type usually needs). */
export function append(fields: FormField[], field: FormField): FormField[] {
  const h = DEFAULT_HEIGHT[field.type];
  return finalize([...readingOrder(fields), { ...field, layout: { row: rowCount(fields) + 1, ...FULL, ...(h ? { height: h } : {}) } }]);
}

const overlapsCols = (a: Layout, b: Layout) => a.col <= b.col + b.span - 1 && b.col <= a.col + a.span - 1;
const coversRow = (l: Layout, r: number) => l.row <= r && r <= bottom(l);

/**
 * Rows used by the fields that are shown, renumbered without holes (a hidden row leaves no empty space).
 *
 * A field that sits under the space a hidden field left moves up into it, column by column: with a tall field on the right, the fields
 * on the left still follow one another. Only space that was OCCUPIED in the design is given back: an empty row the designer left on
 * purpose stays, and nothing moves when nothing is hidden. The result is computed from the designed placement each time, so a field
 * that is shown again takes its own place back.
 *
 * `shown` are the fields to place (in reading order); `all` every field of the section, hidden ones included (default: `shown`).
 */
export function visibleRows(shown: FormField[], all: FormField[] = shown): Map<string, Layout> {
  const designed = all.map((f) => ({ key: f.key, l: f.layout as Layout }));
  const placed: Layout[] = [];
  const moved: { key: string; l: Layout }[] = [];
  for (const f of shown) {
    const l = f.layout as Layout;
    let up = 0;
    for (let r = l.row - 1; r >= 1; r--) {
      const wasTaken = designed.some((d) => d.key !== f.key && overlapsCols(d.l, l) && coversRow(d.l, r));
      const isTaken = placed.some((p) => overlapsCols(p, l) && coversRow(p, r));
      if (wasTaken && !isTaken) up++; else break;
    }
    const at = { ...l, row: l.row - up };
    placed.push(at);
    moved.push({ key: f.key, l: at });
  }
  const covered = new Set<number>();
  for (const { l } of moved) for (let r = l.row; r <= bottom(l); r++) covered.add(r);
  const order = [...covered].sort((a, b) => a - b);
  return new Map(moved.map(({ key, l }) => [key, { ...l, row: order.indexOf(l.row) + 1 }]));
}

/** A band of a section: the fields between two full-width fields (a title, a paragraph, a field across the whole grid). When the fields
 *  of the band sit in columns that do not share their rows (a short field on the left next to a stack of other fields on the right…),
 *  `stacks` holds each column group as its own stack: its fields keep their order, but a row that grows in one stack, or a field that
 *  appears there, no longer moves the fields of the other. */
export interface Band { fields: FormField[]; stacks: FormField[][] | null }

const sameShape = (a: FormField[], b: FormField[]): boolean => {
  const shape = (fs: FormField[]) => fs.map((f) => `${(f.layout as Layout).row}:${heightOf(f)}`).sort().join(",");
  return shape(a) === shape(b);
};

/** The section cut into bands (designed placement, hidden fields included, so that the cut never depends on what is shown). */
export function bands(all: FormField[]): Band[] {
  const cut: FormField[][] = [];
  let open = false; // the last band still takes fields (the previous field was not full width)
  for (const f of readingOrder(all)) {
    const { col, span } = f.layout as Layout;
    if (span >= COLS && col === 1) { cut.push([f]); open = false; continue; }
    if (!open) { cut.push([]); open = true; }
    (cut[cut.length - 1] as FormField[]).push(f);
  }
  return cut.map((fields) => ({ fields, stacks: columnStacks(fields) }));
}

/** Whether a field may leave the form (a rule shows or hides it, or a legacy visibility expression): the rows below it then change. */
const mayHide = (f: FormField): boolean => canHide(f) || Boolean(f.visible_if);

/** Column groups of a band (fields that share a column, directly or through others), or null when there is one group, when no field of
 *  the band can be hidden, or when every group has the same rows: a form that never changes keeps its grid as designed (side by side
 *  fields on the same rows stay aligned, a tall field covers the short ones next to it). */
function columnStacks(fields: FormField[]): FormField[][] | null {
  const groups: { lo: number; hi: number; fields: FormField[] }[] = [];
  for (const f of fields) {
    const { col, span } = f.layout as Layout;
    const touching = groups.filter((g) => col <= g.hi && g.lo <= col + span - 1);
    const merged = { lo: Math.min(col, ...touching.map((g) => g.lo)), hi: Math.max(col + span - 1, ...touching.map((g) => g.hi)), fields: [f, ...touching.flatMap((g) => g.fields)] };
    for (const g of touching) groups.splice(groups.indexOf(g), 1);
    groups.push(merged);
  }
  if (groups.length < 2 || !fields.some(mayHide)) return null;
  const first = (groups[0] as (typeof groups)[number]).fields;
  if (groups.every((g) => sameShape(g.fields, first))) return null;
  return groups.sort((a, b) => a.lo - b.lo).map((g) => readingOrder(g.fields));
}

/** The editor draws a group as a card with its own grid inside: a row of that grid and the card's header take this much room, in grid rows. */
const GROUP_ROW_PX = 80, GROUP_CHROME_PX = 56;
/** Every group is as tall as its fields need (and one spare row to drop into), so that what it holds is never cut: the cards below it are
 * pushed down when it grows, like for any field that becomes taller. */
export function fitGroups(fields: FormField[]): FormField[] {
  let top = topFields(fields);
  for (const g of top.filter((f) => f.type === "group")) {
    const need = clamp(Math.ceil(((rowCount(membersOf(fields, g.key)) + 1) * GROUP_ROW_PX + GROUP_CHROME_PX) / GROUP_ROW_PX), 1, MAX_HEIGHT);
    const at = normalize(top).find((f) => f.key === g.key);
    if (at && heightOf(at) !== need) top = place(top, g.key, { ...(at.layout as Layout), height: need });
  }
  return withGrid(fields, null, top);
}
