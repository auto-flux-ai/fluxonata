import { endSteps } from "./graphOps";
import type { Graph } from "./types";

const step = (id: string) => ({ id, type: "script", name: id, language: "python", script: "" });
const graph = (edges: Graph["edges"], detached?: Graph["detached"]) =>
  ({ inputs: { type: "object", properties: {} }, nodes: [step("a"), step("b"), step("c")], edges, ...(detached ? { detached } : {}) }) as unknown as Graph;

describe("Étapes reliées à Fin", () => {
  it("une étape sans aucun lien sortant va vers Fin", () => {
    expect(
      endSteps(
        graph([
          { from: "a", to: "b" },
          { from: "b", to: "c" },
        ]),
      ).map((n) => n.id),
    ).toEqual(["c"]);
  });

  it("une étape qui n'a que le lien « En cas d'erreur » va aussi vers Fin (sa sortie normale reste visible)", () => {
    const ids = endSteps(
      graph([
        { from: "a", to: "b", label: "error" },
        { from: "b", to: "c" },
      ]),
    ).map((n) => n.id);
    expect(ids).toEqual(["a", "c"]);
  });

  it("une étape qui a un lien normal et un lien d'erreur n'est pas reliée à Fin", () => {
    const ids = endSteps(
      graph([
        { from: "a", to: "b" },
        { from: "a", to: "c", label: "error" },
      ]),
    ).map((n) => n.id);
    expect(ids).toEqual(["b", "c"]);
  });

  it("une étape détachée de la fin n'est pas reliée", () => {
    expect(endSteps(graph([], { end: ["b"] })).map((n) => n.id)).toEqual(["a", "c"]);
  });
});
