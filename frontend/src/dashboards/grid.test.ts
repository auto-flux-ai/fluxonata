import { describe, expect, it } from "vitest";
import { compact, firstFree, inGrid, moveTo, overlaps, readingOrder, resizeTo, rowsOf, type Rect } from "./grid";

const r = (x: number, y: number, w: number, h: number): Rect => ({ x, y, w, h });

describe("grid", () => {
  it("keeps a rectangle inside the 12 columns", () => {
    expect(inGrid(r(10, -3, 6, 2))).toEqual(r(6, 0, 6, 2));
    expect(inGrid(r(0, 0, 40, 99))).toEqual(r(0, 0, 12, 12));
  });

  it("moves a widget anywhere, leaving the empty space it asks for", () => {
    const out = moveTo([r(0, 0, 4, 2), r(4, 0, 4, 2)], 0, 8, 5);
    expect(out[0]).toEqual(r(8, 5, 4, 2));
    expect(out[1]).toEqual(r(4, 0, 4, 2)); // les autres ne bougent pas : pas de gravité automatique
  });

  it("pushes the widgets it lands on below it, and those they then hit", () => {
    const start = [r(0, 0, 6, 2), r(6, 0, 6, 2), r(6, 2, 6, 2)];
    const out = moveTo(start, 0, 5, 0); // recouvre le 2e, qui descend sur le 3e, qui descend aussi
    expect(out[0]).toEqual(r(5, 0, 6, 2));
    expect(out[1]).toEqual(r(6, 2, 6, 2));
    expect(out[2]?.y).toBe(4);
    for (const [i, a] of out.entries()) for (const [j, b] of out.entries()) if (i < j) expect(overlaps(a, b)).toBe(false);
  });

  it("resizes within the grid and pushes what is in the way", () => {
    const out = resizeTo([r(0, 0, 4, 2), r(4, 0, 4, 2)], 0, 6, 3);
    expect(out[0]).toEqual(r(0, 0, 6, 3));
    expect(out[1]?.y).toBe(3);
    expect(resizeTo([r(0, 0, 4, 2)], 0, 0, 0)[0]).toEqual(r(0, 0, 1, 1));
  });

  it("finds the first free spot row by row", () => {
    expect(firstFree([], 6, 4)).toEqual(r(0, 0, 6, 4));
    expect(firstFree([r(0, 0, 6, 4)], 6, 4)).toEqual(r(6, 0, 6, 4));
    expect(firstFree([r(0, 0, 12, 2)], 3, 2)).toEqual(r(0, 2, 3, 2));
  });

  it("tidies up on request by removing empty rows only", () => {
    const out = compact([r(0, 5, 4, 2), r(4, 9, 4, 2), r(0, 12, 4, 2)]);
    expect(out).toEqual([r(0, 0, 4, 2), r(4, 0, 4, 2), r(0, 2, 4, 2)]);
  });

  it("lists in reading order and counts rows", () => {
    const l = [r(6, 0, 3, 1), r(0, 2, 3, 1), r(0, 0, 3, 1)];
    expect(readingOrder(l)).toEqual([2, 0, 1]);
    expect(rowsOf(l)).toBe(3);
  });
});
