import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../context";
import { ServiceOverlay } from "./ServiceOverlay";
import type { FormField } from "./types";

const field = {
  key: "ifaces",
  label: "Interfaces",
  type: "custom",
  control: {
    ref: "ifaces",
    version: "1.0.0",
    name: "Interfaces",
    icon: "custom",
    spec: { version: 1, mode: "repeat", slots: { vlan: { label: "VLAN" } }, parts: [] },
  },
  sources: { vlan: { connection: "netbox", path: "/vlans" } },
} as unknown as FormField;

function show(f: FormField = field) {
  const ctx = { workspace: { slug: "team-a" }, can: () => true } as unknown as Ctx;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AppContext.Provider value={ctx}>
        <ServiceOverlay field={f} connections={["netbox"]} onApply={vi.fn()} onClose={vi.fn()} />
      </AppContext.Provider>
    </QueryClientProvider>,
  );
}

describe("fenêtre « Service » : une étape par onglet", () => {
  it("montre le bandeau de l'emplacement et les étapes Appel, Réponse, Mise en forme, Essai", () => {
    show();
    expect(screen.getByText(/Emplacement « VLAN »/)).toBeTruthy();
    for (const name of ["Appel", "Réponse", "Mise en forme", "Essai"]) expect(screen.getByRole("tab", { name })).toBeTruthy();
  });

  it("n'affiche que l'étape choisie, sans perdre la saisie en changeant d'onglet", () => {
    show();
    const path = document.getElementById("fp-slot-vlan-path") as HTMLInputElement;
    expect(path.value).toBe("/vlans");
    fireEvent.click(screen.getByRole("tab", { name: "Réponse" }));
    expect(screen.queryByRole("textbox", { name: /^Chemin/ })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Appel" }));
    expect((document.getElementById("fp-slot-vlan-path") as HTMLInputElement).value).toBe("/vlans");
  });
});
