import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../../context";
import { DefinitionForm } from "../DefinitionForm";
import { visibleState } from "../logic";
import type { FormDefinition } from "../types";
import { Chart } from "./Chart";
import { ChartProperties, parseRows } from "./ChartProperties";
import type { ChartKind } from "./model";

const rows = [
  { mois: "Jan", ventes: 3, couts: 2 },
  { mois: "Fév", ventes: 5, couts: 4 },
  { mois: "Mar", ventes: 4, couts: 6 },
];
const kinds: ChartKind[] = ["bar", "line", "scatter", "pie", "radar"];

describe("Chart", () => {
  it.each(kinds)("draws a %s chart as an image with a description and the same numbers as a table", (kind) => {
    const scatter = kind === "scatter";
    const { container } = render(
      <Chart config={{ kind, x: scatter ? "couts" : "mois", y: scatter || kind === "pie" ? ["ventes"] : ["ventes", "couts"] }} data={rows} title="Ventes" />,
    );
    expect(screen.getByRole("img", { name: /\d/ })).toBeInTheDocument(); // le nom de l'image résume le graphique
    expect(screen.getByText("Ventes")).toBeInTheDocument();
    expect(container.querySelectorAll("svg title").length).toBeGreaterThan(0); // une infobulle par marque
    expect(container.querySelector("details table")).not.toBeNull();
    expect(container.querySelector("script, foreignObject")).toBeNull();
  });
  it("shows a legend only when there is more than one series (or a pie)", () => {
    const { container, rerender } = render(<Chart config={{ kind: "bar", x: "mois", y: ["ventes"] }} data={rows} />);
    expect(container.querySelector(".ch-legend")).toBeNull();
    rerender(<Chart config={{ kind: "bar", x: "mois", y: ["ventes", "couts"] }} data={rows} />);
    expect(within(container.querySelector(".ch-legend") as HTMLElement).getAllByRole("listitem")).toHaveLength(2);
    rerender(<Chart config={{ kind: "pie", x: "mois", y: ["ventes"] }} data={rows} />);
    expect(within(container.querySelector(".ch-legend") as HTMLElement).getAllByRole("listitem")).toHaveLength(3);
  });
  it("puts the unit and the exact values in the tooltips and the table", () => {
    const { container } = render(<Chart config={{ kind: "bar", x: "mois", y: ["ventes"], unit: "k€" }} data={rows} />);
    expect(container.querySelector("rect title")?.textContent).toBe("Jan · ventes : 3 k€");
    expect(within(container.querySelector("details table") as HTMLElement).getByRole("rowheader", { name: "Fév" })).toBeInTheDocument();
  });
  it("draws a stacked bar, a ring and a lone slice without failing", () => {
    const { container, rerender } = render(<Chart config={{ kind: "bar", x: "mois", y: ["ventes", "couts"], stacked: true }} data={rows} />);
    expect(container.querySelectorAll("rect.ch-mark")).toHaveLength(6);
    rerender(<Chart config={{ kind: "pie", donut: true, x: "mois", y: ["ventes"] }} data={[{ mois: "seul", ventes: 7 }]} />);
    expect(container.querySelectorAll("path.ch-slice")).toHaveLength(1);
    expect(container.querySelector("path.ch-slice")?.getAttribute("d")).not.toContain("NaN");
  });
  it("lets the workflow's rows replace the ones written in the form", () => {
    render(<Chart config={{ kind: "bar", x: "a", y: ["b"], rows: [{ a: "écrit", b: 1 }] }} data={[{ a: "calculé", b: 2 }]} />);
    expect(screen.getByRole("rowheader", { name: "calculé", hidden: true })).toBeInTheDocument();
    expect(screen.queryByRole("rowheader", { name: "écrit", hidden: true })).toBeNull();
  });
  it("says why there is nothing to draw", () => {
    render(<Chart config={{ kind: "bar" }} data={[]} title="Vide" />);
    expect(screen.getByRole("status")).toHaveTextContent("Vide : Aucune donnée à afficher.");
  });
  it("shows text and numbers from the data as text, never as markup or script", () => {
    const evil = '<img src=x onerror="window.__pwned=1"><script>window.__pwned=1</script>';
    const { container } = render(<Chart config={{ kind: "bar", x: "a", y: ["b"] }} data={[{ a: evil, b: 1 }]} title={evil} />);
    expect(container.querySelector("img, script")).toBeNull();
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
    expect(container.textContent).toContain("<img src=x");
  });
  it("tells when it cut the rows", () => {
    render(<Chart config={{ kind: "bar", x: "a", y: ["b"] }} data={Array.from({ length: 250 }, (_, i) => ({ a: String(i), b: i }))} />);
    expect(screen.getByText(/premières lignes/)).toBeInTheDocument();
  });
});

const definition: FormDefinition = {
  version: 1,
  sections: [
    {
      id: "s",
      title: "S",
      fields: [
        { key: "g", type: "chart", label: "Courbe", chart: { kind: "line", x: "a", y: ["b"], rows: [{ a: "fixe", b: 1 }] } },
        { key: "note", type: "text", label: "Note" },
      ],
    },
  ],
};
function Harness({ values: initial }: { values: Record<string, unknown> }) {
  const [values, setValues] = useState(initial);
  return (
    <>
      <DefinitionForm definition={definition} values={values} onChange={setValues} />
      <output aria-label="envoi">{JSON.stringify(visibleState(definition, values).kept)}</output>
    </>
  );
}

describe("a chart in a form", () => {
  it("is drawn from the form's rows, or from the values the workflow gave, and is never part of what is sent", async () => {
    const u = userEvent.setup();
    const { unmount } = render(<Harness values={{}} />);
    expect(screen.getByRole("img")).toBeInTheDocument();
    expect(screen.getByRole("rowheader", { name: "fixe", hidden: true })).toBeInTheDocument();
    unmount();
    render(<Harness values={{ g: [{ a: "calculé", b: 9 }], note: "" }} />);
    expect(screen.getByRole("rowheader", { name: "calculé", hidden: true })).toBeInTheDocument();
    await u.type(screen.getByLabelText("Note"), "ok");
    expect(JSON.parse(screen.getByLabelText("envoi").textContent ?? "{}")).toEqual({ note: "ok" });
  });
});

describe("ChartProperties", () => {
  it("accepts a list of flat rows and says what is wrong otherwise", () => {
    expect(parseRows("")).toEqual({ rows: [] });
    expect(parseRows('[{"a":1,"b":"x","c":null,"d":true}]')).toEqual({ rows: [{ a: 1, b: "x", c: null, d: true }] });
    expect(parseRows("{")).toEqual({ error: "Ce n'est pas du JSON valide." });
    expect(parseRows('{"a":1}')).toHaveProperty("error");
    expect(parseRows('[{"a":[1]}]')).toHaveProperty("error");
    expect(parseRows(JSON.stringify(Array.from({ length: 201 }, () => ({ a: 1 }))))).toHaveProperty("error");
  });
  it("changes the kind and drops the options that belong to another kind", async () => {
    const u = userEvent.setup();
    let field = { key: "g", type: "chart" as const, label: "G", chart: { kind: "bar" as ChartKind, stacked: true, y: ["a", "b"] } };
    render(
      <ChartProperties
        field={field}
        onChange={(f) => {
          field = f as typeof field;
        }}
      />,
    );
    await u.selectOptions(screen.getByLabelText("Type de graphique"), "pie");
    expect(field.chart).toMatchObject({ kind: "pie", y: ["a"] });
    expect(field.chart).not.toHaveProperty("stacked", true);
  });
  it("stays short: a summary and one button open the window of settings, with a live preview", async () => {
    const u = userEvent.setup();
    render(
      <ChartProperties
        field={{ key: "g", type: "chart", label: "G", chart: { kind: "bar", x: "mois", y: ["v"], rows: [{ mois: "Jan", v: 3 }] } }}
        onChange={() => undefined}
      />,
    );
    expect(screen.getByLabelText("Résumé du graphique")).toHaveTextContent("1 ligne écrite");
    expect(screen.queryByLabelText(/Lignes de données/)).toBeNull();
    await u.click(screen.getByRole("button", { name: "Configurer le graphique" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("tab", { name: /Affichage/ })).toBeInTheDocument();
    expect(within(dialog).getByRole("region", { name: "Aperçu" })).toBeInTheDocument();
    expect(within(dialog).getByRole("img")).toBeInTheDocument();
  });
  it("changes nothing until « Appliquer », and keeps what is typed when the rows are not valid yet", async () => {
    const u = userEvent.setup();
    let calls = 0;
    let field = { key: "g", type: "chart" as const, label: "G", chart: { kind: "bar" as ChartKind } } as import("../types").FormField;
    render(
      <ChartProperties
        field={field}
        onChange={(f) => {
          calls++;
          field = f;
        }}
      />,
    );
    await u.click(screen.getByRole("button", { name: "Configurer le graphique" }));
    await u.click(screen.getByRole("tab", { name: /Données/ }));
    fireEvent.change(screen.getByLabelText(/Lignes de données/), { target: { value: "[{" } });
    expect(screen.getAllByRole("alert")[0]).toHaveTextContent(/JSON/);
    expect(screen.getByRole("button", { name: "Appliquer" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Lignes de données/), { target: { value: '[{"a":1}]' } });
    expect(calls).toBe(0);
    await u.click(screen.getByRole("button", { name: "Appliquer" }));
    expect(calls).toBe(1);
    expect(field.chart?.rows).toEqual([{ a: 1 }]);
  });
  it("offers the options of the kind in the window (ring for a pie, stacked bars for a bar)", async () => {
    const u = userEvent.setup();
    const open = async (kind: ChartKind) => {
      const { unmount } = render(<ChartProperties field={{ key: "g", type: "chart", label: "G", chart: { kind } }} onChange={() => undefined} />);
      await u.click(screen.getByRole("button", { name: "Configurer le graphique" }));
      return unmount;
    };
    let unmount = await open("pie");
    expect(screen.getByLabelText("En anneau")).toBeInTheDocument();
    expect(screen.queryByLabelText("Barres empilées")).toBeNull();
    unmount();
    unmount = await open("bar");
    expect(screen.getByLabelText("Barres empilées")).toBeInTheDocument();
    unmount();
  });
});

describe("a chart whose rows come from a web service", () => {
  const served: FormDefinition = {
    sections: [
      {
        id: "s",
        title: "S",
        fields: [
          {
            key: "g",
            type: "chart",
            label: "Ventes",
            chart: { kind: "bar", x: "a", y: ["b"], rows: [{ a: "fixe", b: 1 }] },
            prefill: { connection: "svc", path: "/ventes?r={region}", params: ["region"], value_path: "data" },
          },
          { key: "region", type: "text", label: "Région" },
        ],
      },
    ],
  };
  it("asks the server once with the form's values, then draws what it answers, and never sends the rows with the form", async () => {
    const lookup = vi.fn().mockResolvedValue([{ a: "reçu", b: 7 }]);
    render(<DefinitionForm definition={served} values={{ region: "eu" }} onChange={() => undefined} lookup={lookup} />);
    expect(await screen.findByRole("rowheader", { name: "reçu", hidden: true })).toBeInTheDocument();
    expect(lookup).toHaveBeenCalledTimes(1);
    expect(lookup).toHaveBeenCalledWith("g", { region: "eu" }, "prefill");
  });
  it("does not ask when the workflow already gave the rows", async () => {
    const lookup = vi.fn().mockResolvedValue([{ a: "reçu", b: 7 }]);
    render(<DefinitionForm definition={served} values={{ g: [{ a: "calculé", b: 9 }] }} onChange={() => undefined} lookup={lookup} />);
    expect(screen.getByRole("rowheader", { name: "calculé", hidden: true })).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 400));
    expect(lookup).not.toHaveBeenCalled();
  });
  it("keeps the written rows and says so when the service cannot be read", async () => {
    const lookup = vi.fn().mockRejectedValue(new Error("La liste n'a pas pu être chargée. Réessayez plus tard."));
    render(<DefinitionForm definition={served} values={{}} onChange={() => undefined} lookup={lookup} />);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("n'a pas pu être chargée"));
    expect(screen.getByRole("rowheader", { name: "fixe", hidden: true })).toBeInTheDocument();
  });
  it("tells the designer, in a preview that cannot call a service, where the rows will come from", () => {
    render(<DefinitionForm definition={served} values={{}} onChange={() => undefined} />);
    expect(screen.getByText(/lit ses lignes depuis « svc »/)).toBeInTheDocument();
  });
});

const ws = { slug: "team-a", name: "Équipe A", role: "designer", permissions: ["view", "edit"], environments: [] };
const ctx = {
  me: { username: "dana", is_platform_admin: false, workspaces: [ws] },
  workspace: ws,
  environment: "test",
  setWorkspace: () => undefined,
  setEnvironment: () => undefined,
  can: () => true,
} as Ctx;

describe("ChartProperties : service", () => {
  it("switches the reading of a service on and off in the window, and applies it", async () => {
    const u = userEvent.setup();
    let field = { key: "g", type: "chart" as const, label: "G", chart: { kind: "bar" as const } } as import("../types").FormField;
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AppContext.Provider value={ctx}>
          <ChartProperties
            field={field}
            connections={["svc"]}
            onChange={(f) => {
              field = f;
            }}
          />
        </AppContext.Provider>
      </QueryClientProvider>,
    );
    await u.click(screen.getByRole("button", { name: "Configurer le graphique" }));
    await u.click(screen.getByRole("tab", { name: /Service web/ }));
    await u.click(screen.getByLabelText("Lignes lues depuis un service web"));
    await u.click(screen.getByRole("button", { name: "Appliquer" }));
    expect(field.prefill).toEqual({ connection: "svc", path: "/" });
  });
});
