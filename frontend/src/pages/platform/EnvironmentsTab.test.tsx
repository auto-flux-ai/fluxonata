import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EnvironmentsTab } from "./EnvironmentsTab";

const rows = (active: string[], busy: Record<string, number> = {}) => ({
  results: ["dev", "test", "prod"].map((k) => ({
    kind: k,
    name: { dev: "Développement", test: "Recette", prod: "Production" }[k],
    active: active.includes(k),
    busy_runs: busy[k] ?? 0,
  })),
});

function setup(active: string[], busy: Record<string, number> = {}) {
  const calls: { method: string; body?: string }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init?: RequestInit) => {
      calls.push({ method: init?.method ?? "GET", body: init?.body as string | undefined });
      return new Response(JSON.stringify(rows(active, busy)), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <EnvironmentsTab />
    </QueryClientProvider>,
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe("Plate-forme → Environnements", () => {
  it("coche ce qui est ouvert et n'enregistre qu'après un changement", async () => {
    setup(["dev", "test", "prod"]);
    const prod = (await screen.findByLabelText("Production")) as HTMLInputElement;
    expect(prod.checked).toBe(true);
    expect((screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("Développement"));
    expect((screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("garde seulement la production et l'annonce", async () => {
    const calls = setup(["dev", "test", "prod"]);
    await screen.findByLabelText("Production");
    fireEvent.click(screen.getByLabelText("Développement"));
    fireEvent.click(screen.getByLabelText("Recette"));
    expect(screen.getByText(/plus de bandeau d'avertissement/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    expect(JSON.parse(calls.find((c) => c.method === "PUT")?.body ?? "{}")).toEqual({ active: ["prod"] });
  });

  it("refuse de tout fermer", async () => {
    setup(["prod"]);
    fireEvent.click(await screen.findByLabelText("Production"));
    expect(screen.getByRole("alert").textContent).toContain("au moins un environnement");
    expect((screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("signale les exécutions en cours d'un environnement", async () => {
    setup(["dev", "test", "prod"], { test: 3 });
    expect(await screen.findByText("3 exécution(s) en cours")).toBeTruthy();
  });
});
