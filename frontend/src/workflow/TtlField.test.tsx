import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { TtlField } from "./TtlField";

function Harness({ start = "", onChange }: { start?: string; onChange: (v: string) => void }) {
  const [v, setV] = useState(start);
  return (
    <TtlField
      id="t"
      label="Durée"
      value={v}
      onChange={(x) => {
        setV(x);
        onChange(x);
      }}
    />
  );
}

describe("Durée de vie", () => {
  it("est illimitée par défaut (valeur vide)", () => {
    render(<Harness onChange={vi.fn()} />);
    expect(screen.getByLabelText("Durée")).toHaveValue("");
    expect(screen.queryByLabelText("Durée : nombre de secondes")).toBeNull();
  });

  it("propose des durées usuelles qui donnent un nombre de secondes", async () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    await userEvent.selectOptions(screen.getByLabelText("Durée"), "24 heures");
    expect(onChange).toHaveBeenLastCalledWith("86400");
    await userEvent.selectOptions(screen.getByLabelText("Durée"), "1 an");
    expect(onChange).toHaveBeenLastCalledWith("31536000");
  });

  it("revient à illimitée en renvoyant la valeur vide", async () => {
    const onChange = vi.fn();
    render(<Harness start="3600" onChange={onChange} />);
    expect(screen.getByLabelText("Durée")).toHaveValue("3600");
    await userEvent.selectOptions(screen.getByLabelText("Durée"), "");
    expect(onChange).toHaveBeenLastCalledWith("");
  });

  it("accepte un nombre de secondes personnalisé, et reconnaît une valeur hors liste", async () => {
    const onChange = vi.fn();
    const { unmount } = render(<Harness onChange={onChange} />);
    await userEvent.selectOptions(screen.getByLabelText("Durée"), "custom");
    await userEvent.type(screen.getByLabelText("Durée : nombre de secondes"), "7200");
    expect(onChange).toHaveBeenLastCalledWith("7200");
    unmount();
    render(<Harness start="90" onChange={vi.fn()} />);
    expect(screen.getByLabelText("Durée")).toHaveValue("custom");
    expect(screen.getByLabelText("Durée : nombre de secondes")).toHaveValue("90");
  });
});
