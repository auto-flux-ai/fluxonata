import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ControlInput } from "./ControlInput";
import type { LookupFn } from "./DefinitionForm";
import type { FormField } from "./types";

// un contrôle « Fiche client » : un emplacement qui donne UNE VALEUR (l'identifiant du client) remplit un champ texte
const spec = {
  version: 1,
  mode: "group",
  slots: { cid: { label: "Identifiant", kind: "value" } },
  parts: [
    { key: "nom", label: "Nom", type: "text" },
    { key: "ident", label: "Identifiant du client", type: "text", value_from: "cid" },
  ],
};
const field = (sources: FormField["sources"]) =>
  ({ key: "fiche", type: "custom", label: "Fiche", control: { ref: "fiche", version: "1.0.0", name: "Fiche", spec }, sources }) as unknown as FormField;

function Harness({ f, values, lookup }: { f: FormField; values: Record<string, unknown>; lookup?: LookupFn }) {
  const [value, setValue] = useState<unknown>(undefined);
  return (
    <>
      <ControlInput field={f} id="c" value={value} values={values} lookup={lookup} onChange={setValue} />
      <pre data-testid="value">{JSON.stringify(value ?? null)}</pre>
    </>
  );
}
const stored = () => JSON.parse(screen.getByTestId("value").textContent ?? "null") as Record<string, unknown> | null;
const ident = () => screen.getByLabelText(/Identifiant du client/) as HTMLInputElement;
const settle = () => act(async () => void (await vi.advanceTimersByTimeAsync(600)));

describe("emplacement qui donne une valeur", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => vi.useRealTimers());

  it("reprend la valeur d'un autre champ du formulaire, et la suit quand il change", async () => {
    const f = field({ cid: { field: "client" } });
    const { rerender } = render(<Harness f={f} values={{ client: "ACME" }} />);
    await settle();
    expect(ident().value).toBe("ACME");
    expect(stored()).toEqual({ ident: "ACME" }); // la valeur du contrôle la porte aussi : elle partira avec le formulaire
    expect(ident().readOnly).toBe(false); // sans verrou, la personne peut la changer
    rerender(<Harness f={f} values={{ client: "Globex" }} />);
    await settle();
    expect(ident().value).toBe("Globex");
  });

  it("garde ce que la personne a saisi quand le champ source change", async () => {
    const f = field({ cid: { field: "client" } });
    const { rerender } = render(<Harness f={f} values={{ client: "ACME" }} />);
    await settle();
    fireEvent.change(ident(), { target: { value: "mon-id" } });
    rerender(<Harness f={f} values={{ client: "Globex" }} />);
    await settle();
    expect(ident().value).toBe("mon-id");
  });

  it("verrouillé : le sous-champ est en lecture seule et suit toujours le champ source", async () => {
    const f = field({ cid: { field: "client", locked: true } });
    const { rerender } = render(<Harness f={f} values={{ client: "ACME" }} />);
    await settle();
    expect(ident().readOnly).toBe(true);
    rerender(<Harness f={f} values={{ client: "" }} />);
    await settle();
    expect(ident().value).toBe(""); // la source est vide : un sous-champ verrouillé ne garde pas l'ancienne valeur
  });

  it("prend le résultat unique d'un appel à un service, avec les valeurs du formulaire", async () => {
    const lookup = vi.fn<LookupFn>(async () => [{ value: "c-42", label: "ACME" }]);
    const f = field({ cid: { connection: "crm", path: "/clients?q={client}", params: ["client"], locked: true } });
    render(<Harness f={f} values={{ client: "ACME" }} lookup={lookup} />);
    await settle();
    expect(lookup.mock.calls[0]?.[1]).toEqual({ client: "ACME" });
    expect(lookup.mock.calls[0]?.[3]).toBe("cid");
    expect(ident().value).toBe("c-42");
    expect(ident().readOnly).toBe(true);
  });

  it("plusieurs résultats : rien n'est rempli, un message le dit et un sous-champ verrouillé devient obligatoire", async () => {
    const lookup = vi.fn<LookupFn>(async () => [
      { value: "c-1", label: "ACME Paris" },
      { value: "c-2", label: "ACME Lyon" },
    ]);
    render(<Harness f={field({ cid: { connection: "crm", path: "/clients", locked: true } })} values={{}} lookup={lookup} />);
    await settle();
    expect(ident().value).toBe("");
    expect(screen.getByRole("status").textContent).toMatch(/plusieurs résultats/);
    expect(ident().getAttribute("aria-required")).toBe("true");
  });

  it("un appel qui ne renvoie rien ne remplit rien et ne bloque pas un sous-champ libre", async () => {
    const lookup = vi.fn<LookupFn>(async () => []);
    render(<Harness f={field({ cid: { connection: "crm", path: "/clients" } })} values={{}} lookup={lookup} />);
    await settle();
    expect(ident().value).toBe("");
    expect(ident().getAttribute("aria-required")).toBeNull();
    expect(stored()).toBeNull();
  });
});
