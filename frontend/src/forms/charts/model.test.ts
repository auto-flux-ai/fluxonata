import { describe, expect, it } from "vitest";
import { buildModel, MAX_ROWS, MAX_SERIES, num } from "./model";
import { linear } from "./scale";

const rows = [
  { mois: "Jan", ventes: 3, couts: "2,5" },
  { mois: "Fév", ventes: 5, couts: 4 },
];

describe("chart model", () => {
  it("reads numbers from numbers and plain numeric text only", () => {
    expect([num(3), num("2,5"), num(" -1.5e3 "), num("12px"), num(NaN), num(Infinity), num(null), num({}), num(true)]).toEqual([
      3,
      2.5,
      -1500,
      null,
      null,
      null,
      null,
      null,
      null,
    ]);
  });
  it("draws the columns asked for, one series each, and names the categories", () => {
    const r = buildModel({ kind: "bar", x: "mois", y: ["ventes", "couts"] }, rows);
    expect(r.ok && r.model.labels).toEqual(["Jan", "Fév"]);
    expect(r.ok && r.model.series).toEqual([
      { name: "ventes", values: [3, 5] },
      { name: "couts", values: [2.5, 4] },
    ]);
  });
  it("finds the columns itself when none is given", () => {
    const r = buildModel({ kind: "line" }, rows);
    expect(r.ok && r.model.series.map((s) => s.name)).toEqual(["ventes", "couts"]);
  });
  it("uses the rows computed by the workflow instead of the ones written in the form", () => {
    const r = buildModel({ kind: "bar", rows: [{ a: "x", b: 1 }] }, [{ a: "y", b: 9 }]);
    expect(r.ok && r.model.labels).toEqual(["y"]);
    expect(buildModel({ kind: "bar", rows: [{ a: "x", b: 1 }] }, undefined).ok).toBe(true);
  });
  it("keeps points with two valid numbers for a scatter plot and says why when there is none", () => {
    const r = buildModel({ kind: "scatter", x: "a", y: ["b"] }, [
      { a: 1, b: 2 },
      { a: "x", b: 3 },
      { a: 4, b: null },
    ]);
    expect(r.ok && r.model.points[0]).toEqual([{ x: 1, y: 2 }]);
    expect(buildModel({ kind: "scatter", x: "a", y: ["b"] }, [{ a: "x", b: "y" }])).toEqual({ ok: false, reason: "Aucun point avec deux nombres valides." });
  });
  it("draws one series for a pie and refuses a pie without any positive value", () => {
    const r = buildModel({ kind: "pie", x: "a", y: ["b", "c"] }, [{ a: "x", b: 1, c: 2 }]);
    expect(r.ok && r.model.series).toHaveLength(1);
    expect(
      buildModel({ kind: "pie", x: "a", y: ["b"] }, [
        { a: "x", b: -1 },
        { a: "y", b: 0 },
      ]).ok,
    ).toBe(false);
  });
  it("explains an empty or malformed source instead of drawing nothing", () => {
    expect(buildModel({ kind: "bar" }, []).ok).toBe(false);
    expect(buildModel({ kind: "bar" }, undefined).ok).toBe(false);
    expect(buildModel({ kind: "bar" }, [1, "a", null])).toEqual({ ok: false, reason: "Les données ne sont pas une liste de lignes (objets)." });
    expect(buildModel({ kind: "bar", x: "a", y: ["zz"] }, [{ a: "x", b: 1 }]).ok).toBe(true); // une colonne absente : série vide, pas d'erreur
    expect(buildModel({ kind: "bar" }, [{ a: "x" }])).toEqual({ ok: false, reason: "Aucune colonne de nombres à tracer." });
  });
  it("never draws more than its limits, and says it cut", () => {
    const many = Array.from({ length: MAX_ROWS + 50 }, (_, i) => ({ a: String(i), b: i }));
    const r = buildModel({ kind: "bar", x: "a", y: ["b"] }, many);
    expect(r.ok && r.model.labels).toHaveLength(MAX_ROWS);
    expect(r.ok && r.model.truncated).toBe(true);
    const wide = [Object.fromEntries(Array.from({ length: 20 }, (_, i) => [`s${i}`, i]))];
    const w = buildModel({ kind: "line", x: "none", y: Object.keys(wide[0] as object) }, wide);
    expect(w.ok && w.model.series).toHaveLength(MAX_SERIES);
    expect(w.ok && w.model.truncated).toBe(true);
  });
  it("cuts long labels and never keeps anything but text for them", () => {
    const r = buildModel({ kind: "bar", x: "a", y: ["b"] }, [
      { a: "x".repeat(500), b: 1 },
      { a: { deep: 1 }, b: 2 },
    ]);
    expect(r.ok && r.model.labels[0]).toHaveLength(60);
    expect(r.ok && r.model.labels[1]).toBe("2");
  });
});

describe("linear scale", () => {
  it("gives round ticks that cover the data and maps the ends onto the pixels", () => {
    const s = linear(0, 87, 100, 0);
    expect(s.ticks).toEqual([0, 20, 40, 60, 80, 100]);
    expect([s.at(0), s.at(100)]).toEqual([100, 0]);
  });
  it("includes zero when asked and survives a flat series", () => {
    expect(linear(5, 9, 0, 1, { zero: true }).min).toBe(0);
    const flat = linear(4, 4, 0, 1);
    expect(flat.min).toBeLessThan(4);
    expect(flat.max).toBeGreaterThan(4);
  });
  it("handles negative values", () => {
    const s = linear(-30, 10, 0, 1);
    expect(s.ticks).toContain(0);
    expect(s.min).toBeLessThanOrEqual(-30);
  });
});
