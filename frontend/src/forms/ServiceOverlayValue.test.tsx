import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../context";
import { ServiceOverlay } from "./ServiceOverlay";
import type { FormField } from "./types";

const control = {
  key: "fiche",
  label: "Fiche",
  type: "custom",
  control: {
    ref: "fiche",
    version: "1.0.0",
    name: "Fiche",
    icon: "custom",
    spec: { version: 1, mode: "group", slots: { cid: { label: "Identifiant", kind: "value" }, reseau: { label: "Réseau" } }, parts: [] },
  },
} as unknown as FormField;
const others = [
  { key: "client", label: "Nom du client", type: "text" },
  { key: "case", label: "Case", type: "checkbox" },
  { key: "fiche", label: "Fiche", type: "custom" },
] as FormField[];

function show(f: FormField = control) {
  const onApply = vi.fn<(f: FormField) => void>();
  const ctx = { workspace: { slug: "team-a" }, can: () => true } as unknown as Ctx;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AppContext.Provider value={ctx}>
        <ServiceOverlay field={f} fields={others} connections={["crm"]} onApply={onApply} onClose={vi.fn()} />
      </AppContext.Provider>
    </QueryClientProvider>,
  );
  return onApply;
}

describe("fenêtre « Lier les emplacements »", () => {
  it("un emplacement qui donne une valeur se lie à un champ du formulaire (sans lui-même ni une case à cocher), verrouillable", () => {
    const onApply = show();
    expect(screen.getByText(/Emplacement « Identifiant » · une valeur/)).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: /Champ du formulaire/ }));
    const choices = [...(document.getElementById("fp-from-cid") as HTMLSelectElement).options].map((o) => o.value);
    expect(choices).toEqual(["", "client"]);
    fireEvent.change(document.getElementById("fp-from-cid") as HTMLSelectElement, { target: { value: "client" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /Verrouiller/ }));
    // l'autre emplacement (une liste) doit aussi être lié à un service avant d'appliquer
    fireEvent.click(screen.getByRole("tab", { name: /Réseau/ }));
    fireEvent.change(document.getElementById("fp-slot-reseau-path") as HTMLInputElement, { target: { value: "/networks" } });
    fireEvent.change(document.getElementById("fp-slot-reseau-connection") as HTMLSelectElement | HTMLInputElement, { target: { value: "crm" } });
    fireEvent.click(screen.getByRole("button", { name: "Appliquer" }));
    const sources = onApply.mock.calls[0]?.[0].sources;
    expect(sources?.cid).toEqual({ field: "client", locked: true });
    expect(sources?.reseau).toMatchObject({ connection: "crm", path: "/networks" });
  });

  it("un emplacement « liste » ne propose pas le champ du formulaire", () => {
    show();
    fireEvent.click(screen.getByRole("tab", { name: /Réseau/ }));
    expect(screen.queryByRole("tab", { name: /Champ du formulaire/ })).toBeNull();
    expect(screen.getByText(/Emplacement « Réseau » · une liste/)).toBeTruthy();
  });

  it("tant qu'un emplacement n'est pas lié, « Appliquer » reste inactif", () => {
    show();
    expect(screen.getByRole("button", { name: "Appliquer" })).toHaveProperty("disabled", true);
  });

  it("garde le verrou en passant de « champ » à « appel à un service »", () => {
    show({ ...control, sources: { cid: { field: "client", locked: true }, reseau: { connection: "crm", path: "/n" } } } as FormField);
    expect(screen.getByRole("checkbox", { name: /Verrouiller/ })).toHaveProperty("checked", true);
    fireEvent.click(screen.getByRole("tab", { name: /Appel à un service/ }));
    expect(screen.getByRole("checkbox", { name: /Verrouiller/ })).toHaveProperty("checked", true);
    expect(document.getElementById("fp-slot-cid-path")).toBeTruthy();
  });
});
