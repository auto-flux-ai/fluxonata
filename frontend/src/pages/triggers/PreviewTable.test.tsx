import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PreviewTable } from "./PreviewTable";

describe("Tableau d'essai d'un flux", () => {
  it("dit qu'il n'y a pas d'essai quand la liste est vide ou absente", () => {
    const { rerender } = render(<PreviewTable rows={null} />);
    expect(screen.getByText("Aucun essai pour l'instant.")).toBeTruthy();
    rerender(<PreviewTable rows={[]} />);
    expect(screen.getByText("Aucun essai pour l'instant.")).toBeTruthy();
  });

  it("compte les éléments retenus et montre les raisons de chaque verdict", () => {
    render(
      <PreviewTable
        rows={[
          { title: "Panne réseau", link: "", published: null, passed: true, score: 2, why: ["✔ title contains 'panne'"] },
          { title: "Météo", link: "", published: null, passed: false, score: 0, why: ["✖ title contains 'panne'"] },
        ]}
      />,
    );
    expect(screen.getByRole("status").textContent).toContain("1 retenu(s) sur 2 lu(s)");
    expect(screen.getByText("✔ retenu (2)")).toBeTruthy();
    expect(screen.getByText("✖ écarté")).toBeTruthy();
    expect(screen.getByText("✖ title contains 'panne'")).toBeTruthy();
  });
});
