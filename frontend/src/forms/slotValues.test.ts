import { describe, expect, it } from "vitest";
import type { ControlItem, ControlSpec } from "./controls";
import { fillRow, fillValue, valueParts } from "./slotValues";
import type { FormField } from "./types";

const ident = { key: "ident", label: "Identifiant", type: "text", value_from: "cid" } as FormField;
const age = { key: "age", label: "Âge", type: "number", value_from: "age" } as FormField;
const spec = (mode: ControlSpec["mode"], extra: Partial<ControlSpec> = {}): ControlSpec => ({
  version: 1,
  mode,
  slots: { cid: { kind: "value" }, age: { kind: "value" } },
  parts: [{ key: "nom", label: "Nom", type: "text" } as FormField, ident],
  ...extra,
});
const auto = () => ({}) as Record<string, string | undefined>;

describe("valeurs d'emplacement dans un contrôle", () => {
  it("trouve les sous-champs qui prennent leur valeur d'un emplacement", () => {
    expect(valueParts(spec("group")).map((p) => p.key)).toEqual(["ident"]);
    expect(valueParts(undefined)).toEqual([]);
  });

  it("remplit un sous-champ vide, sans toucher aux autres", () => {
    expect(fillRow({ nom: "a" }, [ident], { cid: { value: "42" } }, auto())).toEqual({ nom: "a", ident: "42" });
  });

  it("garde ce que la personne a saisi, tant que le sous-champ n'est pas verrouillé", () => {
    expect(fillRow({ ident: "perso" }, [ident], { cid: { value: "42" } }, auto())).toEqual({ ident: "perso" });
    expect(fillRow({ ident: "perso" }, [ident], { cid: { value: "42", locked: true } }, auto())).toEqual({ ident: "42" });
  });

  it("suit l'emplacement tant que le sous-champ contient ce que l'emplacement lui avait donné", () => {
    expect(fillRow({ ident: "42" }, [ident], { cid: { value: "43" } }, { cid: "42" })).toEqual({ ident: "43" });
  });

  it("un sous-champ verrouillé se vide quand l'emplacement ne donne plus rien ; un libre reste", () => {
    expect(fillRow({ ident: "42" }, [ident], { cid: { locked: true } }, auto())).toEqual({});
    expect(fillRow({ ident: "42" }, [ident], { cid: {} }, auto())).toEqual({ ident: "42" });
  });

  it("un nombre reste un nombre", () => {
    expect(fillRow({}, [age], { age: { value: "7" } }, auto())).toEqual({ age: 7 });
    expect(fillRow({}, [age], { age: { value: "abc" } }, auto())).toEqual({ age: "abc" });
  });

  it("rend le même objet quand rien ne change (pas de boucle de rendu)", () => {
    const row = { ident: "42" };
    expect(fillRow(row, [ident], { cid: { value: "42" } }, auto())).toBe(row);
    const value = { nom: "a", ident: "42" };
    expect(fillValue(spec("group"), [], value, { cid: { value: "42" } }, auto())).toBe(value);
  });

  it("groupe : une valeur absente devient un objet rempli", () => {
    expect(fillValue(spec("group"), [], undefined, { cid: { value: "42" } }, auto())).toEqual({ ident: "42" });
  });

  it("lignes répétées : chaque ligne est remplie", () => {
    expect(fillValue(spec("repeat"), [], [{ nom: "a" }, { nom: "b", ident: "x" }], { cid: { value: "42", locked: true } }, auto())).toEqual([
      { nom: "a", ident: "42" },
      { nom: "b", ident: "42" },
    ]);
  });

  it("choix et cases : seuls les détails de l'option choisie sont remplis", () => {
    const items: ControlItem[] = [{ value: "a", parts: [{ key: "ip", label: "IP", type: "text", value_from: "cid" } as FormField] }, { value: "b" }];
    const s = spec("items", { parts: [], items });
    expect(fillValue(s, items, [{ value: "a" }, { value: "b" }], { cid: { value: "42" } }, auto())).toEqual([{ value: "a", ip: "42" }, { value: "b" }]);
    expect(fillValue(spec("choice", { parts: [], items }), items, { value: "a" }, { cid: { value: "7" } }, auto())).toEqual({ value: "a", ip: "7" });
    expect(fillValue(spec("choice", { parts: [], items }), items, "a", { cid: { value: "7" } }, auto())).toBe("a"); // sans détails : rien à remplir
  });
});
