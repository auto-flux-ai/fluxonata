import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../context";
import { ConnectionsPage } from "./ConnectionsPage";

const api = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => api(...a) }));

const PUBLIC = {
  id: 7,
  name: "nvd",
  label: "NVD",
  kind: "http_none",
  environment: null,
  config: { base_url: "https://services.nvd.nist.gov" },
  secret: null,
  secret_provider: null,
  last_test_ok: null,
  last_test_at: null,
  last_test_message: "",
};

function show(existing: object[] = []) {
  api.mockImplementation(async (path: string, opts?: { method?: string; json?: unknown }) => {
    if (typeof path !== "string") return {}; // a query started without a path (the wizard's lookups): nothing to answer
    if (opts?.json !== undefined && opts.method !== "PATCH") return { ...PUBLIC, ...(opts.json as object) };
    if (path.endsWith("/connections/")) return { results: existing };
    if (path.endsWith("/secrets/")) return { results: [] };
    if (path.endsWith("/integrations/")) return { results: [] };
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

describe("Connexions : service public (sans authentification)", () => {
  beforeEach(() => api.mockReset());

  it("se crée sans étape de secret et n'envoie aucun secret", async () => {
    const u = userEvent.setup();
    show();
    await u.click(await screen.findByRole("button", { name: /Nouvelle connexion/ }));
    const dialog = await screen.findByRole("dialog");
    await u.click(within(dialog).getByLabelText(/sans authentification/));
    await u.click(within(dialog).getByRole("button", { name: "Continuer" }));
    await u.type(within(dialog).getByLabelText("Nom lisible"), "NVD");
    await u.type(within(dialog).getByLabelText("Identifiant technique"), "nvd");
    await u.type(within(dialog).getByLabelText("Adresse du service"), "https://services.nvd.nist.gov");
    expect(within(dialog).getByText(/Aucun jeton ni clé n'est envoyé/)).toBeInTheDocument();
    await u.click(within(dialog).getByRole("button", { name: "Enregistrer la connexion" }));
    const post = api.mock.calls.find(
      (c) => (c[1] as { method?: string } | undefined)?.method !== "PATCH" && (c[1] as { json?: unknown } | undefined)?.json !== undefined,
    );
    if (!post) throw new Error("aucune création envoyée");
    const sent = (post[1] as { json: Record<string, unknown> }).json;
    expect(sent).toMatchObject({ kind: "http_none", name: "nvd", config: { base_url: "https://services.nvd.nist.gov" } });
    expect(Object.keys(sent).filter((k) => k.startsWith("secret"))).toEqual([]);
  });

  it("ne propose aucun choix de secret à la modification", async () => {
    const u = userEvent.setup();
    show([PUBLIC]);
    await u.click(await screen.findByRole("button", { name: "Modifier la connexion NVD" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Service public : aucun secret n'est envoyé.")).toBeInTheDocument();
    expect(within(dialog).queryByText(/secret existant|Nouveau secret/i)).toBeNull();
  });
});
