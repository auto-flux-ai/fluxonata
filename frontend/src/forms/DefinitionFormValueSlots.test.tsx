import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DefinitionForm, type LookupFn } from "./DefinitionForm";
import type { FormDefinition } from "./types";

// Un champ source de premier niveau (combobox) et un contrôle dont les sous-champs prennent leur valeur d'emplacements « valeur »
// (un lien vers ce champ, un appel de service) : choisir le client doit remplir les sous-champs sans autre action.
const control = (mode: "group" | "repeat") => ({
  ref: "essai",
  version: "0.0.0",
  name: "Essai",
  spec: {
    version: 1,
    mode,
    ...(mode === "repeat" ? { min: 1, row_label: "Ligne", add_label: "Ajouter une ligne" } : {}),
    slots: { nom_client: { label: "Nom", kind: "value" }, id_client: { label: "ID", kind: "value" } },
    parts: [
      { key: "nom", type: "text", label: "Nom du client", value_from: "nom_client" },
      { key: "ident", type: "text", label: "ID du client", value_from: "id_client" },
    ],
  },
});
const definition = (mode: "group" | "repeat") =>
  ({
    version: 1,
    sections: [
      {
        id: "s1",
        title: "Essai",
        fields: [
          {
            key: "client",
            type: "combobox",
            label: "Client",
            options: [
              { value: "ACME", label: "ACME" },
              { value: "Globex", label: "Globex" },
            ],
          },
          {
            key: "lignes",
            type: "custom",
            label: "Contrôle",
            control: control(mode),
            sources: {
              nom_client: { field: "client", locked: true },
              id_client: {
                connection: "crm",
                path: "/t/?name={client}",
                params: ["client"],
                items_path: "results",
                value_path: "id",
                label_path: "name",
                locked: true,
              },
            },
          },
        ],
      },
    ],
  }) as unknown as FormDefinition;

const ids: Record<string, string> = { ACME: "101", Globex: "202" };
const lookup: LookupFn = (_k, params) => Promise.resolve(params.client ? [{ value: ids[params.client] ?? "", label: params.client }] : []);

function Host({ mode, start }: { mode: "group" | "repeat"; start?: Record<string, unknown> }) {
  const [values, setValues] = useState<Record<string, unknown>>(start ?? {});
  return <DefinitionForm definition={definition(mode)} values={values} onChange={setValues} lookup={lookup} />;
}
const settle = () => act(async () => void (await vi.advanceTimersByTimeAsync(600)));
const pick = (name: string) => fireEvent.change(screen.getByLabelText("Client"), { target: { value: name } });
const nom = () => screen.getAllByLabelText(/Nom du client/) as HTMLInputElement[];
const ident = () => screen.getAllByLabelText(/ID du client/) as HTMLInputElement[];

describe.each(["group", "repeat"] as const)("emplacements « valeur » dans un formulaire complet (%s)", (mode) => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => vi.useRealTimers());

  it("choisir le client remplit les sous-champs sans autre action, puis les met à jour", async () => {
    render(<Host mode={mode} />);
    await settle();
    pick("ACME");
    await settle();
    expect(nom().map((i) => i.value)).toEqual(["ACME"]);
    expect(ident().map((i) => i.value)).toEqual(["101"]);
    pick("Globex");
    await settle();
    expect(nom().map((i) => i.value)).toEqual(["Globex"]);
    expect(ident().map((i) => i.value)).toEqual(["202"]);
    pick("");
    await settle();
    expect(nom().map((i) => i.value)).toEqual([""]);
    expect(ident().map((i) => i.value)).toEqual([""]);
  });

  it("à l'affichage, une source déjà renseignée est lue sans action", async () => {
    render(<Host mode={mode} start={{ client: "ACME" }} />);
    await settle();
    expect(nom().map((i) => i.value)).toEqual(["ACME"]);
    expect(ident().map((i) => i.value)).toEqual(["101"]);
  });
});

describe("lignes ajoutées", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => vi.useRealTimers());
  it("une ligne ajoutée hérite des valeurs, et un changement de client met toutes les lignes à jour", async () => {
    render(<Host mode="repeat" />);
    pick("ACME");
    await settle();
    fireEvent.click(screen.getByRole("button", { name: /Ajouter une ligne/ }));
    await settle();
    expect(nom().map((i) => i.value)).toEqual(["ACME", "ACME"]);
    pick("Globex");
    await settle();
    expect(ident().map((i) => i.value)).toEqual(["202", "202"]);
  });
});
