import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { DefinitionForm, type LookupFn } from "./DefinitionForm";
import type { FormDefinition } from "./types";

const POLICIES = [
  { value: "gold", label: "Or" },
  { value: "silver", label: "Argent" },
  { value: "bronze", label: "Bronze" },
];

const listField = (extra: Record<string, unknown>) => ({ key: "policy", type: "select", label: "Policy", options: POLICIES, ...extra });
const globalField = { key: "global", type: "select", label: "Policy globale", options: POLICIES.slice(0, 2) };
const definition = (...fields: unknown[]) => ({ version: 1, sections: [{ id: "s", title: "S", fields }] }) as unknown as FormDefinition;

function Host({ def, lookup }: { def: FormDefinition; lookup?: LookupFn }) {
  const [values, setValues] = useState<Record<string, unknown>>({});
  return <DefinitionForm definition={def} values={values} onChange={setValues} lookup={lookup} />;
}
const select = (name: string) => screen.getByLabelText(name) as HTMLSelectElement;

describe("Liste : valeur par défaut", () => {
  it("présélectionne la valeur écrite dans le champ", () => {
    render(<Host def={definition(listField({ default: "silver" }))} />);
    expect(select("Policy").value).toBe("silver");
  });

  it("ne présélectionne rien quand la liste ne propose pas cette valeur", () => {
    render(<Host def={definition(listField({ default: "platine" }))} />);
    expect(select("Policy").value).toBe("");
  });

  it("reprend la valeur d'un autre champ et la suit tant que la personne n'a pas choisi elle-même", () => {
    render(<Host def={definition(globalField, listField({ default_from: "global" }))} />);
    expect(select("Policy").value).toBe("");
    fireEvent.change(select("Policy globale"), { target: { value: "silver" } });
    expect(select("Policy").value).toBe("silver");
    fireEvent.change(select("Policy globale"), { target: { value: "gold" } });
    expect(select("Policy").value).toBe("gold"); // elle suit
    fireEvent.change(select("Policy"), { target: { value: "bronze" } }); // la personne choisit : modifiable
    expect(select("Policy").value).toBe("bronze");
    fireEvent.change(select("Policy globale"), { target: { value: "silver" } });
    expect(select("Policy").value).toBe("bronze"); // son choix n'est plus écrasé
  });

  it("retire la présélection quand l'autre champ prend une valeur que la liste ne propose pas", () => {
    const def = definition({ ...globalField, options: [...POLICIES, { value: "platine" }] }, listField({ default_from: "global" }));
    render(<Host def={def} />);
    fireEvent.change(select("Policy globale"), { target: { value: "gold" } });
    expect(select("Policy").value).toBe("gold");
    fireEvent.change(select("Policy globale"), { target: { value: "platine" } });
    expect(select("Policy").value).toBe("");
  });
});

describe("Contrôle : valeur par défaut d'un sous-champ reprise d'un emplacement", () => {
  const spec = {
    version: 1,
    mode: "group",
    slots: { policies: { label: "Policies", kind: "list" }, policy_default: { label: "Par défaut", kind: "value" } },
    parts: [{ key: "storage", type: "select", label: "Policy storage", options_from: "policies", default_from: "policy_default" }],
  };
  const def = definition(globalField, {
    key: "vm",
    type: "custom",
    label: "VM",
    control: { ref: "vm", version: "1.0.0", name: "VM", spec },
    sources: { policies: { connection: "vc", path: "/policies" }, policy_default: { field: "global" } },
  });
  const lookup: LookupFn = () => Promise.resolve(POLICIES);

  it("reçoit la liste, et comme choix celui du champ global", async () => {
    render(<Host def={def} lookup={lookup} />);
    await waitFor(() => expect(screen.getByRole("option", { name: "Argent" })).toBeTruthy());
    fireEvent.change(select("Policy globale"), { target: { value: "silver" } });
    await waitFor(() => expect(select("Policy storage").value).toBe("silver"));
    fireEvent.change(select("Policy storage"), { target: { value: "bronze" } }); // modifiable
    expect(select("Policy storage").value).toBe("bronze");
    fireEvent.change(select("Policy globale"), { target: { value: "gold" } });
    expect(select("Policy storage").value).toBe("bronze");
  });
});

describe("Contrôle imbriqué : un emplacement valeur reprend un sous-champ voisin (@clé)", () => {
  const disks = {
    version: 1,
    mode: "group",
    slots: { policy: { label: "Policy", kind: "value" } },
    parts: [{ key: "disk_policy", type: "select", label: "Policy du disque", options: POLICIES, default_from: "policy" }],
  };
  const vm = {
    version: 1,
    mode: "group",
    parts: [
      { key: "storage", type: "select", label: "Politique de stockage", options: POLICIES },
      {
        key: "disks",
        type: "custom",
        label: "Disques",
        slot_map: { policy: "@storage" },
        control: { ref: "disks", version: "1.0.0", name: "Disques", spec: disks },
      },
    ],
  };
  const def = definition({ key: "vm", type: "custom", label: "VM", control: { ref: "vm", version: "1.0.0", name: "VM", spec: vm } });

  it("le disque reçoit la politique choisie dans la machine, et reste modifiable", async () => {
    render(<Host def={def} />);
    expect(select("Policy du disque").value).toBe("");
    fireEvent.change(select("Politique de stockage"), { target: { value: "silver" } });
    await waitFor(() => expect(select("Policy du disque").value).toBe("silver"));
    fireEvent.change(select("Policy du disque"), { target: { value: "bronze" } });
    fireEvent.change(select("Politique de stockage"), { target: { value: "gold" } });
    expect(select("Policy du disque").value).toBe("bronze");
  });
});
