import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AskPanel } from "./AskPanel";

const api = vi.fn();
vi.mock("../api", () => ({ api: (...a: unknown[]) => api(...a) }));
vi.mock("../context", () => ({ useApp: () => ({ workspace: { slug: "demo" } }) }));

const FORM = { version: 1, sections: [{ id: "s1", title: "Diagnostic", fields: [{ key: "symptome", type: "text", label: "Symptôme", required: true }] }] };
const state = (over = {}) => ({
  pending: { turn: 1, node: "q1", title: "Quel symptôme ?", intro: "Le **contrôle réseau** a répondu.", definition: FORM, prefill: { symptome: "lenteur" } },
  can_back: false,
  history: [],
  ...over,
});

function show(active = true) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AskPanel runId="r1" active={active} />
    </QueryClientProvider>,
  );
}

beforeEach(() => api.mockReset());

describe("Question d'un parcours guidé", () => {
  it("affiche la question, son introduction et le formulaire prérempli", async () => {
    api.mockResolvedValue(state());
    show();
    expect(await screen.findByRole("heading", { name: "Quel symptôme ?" })).toBeTruthy();
    expect(screen.getByText("contrôle réseau")).toBeTruthy();
    expect(screen.getByLabelText(/Symptôme/)).toHaveValue("lenteur");
    expect(screen.queryByRole("button", { name: /Retour/ })).toBeNull();
  });

  it("envoie les réponses avec le numéro de la question", async () => {
    api.mockResolvedValue(state());
    show();
    const field = await screen.findByLabelText(/Symptôme/);
    await userEvent.clear(field);
    await userEvent.type(field, "coupure");
    await userEvent.click(screen.getByRole("button", { name: /Continuer/ }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/workspaces/demo/workflow-runs/r1/ask/", { json: { turn: 1, answers: { symptome: "coupure" } } }));
  });

  it("ne part pas tant qu'un champ obligatoire est vide", async () => {
    api.mockResolvedValue(state({ pending: { ...state().pending, prefill: {} } }));
    show();
    await screen.findByLabelText(/Symptôme/);
    await userEvent.click(screen.getByRole("button", { name: /Continuer/ }));
    expect(api.mock.calls.filter((c) => (c[1] as { json?: unknown } | undefined)?.json).length).toBe(0);
  });

  it("propose le retour quand le serveur le permet, et l'historique des réponses", async () => {
    api.mockResolvedValue(state({ can_back: true, history: [{ turn: 1, node: "q0", title: "Avant", answers: { a: 1 } }] }));
    show();
    const back = await screen.findByRole("button", { name: /Retour/ });
    await userEvent.click(back);
    await waitFor(() => expect(api).toHaveBeenCalledWith("/workspaces/demo/workflow-runs/r1/ask/back/", { method: "POST" }));
    expect(screen.getByText(/Vos réponses précédentes \(1\)/)).toBeTruthy();
  });

  it("annonce que le traitement continue quand aucune question n'est posée", async () => {
    api.mockResolvedValue({ pending: null, can_back: false, history: [] });
    show();
    expect(await screen.findByText(/Le traitement se poursuit/)).toBeTruthy();
  });

  it("ne montre rien à une personne qui n'a pas lancé l'exécution (404) ni quand l'exécution est terminée", async () => {
    api.mockRejectedValue({ status: 404 });
    const { container } = render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AskPanel runId="r1" active />
      </QueryClientProvider>,
    );
    await waitFor(() => expect(api).toHaveBeenCalled());
    expect(container.querySelector(".ask-panel")).toBeNull();
    api.mockReset();
    show(false);
    expect(api).not.toHaveBeenCalled();
  });
});
