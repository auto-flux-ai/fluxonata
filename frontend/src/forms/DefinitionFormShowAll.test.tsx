import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DefinitionForm } from "./DefinitionForm";
import type { FormDefinition } from "./types";

const definition: FormDefinition = {
  version: 1,
  sections: [
    {
      id: "s",
      title: "S",
      fields: [
        { key: "mode", type: "text", label: "Mode" },
        { key: "cond", type: "text", label: "Conditionnel", visible_if: "values.mode == 'x'" },
        // biome-ignore lint/suspicious/noThenProperty: `then` est un nom du format des règles du formulaire (contrat d'API) ; ces objets sont des données — acceptée le 2026-12-21 : valeur toujours un tableau littéral
        { key: "regle", type: "text", label: "Par règle", rules: [{ when: { field: "mode", op: "equals", value: "x" }, then: [{ do: "hide" }] }] },
      ],
    },
  ],
};

describe("tout afficher (aperçu du réglage CSS)", () => {
  it("par défaut, les règles masquent les champs", () => {
    render(<DefinitionForm definition={definition} values={{ mode: "x" }} onChange={() => {}} />);
    expect(screen.queryByLabelText("Par règle")).toBeNull();
    expect(screen.queryByLabelText("Conditionnel")).not.toBeNull();
  });

  it("avec showAll, un champ masqué par une règle ou par sa condition est affiché", () => {
    render(<DefinitionForm showAll definition={definition} values={{ mode: "" }} onChange={() => {}} />);
    expect(screen.getByLabelText("Conditionnel")).toBeTruthy();
    expect(screen.getByLabelText("Par règle")).toBeTruthy();
  });

  it("avec showAll, même quand la règle masque le champ pour ces valeurs", () => {
    render(<DefinitionForm showAll definition={definition} values={{ mode: "x" }} onChange={() => {}} />);
    expect(screen.getByLabelText("Par règle")).toBeTruthy();
  });
});
