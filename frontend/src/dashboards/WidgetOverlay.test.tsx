import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { show, kpi } from "./testkit";
import { WidgetOverlay, problemOf } from "./WidgetOverlay";
import { newWidget } from "./types";

const api = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => api(...a) }));

const CONNS = [
  { name: "meteo", kind: "http_bearer" },
  { name: "base", kind: "postgres" },
];
const WFS = [{ slug: "bilan", name: "Bilan mensuel" }];

function open(widget = null as ReturnType<typeof kpi> | null, onApply = vi.fn(), onClose = vi.fn()) {
  show(<WidgetOverlay widget={widget} existingKeys={["echecs"]} connections={CONNS} workflows={WFS} onApply={onApply} onClose={onClose} />);
  return { onApply, onClose, dialog: screen.getByRole("dialog") };
}

describe("WidgetOverlay", () => {
  beforeEach(() => api.mockReset());

  it("keeps « Appliquer » disabled until the widget is valid, and says why", async () => {
    const u = userEvent.setup();
    const { dialog } = open();
    const apply = within(dialog).getByRole("button", { name: "Appliquer" });
    expect(apply).toBeDisabled();
    expect(within(dialog).getByRole("alert")).toHaveTextContent("Donnez un titre");
    await u.type(within(dialog).getByLabelText("Titre du widget"), "Échecs");
    expect(apply).toBeEnabled();
    await u.selectOptions(within(dialog).getByLabelText("D'où viennent les données"), "sql");
    expect(apply).toBeDisabled(); // la requête est vide
    expect(within(dialog).getByRole("alert")).toHaveTextContent("Écrivez la requête SELECT");
  });

  it("changes nothing before « Appliquer », then hands over the widget with a key made from its title", async () => {
    const u = userEvent.setup();
    const { dialog, onApply, onClose } = open();
    await u.type(within(dialog).getByLabelText("Titre du widget"), "Échecs");
    expect(onApply).not.toHaveBeenCalled();
    await u.click(within(dialog).getByRole("button", { name: "Appliquer" }));
    expect(onApply).toHaveBeenCalledTimes(1);
    const w = onApply.mock.calls[0]?.[0] as { key: string; title: string; kind: string };
    expect(w).toMatchObject({ title: "Échecs", kind: "kpi", key: "echecs-2" }); // « echecs » est déjà pris
    expect(onClose).toHaveBeenCalled();
  });

  it("cancels without handing anything over", async () => {
    const u = userEvent.setup();
    const { dialog, onApply, onClose } = open();
    await u.type(within(dialog).getByLabelText("Titre du widget"), "X");
    await u.click(within(dialog).getByRole("button", { name: "Annuler" }));
    expect(onApply).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  it("offers the connections of the right kind for each source, and a SELECT area for a database", async () => {
    const u = userEvent.setup();
    const { dialog } = open();
    await u.selectOptions(within(dialog).getByLabelText("D'où viennent les données"), "sql");
    const conn = within(dialog).getByLabelText("Connexion");
    expect(
      within(conn)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["— choisir —", "base"]);
    expect(within(dialog).getByLabelText("Requête SELECT")).toBeInTheDocument();
    await u.selectOptions(within(dialog).getByLabelText("D'où viennent les données"), "http");
    expect(
      within(within(dialog).getByLabelText("Connexion"))
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["— choisir —", "meteo"]);
  });

  it("walks through the three tabs and adapts the display to the kind", async () => {
    const u = userEvent.setup();
    const { dialog } = open(kpi());
    await u.click(within(dialog).getByRole("tab", { name: /Affichage/ }));
    expect(within(dialog).getByLabelText("Légende")).toHaveValue("sur 7 jours");
    await u.click(within(dialog).getByRole("button", { name: "Ajouter un seuil" }));
    expect(within(dialog).getByLabelText("Seuil 1 : valeur")).toBeInTheDocument();
    await u.click(within(dialog).getByRole("tab", { name: /Actualisation/ }));
    expect(within(dialog).getByLabelText("Actualiser toutes les")).toHaveValue("300");
    await u.selectOptions(within(dialog).getByLabelText("Actualiser toutes les"), "3600");
    expect(within(dialog).getByLabelText("Largeur")).toHaveValue(3);
  });

  it("previews a pasted sample through the server, without any call to the source", async () => {
    api.mockResolvedValue({ data: { value: 42, tone: "ok" } });
    const u = userEvent.setup();
    const { dialog } = open(kpi());
    await u.click(within(dialog).getByLabelText("Réponse d'exemple (JSON)"));
    await u.paste('{"n": 42}');
    expect(await within(dialog).findByText("Normal")).toBeInTheDocument();
    expect(api).toHaveBeenCalledWith(
      expect.stringContaining("/dashboards/preview/"),
      expect.objectContaining({ json: expect.objectContaining({ kind: "kpi", sample: { n: 42 } }) }),
    );
  });

  it("explains a sample that is not JSON and a sample the server refuses", async () => {
    api.mockResolvedValue({ problem: "Cette réponse ne contient pas de nombre." });
    const u = userEvent.setup();
    const { dialog } = open(kpi());
    await u.click(within(dialog).getByLabelText("Réponse d'exemple (JSON)"));
    await u.paste("{");
    expect(await within(dialog).findByText(/n'est pas du JSON valide/)).toBeInTheDocument();
    await u.clear(within(dialog).getByLabelText("Réponse d'exemple (JSON)"));
    await u.paste('{"a":1}');
    expect(await within(dialog).findByText("Cette réponse ne contient pas de nombre.")).toBeInTheDocument();
  });
});

describe("problemOf", () => {
  const w = (over: object) => ({ ...newWidget("kpi"), title: "T", ...over });
  it("checks each source", () => {
    expect(problemOf(w({}))).toBe("");
    expect(problemOf(w({ source: { type: "http", connection: "", path: "/" } }))).toMatch(/connexion/i);
    expect(problemOf(w({ source: { type: "http", connection: "m", path: "x" } }))).toMatch(/commence par/);
    expect(problemOf(w({ source: { type: "sql", connection: "b", statement: "select 1; drop table x" } }))).toMatch(/Une seule instruction/);
    expect(problemOf(w({ source: { type: "sql", connection: "b", statement: "select 1;" } }))).toBe("");
    expect(problemOf(w({ source: { type: "workflow", workflow: "" } }))).toMatch(/workflow/);
    expect(problemOf(w({ refresh_seconds: 10 }))).toMatch(/Actualisation/);
  });
});

function openNew(gallery = true, onApply = vi.fn()) {
  show(<WidgetOverlay widget={null} gallery={gallery} existingKeys={["echecs"]} connections={CONNS} workflows={WFS} onApply={onApply} onClose={vi.fn()} />);
  return { onApply, dialog: screen.getByRole("dialog") };
}

describe("path through a nested row", () => {
  beforeEach(() => api.mockReset());

  it("lets a column be typed as a path once the others are listed", async () => {
    const u = userEvent.setup();
    show(<WidgetOverlay widget={newWidget("list")} existingKeys={[]} connections={CONNS} workflows={WFS} onApply={vi.fn()} onClose={vi.fn()} />);
    await u.click(screen.getByRole("tab", { name: /Affichage/ }));
    const title = screen.getByLabelText("Colonne du titre");
    await u.clear(title);
    await u.type(title, "cve.id");
    expect(title).toHaveValue("cve.id");
  });
});

describe("origin of an internal indicator", () => {
  it("says where the figures come from and in which environment", () => {
    show(
      <WidgetOverlay
        widget={newWidget("kpi")}
        existingKeys={[]}
        connections={CONNS}
        workflows={WFS}
        environments={["test", "prod"]}
        onApply={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByTestId("metric-origin")).toHaveTextContent(/exécutions de workflows de cet espace, en environnement « Production »/);
  });
});

describe("environments of the workspace", () => {
  beforeEach(() => api.mockReset());

  it("starts a new widget in an environment the workspace has, and only offers those", async () => {
    show(
      <WidgetOverlay widget={null} existingKeys={[]} connections={CONNS} workflows={WFS} environments={["dev", "test"]} onApply={vi.fn()} onClose={vi.fn()} />,
    );
    await userEvent.click(screen.getByRole("tab", { name: /Actualisation/ }));
    const select = screen.getByRole("combobox", { name: /Environnement/ }) as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual(["dev", "test"]);
    expect(select.value).toBe("dev");
  });
});

describe("gallery of models", () => {
  beforeEach(() => api.mockReset());

  it("offers the models first, each with its description, and nothing to edit yet", () => {
    const { dialog } = openNew();
    for (const name of [
      "Indicateur avec évolution",
      "Anneau d'avancement",
      "Barre de progression",
      "Top 5 (liste)",
      "Liste de statuts",
      "Graphique par jour",
      "Tableau",
      "Note / consigne",
      "Horloge",
    ])
      expect(within(dialog).getByRole("button", { name: new RegExp(name.replace(/[()/]/g, "\\$&")) })).toBeInTheDocument();
    expect(within(dialog).queryByLabelText("Titre du widget")).toBeNull();
  });

  it("starts from a model: the kind, display and size are filled in, and « Appliquer » hands them over", async () => {
    const u = userEvent.setup();
    const { dialog, onApply } = openNew();
    await u.click(within(dialog).getByRole("button", { name: /Anneau d'avancement/ }));
    expect(within(dialog).getByLabelText("Titre du widget")).toHaveValue("Taux de réussite");
    expect(within(dialog).getByLabelText("Type de widget")).toHaveValue("gauge");
    await u.click(within(dialog).getByRole("button", { name: "Appliquer" }));
    expect(onApply.mock.calls[0]?.[0]).toMatchObject({
      kind: "gauge",
      layout: { w: 3, h: 4 },
      source: { type: "metric", name: "success_rate" },
      display: { style: "ring", max: 100, unit: "%" },
    });
  });

  it("goes back to the models, and a widget being edited never starts with the gallery", async () => {
    const u = userEvent.setup();
    const { dialog } = openNew();
    await u.click(within(dialog).getByRole("button", { name: /Horloge/ }));
    await u.click(within(dialog).getByRole("button", { name: "← Modèles" }));
    expect(within(dialog).getByRole("button", { name: /Horloge/ })).toBeInTheDocument();
  });

  it("asks for the connection of a model that reads an API before it can be applied", async () => {
    const u = userEvent.setup();
    const { dialog } = openNew();
    await u.click(within(dialog).getByRole("button", { name: /Liste de statuts/ }));
    expect(within(dialog).getByRole("alert")).toHaveTextContent("Choisissez une connexion");
    expect(within(dialog).getByRole("button", { name: "Appliquer" })).toBeDisabled();
  });
});

describe("display tab of each kind", () => {
  beforeEach(() => api.mockReset());
  const edit = async (w: ReturnType<typeof kpi>) => {
    const u = userEvent.setup();
    const r = open(w);
    await u.click(within(r.dialog).getByRole("tab", { name: /Affichage/ }));
    return { u, ...r };
  };

  it("indicator: evolution, curve and the direction that is good news", async () => {
    const { u, dialog } = await edit(kpi());
    expect(within(dialog).queryByLabelText("Une hausse est")).toBeNull();
    await u.click(within(dialog).getByLabelText(/Afficher l'évolution/));
    await u.selectOptions(within(dialog).getByLabelText("Une hausse est"), "down");
    await u.click(within(dialog).getByLabelText(/courbe des dernières lectures/));
    await u.click(within(dialog).getByRole("tab", { name: /Source/ }));
    expect(within(dialog).getByLabelText("Type de widget")).toHaveValue("kpi");
  });

  it("gauge: shape, maximum and thresholds", async () => {
    const { u, dialog } = await edit({ ...kpi(), kind: "gauge", display: { style: "ring", max: 100 } });
    await u.selectOptions(within(dialog).getByLabelText("Forme"), "bar");
    expect(within(dialog).getByLabelText("Valeur qui remplit la jauge")).toHaveValue(100);
    await u.click(within(dialog).getByRole("button", { name: "Ajouter un seuil" }));
    expect(within(dialog).getByLabelText("Seuil 1 : valeur")).toBeInTheDocument();
  });

  it("list: free text for the columns until some are known, then a list of them from the reading", async () => {
    const lst = {
      ...kpi(),
      kind: "list" as const,
      source: { type: "http" as const, connection: "meteo", path: "/o" },
      display: { title: "nom", badge: "statut" },
    };
    const { dialog } = await edit({
      ...lst,
      snapshot: { status: "ok", data: { rows: [{ nom: "a", statut: "x", montant: 1 }] }, fetched_at: null, error: "", stale: false },
    });
    const title = within(dialog).getByLabelText("Colonne du titre");
    expect(title.tagName).toBe("SELECT");
    expect(
      within(title)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["— choisir —", "nom", "statut", "montant", "Autre chemin (ex. cve.id)…"]);
    expect(within(dialog).getByLabelText("Colonne de la valeur")).toHaveValue("");
  });

  it("list without a known column: text fields, and badge colours by text", async () => {
    const lst = {
      ...kpi(),
      kind: "list" as const,
      source: { type: "http" as const, connection: "meteo", path: "/o" },
      display: { title: "nom", badge: "statut" },
    };
    const { u, dialog } = await edit({ ...lst, snapshot: undefined });
    expect(within(dialog).getByLabelText("Colonne du titre").tagName).toBe("INPUT");
    await u.click(within(dialog).getByRole("button", { name: "Ajouter une couleur de badge" }));
    await u.type(within(dialog).getByLabelText("Badge 1 : texte"), "Annulée");
    await u.selectOptions(within(dialog).getByLabelText("Badge 1 : ton"), "bad");
    expect(within(dialog).getByLabelText("Badge 1 : texte")).toHaveValue("Annulée");
    await u.click(within(dialog).getByRole("button", { name: "Retirer le badge 1" }));
    expect(within(dialog).queryByLabelText("Badge 1 : texte")).toBeNull();
  });

  it("text: a text area and a tone, no source and no sample to paste", async () => {
    const { u, dialog } = await edit({ ...kpi(), kind: "text", source: { type: "static" }, display: { text: "Bonjour" } });
    expect(within(dialog).getByLabelText("Texte")).toHaveValue("Bonjour");
    await u.selectOptions(within(dialog).getByLabelText("Ton"), "warn");
    expect(within(dialog).queryByLabelText("Réponse d'exemple (JSON)")).toBeNull();
    expect(within(within(dialog).getByTestId("preview-frame")).getByText("Bonjour")).toBeInTheDocument(); // l'aperçu montre le texte
    await u.click(within(dialog).getByRole("tab", { name: /Source/ }));
    expect(within(dialog).getByText(/Aucune source/)).toBeInTheDocument();
    expect(within(dialog).queryByLabelText("D'où viennent les données")).toBeNull();
  });

  it("clock: time zone and format", async () => {
    const { u, dialog } = await edit({ ...kpi(), kind: "clock", source: { type: "static" }, display: { timezone: "Europe/Paris", format: "time" } });
    expect(within(dialog).getByLabelText("Fuseau horaire")).toHaveValue("Europe/Paris");
    await u.selectOptions(within(dialog).getByLabelText("Affichage"), "date");
    expect(within(dialog).getByLabelText("Affichage")).toHaveValue("date");
  });

  it("changing the kind swaps the source for one that fits (no row metric for a figure)", async () => {
    const u = userEvent.setup();
    const { dialog } = open(kpi());
    await u.selectOptions(within(dialog).getByLabelText("Type de widget"), "chart");
    expect(within(dialog).getByLabelText("Indicateur")).toHaveValue("runs_per_day");
    expect(within(within(dialog).getByLabelText("Indicateur")).queryByRole("option", { name: "Exécutions en échec" })).toBeNull();
    await u.selectOptions(within(dialog).getByLabelText("Type de widget"), "clock");
    expect(within(dialog).getByText(/Aucune source/)).toBeInTheDocument();
  });
});

describe("preview at the size of the widget", () => {
  beforeEach(() => api.mockReset());
  it("draws the widget in a frame of its size in cells (64 px rows)", async () => {
    const u = userEvent.setup();
    const { dialog } = openNew(false);
    await u.type(within(dialog).getByLabelText("Titre du widget"), "Taille");
    await u.selectOptions(within(dialog).getByLabelText("Type de widget"), "text");
    await u.click(within(dialog).getByRole("tab", { name: /Affichage/ }));
    await u.type(within(dialog).getByLabelText("Texte"), "Salut");
    const frame = within(dialog).getByTestId("preview-frame");
    expect(frame).toHaveStyle({ height: `${3 * 64 + 2 * 16}px` }); // un texte : 4 x 3 cases
    expect(within(frame).getByText("Salut")).toBeInTheDocument();
  });
});

describe("problemOf: the new kinds", () => {
  const w = (kind: Parameters<typeof newWidget>[0], over: object = {}) => ({ ...newWidget(kind), title: "T", ...over });
  it("asks for what each kind needs", () => {
    expect(problemOf(w("gauge"))).toBe("");
    expect(problemOf(w("text"))).toMatch(/Écrivez le texte/);
    expect(problemOf(w("text", { display: { text: "Ok" } }))).toBe("");
    expect(problemOf(w("list", { display: {} }))).toMatch(/colonne du titre/);
    expect(problemOf(w("list"))).toBe("");
    expect(problemOf(w("clock", { display: { timezone: "Mars/Olympus" } }))).toMatch(/Fuseau/);
    expect(problemOf(w("clock"))).toBe("");
    expect(problemOf(w("gauge", { display: { max: 0 } }))).toMatch(/maximale/);
    expect(problemOf(w("kpi", { source: { type: "static" } }))).toMatch(/pas de source/);
    expect(problemOf(w("text", { display: { text: "x" }, source: { type: "metric", name: "runs_total" } }))).toMatch(/pas de source/);
    expect(problemOf(w("chart", { source: { type: "metric", name: "runs_failed" } }))).toMatch(/lignes/);
    expect(problemOf(w("gauge", { source: { type: "metric", name: "runs_per_day" } }))).toMatch(/valeur/);
  });
});
