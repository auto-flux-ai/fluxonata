import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import type { ControlSpec } from "../../forms/controls";
import type { FormDefinition } from "../../forms/types";
import { ControlDesigner } from "./ControlDesigner";

const row: FormDefinition = {
  version: 1,
  sections: [
    {
      id: "row",
      title: "Ligne",
      fields: [
        { key: "nom", label: "Nom", type: "text" },
        { key: "reseau", label: "Réseau", type: "combobox", options_from: "reseau" },
      ],
    },
  ],
};
const meta = { name: "Interfaces", description: "", icon: "layers", folder: "", tags: [] };

function setup(cfg: Omit<ControlSpec, "parts">, edit = true, definition: FormDefinition = row) {
  const onCfg = vi.fn();
  render(
    <ControlDesigner
      slug="interfaces"
      meta={meta}
      cfg={cfg}
      row={definition}
      edit={edit}
      problems={[]}
      onMeta={() => undefined}
      onCfg={onCfg}
      onRow={() => undefined}
    />,
  );
  return onCfg;
}

beforeAll(() => {
  // jsdom n'a pas matchMedia : l'écran est « étroit » (le panneau latéral de documentation n'est pas affiché)
  window.matchMedia = ((query: string) => ({
    matches: false,
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    onchange: null,
    dispatchEvent: () => false,
  })) as typeof window.matchMedia;
});

describe("onglet « Emplacements » d'un contrôle (tous les types, y compris les lignes répétées)", () => {
  it("existe pour des lignes répétées, qui n'ont pas d'onglet « Options »", () => {
    setup({ version: 1, mode: "repeat" });
    expect(screen.getByRole("button", { name: /Emplacements/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Options/ })).toBeNull();
  });

  it("se place juste après « Général » dans la navigation", () => {
    setup({ version: 1, mode: "repeat" });
    const labels = screen
      .getAllByRole("button")
      .map((b) => b.textContent ?? "")
      .filter((t) => /^(Général|Emplacements|Lignes|Champs|Documentation)/.test(t));
    expect(labels.slice(0, 3).map((t) => t.replace(/\d+$/, ""))).toEqual(["Général", "Emplacements", "Lignes"]);
  });

  it("ajoute un emplacement (nom valide), l'enregistre dans la description du contrôle et refuse un nom invalide", () => {
    const onCfg = setup({ version: 1, mode: "repeat" });
    fireEvent.click(screen.getByRole("button", { name: /Emplacements/ }));
    const input = screen.getByLabelText(/Nouvel emplacement/);
    fireEvent.change(input, { target: { value: "Réseau 1" } });
    expect((screen.getByRole("button", { name: /Ajouter/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("alert").textContent).toMatch(/Nom invalide/);
    fireEvent.change(input, { target: { value: "reseau" } });
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    expect(onCfg).toHaveBeenLastCalledWith({ version: 1, mode: "repeat", slots: { reseau: {} } });
  });

  it("règle le libellé, refuse un doublon et retire un emplacement (le dernier retiré supprime la clé)", () => {
    const onCfg = setup({ version: 1, mode: "repeat", slots: { reseau: {} } });
    fireEvent.click(screen.getByRole("button", { name: /Emplacements/ }));
    fireEvent.change(document.getElementById("cs-slot-reseau") as HTMLInputElement, { target: { value: "Réseau (hyperviseur)" } });
    expect(onCfg).toHaveBeenLastCalledWith({ version: 1, mode: "repeat", slots: { reseau: { label: "Réseau (hyperviseur)" } } });
    fireEvent.change(screen.getByLabelText(/Nouvel emplacement/), { target: { value: "reseau" } });
    expect((screen.getByRole("button", { name: /^Ajouter/ }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /Retirer l'emplacement reseau/ }));
    expect(onCfg).toHaveBeenLastCalledWith({ version: 1, mode: "repeat" });
  });

  it("montre l'état vide, puis quels sous-champs utilisent chaque emplacement (et signale celui qui n'est utilisé par aucun)", () => {
    setup({ version: 1, mode: "repeat" });
    fireEvent.click(screen.getByRole("button", { name: /Emplacements/ }));
    expect(screen.getByText("Aucun emplacement")).toBeTruthy();
    cleanup();
    setup({ version: 1, mode: "repeat", slots: { reseau: {}, vlan: {} } });
    fireEvent.click(screen.getByRole("button", { name: /Emplacements/ }));
    expect(screen.getByText("Utilisé par : Réseau")).toBeTruthy();
    expect(screen.getByText(/Aucun sous-champ ne l'utilise encore/)).toBeTruthy();
  });

  it("en lecture seule, ne propose ni ajout ni modification", () => {
    setup({ version: 1, mode: "repeat", slots: { reseau: {} } }, false);
    fireEvent.click(screen.getByRole("button", { name: /Emplacements/ }));
    expect(screen.queryByLabelText(/Nouvel emplacement/)).toBeNull();
    expect((document.getElementById("cs-slot-reseau") as HTMLInputElement as HTMLInputElement).disabled).toBe(true);
  });

  it("choisit ce que donne un emplacement (liste ou valeur) sans perdre son libellé", () => {
    const onCfg = setup({ version: 1, mode: "repeat", slots: { reseau: { label: "Réseau" } } });
    fireEvent.click(screen.getByRole("button", { name: /Emplacements/ }));
    fireEvent.change(document.getElementById("cs-kind-reseau") as HTMLSelectElement, { target: { value: "value" } });
    expect(onCfg).toHaveBeenLastCalledWith({ version: 1, mode: "repeat", slots: { reseau: { label: "Réseau", kind: "value" } } });
    fireEvent.change(document.getElementById("cs-slot-reseau") as HTMLInputElement, { target: { value: "Réseau 2" } });
    expect(onCfg).toHaveBeenLastCalledWith({ version: 1, mode: "repeat", slots: { reseau: { label: "Réseau 2" } } });
  });

  it("déclare un nouvel emplacement qui donne une valeur", () => {
    const onCfg = setup({ version: 1, mode: "repeat" });
    fireEvent.click(screen.getByRole("button", { name: /Emplacements/ }));
    fireEvent.change(screen.getByLabelText(/Nouvel emplacement/), { target: { value: "client_id" } });
    fireEvent.change(document.getElementById("cs-slot-newkind") as HTMLSelectElement, { target: { value: "value" } });
    fireEvent.click(screen.getByRole("button", { name: /Ajouter/ }));
    expect(onCfg).toHaveBeenLastCalledWith({ version: 1, mode: "repeat", slots: { client_id: { kind: "value" } } });
  });

  it("compte aussi un champ qui prend sa valeur d'un emplacement parmi ses utilisateurs", () => {
    const withValue: FormDefinition = {
      version: 1,
      sections: [{ id: "row", title: "Ligne", fields: [{ key: "ident", label: "Identifiant", type: "text", value_from: "cid" }] }],
    };
    setup({ version: 1, mode: "repeat", slots: { cid: { kind: "value" } } }, true, withValue);
    fireEvent.click(screen.getByRole("button", { name: /Emplacements/ }));
    expect(screen.getByText("Utilisé par : Identifiant")).toBeTruthy();
  });
});
