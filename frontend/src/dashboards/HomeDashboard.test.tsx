import { screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { HomeDashboard } from "./HomeDashboard";
import { kpi, show } from "./testkit";

const api = vi.fn();
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api: (...a: unknown[]) => api(...a) }));

const home = (can_edit: boolean) => ({
  dashboard: { slug: "ops", name: "Exploitation", description: "", is_home: true, published: true, widgets: [kpi()], can_edit, updated_at: "" },
});

describe("HomeDashboard", () => {
  beforeEach(() => api.mockReset());

  it("shows the home dashboard with a link to customise it for who may edit it", async () => {
    api.mockResolvedValue(home(true));
    show(<HomeDashboard />);
    expect(await screen.findByRole("heading", { name: "Exploitation" })).toBeInTheDocument();
    expect(screen.getByRole("article", { name: "Échecs" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Personnaliser" })).toHaveAttribute("href", "/dashboards/ops");
  });

  it("shows no link to customise to a reader", async () => {
    api.mockResolvedValue(home(false));
    show(<HomeDashboard />, { can: false });
    await screen.findByRole("heading", { name: "Exploitation" });
    expect(screen.queryByRole("link", { name: "Personnaliser" })).toBeNull();
  });

  it("offers to create a dashboard when there is none and the person may", async () => {
    api.mockResolvedValue({ dashboard: null });
    show(<HomeDashboard />);
    expect(await screen.findByRole("link", { name: "Créer un tableau de bord" })).toHaveAttribute("href", "/dashboards");
  });

  it("shows nothing when there is none and the person may not create one", async () => {
    api.mockResolvedValue({ dashboard: null });
    const { container } = show(<HomeDashboard />, { can: false });
    await waitFor(() => expect(api.mock.calls.length).toBeGreaterThan(0));
    expect(container.querySelector("section")).toBeNull();
  });
});
