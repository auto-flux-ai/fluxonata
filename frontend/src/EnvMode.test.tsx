import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EnvMode } from "./EnvMode";

describe("EnvMode", () => {
  it("marque la page quand le serveur n'ouvre qu'un environnement, et retire la marque sinon", () => {
    const { rerender, unmount } = render(<EnvMode single />);
    expect(document.documentElement.dataset.envSingle).toBe("1");
    rerender(<EnvMode single={false} />);
    expect(document.documentElement.dataset.envSingle).toBeUndefined();
    rerender(<EnvMode single />);
    unmount();
    expect(document.documentElement.dataset.envSingle).toBeUndefined();
  });
});
