import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { StepRun, WorkflowRun } from "../api";
import { RunSummary } from "./RunSchemaView";

const step = (extra: Partial<StepRun>): StepRun =>
  ({
    node_id: "ap",
    name: "Valider",
    node_type: "approval",
    status: "waiting",
    status_label: "En attente",
    attempt: 1,
    output: null,
    error: null,
    available_at: null,
    started_at: "2026-11-30T10:00:00Z",
    finished_at: null,
    approval_id: 7,
    execution_id: null,
    child_run_ids: [],
    ...extra,
  }) as StepRun;

const view = (s: StepRun) =>
  render(
    <MemoryRouter>
      <RunSummary run={{ steps: [s] } as unknown as WorkflowRun} />
    </MemoryRouter>,
  );

describe("résumé d'une exécution : approbation attendue", () => {
  it("dit depuis combien de temps l'approbation est attendue", () => {
    view(step({ approval_wait: { status: "pending", requested_at: "2026-11-30T10:00:00Z", decided_at: null, decided_by: null, seconds: 7500 } }));
    expect(screen.getByText(/Une approbation est attendue/).closest("li")?.textContent).toContain("depuis 2 h 5 min");
  });

  it("reste lisible quand la durée n'est pas fournie", () => {
    view(step({ approval_wait: null }));
    expect(screen.getByText(/Une approbation est attendue/).closest("li")?.textContent).not.toContain("depuis");
  });
});
