import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HttpConfig } from "./HttpConfig";
import type { GraphNode } from "./types";

vi.mock("../lib", () => ({ useWsQuery: () => ({ data: { results: [] } }) }));

const node = { id: "h", type: "http", name: "Appel", method: "GET", mode: "test" } as unknown as GraphNode;
const withJar = (cookie_jar: GraphNode["cookie_jar"]) => ({ ...node, cookie_jar }) as GraphNode;

describe("Étape HTTP : session par cookie", () => {
  it("n'est pas activée par défaut : aucune session, aucun champ de nom", () => {
    render(<HttpConfig node={node} onUpdate={vi.fn()} />);
    expect((screen.getByLabelText("Session par cookie") as HTMLSelectElement).value).toBe("none");
    expect(screen.queryByLabelText(/Nom du jar/)).toBeNull();
  });

  it("choisir « pour ce run » écrit cookie_jar: run, et « Aucune » retire le champ", () => {
    const onUpdate = vi.fn();
    const { rerender } = render(<HttpConfig node={node} onUpdate={onUpdate} />);
    fireEvent.change(screen.getByLabelText("Session par cookie"), { target: { value: "run" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ cookie_jar: "run" });
    rerender(<HttpConfig node={withJar("run")} onUpdate={onUpdate} />);
    expect((screen.getByLabelText("Session par cookie") as HTMLSelectElement).value).toBe("run");
    fireEvent.change(screen.getByLabelText("Session par cookie"), { target: { value: "none" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ cookie_jar: undefined });
  });

  it("un jar à part propose un nom, filtré au format accepté par le serveur", () => {
    const onUpdate = vi.fn();
    render(<HttpConfig node={node} onUpdate={onUpdate} />);
    fireEvent.change(screen.getByLabelText("Session par cookie"), { target: { value: "named" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ cookie_jar: "run:session" });
  });

  it("affiche le nom du jar et n'écrit que des caractères valides", () => {
    const onUpdate = vi.fn();
    render(<HttpConfig node={withJar("run:a")} onUpdate={onUpdate} />);
    expect((screen.getByLabelText("Session par cookie") as HTMLSelectElement).value).toBe("named");
    const input = screen.getByLabelText(/Nom du jar/) as HTMLInputElement;
    expect(input.value).toBe("a");
    fireEvent.change(input, { target: { value: "Session B é!" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ cookie_jar: "run:sessionb" });
  });

  it("signale un nom vide (le serveur refuserait l'étape)", () => {
    render(<HttpConfig node={withJar("run:")} onUpdate={vi.fn()} />);
    expect(screen.getByText(/Indiquez un nom/)).toBeTruthy();
  });

  it("n'existe pas sur l'étape sans authentification (pas de connexion, donc pas de jar)", () => {
    render(<HttpConfig node={{ ...node, type: "http_public" } as GraphNode} onUpdate={vi.fn()} open />);
    expect(screen.queryByLabelText("Session par cookie")).toBeNull();
  });
});
