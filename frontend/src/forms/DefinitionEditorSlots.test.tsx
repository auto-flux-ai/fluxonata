import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../context";
import type { SlotDecl } from "./controls";
import { DefinitionEditor } from "./DefinitionEditor";
import { emptyDefinition, type FormDefinition } from "./types";

const api = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => api(...a) }));

beforeAll(() => {
  // jsdom n'a pas matchMedia
  window.matchMedia = ((q: string) => ({
    matches: false,
    media: q,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    onchange: null,
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});

const CARD = {
  slug: "carte",
  name: "Carte réseau",
  description: "",
  icon: "custom",
  published: {
    version: "1.0.0",
    name: "Carte réseau",
    icon: "custom",
    spec: { version: 1, mode: "group", slots: { r: { label: "Réseau" }, vlan: {} }, parts: [{ key: "x", label: "X", type: "select", options_from: "r" }] },
  },
};

function show(slots?: Record<string, SlotDecl>, onSlots?: (s: Record<string, SlotDecl>) => void) {
  api.mockImplementation(async () => ({ results: [CARD] }));
  const onChange = vi.fn<(d: FormDefinition) => void>();
  const ctx = { workspace: { slug: "team-a" }, can: () => true } as unknown as Ctx;
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AppContext.Provider value={ctx}>
        <MemoryRouter>
          <DefinitionEditor control slots={slots} onSlots={onSlots} def={emptyDefinition()} onChange={onChange} edit schema={undefined} connections={[]} />
        </MemoryRouter>
      </AppContext.Provider>
    </QueryClientProvider>,
  );
  return onChange;
}

describe("palette d'un contrôle : « Liste avec recherche »", () => {
  it("n'est pas proposée tant que le contrôle n'a aucun emplacement (le serveur la refuserait)", () => {
    show();
    expect(screen.getByRole("button", { name: /Liste déroulante/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Liste avec recherche/ })).toBeNull();
  });

  it("est proposée dès qu'il y a un emplacement, et l'ajoute reliée au premier, sans options fixes", () => {
    const onChange = show({ reseau: { label: "Réseau" }, vlan: {} });
    fireEvent.click(screen.getByRole("button", { name: /Liste avec recherche/ }));
    const added = onChange.mock.calls.at(-1)?.[0].sections[0]?.fields.at(-1);
    expect(added).toMatchObject({ type: "combobox", options_from: "reseau" });
    expect(added?.options).toBeUndefined();
  });

  it("la liste avec recherche se relie au premier emplacement qui donne une LISTE (pas à une valeur)", () => {
    const onChange = show({ ident: { kind: "value" }, reseau: {} });
    fireEvent.click(screen.getByRole("button", { name: /Liste avec recherche/ }));
    expect(onChange.mock.calls.at(-1)?.[0].sections[0]?.fields.at(-1)).toMatchObject({ type: "combobox", options_from: "reseau" });
  });

  it("n'est pas proposée quand tous les emplacements donnent une valeur", () => {
    show({ ident: { kind: "value" } });
    expect(screen.queryByRole("button", { name: /Liste avec recherche/ })).toBeNull();
  });

  it("ajouter un contrôle qui a des emplacements les relie à ceux du contrôle, en déclarant ceux qui manquent", async () => {
    const onSlots = vi.fn();
    const onChange = show({ r: { label: "Réseau" } }, onSlots);
    fireEvent.click(await screen.findByRole("button", { name: /Carte réseau/ }));
    const added = onChange.mock.calls.at(-1)?.[0].sections[0]?.fields.at(-1);
    expect(added).toMatchObject({ type: "custom", slot_map: { r: "r", vlan: "vlan" } });
    expect(onSlots).toHaveBeenCalledWith({ r: { label: "Réseau" }, vlan: {} });
  });
});
