import { detailsOf, type ControlItem, type ControlSpec } from "./controls";
import { isEmpty } from "./logic";
import { isBlock, type FormField } from "./types";

type Row = Record<string, unknown>;

/** What a slot that offers a value gives to the sub-fields plugged into it (`value_from`), and whether the form locked them. */
export type Given = Record<string, { value?: string; locked?: boolean }>;

const asRow = (v: unknown): Row => (v !== null && typeof v === "object" && !Array.isArray(v) ? (v as Row) : {});

/** The sub-fields of a control that take their value from a slot, wherever they are (shared ones and those an option opens). */
export const valueParts = (spec: ControlSpec | undefined): FormField[] =>
  [...(spec?.parts ?? []), ...(spec?.items ?? []).flatMap((o) => o.parts ?? [])].filter((p) => !isBlock(p.type) && typeof p.value_from === "string");

/** A value as the sub-field keeps it: a number for a number field (when the text is one), a text otherwise. */
const typed = (p: FormField, v: string): unknown => (p.type === "number" && v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : v);

/**
 * One line: the sub-fields plugged into a slot that offers a value take it. A locked one always has it (and none when the slot gives
 * nothing); another keeps what the person typed, and follows the slot only while it still holds what the slot gave it last time (`auto`).
 * Returns the same object when nothing changes, so that the caller can tell.
 */
export function fillRow(row: Row, parts: FormField[], given: Given, auto: Record<string, string | undefined>): Row {
  let next = row;
  for (const p of parts) {
    const slot = p.value_from;
    const g = slot ? given[slot] : undefined;
    if (!slot || !g) continue;
    const have = next[p.key];
    const want = g.value === undefined ? undefined : typed(p, g.value);
    const follows = g.locked || isEmpty(have) || String(have) === auto[slot];
    if (want === undefined) {
      if (g.locked && !isEmpty(have)) next = Object.fromEntries(Object.entries(next).filter(([k]) => k !== p.key));
    } else if (follows && have !== want) next = { ...next, [p.key]: want };
  }
  return next;
}

/** The whole value of a control, every line and every opened option filled. The same value comes back when nothing changes. */
export function fillValue(spec: ControlSpec, items: ControlItem[], value: unknown, given: Given, auto: Record<string, string | undefined>, floor = 0): unknown {
  const parts = (item?: ControlItem) => valueParts({ ...spec, parts: detailsOf(spec, item), items: [] });
  if (spec.mode === "group") {
    const row = asRow(value);
    const next = fillRow(row, parts(), given, auto);
    return next === row ? value : next;
  }
  if (spec.mode === "repeat") {
    // les lignes minimales sont affichées avant d'être stockées : elles reçoivent aussi les valeurs (sinon rien ne les remplit avant une saisie)
    const have = Array.isArray(value) ? value : [];
    const lines = have.length < floor ? [...have, ...Array.from({ length: floor - have.length }, () => ({}))] : have;
    if (!Array.isArray(value) && lines.length === 0) return value;
    const rows = lines.map((r) => fillRow(asRow(r), parts(), given, auto));
    return rows.every((r, i) => r === lines[i] || r === asRow(lines[i])) ? value : rows;
  }
  if (spec.mode === "choice") {
    if (value === null || typeof value !== "object") return value;
    const row = asRow(value);
    const next = fillRow(row, parts(items.find((o) => o.value === row.value)), given, auto);
    return next === row ? value : next;
  }
  if (!Array.isArray(value)) return value;
  const filled = value.map((raw) => {
    if (raw === null || typeof raw !== "object") return raw;
    const row = asRow(raw);
    const next = fillRow(row, parts(items.find((o) => o.value === row.value)), given, auto);
    return next === row ? raw : next;
  });
  return filled.every((r, i) => r === value[i]) ? value : filled;
}
