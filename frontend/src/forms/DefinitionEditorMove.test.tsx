import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../context";
import { DefinitionEditor } from "./DefinitionEditor";
import type { FormDefinition } from "./types";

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
        { key: "a", type: "text", label: "Alpha", layout: { row: 1, col: 1, span: 6 } },
        { key: "b", type: "text", label: "Bêta", required: true, visible_if: "values.a == 'x'", layout: { row: 2, col: 1, span: 12 } },
      ],
    },
    { id: "s2", title: "Seconde", fields: [{ key: "c", type: "text", label: "Gamma", layout: { row: 1, col: 1, span: 12 } }] },
  ],
} as unknown as FormDefinition;

let latest: FormDefinition = start;
function Harness() {
  const [def, setDef] = useState(start);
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

describe("Déplacer un champ vers une autre section", () => {
  it("le sélecteur de la barre d'outils envoie le champ dans l'autre section avec tous ses réglages", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /^Bêta/ }));
    fireEvent.change(screen.getByLabelText("Déplacer vers une autre section"), { target: { value: "1" } });
    expect(latest.sections[0]?.fields.map((f) => f.key)).toEqual(["a"]);
    const moved = latest.sections[1]?.fields.map((f) => f.key);
    expect(moved).toEqual(["c", "b"]);
    const b = latest.sections[1]?.fields.find((f) => f.key === "b");
    expect(b).toMatchObject({ label: "Bêta", required: true, visible_if: "values.a == 'x'" });
    expect(screen.getByRole("button", { name: /^Bêta/ }).getAttribute("aria-pressed")).toBe("true"); // il reste sélectionné, dans sa nouvelle section
  });

  it("n'offre pas la section où le champ se trouve déjà", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /^Alpha/ }));
    const options = [...(screen.getByLabelText("Déplacer vers une autre section") as HTMLSelectElement).options].map((o) => o.textContent);
    expect(options).toEqual(["Déplacer vers…", "Seconde"]);
  });
});
