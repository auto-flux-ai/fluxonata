import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../context";
import { ConnectionsPage } from "./ConnectionsPage";

const api = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => api(...a) }));

const ITOP = {
  slug: "itop",
  name: "iTop",
  category: "Tickets",
  description: "d",
  operations: [],
  connection: {
    kind: "basic",
    config: { base_url: "https://VOTRE-ITOP", username: "rest.api" },
    setup: "Mot de passe d'un compte iTop.",
    also: [
      {
        kind: "api_key",
        label: "iTop (jeton)",
        config: { base_url: "https://VOTRE-ITOP", in: "header", name: "Auth-Token", prefix: "" },
        setup: "Jeton personnel iTop (portée REST/JSON).",
      },
    ],
  },
};

function show() {
  api.mockImplementation(async (path: string) => {
    if (path.endsWith("/connections/")) return { results: [] };
    if (path.endsWith("/secrets/")) return { results: [] };
    if (path.endsWith("/integrations/")) return { results: [ITOP] };
    return {};
  });
  const ctx = { workspace: { slug: "team-a" }, can: () => true } as unknown as Ctx;
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AppContext.Provider value={ctx}>
        <MemoryRouter>
          <ConnectionsPage />
        </MemoryRouter>
      </AppContext.Provider>
    </QueryClientProvider>,
  );
}

describe("Connexions : variante d'un service connu (jeton)", () => {
  beforeEach(() => {
    api.mockReset();
  });

  it("le service propose deux tuiles : mot de passe et jeton, la seconde préremplit une clé d'API dans l'en-tête Auth-Token", async () => {
    show();
    await userEvent.click(await screen.findByRole("button", { name: /Nouvelle connexion/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Service iTop" })).toBeTruthy();
    await userEvent.click(within(dialog).getByRole("button", { name: "Service iTop (jeton)" }));
    expect(within(dialog).getByText("Jeton personnel iTop (portée REST/JSON).")).toBeTruthy();
    expect((within(dialog).getByLabelText("Nom lisible") as HTMLInputElement).value).toBe("iTop (jeton)");
    expect((within(dialog).getByLabelText("Identifiant technique") as HTMLInputElement).value).toBe("itop");
  });

  it("la tuile principale garde le mot de passe", async () => {
    show();
    await userEvent.click(await screen.findByRole("button", { name: /Nouvelle connexion/ }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Service iTop" }));
    expect(within(dialog).getByText("Mot de passe d'un compte iTop.")).toBeTruthy();
  });
});
