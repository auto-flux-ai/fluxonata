import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CacheConfig } from "./CacheConfig";
import type { GraphNode } from "./types";

vi.mock("../lib", () => ({
  useWsQuery: () => ({
    data: {
      results: [
        { slug: "inventaire", name: "Inventaire", cache_key: "inv-serveurs" },
        { slug: "autre", name: "Autre", cache_key: "" },
      ],
    },
  }),
}));

const base: GraphNode = { id: "c", type: "cache", name: "Cache", operation: "read", key: "inv" };
const setup = (node: Partial<GraphNode> = {}) => {
  const onUpdate = vi.fn();
  render(<CacheConfig node={{ ...base, ...node }} onUpdate={onUpdate} />);
  return onUpdate;
};

describe("CacheConfig", () => {
  it("lecture : âge maximal et comportement si absent, pas de valeur ni de durée de vie", () => {
    setup();
    expect(screen.getByLabelText("Âge maximal accepté")).toBeTruthy();
    expect(screen.getByLabelText("Si aucune valeur")).toBeTruthy();
    expect(screen.queryByLabelText("Valeur à écrire")).toBeNull();
    expect(screen.queryByLabelText("Durée de vie")).toBeNull();
  });

  it("écriture : valeur et durée de vie, pas de réglages de lecture", () => {
    setup({ operation: "write" });
    expect(screen.getByLabelText("Valeur à écrire")).toBeTruthy();
    expect(screen.getByLabelText("Durée de vie")).toBeTruthy();
    expect(screen.queryByLabelText("Si aucune valeur")).toBeNull();
  });

  it("suppression : seulement l'opération et la clé", () => {
    setup({ operation: "delete" });
    expect(screen.getByLabelText("Clé")).toBeTruthy();
    expect(screen.queryByLabelText("Valeur à écrire")).toBeNull();
    expect(screen.queryByLabelText("Âge maximal accepté")).toBeNull();
  });

  it("la clé et l'opération sont transmises", () => {
    const onUpdate = setup();
    fireEvent.change(screen.getByLabelText("Clé"), { target: { value: "autre" } });
    expect(onUpdate).toHaveBeenCalledWith({ key: "autre" });
    fireEvent.change(screen.getByLabelText("Opération"), { target: { value: "write" } });
    expect(onUpdate).toHaveBeenCalledWith({ operation: "write" });
  });

  it("une valeur JSON est enregistrée comme JSON, une expression comme texte", () => {
    const onUpdate = setup({ operation: "write" });
    fireEvent.change(screen.getByLabelText("Valeur à écrire"), { target: { value: '{"a": [1, 2]}' } });
    expect(onUpdate).toHaveBeenLastCalledWith({ value: { a: [1, 2] } });
    fireEvent.change(screen.getByLabelText("Valeur à écrire"), { target: { value: "{{ steps.x.output.rows }}" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ value: "{{ steps.x.output.rows }}" });
    fireEvent.change(screen.getByLabelText("Valeur à écrire"), { target: { value: "{ cassé" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ value: "{ cassé" });
  });

  it("les durées sont des entiers, ou le texte tapé tant qu'il n'est pas valide, ou vide", () => {
    const onUpdate = setup({ operation: "write", ttl_seconds: 60 });
    const pick = screen.getByLabelText("Durée de vie");
    expect(pick).toHaveValue("custom"); // 60 s n'est pas une durée proposée
    const ttl = screen.getByLabelText("Durée de vie : nombre de secondes");
    fireEvent.change(ttl, { target: { value: "3600" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ ttl_seconds: 3600 });
    fireEvent.change(ttl, { target: { value: "1h" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ ttl_seconds: "1h" });
    fireEvent.change(ttl, { target: { value: "" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ ttl_seconds: "" });
    fireEvent.change(pick, { target: { value: "86400" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ ttl_seconds: 86400 });
    fireEvent.change(pick, { target: { value: "" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ ttl_seconds: "" }); // illimitée
  });

  it("reconstruire : les entrées du workflow producteur se saisissent en JSON et se vident", () => {
    const onUpdate = setup({ on_missing: "rebuild", rebuild_inputs: { site: "lyon" } });
    const box = screen.getByLabelText("Entrées du workflow producteur (JSON, facultatif)");
    fireEvent.change(box, { target: { value: '{"site": "paris"}' } });
    expect(onUpdate).toHaveBeenLastCalledWith({ rebuild_inputs: { site: "paris" } });
    fireEvent.change(box, { target: { value: "" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ rebuild_inputs: undefined });
  });

  it("sans « reconstruire », pas de champ d'entrées ; l'option est proposée", () => {
    setup();
    expect(screen.queryByLabelText("Entrées du workflow producteur (JSON, facultatif)")).toBeNull();
    expect(screen.getByRole("option", { name: "Reconstruire avec le workflow producteur" })).toBeTruthy();
  });

  it("écriture : la case « Valeur sensible » est transmise, absente en lecture", () => {
    const onUpdate = setup({ operation: "write" });
    fireEvent.click(screen.getByLabelText("Valeur sensible"));
    expect(onUpdate).toHaveBeenLastCalledWith({ sensitive: true });
  });

  it("lecture : pas de case « Valeur sensible »", () => {
    setup();
    expect(screen.queryByLabelText("Valeur sensible")).toBeNull();
  });

  it("lecture : choisir le workflow remplace la clé ; seuls les workflows qui publient sont proposés", () => {
    const onUpdate = setup();
    const select = screen.getByLabelText("Cache du workflow") as HTMLSelectElement;
    expect([...select.options].map((o) => o.value)).toEqual(["", "inventaire"]);
    fireEvent.change(select, { target: { value: "inventaire" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ workflow: "inventaire" });
  });

  it("un workflow choisi masque la clé", () => {
    setup({ workflow: "inventaire" });
    expect(screen.queryByLabelText("Clé")).toBeNull();
  });

  it("écriture : le choix du workflow est proposé et remplace la clé", () => {
    const onUpdate = setup({ operation: "write" });
    fireEvent.change(screen.getByLabelText("Cache du workflow"), { target: { value: "inventaire" } });
    expect(onUpdate).toHaveBeenLastCalledWith({ workflow: "inventaire" });
    expect(screen.getByLabelText("Clé")).toBeTruthy();
  });

  it("écriture vers un workflow : l'héritage des réglages est coché, se coupe et n'apparaît pas sans workflow", () => {
    const onUpdate = setup({ operation: "write", workflow: "inventaire" });
    const box = screen.getByLabelText(/Reprendre les réglages du workflow/) as HTMLInputElement;
    expect(box.checked).toBe(true);
    fireEvent.click(box);
    expect(onUpdate).toHaveBeenLastCalledWith({ inherit_settings: false });
  });

  it("sans workflow choisi, pas d'option d'héritage", () => {
    setup({ operation: "write" });
    expect(screen.queryByLabelText(/Reprendre les réglages du workflow/)).toBeNull();
  });
});
