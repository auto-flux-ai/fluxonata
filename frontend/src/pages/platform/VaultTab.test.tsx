import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { VaultTab } from "./VaultTab";

const api = vi.fn();
vi.mock("../../api", async (orig) => ({ ...(await orig<typeof import("../../api")>()), api: (...a: unknown[]) => api(...a) }));

const row = (over: Record<string, unknown> = {}) => ({
  name: "principal",
  principal: true,
  address: "https://vault.exemple.org:8200",
  namespace: "",
  kv_mount: "secret",
  base_prefix: "fluxonata",
  auth_mount: "approle",
  role_id: "r",
  secret_id_set: true,
  ca_set: false,
  read_only: false,
  allow_values: true,
  http: false,
  verify_tls: true,
  enabled: true,
  last_test_ok: null,
  last_test_at: null,
  last_test_message: "",
  secrets: { internal: 0, vault: 0 },
  ...over,
});

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <VaultTab />
    </QueryClientProvider>,
  );
}

describe("Coffres HashiCorp Vault (plate-forme)", () => {
  beforeEach(() => {
    api.mockReset();
    api.mockImplementation(async (path: string) => (path === "/platform/vaults/" ? { results: [row()] } : path.endsWith("/grants/") ? { results: [] } : row()));
  });

  it("avertit quand l'adresse est en http, pas en https", async () => {
    show();
    const addr = (await screen.findByLabelText("Adresse de Vault")) as HTMLInputElement;
    await waitFor(() => expect(addr.value).toBe("https://vault.exemple.org:8200")); // la configuration est chargée
    expect(screen.queryByText(/Adresse en http/)).toBeNull();
    await userEvent.clear(addr);
    await userEvent.type(addr, "http://vault.interne:8200");
    expect(screen.getByText(/Adresse en http/)).toBeTruthy();
  });

  it("crée un coffre en copiant la connexion d'un autre, en lecture seule et sans valeurs", async () => {
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Ajouter un coffre" }));
    await userEvent.type(screen.getByLabelText("Nom du coffre"), "ssh-keys");
    await userEvent.selectOptions(screen.getByLabelText("Copier la connexion du coffre"), "principal");
    await userEvent.click(screen.getByRole("button", { name: "Créer" }));
    await waitFor(() =>
      expect(api).toHaveBeenCalledWith("/platform/vaults/", {
        method: "POST",
        json: { name: "ssh-keys", copy_from: "principal", read_only: true, allow_values: false },
      }),
    );
  });

  it("explique un préfixe vide : aucune zone propre", async () => {
    api.mockImplementation(async (path: string) =>
      path === "/platform/vaults/" ? { results: [row({ base_prefix: "" })] } : path.endsWith("/grants/") ? { results: [] } : row({ base_prefix: "" }),
    );
    show();
    expect(await screen.findByText(/aucune zone propre aux espaces/)).toBeTruthy();
  });
});
