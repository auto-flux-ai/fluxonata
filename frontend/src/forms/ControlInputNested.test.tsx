import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ControlInput } from "./ControlInput";
import type { LookupFn } from "./DefinitionForm";
import type { FormField } from "./types";

// un contrôle « Machine » dont un sous-champ est un contrôle imbriqué « Carte réseau » : ses emplacements « r » et « v » sont alimentés par
// ceux de la machine (« reseau », « vlan »), que le formulaire lit seul (une connexion par emplacement)
const card = {
  version: 1,
  mode: "group",
  slots: { r: { label: "Réseau" }, v: { label: "VLAN" } },
  parts: [
    { key: "reseau", label: "Réseau de la carte", type: "select", options_from: "r" },
    { key: "vlan", label: "VLAN de la carte", type: "select", options_from: "v" },
  ],
};
const machineWith = (inner: unknown) => ({
  version: 1,
  mode: "group",
  slots: { reseau: { label: "Réseau" }, vlan: { label: "VLAN" } },
  parts: [
    { key: "nom", label: "Nom", type: "text" },
    {
      key: "carte",
      label: "Carte",
      type: "custom",
      slot_map: { r: "reseau", v: "vlan" },
      control: { ref: "carte", version: "1.0.0", name: "Carte", spec: inner },
    },
  ],
});
const field = (sources: FormField["sources"], inner: unknown = card) =>
  ({ key: "machine", type: "custom", label: "Machine", control: { ref: "machine", spec: machineWith(inner) }, sources }) as unknown as FormField;
const SOURCES = { reseau: { connection: "vcenter", path: "/networks" }, vlan: { connection: "netbox", path: "/vlans/{site}", params: ["site"] } };
const answers: Record<string, { value: string; label: string }[]> = {
  reseau: [{ value: "net-1", label: "Réseau 1" }],
  vlan: [{ value: "v10", label: "VLAN 10" }],
};

describe("contrôle imbriqué : il reçoit les emplacements de son parent", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => vi.useRealTimers());

  it("affiche les options lues par le formulaire, sans que le contrôle imbriqué n'appelle rien lui-même", async () => {
    const lookup = vi.fn<LookupFn>(async (_k, _p, _kind, slot) => answers[slot ?? ""] ?? []);
    render(<ControlInput field={field(SOURCES)} id="c" value={undefined} values={{ site: "paris" }} lookup={lookup} onChange={() => undefined} />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    // une seule lecture par emplacement du PARENT, au nom du champ du formulaire, avec les valeurs du formulaire (pas celles de la ligne)
    expect(lookup.mock.calls.map((c) => [c[0], c[2], c[3]]).sort()).toEqual([
      ["machine", "options", "reseau"],
      ["machine", "options", "vlan"],
    ]);
    expect(lookup.mock.calls.find((c) => c[3] === "vlan")?.[1]).toEqual({ site: "paris" });
    expect(screen.getByRole("option", { name: "Réseau 1" })).toBeTruthy();
    expect(screen.getByRole("option", { name: "VLAN 10" })).toBeTruthy();
  });

  it("une recherche à la frappe dans le contrôle imbriqué remonte à l'emplacement du parent", async () => {
    const lookup = vi.fn<LookupFn>(async () => [{ value: "net-1", label: "Réseau 1" }]);
    const typed = { ...SOURCES, reseau: { connection: "vcenter", path: "/networks?q={q}", params: ["q"] } };
    const searchable = { ...card, parts: [{ key: "reseau", label: "Réseau de la carte", type: "combobox", options_from: "r" }, card.parts[1]] };
    const f = field(typed, searchable);
    render(<ControlInput field={f} id="c" value={undefined} values={{ site: "paris" }} lookup={lookup} onChange={() => undefined} />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    fireEvent.change(screen.getByRole("combobox", { name: /Réseau de la carte/ }), { target: { value: "res" } });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(600);
    });
    const search = lookup.mock.calls.find((c) => (c[1] as { q?: string })?.q === "res");
    expect(search?.[0]).toBe("machine");
    expect(search?.[3]).toBe("reseau");
  });
});
