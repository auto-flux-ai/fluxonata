import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { WorkflowSummary } from "../../api";
import { ScheduleForm } from "./ScheduleForm";

vi.mock("@tanstack/react-query", () => ({ useQuery: () => ({ data: { local: ["03/12/2026 08:00", "04/12/2026 08:00"] }, isError: false }) }));
vi.mock("../../context", () => ({ useApp: () => ({ workspace: { slug: "demo" } }) }));

const wf = (slug: string, name: string, props: Record<string, unknown> = {}): WorkflowSummary =>
  ({
    slug,
    name,
    latest_version: { version: "1.0.0", created_at: "", changelog: "", input_schema: { type: "object", properties: props, required: [] } },
  }) as unknown as WorkflowSummary;
const workflows = [wf("rapport", "Rapport du matin"), wf("alerte", "Alerte", { site: { type: "string", title: "Site" } })];

describe("Nouvelle planification", () => {
  it("n'affiche pas de cron par défaut : une phrase claire et les prochains lancements", () => {
    render(<ScheduleForm workflows={workflows} initialWorkflow="" onSubmit={vi.fn()} />);
    expect(screen.queryByLabelText(/Expression cron/)).toBeNull();
    expect(screen.getByText(/Lancé tous les jours à 08:00/)).toBeTruthy();
    expect(screen.getByText(/Prochains lancements : 03\/12\/2026 08:00/)).toBeTruthy();
  });

  it("envoie le cron écrit à partir des choix, et reprend le nom du workflow", () => {
    const onSubmit = vi.fn();
    render(<ScheduleForm workflows={workflows} initialWorkflow="" onSubmit={onSubmit} />);
    fireEvent.change(screen.getByLabelText("Quel workflow lancer ?"), { target: { value: "rapport" } });
    expect((screen.getByLabelText("Nom de la planification") as HTMLInputElement).value).toBe("Rapport du matin");
    fireEvent.change(screen.getByLabelText("Fréquence"), { target: { value: "weekly" } });
    fireEvent.click(screen.getByRole("button", { name: "Du lundi au vendredi" }));
    fireEvent.change(screen.getByLabelText("À"), { target: { value: "09:30" } });
    expect(screen.getByText(/Lancé du lundi au vendredi à 09:30/)).toBeTruthy();
    fireEvent.submit(document.getElementById("sched-form") as HTMLFormElement);
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({ workflow: "rapport", cron: "30 9 * * 1,2,3,4,5", timezone: "Europe/Paris", environment: "test", inputs: {} }),
    );
  });

  it("refuse une fréquence « certains jours » sans aucun jour", () => {
    const onSubmit = vi.fn();
    render(<ScheduleForm workflows={workflows} initialWorkflow="rapport" onSubmit={onSubmit} />);
    fireEvent.change(screen.getByLabelText("Fréquence"), { target: { value: "weekly" } });
    for (const d of ["Lun", "Mar", "Mer", "Jeu", "Ven"]) fireEvent.click(screen.getByLabelText(d));
    expect(screen.getByRole("alert").textContent).toContain("au moins un jour");
    fireEvent.submit(document.getElementById("sched-form") as HTMLFormElement);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("propose un champ par entrée du workflow au lieu d'un JSON, et n'envoie rien tant qu'il est invalide", () => {
    const onSubmit = vi.fn();
    render(<ScheduleForm workflows={workflows} initialWorkflow="alerte" onSubmit={onSubmit} />);
    expect(screen.getByLabelText(/Site/)).toBeTruthy();
    expect(screen.queryByLabelText(/JSON/)).toBeNull();
    fireEvent.change(screen.getByLabelText(/Site/), { target: { value: "paris" } });
    fireEvent.change(screen.getByLabelText("Nom de la planification"), { target: { value: "Alerte Paris" } });
    fireEvent.submit(document.getElementById("sched-form") as HTMLFormElement);
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ inputs: { site: "paris" }, name: "Alerte Paris" }));
  });

  it("le cron reste accessible pour les experts, dans les options avancées", () => {
    render(<ScheduleForm workflows={workflows} initialWorkflow="rapport" onSubmit={vi.fn()} />);
    expect(screen.getByText("Options avancées")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "La modifier à la main" }));
    expect((screen.getByLabelText(/Expression cron/) as HTMLInputElement).value).toBe("0 8 * * *");
  });
});
