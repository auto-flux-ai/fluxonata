import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { DefinitionForm, type LookupFn } from "./DefinitionForm";
import { render as renderText, TOKEN_RE } from "./rules";
import { visibleState } from "./logic";
import { TokenOptions } from "./rules/TokenOptions";
import type { FormDefinition } from "./types";

const fillNote = (field: Record<string, unknown>, value = "{ds.label} ({ds})") =>
  ({
    version: 1,
    sections: [
      {
        id: "s",
        title: "S",
        fields: [
          { key: "ds", type: "select", label: "Datastore", layout: { row: 1, col: 1, span: 12 }, ...field },
          {
            key: "note",
            type: "text",
            label: "Note",
            layout: { row: 2, col: 1, span: 12 },
            // biome-ignore lint/suspicious/noThenProperty: `then` est un nom du format des règles du formulaire (contrat d'API) ; donnée littérale — acceptée le 2026-12-21
            rules: [{ id: "r", when: { op: "not_empty", field: "ds" }, then: [{ do: "fill", value }] }],
          },
        ],
      },
    ],
  }) as unknown as FormDefinition;

function Harness({ definition, lookup }: { definition: FormDefinition; lookup?: LookupFn }) {
  const [v, setV] = useState<Record<string, unknown>>({});
  return <DefinitionForm definition={definition} values={v} onChange={setV} lookup={lookup} />;
}

const OPTIONS = [
  { value: "ds-01", label: "Stockage rapide" },
  { value: "ds-02", label: "Archives" },
];

describe("{champ.label} : le libellé de l'élément choisi", () => {
  it("le jeton reconnaît .label et .value, et garde la clé du champ en premier groupe", () => {
    const found = [..."{ds} {ds.label} {ds.value} {ds.autre}".matchAll(TOKEN_RE)].map((m) => [m[1], m[2]]);
    expect(found).toEqual([
      ["ds", undefined],
      ["ds", "label"],
      ["ds", "value"],
    ]);
  });

  it("render donne le libellé, la valeur, ou la valeur quand la liste ne nomme pas l'option", () => {
    const values = { ds: "ds-02", ".labels": { ds: { "ds-02": "Archives" } } };
    expect(renderText("{ds.label} / {ds.value} / {ds}", values)).toBe("Archives / ds-02 / ds-02");
    expect(renderText("{ds.label}", { ds: "ds-09", ".labels": { ds: {} } })).toBe("ds-09");
    expect(renderText("{ds.label}", { ds: ["ds-01", "ds-02"], ".labels": { ds: { "ds-01": "A", "ds-02": "B" } } })).toBe("A, B");
    expect(renderText("[{ds.label}]", {})).toBe("[]");
  });

  it("une règle remplit un champ avec le libellé du choix d'une liste fixe", () => {
    const def = fillNote({ options: OPTIONS });
    expect(visibleState(def, { ds: "ds-02" }).kept.note).toBe("Archives (ds-02)");
    render(<Harness definition={def} />);
    fireEvent.change(screen.getByLabelText("Datastore"), { target: { value: "ds-01" } });
    expect((screen.getByLabelText("Note") as HTMLInputElement).value).toBe("Stockage rapide (ds-01)");
  });

  it("pour une liste dynamique, le libellé est celui que le service a donné", async () => {
    const def = fillNote({ source: { connection: "c", path: "/ds" } });
    const lookup: LookupFn = async () => OPTIONS;
    render(<Harness definition={def} lookup={lookup} />);
    await waitFor(() => expect(screen.getByRole("option", { name: "Archives" })).toBeTruthy());
    fireEvent.change(screen.getByLabelText("Datastore"), { target: { value: "ds-02" } });
    await waitFor(() => expect((screen.getByLabelText("Note") as HTMLInputElement).value).toBe("Archives (ds-02)"));
  });

  it("l'éditeur propose le libellé pour une liste, et seulement la valeur pour les autres champs", () => {
    render(
      <select aria-label="insérer">
        <TokenOptions
          fields={[
            { key: "ds", label: "Datastore", type: "select" },
            { key: "nom", label: "Nom", type: "text" },
          ]}
        />
      </select>,
    );
    expect([...(screen.getByLabelText("insérer") as HTMLSelectElement).options].map((o) => o.value)).toEqual(["ds", "ds.label", "nom"]);
  });
});
