import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PublicationTab } from "./PublicationTab";

const settings = {
  send: false,
  receive: false,
  instance_public_key: "AAAA",
  targets: [
    {
      id: 1,
      name: "Production",
      base_url: "https://prod.example.org",
      remote_workspace: "ops",
      token_set: true,
      enabled: true,
      last_test_ok: null,
      last_test_message: "",
    },
  ],
};

function setup() {
  const calls: { url: string; method: string; body?: string }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, method: init?.method ?? "GET", body: init?.body as string | undefined });
      return new Response(JSON.stringify(settings), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PublicationTab />
    </QueryClientProvider>,
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe("Plate-forme → Publication", () => {
  it("montre les serveurs cibles sans jamais afficher le jeton", async () => {
    setup();
    expect(await screen.findByText("Production")).toBeTruthy();
    expect(screen.getByText("AAAA")).toBeTruthy();
    expect(screen.queryByDisplayValue(/orch_/)).toBeNull();
  });

  it("active l'envoi depuis l'interface", async () => {
    const calls = setup();
    fireEvent.click(await screen.findByLabelText(/Envoyer des workflows/));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    expect(JSON.parse(calls.find((c) => c.method === "PUT")?.body ?? "{}")).toEqual({ send: true });
  });

  it("ajoute un serveur cible avec son jeton", async () => {
    const calls = setup();
    await screen.findByText("Production");
    fireEvent.change(screen.getByLabelText("Nom"), { target: { value: "Recette 2" } });
    fireEvent.change(screen.getByLabelText("Espace sur ce serveur"), { target: { value: "ops" } });
    fireEvent.change(screen.getByLabelText(/Jeton d'API/), { target: { value: "orch_x" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter le serveur" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/platform/deploy/targets/"))).toBe(true));
  });
});
