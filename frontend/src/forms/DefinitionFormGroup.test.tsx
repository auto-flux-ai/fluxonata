import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { DefinitionForm } from "./DefinitionForm";
import { visibleState } from "./logic";
import { orderedFields } from "./layout";
import type { FormDefinition } from "./types";

const def = (group: Record<string, unknown> = {}): FormDefinition =>
  ({
    version: 1,
    sections: [
      {
        id: "s",
        title: "S",
        fields: [
          { key: "mode", type: "text", label: "Mode", layout: { row: 1, col: 1, span: 12 } },
          { key: "g1", type: "group", label: "Passerelle", layout: { row: 2, col: 7, span: 6, height: 3 }, ...group },
          { key: "b", type: "text", label: "Système", group: "g1", layout: { row: 1, col: 1, span: 12 } },
          { key: "c", type: "text", label: "Adresse IP", group: "g1", layout: { row: 2, col: 1, span: 12 } },
          { key: "d", type: "text", label: "Hors groupe", layout: { row: 2, col: 1, span: 6 } },
        ],
      },
    ],
  }) as unknown as FormDefinition;

function Harness({ definition, start = {} }: { definition: FormDefinition; start?: Record<string, unknown> }) {
  const [values, setValues] = useState(start);
  return <DefinitionForm definition={definition} values={values} onChange={setValues} />;
}

describe("groupes de champs", () => {
  it("les champs d'un groupe sont dans un cadre titré", () => {
    render(<Harness definition={def()} />);
    const frame = screen.getByRole("group", { name: "Passerelle" });
    expect(frame.className).toContain("fb-group");
    expect(frame.contains(screen.getByLabelText("Système"))).toBe(true);
    expect(frame.contains(screen.getByLabelText("Adresse IP"))).toBe(true);
    expect(frame.contains(screen.getByLabelText("Hors groupe"))).toBe(false);
  });

  it("l'ordre de lecture donne chaque groupe suivi de ses champs", () => {
    expect(orderedFields(def()).map((f) => f.key)).toEqual(["mode", "d", "g1", "b", "c"]);
  });

  it("masquer le groupe masque ses champs et abandonne leurs valeurs", () => {
    const hidden = def({ visible_if: "values.mode == 'x'" });
    const on = visibleState(hidden, { mode: "x", b: "1", c: "2" });
    expect([...on.shown].sort()).toEqual(["b", "c", "d", "g1", "mode"]);
    const off = visibleState(hidden, { mode: "y", b: "1", c: "2" });
    expect(off.shown.has("b")).toBe(false);
    expect(off.kept).toEqual({ mode: "y" });
    render(<Harness definition={hidden} start={{ mode: "y" }} />);
    expect(screen.queryByLabelText("Système")).toBeNull();
    expect(screen.queryByRole("group", { name: "Passerelle" })).toBeNull();
  });

  it("un groupe repliable se replie et se déplie sans perdre ce qui est saisi", () => {
    render(<Harness definition={def({ collapsible: true, collapsed: true })} />);
    const toggle = screen.getByRole("button", { name: "Passerelle" });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    fireEvent.change(screen.getByLabelText("Système"), { target: { value: "Linux" } });
    fireEvent.click(toggle);
    fireEvent.click(toggle);
    expect((screen.getByLabelText("Système") as HTMLInputElement).value).toBe("Linux");
  });

  it("sans titre ni repli, pas d'en-tête", () => {
    const { container } = render(<Harness definition={def({ label: "" })} />);
    expect(container.querySelector(".fb-group-head")).toBeNull();
  });
});
