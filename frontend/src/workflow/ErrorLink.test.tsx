import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ErrorLinkSection } from "./ErrorLinkSection";
import { NodePanel } from "./NodePanel";
import { emptyGraph } from "./graphOps";
import type { Graph, GraphEdge, GraphNode } from "./types";

vi.mock("../lib", () => ({
  useWsQuery: () => ({ data: undefined, isError: false, isLoading: false }),
  useWsMutation: () => ({ mutate: vi.fn() }),
}));
vi.mock("./ExprPreview", () => ({ ExprPreview: () => null }));
vi.mock("../context", () => ({ useApp: () => ({ workspace: { slug: "ws" }, can: () => true }) }));

const step = (id: string, type = "script"): GraphNode => ({ id, type, name: `Étape ${id}` }) as GraphNode;

function panel(type: string, edges: GraphEdge[] = [], others = ["b"]) {
  const node = step("a", type);
  const graph = { ...emptyGraph(), nodes: [node, ...others.map((o) => step(o))], edges } as Graph;
  const onConnect = vi.fn();
  render(
    <NodePanel
      graph={graph}
      node={node}
      actions={[]}
      workflows={[]}
      issues={[]}
      editable
      onUpdate={vi.fn()}
      onConnect={onConnect}
      onDisconnect={vi.fn()}
      onRelabel={vi.fn()}
      onDuplicate={vi.fn()}
      onDelete={vi.fn()}
      onOpenScript={vi.fn()}
    />,
  );
  return onConnect;
}

describe("traitement d'erreur d'une étape", () => {
  it("le panneau dit ce qui se passe sans traitement d'erreur et crée directement un lien « En cas d'erreur »", async () => {
    const onConnect = panel("script");
    expect(screen.getByText(/l'échec de cette étape arrête le workflow/)).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Ajouter un traitement d'erreur"), "b");
    expect(onConnect).toHaveBeenCalledWith("b", "error");
  });

  it("une condition n'a pas de traitement d'erreur : ni explication ni choix", () => {
    panel("condition");
    expect(screen.queryByLabelText("Ajouter un traitement d'erreur")).not.toBeInTheDocument();
    expect(screen.queryByText(/l'échec de cette étape arrête le workflow/)).not.toBeInTheDocument();
  });

  it("une étape qui a déjà son lien d'erreur n'en propose pas un second", () => {
    panel("script", [{ from: "a", to: "b", label: "error" }], ["b", "c"]);
    expect(screen.getByText(/Traitement d'erreur défini/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Ajouter un traitement d'erreur")).not.toBeInTheDocument();
  });
});

describe("ErrorLinkSection", () => {
  it("sans étape disponible mais avec des étapes déjà reliées, explique de passer par une jonction", () => {
    render(<ErrorLinkSection hasErrorLink={false} targets={[]} hasLinkedSteps onAdd={vi.fn()} />);
    expect(screen.getByText(/passez par une étape « Jonction »/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Ajouter un traitement d'erreur")).not.toBeInTheDocument();
  });

  it("sans aucune connexion, n'évoque pas le menu des connexions ni la jonction", () => {
    render(<ErrorLinkSection hasErrorLink={false} targets={[step("b")]} hasLinkedSteps={false} onAdd={vi.fn()} />);
    expect(screen.queryByText(/menu de chaque connexion/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Jonction/)).not.toBeInTheDocument();
  });
});
