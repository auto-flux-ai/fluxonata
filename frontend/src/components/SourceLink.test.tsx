import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DEFAULT_SOURCE_URL, SourceLink } from "./SourceLink";

describe("SourceLink", () => {
  it("propose le code source par défaut, dans un nouvel onglet sûr", () => {
    render(<SourceLink />);
    const a = screen.getByRole("link", { name: /Code source/ });
    expect(a).toHaveAttribute("href", DEFAULT_SOURCE_URL);
    expect(a).toHaveAttribute("target", "_blank");
    expect(a.getAttribute("rel")).toContain("noopener");
    expect(a).toHaveTextContent("AGPL-3.0");
    expect(a.closest("p")).toHaveClass("source-link");
    expect(a.closest("p")).not.toHaveClass("nav-source");
  });
  it("pointe vers les sources d'une version modifiée quand l'opérateur les indique", () => {
    render(<SourceLink url="https://git.example.org/ma-version" />);
    expect(screen.getByRole("link", { name: /Code source/ })).toHaveAttribute("href", "https://git.example.org/ma-version");
  });
});
