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

describe("propriétés d'un contrôle imbriqué : emplacements", () => {
  it("signale un emplacement non relié et permet de le relier à un emplacement du contrôle", () => {
    const onChange = show(nested);
    expect(screen.getByRole("alert").textContent).toMatch(/Choisissez l'emplacement de ce contrôle/);
    fireEvent.change(screen.getByLabelText(/Réseau →/), { target: { value: "reseau" } });
    expect(onChange.mock.calls.at(-1)?.[0].slot_map).toEqual({ r: "reseau" });
  });

  it("retirer le choix supprime la clé (le serveur réclamerait sinon un emplacement inconnu)", () => {
    const onChange = show({ ...nested, slot_map: { r: "reseau" } });
    fireEvent.change(screen.getByLabelText(/Réseau →/), { target: { value: "" } });
    expect(onChange.mock.calls.at(-1)?.[0].slot_map).toEqual({});
  });
});
