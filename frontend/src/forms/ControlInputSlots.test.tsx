import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ControlInput } from "./ControlInput";
import type { LookupFn } from "./DefinitionForm";
import type { FormField } from "./types";

const field = {
  key: "lignes",
  type: "custom",
  label: "Lignes",
  control: {
    ref: "lignes",
    spec: {
      version: 1,
      mode: "group",
      slots: { reseau: { label: "Réseau" }, vlan: { label: "VLAN" } },
      parts: [
        { key: "reseau", label: "Réseau", type: "select", options_from: "reseau" },
        { key: "vlan", label: "VLAN", type: "select", options_from: "vlan" },
      ],
    },
  },
  sources: { reseau: { connection: "vcenter", path: "/networks" }, vlan: { connection: "netbox", path: "/vlans/{site}", params: ["site"] } },
} as unknown as FormField;

const answers: Record<string, { value: string; label: string }[]> = {
  reseau: [{ value: "net-1", label: "Réseau 1" }],
  vlan: [{ value: "v10", label: "VLAN 10" }],
};

describe("contrôle à emplacements : chaque sous-champ lit les options de son emplacement", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => vi.useRealTimers());

  it("demande chaque emplacement avec son nom et affiche ses options", async () => {
    const lookup = vi.fn<LookupFn>(async (_key, _params, _kind, slot) => answers[slot ?? ""] ?? []);
    render(<ControlInput field={field} id="c" value={undefined} values={{ site: "paris" }} lookup={lookup} onChange={() => undefined} />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(lookup.mock.calls.map((c) => [c[0], c[2], c[3]]).sort()).toEqual([
      ["lignes", "options", "reseau"],
      ["lignes", "options", "vlan"],
    ]);
    expect(lookup.mock.calls.find((c) => c[3] === "vlan")?.[1]).toEqual({ site: "paris" });
    expect(screen.getByRole("option", { name: "Réseau 1" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "VLAN 10" })).toBeTruthy();
  });

  it("un emplacement qui attend un champ n'appelle rien et le dit ; un emplacement en échec ne bloque pas l'autre", async () => {
    const lookup = vi.fn<LookupFn>(async (_k, _p, _kind, slot) => {
      if (slot === "reseau") throw new Error("Le service est en panne.");
      return answers[slot ?? ""] ?? [];
    });
    render(<ControlInput field={field} id="c" value={undefined} values={{}} lookup={lookup} onChange={() => undefined} />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(lookup.mock.calls.map((c) => c[3])).toEqual(["reseau"]); // « vlan » lit {site} : rien n'est demandé tant qu'il est vide
    expect(screen.getByText(/« VLAN » : les options apparaîtront quand « site » sera renseigné/)).toBeTruthy();
    expect(screen.getByText(/« Réseau » : Le service est en panne\./)).toBeTruthy();
  });

  it("sans fonction de recherche (éditeur), n'appelle rien et indique la connexion lue", () => {
    render(<ControlInput field={field} id="c" value={undefined} onChange={() => undefined} />);
    expect(screen.getByText(/« Réseau » : options lues depuis « vcenter »/)).toBeTruthy();
    expect(screen.getByText(/« VLAN » : options lues depuis « netbox »/)).toBeTruthy();
  });
});

describe("emplacement à recherche : le sous-champ « liste avec recherche » interroge le serveur à la frappe", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => vi.useRealTimers());

  const searchable = {
    key: "lignes",
    type: "custom",
    label: "Lignes",
    control: {
      ref: "lignes",
      spec: {
        version: 1,
        mode: "group",
        slots: { reseau: { label: "Réseau" } },
        parts: [{ key: "reseau", label: "Réseau", type: "combobox", options_from: "reseau" }],
      },
    },
    sources: { reseau: { connection: "vcenter", path: "/networks/{site}?q={q}", params: ["site", "q"] } },
  } as unknown as FormField;

  it("envoie le texte tapé et les champs du formulaire, avec le nom de l'emplacement", async () => {
    const lookup = vi.fn<LookupFn>(async () => [{ value: "net-2", label: "Réseau 2" }]);
    render(<ControlInput field={searchable} id="c" value={undefined} values={{ site: "paris" }} lookup={lookup} onChange={() => undefined} />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(lookup).toHaveBeenLastCalledWith("lignes", { site: "paris", q: "" }, "options", "reseau"); // au premier affichage, recherche vide
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "2" } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(lookup).toHaveBeenLastCalledWith("lignes", { site: "paris", q: "2" }, "options", "reseau");
  });

  it("n'appelle rien tant que le champ lu par le chemin est vide, et le dit", async () => {
    const lookup = vi.fn<LookupFn>(async () => []);
    render(<ControlInput field={searchable} id="c" value={undefined} values={{}} lookup={lookup} onChange={() => undefined} />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "2" } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(lookup).not.toHaveBeenCalled();
    expect(screen.getByText(/la recherche sera possible quand « site » sera renseigné/)).toBeTruthy();
  });
});
