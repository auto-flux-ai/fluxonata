import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FeedConfig } from "./FeedConfig";
import type { GraphNode } from "./types";

vi.mock("../pages/triggers/FilterEditor", () => ({
  EMPTY_FILTER: { version: 1 },
  FilterEditor: ({ onChange }: { onChange: (f: unknown) => void }) => (
    <button type="button" onClick={() => onChange({ version: 1, rule: { all: [{ field: "title", op: "contains", value: "panne" }] } })}>
      règle
    </button>
  ),
}));

const base = { id: "f", type: "feed", name: "Flux", mode: "test" } as unknown as GraphNode;

describe("Configuration de l'étape Flux RSS / Atom", () => {
  it("saisit l'adresse et le nombre d'éléments", () => {
    const onUpdate = vi.fn();
    render(<FeedConfig node={base} onUpdate={onUpdate} />);
    fireEvent.change(screen.getByLabelText("Adresse du flux"), { target: { value: "https://x.fr/rss" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ url: "https://x.fr/rss" });
    fireEvent.change(screen.getByLabelText("Nombre d'éléments rendus au plus"), { target: { value: "20" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ max_items: 20 });
  });

  it("rend par défaut seulement les éléments retenus, et le mode test est le défaut", () => {
    const onUpdate = vi.fn();
    render(<FeedConfig node={base} onUpdate={onUpdate} />);
    expect(screen.getByLabelText("Ne rendre que les éléments retenus par le filtre")).toBeChecked();
    expect((screen.getByLabelText("Mode") as HTMLSelectElement).value).toBe("test");
    fireEvent.click(screen.getByLabelText("Ne rendre que les éléments retenus par le filtre"));
    expect(onUpdate).toHaveBeenLastCalledWith({ only_matching: false });
  });

  it("enregistre le filtre édité dans l'étape", () => {
    const onUpdate = vi.fn();
    render(<FeedConfig node={base} onUpdate={onUpdate} />);
    fireEvent.click(screen.getByText("règle"));
    expect(onUpdate).toHaveBeenLastCalledWith({ item_filter: { version: 1, rule: { all: [{ field: "title", op: "contains", value: "panne" }] } } });
  });
});
