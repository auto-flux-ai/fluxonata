import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../context";
import { DefinitionEditor } from "./DefinitionEditor";
import { fitGroups, orderedFields } from "./layout";
import type { FormDefinition, FormField } from "./types";

vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: async () => ({ results: [] }) }));

beforeAll(() => {
  window.matchMedia = ((q: string) => ({
    matches: false,
    media: q,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    onchange: null,
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});

const start = {
  version: 1,
  sections: [
    {
      id: "s1",
      title: "Première",
      fields: [
        { key: "a", type: "text", label: "Alpha", layout: { row: 1, col: 1, span: 12 } },
        { key: "g1", type: "group", label: "Cadre", layout: { row: 2, col: 1, span: 12, height: 3 } },
        { key: "m", type: "text", label: "Membre", group: "g1", layout: { row: 1, col: 1, span: 12 } },
      ],
    },
  ],
} as unknown as FormDefinition;

let latest: FormDefinition = start;
function Harness({ initial = start }: { initial?: FormDefinition }) {
  const [def, setDef] = useState(initial);
  latest = def;
  const ctx = { workspace: { slug: "team-a" }, can: () => true } as unknown as Ctx;
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AppContext.Provider value={ctx}>
        <MemoryRouter>
          <DefinitionEditor def={def} onChange={setDef} edit schema={undefined} connections={[]} />
        </MemoryRouter>
      </AppContext.Provider>
    </QueryClientProvider>
  );
}
const keys = (d: FormDefinition) => orderedFields(d).map((f) => `${f.key}${f.group ? `@${f.group}` : ""}`);
const card = (name: RegExp) => screen.getByRole("button", { name });

describe("Groupes dans l'éditeur", () => {
  it("la carte du groupe contient la grille de ses champs", () => {
    render(<Harness />);
    const inside = screen.getByRole("group", { name: "Champs du groupe Cadre" });
    expect(within(inside).getByRole("button", { name: /^Membre/ })).toBeTruthy();
    expect(within(inside).queryByRole("button", { name: /^Alpha/ })).toBeNull();
  });

  it("la palette pose un groupe dans la section ; un élément choisi alors que le groupe est sélectionné entre dedans", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /^Groupe/ }));
    expect(latest.sections[0]?.fields.filter((f) => f.type === "group").length).toBe(2);
    fireEvent.click(card(/^Cadre/));
    fireEvent.click(screen.getByRole("button", { name: /^Texte court/ }));
    const added = latest.sections[0]?.fields.find((f) => f.key.startsWith("champ_")) as FormField;
    expect(added.group).toBe("g1");
  });

  it("sans groupe sélectionné, un champ de la palette entre dans la section", () => {
    render(<Harness />);
    fireEvent.click(card(/^Alpha/));
    fireEvent.click(screen.getByRole("button", { name: /^Texte court/ }));
    expect(latest.sections[0]?.fields.find((f) => f.key.startsWith("champ_"))?.group).toBeUndefined();
  });

  it("la liste « Déplacer vers… » envoie un champ dans un groupe, et un groupe n'a pas d'autre groupe pour cible", () => {
    render(<Harness />);
    fireEvent.click(card(/^Alpha/));
    const select = screen.getByLabelText("Déplacer vers une autre section") as HTMLSelectElement;
    expect([...select.options].map((o) => o.value)).toEqual(["", "0/g1"]);
    fireEvent.change(select, { target: { value: "0/g1" } });
    expect(keys(latest)).toEqual(["g1", "m@g1", "a@g1"]);
    fireEvent.click(card(/^Cadre/));
    const forGroup = screen.queryByLabelText("Déplacer vers une autre section");
    expect(forGroup).toBeNull(); // une seule section, et un groupe ne va pas dans un groupe
  });

  it("le groupe grandit avec ce qu'il contient", () => {
    render(<Harness />);
    const before = latest.sections[0]?.fields.find((f) => f.key === "g1")?.layout?.height ?? 1;
    fireEvent.click(card(/^Alpha/));
    fireEvent.change(screen.getByLabelText("Déplacer vers une autre section"), { target: { value: "0/g1" } });
    const after = latest.sections[0]?.fields.find((f) => f.key === "g1")?.layout?.height ?? 1;
    expect(after).toBeGreaterThanOrEqual(before);
  });

  it("dégrouper remet les champs dans la section et supprime le cadre", () => {
    render(<Harness />);
    fireEvent.click(card(/^Cadre/));
    fireEvent.click(screen.getByRole("button", { name: /^Dégrouper/ }));
    expect(latest.sections[0]?.fields.map((f) => f.key).sort()).toEqual(["a", "m"]);
    expect(latest.sections[0]?.fields.some((f) => f.group)).toBe(false);
  });

  it("supprimer un groupe demande confirmation et emporte ses champs", () => {
    render(<Harness />);
    fireEvent.click(card(/^Cadre/));
    fireEvent.click(screen.getByRole("button", { name: /^Supprimer le groupe/ }));
    expect(latest.sections[0]?.fields.length).toBe(3); // rien avant la confirmation
    fireEvent.click(screen.getByRole("button", { name: "Confirmer" }));
    expect(latest.sections[0]?.fields.map((f) => f.key)).toEqual(["a"]);
  });

  it("les propriétés d'un groupe : titre, repliable, replié au départ", () => {
    render(<Harness />);
    fireEvent.click(card(/^Cadre/));
    fireEvent.change(screen.getByLabelText("Titre du groupe"), { target: { value: "Passerelle" } });
    fireEvent.click(screen.getByLabelText(/^Repliable/));
    fireEvent.click(screen.getByLabelText("Replié au départ"));
    expect(latest.sections[0]?.fields.find((f) => f.key === "g1")).toMatchObject({ label: "Passerelle", collapsible: true, collapsed: true });
    fireEvent.click(screen.getByLabelText(/^Repliable/));
    const g = latest.sections[0]?.fields.find((f) => f.key === "g1") as FormField;
    expect(g.collapsible).toBeUndefined();
    expect(g.collapsed).toBeUndefined();
  });
});

describe("fitGroups", () => {
  it("donne au groupe la hauteur de ses champs, et pousse ce qui est dessous", () => {
    const rows = (n: number): FormField[] =>
      Array.from({ length: n }, (_, i) => ({ key: `f${i}`, type: "text", label: `F${i}`, group: "g", layout: { row: i + 1, col: 1, span: 12 } }) as FormField);
    const fields = [
      { key: "g", type: "group", label: "G", layout: { row: 1, col: 1, span: 12 } },
      { key: "below", type: "text", label: "Dessous", layout: { row: 2, col: 1, span: 12 } },
      ...rows(4),
    ] as FormField[];
    const fitted = fitGroups(fields);
    const g = fitted.find((f) => f.key === "g") as FormField;
    const below = fitted.find((f) => f.key === "below") as FormField;
    expect(g.layout?.height).toBeGreaterThan(1);
    expect(below.layout?.row).toBeGreaterThanOrEqual((g.layout?.row ?? 1) + (g.layout?.height ?? 1));
    expect(fitGroups(fitted)).toEqual(fitted); // stable : une seconde passe ne change rien
  });
});
