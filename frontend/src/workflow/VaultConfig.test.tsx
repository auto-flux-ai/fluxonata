import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { GraphNode } from "./types";
import { VaultConfig } from "./VaultConfig";

vi.mock("../lib", () => ({
  useWsQuery: () => ({
    data: {
      results: [
        { name: "principal", mount: "secret", own_prefix: "fluxonata/equipe/", grants: [] },
        { name: "dr", mount: "kv", own_prefix: "x/equipe/", grants: ["kv/partage/*"] },
      ],
    },
  }),
}));

const base = { id: "v", type: "vault", name: "Coffre", vault: "principal", operation: "search", mode: "test" } as unknown as GraphNode;
const wrap = (node: GraphNode, onUpdate = vi.fn()) => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <VaultConfig node={node} onUpdate={onUpdate} />
    </QueryClientProvider>,
  );
  return onUpdate;
};

describe("Configuration du nœud Coffre", () => {
  it("propose les coffres déclarés et change de coffre", () => {
    const onUpdate = wrap(base);
    fireEvent.change(screen.getByLabelText("Coffre"), { target: { value: "dr" } });
    expect(onUpdate).toHaveBeenCalledWith({ vault: "dr", mount: undefined });
    expect(screen.getByText("dr")).toBeTruthy();
  });

  it("recherche par le nom : dossier et texte, sans champ de lecture", () => {
    const onUpdate = wrap(base);
    fireEvent.change(screen.getByLabelText("Le nom contient"), { target: { value: "web" } });
    expect(onUpdate).toHaveBeenCalledWith({ contains: "web" });
    expect(screen.queryByLabelText("Chemin de l'entrée")).toBeNull();
  });

  it("recherche : métadonnées (une paire par ligne), profondeur et jonction des métadonnées", () => {
    const onUpdate = wrap(base);
    fireEvent.change(screen.getByLabelText("Métadonnées égales à (facultatif)"), { target: { value: "GW=true\nzone = A" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ metadata: { GW: "true", zone: "A" } });
    fireEvent.change(screen.getByLabelText("Profondeur (1 à 10, facultatif)"), { target: { value: "3" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ recursive: true, max_depth: 3 });
    fireEvent.click(screen.getByLabelText("Joindre les métadonnées à chaque entrée"));
    expect(onUpdate).toHaveBeenLastCalledWith({ include_metadata: true });
  });

  it("métadonnées d'une entrée et vérification des droits : pas de champ de lecture des clés", () => {
    wrap({ ...base, operation: "metadata" } as GraphNode);
    expect(screen.getByLabelText("Chemin de l'entrée")).toBeTruthy();
    expect(screen.queryByLabelText("Clés à décrire (facultatif)")).toBeNull();
  });

  it("modifier les métadonnées : chemin, paires à poser (une par ligne) et clés à retirer", () => {
    const onUpdate = wrap({ ...base, operation: "set_metadata" } as GraphNode);
    fireEvent.change(screen.getByLabelText("Chemin de l'entrée"), { target: { value: "a/b" } });
    expect(onUpdate).toHaveBeenCalledWith({ path: "a/b" });
    fireEvent.change(screen.getByLabelText("Métadonnées à poser"), { target: { value: "GW=true\nowner = ops" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ metadata_set: { GW: "true", owner: "ops" } });
    fireEvent.change(screen.getByLabelText("Clés à retirer (séparées par des virgules)"), { target: { value: "zone, ancienne" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ metadata_remove: ["zone", "ancienne"] });
    expect(screen.queryByLabelText("Clés à décrire (facultatif)")).toBeNull();
  });

  it("lecture : chemin, clés séparées par des virgules, et rappel qu'aucune valeur n'est en sortie", () => {
    const onUpdate = wrap({ ...base, operation: "read" } as GraphNode);
    fireEvent.change(screen.getByLabelText("Chemin de l'entrée"), { target: { value: "a/b" } });
    expect(onUpdate).toHaveBeenCalledWith({ path: "a/b" });
    fireEvent.change(screen.getByLabelText("Clés à décrire (facultatif)"), { target: { value: "username, password" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ keys: ["username", "password"] });
    expect(screen.getByText(/jamais/i)).toBeTruthy();
  });

  it("le mode test est le choix par défaut", () => {
    wrap({ ...base, mode: undefined } as GraphNode);
    expect((screen.getByLabelText("Mode") as HTMLSelectElement).value).toBe("test");
  });
});
