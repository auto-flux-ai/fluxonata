import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppContext, type Ctx } from "../context";
import type { SlotDecl } from "./controls";
import { FieldProperties } from "./FieldProperties";
import type { FormField } from "./types";

function show(field: FormField, slots: Record<string, SlotDecl> | undefined) {
  const onChange = vi.fn<(f: FormField) => void>();
  const ctx = { workspace: { slug: "team-a" }, can: () => true } as unknown as Ctx;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AppContext.Provider value={ctx}>
        <MemoryRouter>
          <FieldProperties field={field} earlier={[]} inputs={[]} connections={[]} onChange={onChange} part slots={slots} />
        </MemoryRouter>
      </AppContext.Provider>
    </QueryClientProvider>,
  );
  return onChange;
}
const text = { key: "ident", label: "Identifiant", type: "text" } as FormField;

describe("sous-champ d'un contrôle : valeur reprise d'un emplacement", () => {
  it("propose les seuls emplacements qui donnent une valeur et relie le champ", () => {
    const onChange = show(text, { cid: { label: "Id", kind: "value" }, reseau: {} });
    const options = [...(document.getElementById("fp-vfrom") as HTMLSelectElement).options].map((o) => o.value);
    expect(options).toEqual(["", "cid"]);
    fireEvent.change(document.getElementById("fp-vfrom") as HTMLSelectElement, { target: { value: "cid" } });
    expect(onChange.mock.calls.at(-1)?.[0].value_from).toBe("cid");
  });

  it("revenir à la saisie libre supprime la clé", () => {
    const onChange = show({ ...text, value_from: "cid" }, { cid: { kind: "value" } });
    fireEvent.change(document.getElementById("fp-vfrom") as HTMLSelectElement, { target: { value: "" } });
    expect("value_from" in (onChange.mock.calls.at(-1)?.[0] ?? {})).toBe(false);
  });

  it("n'apparaît pas sans emplacement « valeur », ni pour une liste déroulante", () => {
    show(text, { reseau: {} });
    expect(document.getElementById("fp-vfrom")).toBeNull();
  });

  it("une liste déroulante ne choisit son origine que parmi les emplacements « liste »", () => {
    show({ key: "r", label: "R", type: "select", options: [{ value: "a" }] } as FormField, { cid: { kind: "value" }, reseau: {} });
    expect(document.getElementById("fp-vfrom")).toBeNull();
    const options = [...(document.getElementById("fp-from") as HTMLSelectElement).options].map((o) => o.value);
    expect(options).toEqual(["", "reseau"]);
  });

  it("changer le type d'un champ relié à un emplacement retire la liaison devenue impossible", () => {
    const onChange = show({ ...text, value_from: "cid" }, { cid: { kind: "value" } });
    fireEvent.change(screen.getByLabelText(/^Type/), { target: { value: "checkbox" } });
    expect("value_from" in (onChange.mock.calls.at(-1)?.[0] ?? {})).toBe(false);
  });
});
