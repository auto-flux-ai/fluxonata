import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HttpConfig } from "./HttpConfig";
import type { GraphNode } from "./types";

vi.mock("../lib", () => ({ useWsQuery: () => ({ data: { results: [] } }) }));

const node = { id: "h", type: "http_public", name: "Appel", method: "GET", mode: "test" } as unknown as GraphNode;

describe("Requête HTTP sans authentification", () => {
  it("demande une adresse et ne propose ni connexion ni chemin", () => {
    const onUpdate = vi.fn();
    render(<HttpConfig node={node} onUpdate={onUpdate} open />);
    expect(screen.queryByLabelText("Connexion (service HTTP)")).toBeNull();
    expect(screen.queryByLabelText("Chemin")).toBeNull();
    fireEvent.change(screen.getByLabelText("Adresse (URL)"), { target: { value: "https://api.exemple.fr/v1/x" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ url: "https://api.exemple.fr/v1/x" });
  });

  it("garde la méthode, les en-têtes, le corps et le mode, comme l'étape avec connexion", () => {
    render(<HttpConfig node={{ ...node, method: "POST" } as GraphNode} onUpdate={vi.fn()} open />);
    expect(screen.getByLabelText("Méthode")).toHaveValue("POST");
    expect(screen.getByLabelText("En-têtes (JSON)")).toBeTruthy();
    expect(screen.getByLabelText("Corps (JSON ou texte)")).toBeTruthy();
    expect((screen.getByLabelText("Mode") as HTMLSelectElement).value).toBe("test");
  });

  it("l'étape avec connexion reste inchangée (connexion et chemin)", () => {
    render(<HttpConfig node={{ ...node, type: "http" } as GraphNode} onUpdate={vi.fn()} />);
    expect(screen.getByLabelText("Connexion (service HTTP)")).toBeTruthy();
    expect(screen.getByLabelText("Chemin")).toBeTruthy();
    expect(screen.queryByLabelText("Adresse (URL)")).toBeNull();
  });
});
