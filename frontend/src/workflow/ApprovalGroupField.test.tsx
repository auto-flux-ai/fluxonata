import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../context";
import { ApprovalGroupField } from "./ApprovalGroupField";

const api = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => api(...a) }));

function show(value: string | undefined, groups: { name: string; description: string; approvers: number }[]) {
  api.mockResolvedValue({ results: groups });
  const ctx = { workspace: { slug: "team-a" } } as unknown as Ctx;
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AppContext.Provider value={ctx}>
        <ApprovalGroupField value={value} onChange={() => undefined} />
      </AppContext.Provider>
    </QueryClientProvider>,
  );
}

describe("groupe d'approbation d'une étape", () => {
  it("est obligatoire : sans choix, le champ le dit", async () => {
    show(undefined, [{ name: "finance", description: "", approvers: 2 }]);
    expect(await screen.findByRole("option", { name: "finance (2 approbateurs)" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Obligatoire");
  });

  it("prévient quand le groupe choisi n'a aucun approbateur", async () => {
    show("vide", [{ name: "vide", description: "", approvers: 0 }]);
    expect(await screen.findByText(/Aucun membre de ce groupe ne peut approuver/)).toBeInTheDocument();
  });

  it("prévient quand le groupe n'existe plus dans l'espace", async () => {
    show("ancien", [{ name: "finance", description: "", approvers: 1 }]);
    expect(await screen.findByText(/n'existe pas dans l'espace/)).toBeInTheDocument();
  });
});
