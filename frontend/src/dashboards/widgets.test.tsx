import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DashboardGrid } from "./DashboardGrid";
import { chart, kpi, table } from "./testkit";
import { WidgetCard } from "./WidgetCard";

// jsdom has no PointerEvent: a mouse event carries the coordinates and buttons the grid reads
if (!("PointerEvent" in window)) {
  class PointerEventShim extends MouseEvent {
    pointerId: number;
    constructor(type: string, init: PointerEventInit = {}) {
      super(type, init);
      this.pointerId = init.pointerId ?? 0;
    }
  }
  Object.defineProperty(window, "PointerEvent", { value: PointerEventShim, configurable: true });
}

const pointer = (type: string, target: Element | Window, init: { clientX?: number; clientY?: number; buttons?: number }) =>
  fireEvent(target, new window.PointerEvent(type, { bubbles: true, cancelable: true, pointerId: 1, ...init }));

describe("WidgetCard : nothing to show", () => {
  const empty = { status: "ok" as const, data: { rows: [] }, fetched_at: null, error: "", stale: false };

  it("says that no run happened in the period and environment, for an internal indicator", () => {
    render(<WidgetCard widget={chart({ environment: "dev", snapshot: empty })} />);
    expect(screen.getByText("Aucune exécution sur les 7 derniers jours en développement.")).toBeInTheDocument();
  });
  it("says it as well for a table and for the singular day", () => {
    render(<WidgetCard widget={table({ source: { type: "metric", name: "runs_by_workflow", days: 1 }, snapshot: empty })} />);
    expect(screen.getByText("Aucune exécution sur le dernier jour en production.")).toBeInTheDocument();
  });
  it("keeps the plain message for a source that is not an indicator", () => {
    render(<WidgetCard widget={table({ source: { type: "workflow", workflow: "bilan" }, snapshot: empty })} />);
    expect(screen.getByText("Aucune ligne.")).toBeInTheDocument();
  });
});

describe("WidgetCard", () => {
  it("shows a number with its tone as text and an icon, not by color alone", () => {
    render(<WidgetCard widget={kpi()} />);
    expect(screen.getByTestId("kpi-value")).toHaveTextContent("12");
    expect(screen.getByText("sur 7 jours")).toBeInTheDocument();
    expect(screen.getByText("Critique")).toBeInTheDocument(); // le ton est écrit
    expect(screen.getByText("À jour il y a 3 minutes", { exact: false })).toBeInTheDocument();
  });
  it("formats a number with its unit and decimals", () => {
    render(
      <WidgetCard
        widget={kpi({
          display: { unit: "%", decimals: 1 },
          snapshot: { status: "ok", data: { value: 97.456, tone: "ok" }, fetched_at: null, error: "", stale: false },
        })}
      />,
    );
    expect(screen.getByTestId("kpi-value").textContent).toMatch(/97,5\s%/);
    expect(screen.getByText("Normal")).toBeInTheDocument();
  });
  it("draws a chart from the rows of the snapshot, with the same figures as a table", () => {
    render(<WidgetCard widget={chart()} />);
    expect(screen.getByRole("img")).toBeInTheDocument();
    expect(screen.getByRole("rowheader", { name: "lun", hidden: true })).toBeInTheDocument();
  });
  it("shows a table with column headers", () => {
    render(<WidgetCard widget={table()} />);
    const t = screen.getByRole("table");
    expect(within(t).getByRole("columnheader", { name: "workflow" })).toBeInTheDocument();
    expect(within(t).getByRole("cell", { name: "alpha" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: /Par workflow/ })).toBeInTheDocument();
  });
  it("says a first reading is under way when the server has nothing yet", () => {
    render(<WidgetCard widget={kpi({ snapshot: { status: "pending", data: null, fetched_at: null, error: "", stale: false } })} />);
    expect(screen.getByText("Première lecture en cours…")).toBeInTheDocument();
  });
  it("keeps the last value and says what went wrong, with the neutral message of the server", () => {
    const snapshot = {
      status: "error" as const,
      data: { value: 7, tone: null },
      fetched_at: new Date().toISOString(),
      error: "La source n'a pas répondu.",
      stale: true,
    };
    render(<WidgetCard widget={kpi({ snapshot })} />);
    expect(screen.getByText(/La source n'a pas répondu\./)).toBeInTheDocument();
    expect(screen.getByTestId("kpi-value")).toHaveTextContent("7");
    expect(screen.getByText("Données périmées")).toBeInTheDocument();
  });
  it("asks for a refresh and says when it is asked too often", async () => {
    const u = userEvent.setup();
    const ok = vi.fn().mockResolvedValue({ status: "queued" });
    const { unmount } = render(<WidgetCard widget={kpi()} onRefresh={ok} />);
    await u.click(screen.getByRole("button", { name: "Actualiser « Échecs »" }));
    expect(ok).toHaveBeenCalledWith("echecs");
    expect(await screen.findByText("Actualisation demandée.")).toBeInTheDocument();
    unmount();
    render(<WidgetCard widget={kpi()} onRefresh={() => Promise.reject({ status: 429 })} />);
    await u.click(screen.getByRole("button", { name: "Actualiser « Échecs »" }));
    expect(await screen.findByText(/trop fréquente/)).toBeInTheDocument();
  });
  it("offers no refresh button when nothing can be asked", () => {
    render(<WidgetCard widget={kpi()} />);
    expect(screen.queryByRole("button", { name: /Actualiser/ })).toBeNull();
  });
});

describe("status mosaic", () => {
  const mosaic = (display: object, rows: object[]) =>
    chart({
      kind: "status",
      title: "Serveurs",
      source: { type: "http", connection: "svc", path: "/s" },
      display,
      snapshot: { status: "ok", data: { rows }, fetched_at: null, error: "", stale: false },
    });
  const rows = [
    { nom: "web-01", etat: "OK", info: "10.0.0.1" },
    { nom: "db-01", etat: "warn" },
    { nom: "cache-01", etat: "Hors service" },
    { nom: "queue-01", etat: "bizarre" },
  ];

  it("draws one tile per row, the state written, with the colour from the usual words or the mapping", () => {
    render(<WidgetCard widget={mosaic({ label: "nom", status: "etat", detail: "info", tones: { "Hors service": "bad" } }, rows)} />);
    const tiles = within(screen.getByRole("list", { name: "Mosaïque : Serveurs" })).getAllByRole("listitem");
    expect(tiles.map((t) => t.className)).toEqual(["ds-tile tone-ok", "ds-tile tone-warn", "ds-tile tone-bad", "ds-tile tone-none"]);
    expect(tiles[0]).toHaveTextContent("web-01");
    expect(tiles[0]).toHaveTextContent("OK");
    expect(tiles[0]).toHaveAttribute("title", "10.0.0.1");
    expect(tiles[3]).toHaveTextContent("bizarre"); // an unknown state is shown as is, on a neutral tile
  });
  it("counts the tiles by state above them, worst first", () => {
    render(<WidgetCard widget={mosaic({ label: "nom", status: "etat", tones: { "Hors service": "bad" } }, rows)} />);
    expect(screen.getByText("1 critique · 1 attention · 1 normal · 1 sans état connu")).toBeInTheDocument();
  });
  it("shows no more tiles than max_rows and asks for the columns when they are not chosen", () => {
    const { unmount } = render(<WidgetCard widget={mosaic({ label: "nom", status: "etat", max_rows: 2 }, rows)} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    unmount();
    render(<WidgetCard widget={mosaic({}, rows)} />);
    expect(screen.getByText("Indiquez les colonnes du nom et de l'état.")).toBeInTheDocument();
  });
});

describe("DashboardGrid", () => {
  it("puts each widget in a list item that takes its place, width and height", () => {
    render(<DashboardGrid widgets={[kpi(), chart()]} render={(w) => <span>{w.title}</span>} />);
    const items = within(screen.getByRole("list", { name: "Widgets" })).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]?.style.getPropertyValue("--w")).toBe("3");
    expect(items[1]?.style.getPropertyValue("--w")).toBe("6");
    expect(items[1]?.style.getPropertyValue("--h")).toBe("4");
  });
});

describe("DashboardGrid placement", () => {
  const onLayout = vi.fn();
  it("shows no handle when reading, and in reading order", () => {
    render(<DashboardGrid widgets={[chart(), kpi()]} render={(w) => <span>{w.title}</span>} />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getAllByRole("listitem").map((l) => l.textContent)).toEqual(["Échecs", "Par jour"]); // kpi (y 0, x 0) avant le graphique (x 3)
  });

  it("moves with the arrows and resizes with Shift + arrows, announcing the new place", async () => {
    onLayout.mockClear();
    const u = userEvent.setup();
    render(<DashboardGrid widgets={[kpi(), chart()]} onLayout={onLayout} render={(w) => <span>{w.title}</span>} />);
    screen.getByRole("button", { name: "Déplacer « Échecs »" }).focus();
    await u.keyboard("{ArrowRight}");
    expect(onLayout).toHaveBeenLastCalledWith([expect.objectContaining({ x: 1, y: 0 }), expect.objectContaining({ x: 3 })].map((o) => o));
    onLayout.mockClear();
    screen.getByRole("button", { name: "Redimensionner « Échecs »" }).focus();
    await u.keyboard("{Shift>}{ArrowDown}{/Shift}");
    expect(onLayout.mock.calls[0]?.[0][0]).toMatchObject({ w: 3, h: 3 });
    expect(screen.getByRole("status")).toHaveTextContent("« Échecs » : colonne 1, rangée 1, 3 colonnes sur 3 rangées.");
  });

  it("drags with the mouse, drops on release, and no longer follows the mouse afterwards", () => {
    onLayout.mockClear();
    render(<DashboardGrid widgets={[kpi(), chart()]} onLayout={onLayout} render={(w) => <span>{w.title}</span>} />);
    pointer("pointerdown", screen.getByRole("button", { name: "Déplacer « Échecs »" }), { clientX: 0, clientY: 0, buttons: 1 });
    pointer("pointermove", window, { clientX: 0, clientY: 90, buttons: 1 }); // une rangée plus bas
    pointer("pointerup", window, { clientX: 0, clientY: 90 });
    expect(onLayout).toHaveBeenCalledTimes(1);
    expect(onLayout.mock.calls[0]?.[0][0]).toMatchObject({ x: 0, y: 1 });
    onLayout.mockClear();
    pointer("pointermove", window, { clientX: 300, clientY: 400, buttons: 0 }); // la souris bouge, rien n'est tenu
    pointer("pointermove", window, { clientX: 300, clientY: 500, buttons: 1 });
    pointer("pointerup", window, {});
    expect(onLayout).not.toHaveBeenCalled();
  });

  it("ends the drag when the release was missed (the mouse moves with no button held)", () => {
    onLayout.mockClear();
    render(<DashboardGrid widgets={[kpi(), chart()]} onLayout={onLayout} render={(w) => <span>{w.title}</span>} />);
    pointer("pointerdown", screen.getByRole("button", { name: "Déplacer « Échecs »" }), { clientX: 0, clientY: 0, buttons: 1 });
    pointer("pointermove", window, { clientX: 0, clientY: 90, buttons: 1 });
    pointer("pointermove", window, { clientX: 0, clientY: 200, buttons: 0 });
    expect(onLayout).toHaveBeenCalledTimes(1); // posé là où le dernier mouvement avec bouton l'a laissé
    pointer("pointermove", window, { clientX: 0, clientY: 400, buttons: 1 });
    expect(onLayout).toHaveBeenCalledTimes(1);
  });
});
