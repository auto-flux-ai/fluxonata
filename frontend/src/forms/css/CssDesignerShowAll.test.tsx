import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AppContext, type Ctx } from "../../context";
import type { FormDefinition } from "../types";
import { CssDesigner } from "./CssDesigner";

// biome-ignore lint/suspicious/noThenProperty: `then` est un nom du format des règles du formulaire (contrat d'API) ; donnée littérale — acceptée le 2026-12-21
const hidden = { id: "r", else: [{ do: "hide" }], then: [{ do: "show" }], when: { op: "all", items: [{ op: "equals", field: "a", value: "A" }] } };
const def = {
  version: 1,
  sections: [
    {
      id: "s1",
      title: "S",
      fields: [
        { key: "a", type: "text", label: "A", layout: { col: 1, row: 1, span: 12 } },
        { key: "champ_3", type: "text", label: "Texte court", rules: [hidden], layout: { col: 1, row: 3, span: 12 } },
      ],
    },
  ],
} as unknown as FormDefinition;

const ws = { slug: "team-a", name: "Équipe A", role: "designer", permissions: ["view", "edit"], environments: [] };
const ctx = {
  me: { username: "dana", is_platform_admin: false, workspaces: [ws] },
  workspace: ws,
  environment: "test",
  setWorkspace: () => undefined,
  setEnvironment: () => undefined,
  can: () => true,
} as Ctx;

describe("Aperçu du réglage CSS", () => {
  it("affiche un champ que sa règle masque", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AppContext.Provider value={ctx}>
          <CssDesigner def={def} css="" onCss={() => {}} edit />
        </AppContext.Provider>
      </QueryClientProvider>,
    );
    expect(screen.getByLabelText("Texte court")).toBeTruthy();
  });
});
