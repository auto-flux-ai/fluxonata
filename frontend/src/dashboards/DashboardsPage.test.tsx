import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DashboardPage, DashboardsPage } from "../pages/DashboardsPage";
import { chart, kpi, show } from "./testkit";
import type { Dashboard } from "./types";

const api = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => api(...a) }));

const dash = (over: Partial<Dashboard> = {}): Dashboard => ({
  slug: "ops",
  name: "Exploitation",
  description: "Vue du jour",
  is_home: false,
  published: true,
  for_catalog: false,
  widgets: [kpi(), chart()],
  can_edit: true,
  updated_at: "2026-12-14T10:00:00Z",
  ...over,
});
const calls = (method: string) =>
  api.mock.calls.filter(
    (c) => ((c[1] as { method?: string } | undefined)?.method ?? ((c[1] as { json?: unknown } | undefined)?.json !== undefined ? "POST" : "GET")) === method,
  );

function serve(d: Dashboard = dash()) {
  api.mockImplementation(async (path: string, opts?: { method?: string; json?: unknown }) => {
    if (path.endsWith("/dashboards/") && !opts)
      return {
        results: [
          {
            slug: "ops",
            name: "Exploitation",
            description: "Vue du jour",
            is_home: true,
            published: true,
            for_catalog: true,
            widgets_count: 2,
            tiles: [{ kind: "kpi", x: 0, y: 0, w: 3, h: 3 }],
            updated_at: "2026-12-14T10:00:00Z",
          },
        ],
      };
    if (path.endsWith("/dashboards/") && opts?.json) return dash({ slug: "nouveau", name: (opts.json as { name: string }).name, widgets: [] });
    if (path.endsWith("/dashboards/ops/") && opts?.method === "PUT") return { ...d, ...(opts.json as object) };
    if (path.endsWith("/dashboards/ops/")) return d;
    if (path.endsWith("/connections/")) return { results: [{ name: "meteo", kind: "http_bearer" }] };
    if (path.endsWith("/workflows/")) return { results: [{ slug: "bilan", name: "Bilan" }] };
    return {};
  });
}

describe("DashboardsPage", () => {
  beforeEach(() => {
    api.mockReset();
    serve();
  });

  it("lists the dashboards with their widget count and the one shown on the home page", async () => {
    show(<DashboardsPage />);
    const list = await screen.findByRole("list", { name: "Tableaux de bord" });
    expect(within(list).getByRole("link", { name: "Exploitation" })).toHaveAttribute("href", "/dashboards/ops");
    expect(within(list).getByText("2 widgets")).toBeInTheDocument();
    expect(within(list).getByText("Accueil")).toBeInTheDocument();
    expect(within(list).getByText("Catalogue")).toBeInTheDocument();
  });

  it("removes a dashboard only after a confirmation", async () => {
    const u = userEvent.setup();
    show(<DashboardsPage />);
    await u.click(await screen.findByRole("button", { name: "Supprimer le tableau « Exploitation »" }));
    expect(calls("DELETE")).toHaveLength(0);
    await u.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Supprimer le tableau" }));
    const deletes = calls("DELETE");
    expect(deletes).toHaveLength(1);
    expect(deletes[0]?.[0]).toMatch(/\/dashboards\/ops\/$/);
  });

  it("keeps the dashboard when the confirmation is cancelled", async () => {
    const u = userEvent.setup();
    show(<DashboardsPage />);
    await u.click(await screen.findByRole("button", { name: "Supprimer le tableau « Exploitation »" }));
    await u.click(within(screen.getByRole("dialog")).getByRole("button", { name: /Annuler/ }));
    expect(calls("DELETE")).toHaveLength(0);
  });

  it("creates a dashboard by its name", async () => {
    const u = userEvent.setup();
    show(<DashboardsPage />);
    await u.click(await screen.findByRole("button", { name: "Nouveau tableau de bord" }));
    await u.type(screen.getByLabelText("Nom du tableau"), "Finance");
    await u.click(screen.getByRole("button", { name: "Créer le tableau de bord" }));
    const posts = calls("POST");
    expect(posts).toHaveLength(1);
    const [, opts] = posts[0] as [string, { json: { name: string } }];
    expect(opts.json.name).toBe("Finance");
  });

  it("hides the creation form from a person who may not publish", async () => {
    show(<DashboardsPage />, { can: false });
    await screen.findByRole("list", { name: "Tableaux de bord" });
    expect(screen.queryByLabelText("Nom du tableau")).toBeNull();
    expect(screen.queryByRole("button", { name: /Supprimer le tableau/ })).toBeNull();
  });
});

describe("DashboardPage", () => {
  beforeEach(() => {
    api.mockReset();
    serve();
  });
  const page = (can_edit = true) => {
    serve(dash({ can_edit }));
    return show(<DashboardPage />, { at: "/dashboards/ops", path: "/dashboards/:slug" });
  };

  it("shows the widgets read-only, with « Personnaliser » only for who may edit", async () => {
    page(false);
    expect(await screen.findByRole("heading", { name: "Exploitation" })).toBeInTheDocument();
    expect(screen.getByRole("article", { name: "Échecs" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Personnaliser" })).toBeNull();
  });

  it("customises: renames, moves, removes after a confirmation, and saves explicitly without the snapshots", async () => {
    const u = userEvent.setup();
    page();
    await u.click(await screen.findByRole("button", { name: "Personnaliser" }));
    await u.click(screen.getByRole("tab", { name: /Informations/ }));
    await u.clear(screen.getByLabelText("Nom du tableau"));
    await u.type(screen.getByLabelText("Nom du tableau"), "Ops");
    await u.click(screen.getByLabelText("Afficher sur l'accueil"));
    await u.click(screen.getByRole("tab", { name: /Design/ })); // the grid is the other tab
    const handle = screen.getByRole("button", { name: "Déplacer « Échecs »" });
    handle.focus();
    await u.keyboard("{ArrowDown}{ArrowDown}"); // déplacé de deux rangées au clavier
    await u.click(screen.getByRole("button", { name: "Supprimer « Par jour »" }));
    const confirm = screen.getByRole("dialog");
    expect(within(confirm).getByText(/qu'à l'enregistrement/)).toBeInTheDocument();
    await u.click(within(confirm).getByRole("button", { name: "Retirer le widget" }));
    expect(calls("PUT")).toHaveLength(0); // pas d'enregistrement automatique
    await u.click(screen.getByRole("button", { name: "Enregistrer" }));
    const put = calls("PUT");
    expect(put).toHaveLength(1);
    const [, opts] = put[0] as [string, { json: { name: string; is_home: boolean; widgets: { key: string; snapshot?: unknown }[] } }];
    const sent = opts.json;
    expect(sent).toMatchObject({ name: "Ops", is_home: true });
    expect(sent.widgets.map((w) => w.key)).toEqual(["echecs"]);
    expect(sent.widgets[0]).not.toHaveProperty("snapshot");
    expect((sent.widgets[0] as { layout?: unknown }).layout).toEqual({ x: 0, y: 2, w: 3, h: 2 });
  });

  it("adds a widget through the window and keeps it in the draft", async () => {
    const u = userEvent.setup();
    page();
    await u.click(await screen.findByRole("button", { name: "Personnaliser" }));
    await u.click(screen.getByRole("button", { name: "Ajouter un widget" }));
    const dialog = await screen.findByRole("dialog");
    await u.click(within(dialog).getByRole("button", { name: /Indicateur simple/ })); // la galerie de modèles d'abord
    await u.type(within(dialog).getByLabelText("Titre du widget"), "Durée moyenne");
    await u.click(within(dialog).getByRole("button", { name: "Appliquer" }));
    expect(screen.getByRole("article", { name: "Durée moyenne" })).toBeInTheDocument();
  });

  it("starts a widget from a model of the gallery, with its kind, display and size filled in", async () => {
    const u = userEvent.setup();
    page();
    await u.click(await screen.findByRole("button", { name: "Personnaliser" }));
    await u.click(screen.getByRole("button", { name: "Ajouter un widget" }));
    await u.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /Note \/ consigne/ }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByLabelText("Titre du widget")).toHaveValue("Consigne");
    await u.click(within(dialog).getByRole("button", { name: "Appliquer" }));
    expect(screen.getByRole("article", { name: "Consigne" })).toBeInTheDocument();
    expect(screen.getByText("Astreinte de la semaine : voir le planning.")).toBeInTheDocument();
  });

  it("offers the widget actions as icons (no text), each with its tooltip and accessible name", async () => {
    const u = userEvent.setup();
    page();
    await u.click(await screen.findByRole("button", { name: "Personnaliser" }));
    for (const [verb, tip] of [
      ["Modifier", "Modifier"],
      ["Dupliquer", "Dupliquer"],
      ["Supprimer", "Supprimer"],
    ] as const) {
      const btn = screen.getByRole("button", { name: `${verb} « Échecs »` });
      expect(btn).toHaveAttribute("title", tip);
      expect(btn.textContent).toBe(""); // an icon, not a labelled button
      expect(btn.querySelector("svg")).not.toBeNull();
    }
  });

  it("duplicates a widget into the first free place, with a new key and a title marked as a copy", async () => {
    const u = userEvent.setup();
    page();
    await u.click(await screen.findByRole("button", { name: "Personnaliser" }));
    await u.click(screen.getByRole("button", { name: "Dupliquer « Échecs »" }));
    expect(screen.getByRole("article", { name: "Échecs (copie)" })).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Enregistrer" }));
    const [, opts] = calls("PUT")[0] as [string, { json: { widgets: { key: string; title: string; layout: unknown }[] } }];
    const copy = opts.json.widgets.find((w) => w.title === "Échecs (copie)");
    expect(copy?.key).toBe("echecs-copie");
    expect(copy?.layout).not.toEqual(opts.json.widgets[0]?.layout); // pas par-dessus l'original
  });

  it("shows a readable message when the server refuses the save (400 on a widget)", async () => {
    const u = userEvent.setup();
    page();
    api.mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (opts?.method === "PUT")
        throw {
          status: 400,
          code: "validation_error",
          message: "Requête invalide",
          details: { widgets: { "1": { source: ["Connexion « x » introuvable."] } } },
        };
      return path.endsWith("/dashboards/ops/") ? dash() : { results: [] };
    });
    await u.click(await screen.findByRole("button", { name: "Personnaliser" }));
    await u.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Widget 2 : Connexion « x » introuvable.");
    expect(screen.getByRole("button", { name: "Enregistrer" })).toBeEnabled(); // le brouillon est gardé
  });

  it("deletes the dashboard only after a confirmation", async () => {
    const u = userEvent.setup();
    page();
    await u.click(await screen.findByRole("button", { name: "Personnaliser" }));
    await u.click(screen.getByRole("button", { name: "Supprimer le tableau" }));
    expect(calls("DELETE")).toHaveLength(0);
    await u.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Supprimer le tableau" }));
    expect(calls("DELETE")).toHaveLength(1);
  });
});

describe("brouillon", () => {
  it("shows a draft as such and lets an editor publish it before it can be the home page", async () => {
    const u = userEvent.setup();
    api.mockReset();
    serve(dash({ published: false }));
    show(<DashboardPage />, { at: "/dashboards/ops", path: "/dashboards/:slug" });
    expect(await screen.findByText(/Brouillon : ce tableau n'est visible/)).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Personnaliser" }));
    await u.click(screen.getByRole("tab", { name: /Informations/ }));
    expect(screen.getByLabelText("Afficher sur l'accueil")).toBeDisabled(); // un brouillon ne peut pas être l'accueil
    await u.click(screen.getByLabelText(/Publié/));
    expect(screen.getByLabelText("Afficher sur l'accueil")).toBeEnabled();
  });
});

describe("visible du catalogue", () => {
  it("is offered once the dashboard is published, and sent with the definition", async () => {
    const u = userEvent.setup();
    api.mockReset();
    serve(dash({ published: false }));
    show(<DashboardPage />, { at: "/dashboards/ops", path: "/dashboards/:slug" });
    await u.click(await screen.findByRole("button", { name: "Personnaliser" }));
    await u.click(screen.getByRole("tab", { name: /Informations/ }));
    expect(screen.getByLabelText(/Visible des utilisateurs du catalogue/)).toBeDisabled(); // un brouillon n'est lu de personne
    await u.click(screen.getByLabelText(/Publié/));
    await u.click(screen.getByLabelText(/Visible des utilisateurs du catalogue/));
    await u.click(screen.getByRole("button", { name: "Enregistrer" }));
    const puts = calls("PUT");
    expect(puts).toHaveLength(1);
    const [, opts] = puts[0] as [string, { json: { for_catalog: boolean; published: boolean } }];
    expect(opts.json).toMatchObject({ published: true, for_catalog: true });
  });
  it("is withdrawn when the dashboard goes back to a draft", async () => {
    const u = userEvent.setup();
    api.mockReset();
    serve(dash({ for_catalog: true }));
    show(<DashboardPage />, { at: "/dashboards/ops", path: "/dashboards/:slug" });
    await u.click(await screen.findByRole("button", { name: "Personnaliser" }));
    await u.click(screen.getByRole("tab", { name: /Informations/ }));
    expect(screen.getByLabelText(/Visible des utilisateurs du catalogue/)).toBeChecked();
    await u.click(screen.getByLabelText(/Publié/));
    expect(screen.getByLabelText(/Visible des utilisateurs du catalogue/)).not.toBeChecked();
  });
});
