import { describe, expect, it } from "vitest";
import { processControl, type ControlSpec } from "./controls";
import type { FormField } from "./types";

const spec = {
  version: 1,
  mode: "group",
  parts: [
    { key: "gw", type: "checkbox", label: "Passerelle", layout: { row: 1, col: 1, span: 12 } },
    { key: "cadre", type: "group", label: "Réseau", visible_if: "values.gw == true", layout: { row: 2, col: 1, span: 12, height: 2 } },
    { key: "ip", type: "text", label: "IP", group: "cadre", layout: { row: 1, col: 1, span: 12 } },
  ],
} as unknown as ControlSpec;
const field = { key: "vm", type: "custom", label: "VM", control: { ref: "vm", version: "1.0.0", name: "VM", icon: "custom", spec } } as unknown as FormField;

describe("groupes dans les sous-champs d'un contrôle", () => {
  it("un groupe masqué retire les valeurs de ses champs", () => {
    expect(processControl(field, { gw: false, ip: "10.0.0.1" }).value).toEqual({ gw: false });
  });
  it("un groupe visible les garde", () => {
    expect(processControl(field, { gw: true, ip: "10.0.0.1" }).value).toEqual({ gw: true, ip: "10.0.0.1" });
  });
});
