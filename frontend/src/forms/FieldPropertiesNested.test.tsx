import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../context";
import { FieldProperties } from "./FieldProperties";
import type { FormField } from "./types";

const nested = {
  key: "carte",
  label: "Carte",
  type: "custom",
  control: { ref: "carte", version: "1.0.0", name: "Carte", spec: { version: 1, mode: "group", slots: { r: { label: "Réseau" } }, parts: [] } },
} as unknown as FormField;

function show(field: FormField) {
  const onChange = vi.fn<(f: FormField) => void>();
  const ctx = { workspace: { slug: "team-a" }, can: () => true } as unknown as Ctx;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AppContext.Provider value={ctx}>
        <MemoryRouter>
          <FieldProperties field={field} earlier={[]} inputs={[]} connections={[]} onChange={onChange} part slots={{ reseau: { label: "Réseau" }, vlan: {} }} />
        </MemoryRouter>
      </AppContext.Provider>
    </QueryClientProvider>,
  );
  return onChange;
}

const open = () => fireEvent.click(screen.getByRole("button", { name: /Lier les emplacements/ }));

describe("propriétés d'un contrôle imbriqué : emplacements", () => {
  it("signale un emplacement non relié ; la fenêtre « Lier » le relie à un emplacement du contrôle", () => {
    const onChange = show(nested);
    expect(screen.getByRole("alert").textContent).toMatch(/emplacement à lier/);
    open();
    expect(screen.getByRole("button", { name: "Appliquer" })).toHaveProperty("disabled", true);
    fireEvent.change(screen.getByLabelText(/Réseau \(une liste\) →/), { target: { value: "reseau" } });
    fireEvent.click(screen.getByRole("button", { name: "Appliquer" }));
    expect(onChange.mock.calls.at(-1)?.[0].slot_map).toEqual({ r: "reseau" });
  });

  it("n'offre à un emplacement « liste » que des emplacements « liste » (et inversement)", () => {
    const ctl = {
      ...nested,
      control: { ...nested.control, spec: { ...nested.control?.spec, slots: { r: { label: "Réseau" }, cid: { label: "Id", kind: "value" } } } },
    } as FormField;
    show(ctl);
    open();
    const options = (id: string) => [...(document.getElementById(id) as HTMLSelectElement).options].map((o) => o.value).filter(Boolean);
    expect(options("fp-map-r")).toEqual(["reseau", "vlan"]); // les deux emplacements du contrôle donnent une liste
    expect(options("fp-map-cid")).toEqual([]); // aucun ne donne une valeur
    expect(screen.getAllByRole("alert").some((a) => /aucun emplacement « valeur »/.test(a.textContent ?? ""))).toBe(true);
  });

  it("annuler ne change rien", () => {
    const onChange = show({ ...nested, slot_map: { r: "reseau" } });
    open();
    fireEvent.change(screen.getByLabelText(/Réseau \(une liste\) →/), { target: { value: "vlan" } });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(onChange).not.toHaveBeenCalled();
  });
});
