import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GuidedRun } from "./GuidedRun";

const api = vi.fn();
vi.mock("../../api", () => ({ api: (...a: unknown[]) => api(...a) }));
vi.mock("../../context", () => ({ useApp: () => ({ workspace: { slug: "demo" } }) }));

const FORM = { version: 1, sections: [{ id: "s1", title: "Diagnostic", fields: [{ key: "symptome", type: "text", label: "Symptôme" }] }] };
const run = (over = {}) => ({
  id: "r1",
  status: "running",
  status_label: "En cours",
  outputs: null,
  error: "",
  current_step: "",
  awaiting_form: false,
  ...over,
});
const ask = (pending: unknown) => ({ pending, can_back: false, history: [] });

function serve(runState: unknown, askState: unknown) {
  api.mockImplementation((path?: string) => Promise.resolve(String(path ?? "").includes("/ask/") ? askState : runState));
}

function show(onRestart = vi.fn()) {
  render(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <GuidedRun runId="r1" onRestart={onRestart} />
      </QueryClientProvider>
    </MemoryRouter>,
  );
  return onRestart;
}

beforeEach(() => api.mockReset());

describe("Parcours guidé dans le catalogue", () => {
  it("affiche la question dans la page, sans quitter le catalogue", async () => {
    serve(run({ awaiting_form: true }), ask({ turn: 1, node: "q1", title: "Quel symptôme ?", intro: "", definition: FORM, prefill: {} }));
    show();
    expect(await screen.findByRole("heading", { name: "Quel symptôme ?" })).toBeTruthy();
    expect(screen.getByLabelText(/Symptôme/)).toBeTruthy();
  });

  it("montre « Traitement en cours » avec l'étape quand aucune question n'est posée", async () => {
    serve(run({ current_step: "Mesurer la liaison" }), ask(null));
    show();
    expect(await screen.findByText("Traitement en cours…")).toBeTruthy();
    expect(await screen.findByText(/Étape : Mesurer la liaison/)).toBeTruthy();
    expect(screen.getByRole("status")).toBeTruthy();
  });

  it("montre le résultat à la fin, et permet de recommencer", async () => {
    serve(run({ status: "succeeded", outputs: { recommandation: "Redémarrez votre poste.", diagnostic: "srv : 120 ms" } }), ask(null));
    const onRestart = show();
    expect(await screen.findByRole("heading", { name: "Terminé" })).toBeTruthy();
    expect(screen.getByText("Redémarrez votre poste.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Recommencer un parcours" }));
    expect(onRestart).toHaveBeenCalled();
    expect(screen.getByRole("link", { name: /Voir le détail/ }).getAttribute("href")).toBe("/executions/r1");
  });

  it("dit pourquoi le parcours s'est arrêté", async () => {
    serve(run({ status: "failed", error: "La mesure a échoué." }), ask(null));
    show();
    expect(await screen.findByRole("heading", { name: "Le parcours s'est arrêté" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("La mesure a échoué.");
  });
});
