import { MAX_ROWS } from "./model";

/** Parses the rows typed as JSON: a list of flat objects, or the reason it is not one. */
export function parseRows(text: string): { rows: Record<string, unknown>[] } | { error: string } {
  if (!text.trim()) return { rows: [] };
  let v: unknown;
  try {
    v = JSON.parse(text);
  } catch {
    return { error: "Ce n'est pas du JSON valide." };
  }
  if (!Array.isArray(v) || v.length > MAX_ROWS) return { error: `Une liste de ${MAX_ROWS} lignes au plus est attendue.` };
  const flat = (r: unknown) =>
    typeof r === "object" && r !== null && !Array.isArray(r) && Object.values(r).every((x) => x === null || ["string", "number", "boolean"].includes(typeof x));
  return v.every(flat)
    ? { rows: v as Record<string, unknown>[] }
    : { error: "Chaque ligne est un objet dont les valeurs sont du texte, un nombre ou un booléen." };
}
