import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { type Cond, RuleEditor, type Rule } from "./FilterEditor";

const OPS = [
  { op: "contains", kind: "text", arity: "one" as const },
  { op: "contains_any", kind: "text", arity: "list" as const },
  { op: "exists", kind: "any", arity: "none" as const },
];
const cond = (over: Partial<Cond> = {}): Cond => ({ field: "title", op: "contains", value: "", ...over });

describe("Éditeur de règle de filtre", () => {
  it("modifie la valeur d'une condition", () => {
    const onChange = vi.fn();
    render(<RuleEditor rule={cond()} ops={OPS} id="t" onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Valeur"), { target: { value: "panne" } });
    expect(onChange).toHaveBeenCalledWith(cond({ value: "panne" }));
  });

  it("passe à une liste de valeurs et supprime la valeur pour un opérateur sans argument", () => {
    const onChange = vi.fn();
    const { rerender } = render(<RuleEditor rule={cond()} ops={OPS} id="t" onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Opérateur"), { target: { value: "contains_any" } });
    expect(onChange).toHaveBeenLastCalledWith(cond({ op: "contains_any", value: [] }));
    rerender(<RuleEditor rule={cond()} ops={OPS} id="t" onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Opérateur"), { target: { value: "exists" } });
    expect(onChange).toHaveBeenLastCalledWith(cond({ op: "exists", value: undefined }));
  });

  it("ajoute une condition à un groupe et retire une règle", () => {
    const onChange = vi.fn();
    const rule: Rule = { all: [cond({ value: "a" })] };
    render(<RuleEditor rule={rule} ops={OPS} id="t" onChange={onChange} />);
    fireEvent.click(screen.getByText("+ Condition"));
    expect(onChange).toHaveBeenLastCalledWith({ all: [cond({ value: "a" }), cond()] });
    fireEvent.click(screen.getByLabelText("Retirer cette règle"));
    expect(onChange).toHaveBeenLastCalledWith({ all: [] });
  });

  it("change la combinaison d'un groupe en conservant ses enfants", () => {
    const onChange = vi.fn();
    render(<RuleEditor rule={{ all: [cond()] }} ops={OPS} id="t" onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Combinaison"), { target: { value: "any" } });
    expect(onChange).toHaveBeenCalledWith({ any: [cond()] });
  });

  it("limite la profondeur des groupes imbriqués proposés", () => {
    render(<RuleEditor rule={{ all: [cond()] }} ops={OPS} id="t" depth={4} onChange={() => {}} />);
    expect(screen.queryByText("+ Groupe")).toBeNull();
    expect(screen.getByText("+ Condition")).toBeTruthy();
  });
});
