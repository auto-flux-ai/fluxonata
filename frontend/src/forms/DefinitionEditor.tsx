import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, type JsonSchema } from "../api";
import { Confirm } from "../components/AdminUi";
import { useApp } from "../context";
import { DefinitionForm, type LookupFn } from "./DefinitionForm";
import { FieldProperties, type InputInfo } from "./FieldProperties";
import { FormIcon, IconButton, IconLabel, fieldIcon } from "./FormIcon";
import { LayoutCanvas } from "./LayoutCanvas";
import { computeLoops, readers, SUBMIT_FIELD, type Rule } from "./rules";
import {
  append,
  COLS,
  fitGroups,
  groupKeys,
  groupOf,
  MAX_HEIGHT,
  membersOf,
  normalize,
  orderedFields,
  place,
  readingOrder,
  sectionOrder,
  topFields,
  withGrid,
} from "./layout";
import { CssTab } from "./CssTab";
import { ModeTabs } from "./ModeTabs";
import { SegmentedControl } from "../components/SegmentedControl";
import { LookMenu } from "./LookMenu";
import { RulesOverlay } from "./rules/RulesOverlay";
import { StyleEditor } from "./StyleEditor";
import { controlIcon, fieldForControl, slotKind, type ControlCard, type SlotDecl } from "./controls";
import { FIELD_TYPES, PART_TYPES, isBlock, type FieldType, type FormDefinition, type FormField, type FormSection, type FormStyle, type Layout } from "./types";
import "./forms.css";
import { keyed } from "../components/keyed";

interface Sel {
  s: number;
  key: string | null;
}
const move = <T,>(a: T[], i: number, d: -1 | 1): T[] => {
  const j = i + d;
  if (j < 0 || j >= a.length) return a;
  const out = [...a];
  [out[i], out[j]] = [out[j] as T, out[i] as T];
  return out;
};

export function inputsOf(schema: JsonSchema | undefined): InputInfo[] {
  const required = new Set(schema?.required ?? []);
  return Object.entries(schema?.properties ?? {}).map(([name, p]) => ({
    name,
    type: String((p as JsonSchema).type ?? "string"),
    required: required.has(name),
  }));
}

/** A field per workflow input, with the type that fits it: the quickest way to a working form. */
export function fieldsFromInputs(schema: JsonSchema | undefined): FormField[] {
  const required = new Set(schema?.required ?? []);
  return Object.entries(schema?.properties ?? {}).map(([name, raw]) => {
    const p = raw as JsonSchema;
    const enumValues = Array.isArray((p as { enum?: unknown }).enum) ? (p as { enum: unknown[] }).enum.map(String) : null;
    const base = { key: name, label: p.title ?? name, required: required.has(name), ...(p.description ? { help: p.description } : {}) };
    if (enumValues) return { ...base, type: "select" as const, options: enumValues.map((value) => ({ value })) };
    if (p.type === "integer" || p.type === "number") return { ...base, type: "number" as const };
    if (p.type === "boolean") return { ...base, type: "checkbox" as const };
    if (p.type === "array") return { ...base, type: "checkbox_list" as const, options: [{ value: "option-1", label: "Option 1" }] };
    return { ...base, type: "text" as const };
  });
}

interface Props {
  def: FormDefinition;
  onChange: (d: FormDefinition) => void;
  edit: boolean;
  /** inputs of the workflow the fields are bound to */
  schema: JsonSchema | undefined;
  connections: string[];
  /** where the preview's dynamic lists come from; absent: the preview explains instead of loading */
  lookup?: LookupFn;
  /** extra controls for the toolbar (the form page puts its « reference inputs » choice there) */
  toolbarExtra?: React.ReactNode;
  /** designing the sub-fields of a custom control: one section, no workflow, no style (published controls may be nested) */
  control?: boolean;
  /** designing a control: its slots (the sub-fields may take their options from one) */
  slots?: Record<string, SlotDecl>;
  /** designing a control: declare slots (a nested control that has some is plugged into the slots of this one, created when missing) */
  onSlots?: (next: Record<string, SlotDecl>) => void;
  /** the control being designed: it is never offered in its own palette (a control cannot use itself) */
  selfSlug?: string;
}

const BLOCK_DEFAULTS: Record<string, Partial<FormField>> = {
  heading: { label: "Titre de la partie", level: 3 },
  paragraph: { label: "Texte d'explication à compléter." },
  divider: { label: "" },
  group: { label: "Groupe" },
  chart: {
    label: "Graphique",
    chart: {
      kind: "bar",
      x: "categorie",
      y: ["valeur"],
      rows: [
        { categorie: "A", valeur: 3 },
        { categorie: "B", valeur: 5 },
        { categorie: "C", valeur: 2 },
      ],
    },
  },
};
const HISTORY = 100;

/** The form designer: a toolbar (undo, redo, add, views, validity), a palette, sections laid out on a 12-column grid, the
 * properties of a field, the style, the author's CSS and a live preview. It is shared by the form page and the workflow's
 * input-form tab; the caller keeps the definition and decides when it is saved. */
export function DefinitionEditor({ def, onChange, edit, schema, connections, lookup, toolbarExtra, control, selfSlug, slots, onSlots }: Props) {
  const { workspace } = useApp();
  const controls = useQuery({
    queryKey: ["control-library-published", workspace.slug],
    queryFn: () => api<{ results: ControlCard[] }>(`/workspaces/${workspace.slug}/control-library/?published=1`),
  });
  const inputs = useMemo(() => inputsOf(schema), [schema]);
  const [sel, setSel] = useState<Sel>({ s: 0, key: null });
  const [tab, setTab] = useState("build");
  const [look, setLook] = useState<"simple" | "css">("simple");
  const [previewW, setPreviewW] = useState<"full" | "tablet" | "phone">("full");
  // under 768 px the designer is not usable: only the preview is offered (publication stays available from the page header)
  const [narrow, setNarrow] = useState(() => typeof window !== "undefined" && window.matchMedia("(max-width: 767px)").matches);
  useEffect(() => {
    const m = window.matchMedia("(max-width: 767px)");
    const on = () => setNarrow(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  const [preview, setPreview] = useState<Record<string, unknown>>({});
  const [confirm, setConfirm] = useState<null | { title: string; run: () => void }>(null);
  const [showPalette, setShowPalette] = useState(true);
  const [search, setSearch] = useState("");
  const [problems, setProblems] = useState<string[] | null>(null);

  // undo / redo: our own edits are remembered, a definition replaced from outside (reload) starts a new history
  const past = useRef<FormDefinition[]>([]);
  const future = useRef<FormDefinition[]>([]);
  const last = useRef(def);
  useEffect(() => {
    if (def !== last.current) {
      past.current = [];
      future.current = [];
      last.current = def;
    }
  }, [def]);
  const commit = (next: FormDefinition) => {
    past.current.push(def);
    if (past.current.length > HISTORY) past.current.shift();
    future.current = [];
    last.current = next;
    onChange(next);
  };
  const undo = () => {
    const prev = past.current.pop();
    if (prev) {
      future.current.push(def);
      last.current = prev;
      onChange(prev);
    }
  };
  const redo = () => {
    const next = future.current.pop();
    if (next) {
      past.current.push(def);
      last.current = next;
      onChange(next);
    }
  };

  // validity, as the server sees it (debounced): the pill of the toolbar
  useEffect(() => {
    if (!edit || control) return;
    const timer = window.setTimeout(() => {
      api<{ definition?: Record<string, string> }>(`/workspaces/${workspace.slug}/form-library/check/`, { json: { definition: def } })
        .then((r) => setProblems(Object.entries(r.definition ?? {}).map(([k, v]) => `${k} : ${v}`)))
        .catch(() => setProblems(null));
    }, 700);
    return () => window.clearTimeout(timer);
  }, [def, edit, control, workspace.slug]);

  const si = Math.min(sel.s, def.sections.length - 1);
  const section = def.sections[si] as FormSection;
  const used = new Set(orderedFields(def).map((f) => f.key));
  const fields = sectionOrder(section.fields); // each group followed by its own fields

  const patchSection = (i: number, patch: Partial<FormSection>) => commit({ ...def, sections: def.sections.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  const setFields = (i: number, next: FormField[]) => patchSection(i, { fields: fitGroups(next) }); // a group is always as tall as what it holds
  /** the grid a field sits in: the one of its group, or null for the grid of the section */
  const gridOf = (list: FormField[], f: FormField): string | null => groupOf(f, groupKeys(list)) ?? null;
  const gridList = (list: FormField[], group: string | null) => (group ? membersOf(list, group) : topFields(list));
  /** the group a new field goes into: the one that is selected (its own fields are chosen to be changed, not a target) */
  const targetGroup = (type?: FieldType): string | null => (current?.type === "group" && type !== "group" ? current.key : null);
  const current = sel.key ? fields.find((f) => f.key === sel.key) : undefined;
  // every other data field of the form, wherever it is laid out. Conditions may read any of them, even one that already reads this field
  // (the evaluation is repeated until stable); only a loop through a calculated value is refused.
  const readable = (() => {
    if (!current) return { earlier: [] as FormField[], calcFields: [] as FormField[] };
    const all = orderedFields(def).filter((f) => !isBlock(f.type) && f.key !== current.key);
    const loops = computeLoops(orderedFields(def), current.key);
    const readersOf = readers(orderedFields(def), current.key); // a formula may not read what already reads this field
    // the field itself comes last: a condition may read its own value (to adjust how it asks for it)
    const itself = { ...current, label: `${current.label || current.key} (ce champ)` };
    return { earlier: [...all.filter((f) => !loops.has(f.key)), itself], calcFields: all.filter((f) => !readersOf.has(f.key)) };
  })();
  const earlier = readable.earlier;

  const freeKey = (prefix: string, start: number) => {
    let n = start;
    while (used.has(`${prefix}${n}`)) n++;
    return `${prefix}${n}`;
  };
  /** a new field or block goes to the end of the selected group, else to the end of the section */
  const addInto = (f: FormField) => {
    const g = targetGroup(f.type);
    setFields(si, withGrid(section.fields, g, append(gridList(section.fields, g), g ? { ...f, group: g } : f)));
    setSel({ s: si, key: f.key });
  };
  const addField = (type: FieldType) => {
    let f: FormField;
    if (isBlock(type)) f = { key: freeKey(type === "group" ? "groupe_" : "bloc_", used.size + 1), type, ...BLOCK_DEFAULTS[type] } as FormField;
    else {
      const free = inputs.find((i) => !used.has(i.name));
      const key = free?.name ?? freeKey("champ_", used.size + 1);
      const label = FIELD_TYPES.find((t) => t.type === type)?.label ?? key;
      const searchSlot = control && type === "combobox" ? Object.keys(slots ?? {}).find((n) => slotKind(slots, n) === "list") : undefined; // dans un contrôle : reliée à un emplacement, sans options fixes
      f = {
        key,
        label: free ? free.name : label,
        type,
        ...(searchSlot
          ? { options_from: searchSlot }
          : type === "select" || type === "radio" || type === "combobox" || type === "checkbox_list"
            ? { options: [{ value: "option-1", label: "Option 1" }] }
            : {}),
        ...(type === "datagrid" ? { columns: [{ key: "colonne1", label: "Colonne 1", type: "text" as const }] } : {}),
      };
    }
    addInto(f);
  };
  const addControl = (c: ControlCard) => {
    if (!c.published) return;
    let f = fieldForControl({ slug: c.slug, published: c.published }, freeKey(`${c.slug.replace(/-/g, "_")}_`, 1));
    const inner = Object.entries(f.control?.spec.slots ?? {});
    if (control && inner.length > 0) {
      // a nested control has slots: they are plugged into the slots of THIS control (same names; a missing one is declared here, up to 10)
      const own = { ...(slots ?? {}) };
      const map: Record<string, string> = {};
      for (const [name, sl] of inner) {
        if (!own[name] && Object.keys(own).length < 10)
          own[name] = { ...(sl.label ? { label: sl.label } : {}), ...(sl.kind === "value" ? { kind: "value" as const } : {}) };
        if (own[name] && slotKind(own, name) === slotKind(f.control?.spec.slots, name)) map[name] = name;
      }
      f = { ...f, slot_map: map };
      onSlots?.(own);
    }
    addInto(f);
  };
  const addSection = () => {
    commit({ ...def, sections: [...def.sections, { id: `s${Date.now().toString(36)}`, title: `Section ${def.sections.length + 1}`, fields: [] }] });
    setSel({ s: def.sections.length, key: null });
  };
  const removeSection = (i: number) => {
    commit({ ...def, sections: def.sections.filter((_, j) => j !== i) });
    setSel({ s: 0, key: null });
  };
  const removeField = (key: string) => {
    // a group goes with its fields (the confirmation says so); the others leave their own grid
    setFields(
      si,
      section.fields.filter((f) => f.key !== key && f.group !== key),
    );
    setSel({ s: si, key: null });
  };
  /** The fields of a group come out into the grid of the section, below what is there, and the empty frame goes away. */
  const ungroup = (key: string) => {
    let top = topFields(section.fields).filter((f) => f.key !== key);
    for (const m of readingOrder(membersOf(section.fields, key))) {
      const { group: _g, ...free } = m;
      top = append(top, free);
    }
    setFields(si, top);
    setSel({ s: si, key: null });
  };
  /** A field, a control or a group goes to another grid (dropped on it, or chosen in the toolbar): the grid of another section, or the inside of
   * a group (named « 2 » or « 2/g1 »). It keeps all its settings, and the rules and conditions that read it keep reading it, since they find a
   * field wherever it is laid out. A group takes its fields along and never goes into another group. */
  const transfer = (from: number, key: string, toGrid: string, at?: { row: number; col: number }) => {
    const [toText, toGroup = null] = toGrid.split("/");
    const to = Number(toText);
    const src = def.sections[from];
    const dst = def.sections[to];
    const f = src?.fields.find((x) => x.key === key);
    if (!src || !dst || !f || (f.type === "group" && toGroup)) return;
    const inside = f.type === "group" ? membersOf(src.fields, key) : [];
    const left = src.fields.filter((x) => x.key !== key && !inside.includes(x));
    const base = from === to ? left : dst.fields;
    if (toGroup && !base.some((x) => x.key === toGroup && x.type === "group")) return;
    const moved: FormField = toGroup ? { ...f, group: toGroup } : (({ group: _g, ...free }) => free)(f);
    let next = append(gridList(base, toGroup), moved);
    if (at) next = place(next, key, { row: at.row, col: at.col, span: f.layout?.span ?? COLS, height: f.layout?.height });
    const landed = fitGroups([...withGrid(base, toGroup, next), ...inside]);
    commit({ ...def, sections: def.sections.map((s, j) => (j === to ? { ...s, fields: landed } : j === from ? { ...s, fields: fitGroups(left) } : s)) });
    setSel({ s: to, key });
  };
  const placeField = (key: string, l: Layout) => {
    const f = section.fields.find((x) => x.key === key);
    const g = f ? gridOf(section.fields, f) : null;
    setFields(si, withGrid(section.fields, g, place(gridList(section.fields, g), key, l)));
  };
  const fillFromInputs = () => {
    let next = topFields(section.fields);
    for (const f of fieldsFromInputs(schema).filter((x) => !used.has(x.key))) next = append(next, f);
    setFields(si, withGrid(section.fields, null, next));
  };
  const setStyle = (style: FormStyle | undefined) => {
    const { style: _old, ...rest } = def;
    commit(style ? { ...rest, style } : rest);
  };
  const setSubmit = (rules: Rule[] | undefined) => {
    const { submit: _old, ...rest } = def;
    commit(rules?.length ? { ...rest, submit: { rules } } : rest);
  };
  const [submitOpen, setSubmitOpen] = useState(false);
  const setCss = (css: string | undefined) => {
    const { css: _old, ...rest } = def;
    commit(css ? { ...rest, css } : rest);
  };

  /** where the selected item may be sent: the other sections, and the inside of the groups (not its own grid; a group never goes into a group) */
  const targets = (() => {
    if (!current) return [] as { id: string; label: string }[];
    const here = gridOf(section.fields, current) === null ? String(si) : `${si}/${current.group}`;
    const out: { id: string; label: string }[] = [];
    def.sections.forEach((s, j) => {
      if (String(j) !== here) out.push({ id: String(j), label: s.title || `Section ${j + 1}` });
      if (current.type === "group") return;
      for (const g of s.fields.filter((f) => f.type === "group" && `${j}/${f.key}` !== here))
        out.push({ id: `${j}/${g.key}`, label: `↳ ${g.label || g.key} (${s.title || `section ${j + 1}`})` });
    });
    return out;
  })();
  const toolbar = current && edit && (
    <div className="fb-toolbar" role="toolbar" aria-label={`Placer « ${current.label || current.key} »`}>
      {/* biome-ignore lint/a11y/useSemanticElements: rôle explicite conservé ; l'élément natif changerait la mise en forme */}
      <span className="fb-tgroup" role="group" aria-label="Déplacer">
        <IconButton
          icon="back"
          label="Décaler d'une colonne vers la gauche"
          onClick={() => placeField(current.key, { ...(current.layout as Layout), col: (current.layout as Layout).col - 1 })}
        />
        <IconButton
          icon="right"
          label="Décaler d'une colonne vers la droite"
          onClick={() => placeField(current.key, { ...(current.layout as Layout), col: (current.layout as Layout).col + 1 })}
        />
        <IconButton
          icon="up"
          label="Monter d'une ligne"
          onClick={() => placeField(current.key, { ...(current.layout as Layout), row: (current.layout as Layout).row - 1 })}
          disabled={(current.layout as Layout).row <= 1}
        />
        <IconButton
          icon="down"
          label="Descendre d'une ligne"
          onClick={() => placeField(current.key, { ...(current.layout as Layout), row: (current.layout as Layout).row + 1 })}
        />
      </span>
      {/* biome-ignore lint/a11y/useSemanticElements: rôle explicite conservé ; l'élément natif changerait la mise en forme */}
      <span className="fb-tgroup" role="group" aria-label="Redimensionner">
        <IconButton
          icon="narrower"
          label="Réduire d'une colonne"
          onClick={() => placeField(current.key, { ...(current.layout as Layout), span: (current.layout as Layout).span - 1 })}
          disabled={(current.layout as Layout).span <= 1}
        />
        <IconButton
          icon="taller"
          label="Plus haut d'une ligne"
          onClick={() => placeField(current.key, { ...(current.layout as Layout), height: ((current.layout as Layout).height ?? 1) + 1 })}
          disabled={current.type === "group" || ((current.layout as Layout).height ?? 1) >= MAX_HEIGHT}
        />
        <IconButton
          icon="shorter"
          label="Moins haut d'une ligne"
          onClick={() => placeField(current.key, { ...(current.layout as Layout), height: ((current.layout as Layout).height ?? 1) - 1 })}
          disabled={current.type === "group" || ((current.layout as Layout).height ?? 1) <= 1}
        />
        <IconButton
          icon="wider"
          label="Élargir d'une colonne"
          onClick={() => placeField(current.key, { ...(current.layout as Layout), span: (current.layout as Layout).span + 1 })}
          disabled={(current.layout as Layout).span >= COLS}
        />
      </span>
      {targets.length > 0 && (
        <span className="fb-tgroup">
          <label className="sr-only" htmlFor="fb-move-section">
            Déplacer vers une autre section
          </label>
          <select id="fb-move-section" value="" onChange={(e) => e.target.value !== "" && transfer(si, current.key, e.target.value)}>
            <option value="">Déplacer vers…</option>
            {targets.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}
              </option>
            ))}
          </select>
        </span>
      )}
      {current.type === "group" && (
        <IconButton
          icon="back"
          label={`Dégrouper « ${current.label || current.key} » : ses champs retournent dans la section`}
          onClick={() => ungroup(current.key)}
        />
      )}
      {/* biome-ignore lint/a11y/useSemanticElements: rôle explicite conservé ; l'élément natif changerait la mise en forme */}
      <span className="fb-tgroup fb-tdel" role="group" aria-label="Supprimer">
        <IconButton
          icon="trash"
          danger
          label={`Supprimer ${current.type === "group" ? "le groupe" : "le champ"} ${current.label || current.key}`}
          onClick={() =>
            current.type === "group"
              ? setConfirm({
                  title: `Supprimer le groupe « ${current.label || current.key} » et ses ${membersOf(section.fields, current.key).length} champ(s) ?`,
                  run: () => removeField(current.key),
                })
              : removeField(current.key)
          }
        />
      </span>
    </div>
  );

  const canvas = (
    <div className="fb-canvas">
      {(control ? def.sections.slice(0, 1) : def.sections).map((s, i) => (
        <section key={s.id ?? i} className="fb-panel" aria-label={control ? "Sous-champs du contrôle" : `Section ${i + 1}`}>
          {!control && (
            <div className="fb-sec-head">
              <input
                aria-label={`Titre de la section ${i + 1}`}
                value={s.title}
                disabled={!edit}
                onFocus={() => setSel((p) => (p.s === i ? p : { s: i, key: null }))}
                onChange={(e) => patchSection(i, { title: e.target.value })}
              />
              {edit && (
                <span className="fb-tools">
                  <IconButton
                    icon="up"
                    label={`Monter la section ${s.title}`}
                    onClick={() => commit({ ...def, sections: move(def.sections, i, -1) })}
                    disabled={i === 0}
                  />
                  <IconButton
                    icon="down"
                    label={`Descendre la section ${s.title}`}
                    onClick={() => commit({ ...def, sections: move(def.sections, i, 1) })}
                    disabled={i === def.sections.length - 1}
                  />
                  <IconButton
                    icon="trash"
                    danger
                    label={`Supprimer la section ${s.title}`}
                    onClick={() =>
                      setConfirm({ title: `Supprimer la section « ${s.title} » et ses ${s.fields.length} champ(s) ?`, run: () => removeSection(i) })
                    }
                    disabled={def.sections.length === 1}
                  />
                </span>
              )}
            </div>
          )}
          {!control && (
            <input
              aria-label={`Texte d'introduction de la section ${i + 1}`}
              placeholder="Texte d'introduction (facultatif)"
              disabled={!edit}
              value={s.description ?? ""}
              onChange={(e) => patchSection(i, { description: e.target.value })}
              style={{ width: "100%", marginBottom: 8 }}
            />
          )}
          {s.fields.length === 0 && (
            <p className="hint">
              {control ? "Aucun sous-champ : cliquez sur un élément de la palette." : "Aucun champ : cliquez sur un élément de la palette."}
            </p>
          )}
          {i === si && edit && (
            <div className="fb-tslot">{toolbar || <p className="hint">Sélectionnez un champ pour le déplacer ou le redimensionner.</p>}</div>
          )}
          <LayoutCanvas
            fields={readingOrder(topFields(s.fields))}
            selectedKey={i === si ? sel.key : null}
            edit={edit}
            label={`Grille de la section ${s.title}`}
            gridId={String(i)}
            onTransfer={(key, to, at) => transfer(i, key, to, at)}
            onSelect={(key) => setSel({ s: i, key })}
            onPlace={(key, l) => {
              setSel({ s: i, key });
              setFields(i, withGrid(s.fields, null, place(topFields(s.fields), key, l)));
            }}
            renderGroup={(g) => (
              <LayoutCanvas
                fields={readingOrder(membersOf(s.fields, g.key))}
                selectedKey={i === si ? sel.key : null}
                edit={edit}
                label={`Champs du groupe ${g.label || g.key}`}
                gridId={`${i}/${g.key}`}
                innerGrid
                onTransfer={(key, to, at) => transfer(i, key, to, at)}
                onSelect={(key) => setSel({ s: i, key })}
                onPlace={(key, l) => {
                  setSel({ s: i, key });
                  setFields(i, withGrid(s.fields, g.key, place(membersOf(s.fields, g.key), key, l)));
                }}
              />
            )}
          />
        </section>
      ))}
      {edit && !control && (
        <p>
          <button type="button" onClick={addSection}>
            <IconLabel icon="section">Ajouter une section</IconLabel>
          </button>
        </p>
      )}
    </div>
  );

  const q = search.trim().toLowerCase();
  const firstSlot = control ? Object.keys(slots ?? {}).find((n) => slotKind(slots, n) === "list") : undefined; // une liste avec recherche d'un contrôle lit toujours un emplacement
  const rows = (group: "data" | "content") =>
    FIELD_TYPES.filter(
      (t) =>
        (!control || PART_TYPES.includes(t.type) || (t.type === "combobox" && firstSlot !== undefined)) &&
        (t.group === "content") === (group === "content") &&
        (!q || `${t.label} ${t.hint}`.toLowerCase().includes(q)),
    );
  const palette = (
    <aside className="fb-pal" aria-label="Palette de champs">
      <div className="fb-psearch">
        <FormIcon name="search" size={16} />
        <input aria-label="Rechercher un élément" placeholder="Rechercher un élément" value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>
      <p className="hint">Cliquez sur un élément pour l'ajouter à la section choisie.</p>
      {(["data", "content"] as const).map(
        (g) =>
          rows(g).length > 0 && (
            <div key={g}>
              <h3 className="fb-ph">{g === "data" ? "Champs" : "Contenu"}</h3>
              <ul className="fb-plist">
                {rows(g).map((t) => (
                  <li key={t.type}>
                    <button type="button" className={`fb-prow ${g}`} title={t.hint} onClick={() => addField(t.type)}>
                      <FormIcon name={fieldIcon(t.type)} />
                      <span>{t.label}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ),
      )}
      {(controls.data?.results ?? []).filter((c) => c.slug !== selfSlug).filter((c) => !q || `${c.name} ${c.description}`.toLowerCase().includes(q)).length >
        0 && (
        <div>
          <h3 className="fb-ph">Contrôles personnalisés</h3>
          <ul className="fb-plist">
            {(controls.data?.results ?? [])
              .filter((c) => c.slug !== selfSlug)
              .filter((c) => !q || `${c.name} ${c.description}`.toLowerCase().includes(q))
              .map((c) => (
                <li key={c.slug}>
                  <button type="button" className="fb-prow custom" title={c.description || c.name} onClick={() => addControl(c)}>
                    <FormIcon name={controlIcon(c.published?.icon ?? c.icon)} />
                    <span>{c.published?.name ?? c.name}</span>
                  </button>
                </li>
              ))}
          </ul>
        </div>
      )}
      {!q && inputs.length > 0 && (
        <div>
          <h3 className="fb-ph">Workflow</h3>
          <ul className="fb-plist">
            <li>
              <button type="button" className="fb-prow wf" onClick={fillFromInputs} disabled={inputs.every((i) => used.has(i.name))}>
                <FormIcon name="wand" />
                <span>Un champ par entrée</span>
              </button>
            </li>
          </ul>
        </div>
      )}
      {q && rows("data").length + rows("content").length === 0 && <p className="hint">Aucun élément ne correspond.</p>}
    </aside>
  );

  const bad = problems?.length ?? 0;
  const pill = problems !== null && (
    <span className={`fb-pill ${bad ? "bad" : "ok"}`} role="status">
      <FormIcon name={bad ? "warn" : "check"} size={14} />
      {bad ? `${bad} problème(s)` : "Valide"}
    </span>
  );
  const tabs = narrow
    ? [{ id: "preview", label: "Aperçu", icon: "eye" as const }]
    : [
        { id: "build", label: "Éditeur", icon: "design" as const },
        ...(control ? [] : [{ id: "look", label: "Apparence", icon: "palette" as const }]),
        { id: "preview", label: "Aperçu", icon: "eye" as const },
      ];
  const sample = (
    <DefinitionForm definition={def} values={preview} onChange={setPreview} lookup={lookup}>
      {(submit) => (
        <button type="button" className="primary" disabled={submit.blocked}>
          {submit.label ?? "Envoyer"}
        </button>
      )}
    </DefinitionForm>
  );
  return (
    <div className="fb-editor-fill">
      <div className="fb-bar" role="toolbar" aria-label="Outils de l'éditeur de formulaire">
        <span className="fb-grp">
          <IconButton icon="undo" label="Annuler" onClick={undo} disabled={!edit || past.current.length === 0} />
          <IconButton icon="redo" label="Rétablir" onClick={redo} disabled={!edit || future.current.length === 0} />
        </span>
        {tab === "build" && edit && (
          <button
            type="button"
            className="fb-addbtn"
            aria-pressed={showPalette}
            onClick={() => setShowPalette(!showPalette)}
            title="Afficher ou masquer la palette"
          >
            <IconLabel icon="plus">Ajouter</IconLabel>
          </button>
        )}
        <LookMenu
          look={look}
          onLook={(v) => {
            setLook(v);
            setTab("look");
          }}
          enabled={!narrow && !control}
        >
          <ModeTabs tabs={tabs} active={narrow ? "preview" : tab} onChange={setTab} label="Vue de l'éditeur" />
        </LookMenu>
        {!narrow && !control && (edit || Boolean(def.submit?.rules?.length)) && (
          <button
            type="button"
            className="fb-addbtn"
            onClick={() => setSubmitOpen(true)}
            title="Conditions du bouton d'envoi : le masquer, le bloquer avec un message, changer son libellé"
          >
            <IconLabel icon="rule">{`Bouton d'envoi${def.submit?.rules?.length ? ` (${def.submit.rules.length})` : ""}`}</IconLabel>
          </button>
        )}
        <span className="fb-spacer" />
        {toolbarExtra}
        {pill}
      </div>
      {bad > 0 && (
        <ul className="fb-problems" aria-label="Problèmes du formulaire">
          {keyed((problems ?? []).slice(0, 4), (p) => p).map(({ item: p, key }) => (
            <li key={key}>{p}</li>
          ))}
          {bad > 4 && <li>… et {bad - 4} autre(s)</li>}
        </ul>
      )}
      {narrow && (
        <p role="note" className="notice">
          Édition recommandée sur grand écran : sur un téléphone, vous pouvez consulter l'aperçu du formulaire. Ouvrez-le sur un ordinateur ou une tablette pour
          le modifier.
        </p>
      )}
      <div className="fb-body">
        {!narrow && tab === "build" && (
          <div className={`fb-builder${showPalette && edit ? "" : " nopal"}`}>
            {showPalette && edit && palette}
            {canvas}
            <aside className="fb-panel" aria-label="Propriétés">
              <h2>Propriétés</h2>
              {current ? (
                <fieldset disabled={!edit} style={{ border: 0, padding: 0, margin: 0 }}>
                  <FieldProperties
                    key={`${si}-${fields.findIndex((x) => x.key === current.key)}`}
                    field={current}
                    earlier={earlier}
                    calcFields={readable.calcFields}
                    inputs={inputs}
                    connections={connections}
                    part={control}
                    slots={control ? slots : undefined}
                    onChange={(f) => {
                      const g = gridOf(section.fields, current);
                      setFields(
                        si,
                        withGrid(
                          section.fields,
                          g,
                          normalize(gridList(section.fields, g)).map((x) => (x.key === current.key ? f : x)),
                        ),
                      );
                      if (f.key !== current.key) setSel({ s: si, key: f.key });
                    }}
                  />
                </fieldset>
              ) : (
                <p className="hint">
                  Sélectionnez un champ pour le régler : libellé, type, liaison au workflow, choix, placement, règle d'affichage. Glissez-le sur la grille pour
                  le déplacer.
                </p>
              )}
            </aside>
          </div>
        )}
        {!narrow && tab === "look" && (
          <div className="fb-look">
            {look === "simple" ? (
              <section className="fb-panel fb-stylepanel" aria-label="Style du formulaire">
                <StyleEditor style={def.style} onChange={setStyle} edit={edit} />
                <div className="fb-scroll">
                  <h2 className="fb-prevh">Aperçu</h2>
                  {sample}
                </div>
              </section>
            ) : (
              <CssTab def={def} onCss={setCss} edit={edit} lookup={lookup} />
            )}
          </div>
        )}
        {(narrow || tab === "preview") && (
          <section className="fb-panel fb-scroll" aria-label="Aperçu du formulaire">
            <p className="hint">
              Voici ce que verra la personne : placement, style, CSS, règles d'affichage et conditions du bouton d'envoi s'appliquent. Rien n'est envoyé.
            </p>
            <div className="cs-modes">
              <SegmentedControl
                label="Largeur de l'aperçu"
                active={previewW}
                onChange={(v) => setPreviewW(v as "full" | "tablet" | "phone")}
                segments={[
                  { id: "full", label: "Bureau", icon: "layers" },
                  { id: "tablet", label: "Tablette 768", icon: "list" },
                  { id: "phone", label: "Mobile 390", icon: "phone" },
                ]}
              />
            </div>
            <div className="fb-previewframe" data-width={previewW} style={{ maxWidth: previewW === "phone" ? 390 : previewW === "tablet" ? 768 : undefined }}>
              {sample}
            </div>
          </section>
        )}
      </div>
      {submitOpen && (
        <RulesOverlay
          field={{ ...SUBMIT_FIELD, rules: def.submit?.rules }}
          earlier={orderedFields(def).filter((f) => !isBlock(f.type))}
          onApply={(next) => setSubmit(next.rules)}
          onClose={() => setSubmitOpen(false)}
        />
      )}
      {confirm && (
        <Confirm
          title={confirm.title}
          confirmLabel="Confirmer"
          onConfirm={() => {
            confirm.run();
            setConfirm(null);
          }}
          onCancel={() => setConfirm(null)}
        >
          Cette action modifie le formulaire.
        </Confirm>
      )}
    </div>
  );
}
