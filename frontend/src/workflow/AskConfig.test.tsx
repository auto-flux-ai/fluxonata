import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AskConfig } from "./AskConfig";
import type { GraphNode } from "./types";

vi.mock("../api", () => ({
  api: () =>
    Promise.resolve({
      results: [
        { slug: "diag", name: "Diagnostic réseau", latest_version: { version: "1.2.0" } },
        { slug: "brouillon", name: "Brouillon", latest_version: null },
        { slug: "modele", name: "Modèle", is_template: true, latest_version: { version: "1.0.0" } },
      ],
    }),
}));
vi.mock("../context", () => ({ useApp: () => ({ workspace: { slug: "demo" } }) }));

const base = { id: "q", type: "ask", name: "Question" } as unknown as GraphNode;
function show(node = base, onUpdate = vi.fn()) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AskConfig node={node} onUpdate={onUpdate} />
    </QueryClientProvider>,
  );
  return onUpdate;
}

describe("Configuration de l'étape Formulaire", () => {
  it("ne propose que les formulaires publiés (ni brouillon, ni modèle) et mémorise le choix comme référence", async () => {
    const onUpdate = show();
    expect(await screen.findByRole("option", { name: "Diagnostic réseau (v1.2.0)" })).toBeTruthy();
    expect(screen.queryByRole("option", { name: /Brouillon/ })).toBeNull();
    expect(screen.queryByRole("option", { name: /Modèle/ })).toBeNull();
    fireEvent.change(screen.getByLabelText("Formulaire à afficher"), { target: { value: "diag" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ form: { ref: { form: "diag" } } });
  });

  it("saisit le titre et l'introduction", () => {
    const onUpdate = show();
    fireEvent.change(screen.getByLabelText("Titre de la question"), { target: { value: "Quel symptôme ?" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ title: "Quel symptôme ?" });
    fireEvent.change(screen.getByLabelText("Texte d'introduction (facultatif)"), { target: { value: "Bonjour" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ intro: "Bonjour" });
  });

  it("autorise le retour par défaut et permet de l'interdire", () => {
    const onUpdate = show();
    const box = screen.getByLabelText("Permettre le retour en arrière à cette question");
    expect(box).toBeChecked();
    fireEvent.click(box);
    expect(onUpdate).toHaveBeenLastCalledWith({ allow_back: false });
  });
});
