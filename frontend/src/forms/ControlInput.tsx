import { DefinitionForm } from "./DefinitionForm";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode, useEffectEvent } from "react";
import type { LookupFn } from "./DefinitionForm";
import { DualList } from "./DualList";
import { OptionPicker } from "./OptionPicker";
import { detailsOf, hasDetails, itemsOf, MAX_ROWS, regroup, rowDefinition, seedOf, type ControlItem, type ControlPrefill } from "./controls";
import { FormIcon, IconButton, IconLabel } from "./FormIcon";
import { isEmpty } from "./logic";
import { validateDefinition } from "./logic";
import { waitingFor } from "./serviceParams";
import { fillValue, valueParts, type Given } from "./slotValues";
import { isBlock, isFieldLink, serviceOf, type DataSource, type FormField, type SlotSource } from "./types";
import { slotKind } from "./controls";

/** Une ligne repliée en quelques mots : les premières valeurs saisies, dans l'ordre des sous-champs. */
const summaryOf = (parts: FormField[], row: Record<string, unknown>): string =>
  parts
    .filter((p) => !isBlock(p.type))
    .map((p) => row[p.key])
    .filter((v) => (typeof v === "string" && v.trim() !== "") || typeof v === "number")
    .slice(0, 3)
    .join(" · ") || "(vide)";

type Row = Record<string, unknown>;
const opt = (o: ControlItem) => (
  <option key={o.value} value={o.value} disabled={o.disabled}>
    {o.label || o.value}
  </option>
);
/** consecutive options sharing a group, in order ("" = no group) */
const groupsOf = (items: ControlItem[]): [string, ControlItem[]][] =>
  items.reduce<[string, ControlItem[]][]>((out, o) => {
    const g = o.group ?? "";
    const last = out[out.length - 1];
    if (last && last[0] === g) last[1].push(o);
    else out.push([g, [o]]);
    return out;
  }, []);
const asRow = (v: unknown): Row => (v !== null && typeof v === "object" && !Array.isArray(v) ? (v as Row) : {});

interface Props {
  field: FormField;
  id: string;
  value: unknown /** the values of the whole form: they fill the placeholders of the service's path */;
  values?: Row;
  lookup?: LookupFn /** which service readings may load now (the field's rules may put them under conditions) */;
  allow?: { options: boolean; prefill: boolean };
  error?: string;
  disabled?: boolean;
  onChange: (v: unknown) => void;
}

export const paramsOf = (names: string[] | undefined, values: Row): Record<string, string> =>
  Object.fromEntries((names ?? []).map((p) => [p, values[p] === undefined || values[p] === null ? "" : String(values[p])]));

/** The options a service gives (after the fixed ones), asked of the server, which asks the service. */
function useServiceItems(key: string, source: DataSource | undefined, values: Row, lookup: LookupFn | undefined, enabled: boolean) {
  const params = JSON.stringify(paramsOf(source?.params, values));
  const waiting = waitingFor(source, values);
  const waitKey = waiting.join(",");
  const hasSource = Boolean(source); // la recherche se relance si l'existence de la source, ses paramètres ou l'attente changent
  const [state, setState] = useState<{ items: ControlItem[]; loading: boolean; error: string }>({ items: [], loading: false, error: "" });
  useEffect(() => {
    if (!hasSource || !lookup || !enabled || waitKey) {
      setState({ items: [], loading: false, error: "" });
      return;
    }
    let live = true;
    setState((s) => ({ ...s, loading: true, error: "" }));
    const timer = window.setTimeout(() => {
      lookup(key, JSON.parse(params) as Record<string, string>)
        .then((r) => {
          if (live) setState({ items: r as ControlItem[], loading: false, error: "" });
        })
        .catch((e: unknown) => {
          if (live) setState({ items: [], loading: false, error: e instanceof Error ? e.message : "La liste n'a pas pu être chargée." });
        });
    }, 300);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [key, hasSource, lookup, params, enabled, waitKey]);
  return { ...state, waiting: enabled ? waiting : [] };
}

type SlotState = { items: ControlItem[]; loading: boolean; error: string; waiting: string[]; value?: string; locked?: boolean };
/** What a control hands to the controls nested in it: the options of its slots, the slots searched while typing, and how to search one.
 * A nested control plugs its own slots into these (`slot_map`) and never reads a service itself. */
type SlotScope = { slots: Record<string, SlotState>; searched: Record<string, DataSource>; search: (slot: string, q: string) => Promise<unknown> };
const Scope = createContext<SlotScope | null>(null);
const through = <T,>(link: Record<string, string>, from: Record<string, T>): Record<string, T> =>
  Object.fromEntries(
    Object.entries(link)
      .filter(([, parent]) => from[parent] !== undefined)
      .map(([child, parent]) => [child, from[parent] as T]),
  );
/** A slot of a nested control that takes the value of a sub-field next to it (`@key` in `slot_map`): that value, as any slot that offers one value. */
const siblingSlots = (link: Record<string, string>, row: Row): Record<string, SlotState> =>
  Object.fromEntries(
    Object.entries(link)
      .filter(([, target]) => target.startsWith("@"))
      .map(([child, target]) => {
        const raw = row[target.slice(1)];
        const text = typeof raw === "string" || typeof raw === "number" ? String(raw) : "";
        return [child, { items: text ? [{ value: text }] : [], loading: false, error: "", waiting: [], value: text || undefined, locked: false }];
      }),
  );
/** The options of every slot of a control: the form field plugs a reading of a service into each (its own connection), the server asks them
 * one by one for the worker. A slot waits for the fields its path reads; a failing slot is empty with a message and never blocks the others. */
function useSlots(key: string, sources: Record<string, SlotSource> | undefined, values: Row, lookup: LookupFn | undefined, enabled: boolean) {
  const reads = (n: string) => serviceOf(sources?.[n]);
  const names = Object.keys(sources ?? {}).filter((n) => reads(n) && !(reads(n)?.params ?? []).includes("q")); // un emplacement « avec q » se charge à la frappe (voir `searchLookup`) ; un lien vers un champ n'appelle rien
  const signature = JSON.stringify(names.map((n) => [n, paramsOf(reads(n)?.params, values), waitingFor(reads(n), values)]));
  const [state, setState] = useState<Record<string, SlotState>>({});
  useEffect(() => {
    const plan = JSON.parse(signature) as [string, Record<string, string>, string[]][];
    if (!lookup || !enabled || plan.length === 0) {
      setState({});
      return;
    }
    let live = true;
    setState(Object.fromEntries(plan.map(([n, , wait]) => [n, { items: [], loading: wait.length === 0, error: "", waiting: wait }])));
    const timer = window.setTimeout(() => {
      for (const [n, params, wait] of plan) {
        if (wait.length > 0) continue;
        lookup(key, params, "options", n)
          .then((r) => {
            if (live) setState((s) => ({ ...s, [n]: { items: r as ControlItem[], loading: false, error: "", waiting: [] } }));
          })
          .catch((e: unknown) => {
            if (live)
              setState((s) => ({
                ...s,
                [n]: { items: [], loading: false, error: e instanceof Error ? e.message : "La liste n'a pas pu être chargée.", waiting: [] },
              }));
          });
      }
    }, 300);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [key, signature, lookup, enabled]);
  return state;
}

/** The whole value a service pre-fills the control with, while the person has not touched it; they may ask for it again. */
function usePrefill(
  key: string,
  cfg: ControlPrefill | undefined,
  values: Row,
  lookup: LookupFn | undefined,
  enabled: boolean,
  value: unknown,
  fill: (v: unknown) => void,
  touched: { current: boolean },
) {
  const params = JSON.stringify(paramsOf(cfg?.params, values));
  const [state, setState] = useState<{ loading: boolean; error: string; done: boolean }>({ loading: false, error: "", done: false });
  const ours = useRef<string | null>(null);
  const current = useRef(value);
  current.current = value;
  const hasCfg = Boolean(cfg); // la clé et l'existence de la configuration identifient la requête
  const applyFill = useEffectEvent((v: unknown) => fill(v));
  const run = useCallback(() => {
    if (!hasCfg || !lookup || !enabled) return () => undefined;
    let live = true;
    setState((s) => ({ ...s, loading: true, error: "" }));
    lookup(key, JSON.parse(params) as Record<string, string>, "prefill")
      .then((r) => {
        if (!live) return;
        const mine = ours.current !== null && JSON.stringify(current.current) === ours.current;
        if (!touched.current && (isEmpty(current.current) || mine)) {
          ours.current = JSON.stringify(r);
          touched.current = false;
          applyFill(r);
        }
        setState({ loading: false, error: "", done: true });
      })
      .catch((e: unknown) => {
        if (live) setState({ loading: false, error: e instanceof Error ? e.message : "Le service n'a pas répondu.", done: false });
      });
    return () => {
      live = false;
    };
  }, [key, hasCfg, lookup, params, enabled, touched]);
  useEffect(() => {
    if (!hasCfg || !lookup || !enabled || touched.current) return;
    const timer = window.setTimeout(() => {
      void run();
    }, 300);
    return () => window.clearTimeout(timer);
  }, [run, hasCfg, lookup, enabled, touched]);
  return state;
}

/** A custom control, as the person fills it in: a group of fields, repeated lines, or boxes to tick with their details. Each line is
 * a small form (rules, calculations and checks of its sub-fields apply); the server checks the whole value again. */
export function ControlInput({ field, id, value, values = {}, lookup, allow = { options: true, prefill: true }, error, disabled, onChange: setValue }: Props) {
  const spec = field.control?.spec;
  const touched = useRef(false);
  // lignes repliées (état d'affichage seulement : il n'entre jamais dans la valeur) ; options cochées dont les détails sont repliés
  const [folded, setFolded] = useState<boolean[]>([]);
  const [foldedItems, setFoldedItems] = useState<Record<string, boolean>>({});
  const onChange = (v: unknown) => {
    touched.current = true;
    setValue(v);
  };
  const service = useServiceItems(field.key, field.source, values, lookup, allow.options);
  const prefill = usePrefill(field.key, field.prefill, values, lookup, allow.prefill, value, setValue, touched);
  const outer = useContext(Scope);
  const link = outer ? field.slot_map : undefined; // un contrôle imbriqué : ses emplacements sont ceux du contrôle qui le contient
  const served = useSlots(field.key, field.sources, values, lookup, allow.options);
  /** what each slot of this control gives: the options a service answered, or (a slot that offers a value) THE value: the other field's, or the
   * only result of the service (several results are no value: the message says so, and a locked sub-field then blocks the form) */
  const ownSlots: Record<string, SlotState> = {};
  for (const [n, src] of Object.entries(field.sources ?? {})) {
    const locked = src.locked === true;
    if (isFieldLink(src)) {
      const raw = values[src.field];
      const text = typeof raw === "string" || typeof raw === "number" ? String(raw) : "";
      ownSlots[n] = { items: text ? [{ value: text }] : [], loading: false, error: "", waiting: [], value: text || undefined, locked };
      continue;
    }
    const st = served[n];
    if (!st) continue;
    if (slotKind(spec?.slots, n) !== "value") ownSlots[n] = st;
    else
      ownSlots[n] = {
        ...st,
        locked,
        value: st.items.length === 1 ? st.items[0]?.value : undefined,
        error: st.items.length > 1 ? "plusieurs résultats : l'appel doit n'en renvoyer qu'un seul." : st.error,
      };
  }
  // Un emplacement dont la lecture prend `q` : le sous-champ « liste avec recherche » interroge le serveur à la frappe (comme une liste de
  // premier niveau). Son `source` (mémorisé : il ne change que si la lecture ou les champs qu'elle lit changent) ne déclare que `q` ; les
  // autres paramètres sont pris dans le formulaire au moment de l'appel, par `searchLookup`.
  const readNow = useRef({ field, values, lookup, outer });
  readNow.current = { field, values, lookup, outer };
  const searchKey = JSON.stringify(
    Object.entries(field.sources ?? {})
      .filter(([, s]) => (serviceOf(s)?.params ?? []).includes("q"))
      .map(([n, s]) => [n, s, paramsOf(serviceOf(s)?.params, values)]),
  );
  const ownSearched = useMemo(
    () => Object.fromEntries((JSON.parse(searchKey) as [string, DataSource][]).map(([n, s]) => [n, { ...s, params: ["q"] }])),
    [searchKey],
  );
  const slots = link && outer ? { ...through(link, outer.slots), ...siblingSlots(link, values) } : ownSlots;
  const searched = link && outer ? through(link, outer.searched) : ownSearched;
  /** one search of a slot of THIS control: asked of the form field's own reading, or handed up to the control it is nested in */
  const searchSlot = useCallback((slot: string, q: string): Promise<unknown> => {
    const { field: f, values: v, lookup: ask, outer: up } = readNow.current;
    if (f.slot_map && up) return up.search(f.slot_map[slot] ?? "", q);
    const src = serviceOf(f.sources?.[slot]);
    if (!ask || !src || waitingFor(src, v).length > 0) return Promise.resolve([]); // un champ lu par le chemin manque : rien n'est demandé
    return ask(f.key, { ...paramsOf(src.params, v), q }, "options", slot);
  }, []);
  const searchLookup = useCallback<LookupFn>(
    (partKey, params, kind = "options") => {
      const f = readNow.current.field;
      const parts = [...(f.control?.spec.parts ?? []), ...(f.control?.spec.items ?? []).flatMap((o) => o.parts ?? [])];
      const slot = parts.find((p) => p.key === partKey)?.options_from;
      return slot && kind === "options" ? searchSlot(slot, params.q ?? "") : Promise.resolve([]);
    },
    [searchSlot],
  );
  const scope: SlotScope = { slots, searched, search: searchSlot };
  // Les sous-champs reliés à un emplacement qui donne une valeur la reçoivent (écrite dans la valeur du contrôle, sans compter comme une saisie)
  const given: Given = {};
  for (const p of valueParts(spec)) {
    const st = p.value_from ? slots[p.value_from] : undefined;
    if (st && p.value_from) given[p.value_from] = { value: st.value, locked: st.locked };
  }
  const givenKey = JSON.stringify(given);
  const auto = useRef<Record<string, string | undefined>>({});
  const fillSlots = useEffectEvent(() => {
    if (!spec || disabled || Object.keys(given).length === 0) return;
    const next = fillValue(spec, itemsOf(field), value, given, auto.current, Math.max(spec.min ?? 0, field.required ? 1 : 0));
    auto.current = Object.fromEntries(Object.entries(given).map(([k, g]) => [k, g.value]));
    if (next !== value) setValue(next);
  });
  // biome-ignore lint/correctness/useExhaustiveDependencies: l'événement lit toujours les dernières valeurs ; seuls un changement des emplacements ou de la valeur le relancent
  useEffect(() => fillSlots(), [givenKey, value, disabled]);
  if (!spec) return <p className="hint">Contrôle inconnu.</p>;
  /** the sub-fields plugged into a slot get that slot's options: loaded at once (none until the service answered), or searched while typing */
  const plug = (parts: FormField[]): FormField[] =>
    parts.map((part) => {
      // a drop-down that takes its default choice from a slot: the slot's value becomes its default (the list applies it, and drops it when it is not offered)
      const p = part.default_from !== undefined ? { ...part, default: slots[part.default_from]?.value ?? "", default_from: undefined } : part;
      if (p.value_from) {
        const st = slots[p.value_from];
        return st?.locked ? { ...p, locked: true, ...(st.error ? { required: true } : {}) } : p;
      }
      if (!p.options_from) return p;
      const search = searched[p.options_from];
      return search ? { ...p, type: "combobox", source: search } : { ...p, options: slots[p.options_from]?.items ?? [] };
    });
  const fixed = itemsOf(field);
  const allItems: ControlItem[] = regroup([...fixed, ...service.items.filter((o) => !fixed.some((f) => f.value === o.value))]);
  const status = (
    <>
      {field.source && lookup && service.waiting.length > 0 && !service.loading && (
        <p className="hint" role="status">
          Les options apparaîtront quand « {service.waiting.join(", ")} » sera renseigné.
        </p>
      )}
      {field.source && lookup && service.loading && (
        <p className="hint" role="status">
          Chargement des options…
        </p>
      )}
      {field.source && lookup && service.error && (
        <p className="hint" role="status">
          {service.error}
        </p>
      )}
      {field.source && !lookup && (
        <p className="hint">
          Options lues depuis {field.source.connection_from ? `la connexion choisie par « ${field.source.connection_from} »` : `« ${field.source.connection} »`}{" "}
          : elles sont chargées dans le formulaire publié.
        </p>
      )}
      {field.prefill && !lookup && <p className="hint">Ce contrôle se remplit depuis « {field.prefill.connection} » dans le formulaire publié.</p>}
      {field.prefill && lookup && prefill.error && (
        <p className="hint" role="status">
          {prefill.error}
        </p>
      )}
      {Object.entries(field.sources ?? {}).map(([name, link]) => {
        const src = serviceOf(link);
        if (!src) return null;
        const label = spec.slots?.[name]?.label || name;
        const st = slots[name];
        const waits = waitingFor(src, values);
        if (lookup && (src.params ?? []).includes("q"))
          return waits.length > 0 ? (
            <p key={name} className="hint" role="status">
              « {label} » : la recherche sera possible quand « {waits.join(", ")} » sera renseigné.
            </p>
          ) : null;
        if (!lookup)
          return (
            <p key={name} className="hint">
              « {label} » : options lues depuis « {src.connection || src.connection_from} » dans le formulaire publié.
            </p>
          );
        if (!st) return null;
        if (st.waiting.length > 0)
          return (
            <p key={name} className="hint" role="status">
              « {label} » : les options apparaîtront quand « {st.waiting.join(", ")} » sera renseigné.
            </p>
          );
        if (st.loading)
          return (
            <p key={name} className="hint" role="status">
              « {label} » : chargement des options…
            </p>
          );
        return st.error ? (
          <p key={name} className="hint" role="status">
            « {label} » : {st.error}
          </p>
        ) : null;
      })}
    </>
  );
  const render = (): ReactNode => {
    const formOf = (parts: FormField[], row: Row, set: (r: Row) => void, key: string, inline?: boolean) => {
      const d = rowDefinition(plug(parts));
      return (
        <DefinitionForm
          definition={d}
          values={row}
          onChange={set}
          errors={error ? validateDefinition(d, row) : {}}
          disabled={disabled}
          idPrefix={`${id}-${key}-`}
          inline={inline}
          lookup={lookup ? searchLookup : undefined}
        />
      );
    };
    const form = (row: Row, set: (r: Row) => void, key: string) => formOf(spec.parts ?? [], row, set, key);

    if (spec.mode === "group")
      return (
        // biome-ignore lint/a11y/useSemanticElements: groupe de champs d'un contrôle (pas un fieldset : mise en forme) ; il porte le libellé du champ, sans quoi les champs internes sont lus sans contexte
        <div className="ctl ctl-group" role="group" aria-labelledby={`${id}-l`}>
          {form(asRow(value), onChange, "g")}
        </div>
      );

    if (spec.mode === "repeat") {
      const rows = Array.isArray(value) ? (value as unknown[]).map(asRow) : [];
      const floor = Math.max(spec.min ?? 0, field.required ? 1 : 0);
      const shown = rows.length < floor ? [...rows, ...Array.from({ length: floor - rows.length }, () => ({}) as Row)] : rows;
      const max = Math.min(spec.max ?? MAX_ROWS, MAX_ROWS);
      const label = spec.row_label || "Ligne";
      const set = (next: Row[]) => onChange(next);
      const table = spec.display === "table";
      // Dupliquer : une nouvelle ligne juste en dessous, avec les mêmes valeurs saisies (copie profonde : modifier l'une ne touche jamais l'autre)
      const duplicate = (i: number) => {
        set([...shown.slice(0, i + 1), JSON.parse(JSON.stringify(shown[i] ?? {})) as Row, ...shown.slice(i + 1)]);
        setFolded((f) => {
          const x = flags(f);
          x.splice(i + 1, 0, false);
          return x;
        });
      };
      const dupButton = (i: number) => (
        <IconButton icon="copy" label={`Dupliquer ${label.toLowerCase()} ${i + 1}`} disabled={shown.length >= max} onClick={() => duplicate(i)} />
      );
      const flags = (f: boolean[]) => shown.map((_, k) => f[k] === true);
      const swap = (i: number, j: number) => {
        const c = [...shown];
        [c[i], c[j]] = [c[j] as Row, c[i] as Row];
        set(c);
        setFolded((f) => {
          const x = flags(f);
          [x[i], x[j]] = [x[j] as boolean, x[i] as boolean];
          return x;
        });
      };
      const toggleRow = (i: number) =>
        setFolded((f) => {
          const x = flags(f);
          x[i] = !x[i];
          return x;
        });
      const foldAll = (on: boolean) => setFolded(shown.map(() => on));
      const removeRow = (i: number) => {
        set(shown.filter((_, k) => k !== i));
        setFolded((f) => flags(f).filter((_, k) => k !== i));
      };
      if (table) {
        const cols = (spec.parts ?? []).filter((p) => !isBlock(p.type));
        const grid = { gridTemplateColumns: `repeat(${cols.length}, minmax(9rem, 1fr))` };
        const sums = (spec.totals ?? []).map((k) => [k, shown.reduce((t, r) => t + (typeof r[k] === "number" ? (r[k] as number) : 0), 0)] as const);
        return (
          // biome-ignore lint/a11y/useSemanticElements: rôle explicite conservé ; l'élément natif changerait la mise en forme
          <div className="ctl ctl-repeat" role="group" aria-labelledby={`${id}-l`}>
            <div className="ctl-table">
              <div className="ctl-trow ctl-thead" aria-hidden="true">
                <div className="fb-grid fb-inline" style={grid}>
                  {cols.map((c) => (
                    <div key={c.key} className="fb-cell">
                      {c.label || c.key}
                    </div>
                  ))}
                </div>
                <span className="ctl-tools" />
              </div>
              {shown.map((r, i) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: liste affichée en entier, sans réordonnancement ni état par ligne
                // biome-ignore lint/a11y/useSemanticElements: rôle explicite conservé ; l'élément natif changerait la mise en forme
                <div key={i} className="ctl-trow" role="group" aria-label={`${label} ${i + 1}`}>
                  {formOf(spec.parts ?? [], r, (next) => set(shown.map((x, k) => (k === i ? next : x))), `r${i}`, true)}
                  {!disabled && (
                    <span className="ctl-tools">
                      <IconButton icon="up" label={`Monter ${label.toLowerCase()} ${i + 1}`} disabled={i === 0} onClick={() => swap(i, i - 1)} />
                      <IconButton
                        icon="down"
                        label={`Descendre ${label.toLowerCase()} ${i + 1}`}
                        disabled={i === shown.length - 1}
                        onClick={() => swap(i, i + 1)}
                      />
                      {dupButton(i)}
                      <IconButton
                        icon="trash"
                        danger
                        label={`Supprimer ${label.toLowerCase()} ${i + 1}`}
                        disabled={shown.length <= floor}
                        onClick={() => removeRow(i)}
                      />
                    </span>
                  )}
                </div>
              ))}
              {sums.length > 0 && (
                // biome-ignore lint/a11y/useAriaPropsSupportedByRole: le libellé nomme le bloc ou l'élément pour les lecteurs d'écran
                <div className="ctl-trow ctl-tfoot" aria-label="Totaux">
                  <div className="fb-grid fb-inline" style={grid}>
                    {cols.map((c) => (
                      <div key={c.key} className="fb-cell">
                        {(spec.totals ?? []).includes(c.key) ? (
                          <span>
                            Total {c.label || c.key} : {Math.round((sums.find(([k]) => k === c.key)?.[1] ?? 0) * 1e6) / 1e6}
                          </span>
                        ) : null}
                      </div>
                    ))}
                  </div>
                  <span className="ctl-tools" />
                </div>
              )}
            </div>
            {!disabled && (
              <button type="button" onClick={() => set([...shown, {}])} disabled={shown.length >= max}>
                <IconLabel icon="plus">{spec.add_label || "Ajouter une ligne"}</IconLabel>
              </button>
            )}
            <p className="hint">
              {shown.length} / {max} ligne(s){floor ? ` · au moins ${floor}` : ""}
            </p>
          </div>
        );
      }
      const rowParts = spec.parts ?? [];
      return (
        // biome-ignore lint/a11y/useSemanticElements: rôle explicite conservé ; l'élément natif changerait la mise en forme
        <div className="ctl ctl-repeat" role="group" aria-labelledby={`${id}-l`}>
          {shown.length >= 2 && (
            <div className="ctl-foldbar">
              <IconButton icon="foldAll" label="Tout replier" onClick={() => foldAll(true)} disabled={shown.every((_, k) => folded[k] === true)} />
              <IconButton icon="unfoldAll" label="Tout déplier" onClick={() => foldAll(false)} disabled={shown.every((_, k) => folded[k] !== true)} />
            </div>
          )}
          {shown.map((r, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: liste affichée en entier, sans réordonnancement ni état par ligne
            // biome-ignore lint/a11y/useSemanticElements: rôle explicite conservé ; l'élément natif changerait la mise en forme
            <div key={i} className={`ctl-row${folded[i] ? " folded" : ""}`} role="group" aria-label={`${label} ${i + 1}`}>
              <div className="ctl-rowhead">
                <button
                  type="button"
                  className="ctl-fold fb-ibtn"
                  aria-expanded={!folded[i]}
                  aria-controls={`${id}-body${i}`}
                  aria-label={`${folded[i] ? "Déplier" : "Replier"} ${label.toLowerCase()} ${i + 1}`}
                  title={folded[i] ? "Déplier" : "Replier"}
                  onClick={() => toggleRow(i)}
                >
                  <FormIcon name="chevron" />
                </button>
                <strong>
                  {label} {i + 1}
                </strong>
                {folded[i] && (
                  <span className="ctl-sum">
                    {summaryOf(rowParts, r)}
                    {error && Object.keys(validateDefinition(rowDefinition(plug(rowParts)), r)).length > 0 && (
                      <span className="ctl-sumerr" title="Cette ligne contient une erreur : dépliez-la">
                        <FormIcon name="warn" size={14} />
                      </span>
                    )}
                  </span>
                )}
                {!disabled && (
                  <span className="ctl-rowtools">
                    <IconButton icon="up" label={`Monter ${label.toLowerCase()} ${i + 1}`} disabled={i === 0} onClick={() => swap(i, i - 1)} />
                    <IconButton
                      icon="down"
                      label={`Descendre ${label.toLowerCase()} ${i + 1}`}
                      disabled={i === shown.length - 1}
                      onClick={() => swap(i, i + 1)}
                    />
                    {dupButton(i)}
                    <IconButton
                      icon="trash"
                      danger
                      label={`Supprimer ${label.toLowerCase()} ${i + 1}`}
                      disabled={shown.length <= floor}
                      onClick={() => removeRow(i)}
                    />
                  </span>
                )}
              </div>
              <div id={`${id}-body${i}`} className="ctl-body" hidden={folded[i] === true}>
                {form(r, (next) => set(shown.map((x, k) => (k === i ? next : x))), `r${i}`)}
              </div>
            </div>
          ))}
          {!disabled && (
            <button type="button" onClick={() => set([...shown, {}])} disabled={shown.length >= max}>
              <IconLabel icon="plus">{spec.add_label || "Ajouter une ligne"}</IconLabel>
            </button>
          )}
          <p className="hint">
            {shown.length} / {max} ligne(s){floor ? ` · au moins ${floor}` : ""}
          </p>
        </div>
      );
    }

    if (spec.mode === "choice") {
      const items = allItems;
      const raw = typeof value === "string" ? { value } : asRow(value);
      const current = typeof raw.value === "string" ? items.find((o) => o.value === raw.value) : undefined;
      const details = hasDetails(spec);
      const pick = (v: string) =>
        onChange(
          v === ""
            ? undefined
            : details
              ? {
                  ...seedOf(
                    spec,
                    items.find((o) => o.value === v),
                  ),
                  value: v,
                }
              : v,
        );
      const parts = detailsOf(spec, current);
      return (
        // biome-ignore lint/a11y/useSemanticElements: rôle explicite conservé ; l'élément natif changerait la mise en forme
        <div className="ctl ctl-choice" role="group" aria-labelledby={`${id}-l`}>
          {spec.display === "dropdown" ? (
            <OptionPicker
              id={id}
              items={items}
              selected={current ? [current.value] : []}
              multiple={false}
              placeholder={spec.placeholder}
              disabled={disabled}
              invalid={Boolean(error)}
              onToggle={(v) => pick(v)}
            />
          ) : spec.display === "radio" ? (
            <div role="radiogroup" aria-labelledby={`${id}-l`} className="fb-choices">
              {items.map((o, i) => (
                <label key={o.value} className="fb-choice">
                  <input
                    type="radio"
                    name={id}
                    id={i === 0 ? id : undefined}
                    disabled={disabled}
                    checked={current?.value === o.value}
                    onChange={() => pick(o.value)}
                  />{" "}
                  {o.label || o.value}
                </label>
              ))}
            </div>
          ) : (
            <select id={id} disabled={disabled} value={current?.value ?? ""} onChange={(e) => pick(e.target.value)} aria-invalid={error ? true : undefined}>
              <option value="">Choisir…</option>
              {groupsOf(items).map(([g, os]) =>
                g ? (
                  <optgroup key={g} label={g}>
                    {os.map(opt)}
                  </optgroup>
                ) : (
                  os.map(opt)
                ),
              )}
            </select>
          )}
          {current && details && parts.some((p) => !isBlock(p.type)) && (
            <div className="ctl-details" key={current.value}>
              {formOf(
                parts,
                Object.fromEntries(Object.entries(raw).filter(([k]) => k !== "value")),
                (next) => onChange({ ...next, value: current.value }),
                `c-${current.value}`,
              )}
            </div>
          )}
        </div>
      );
    }

    // items: boxes to tick, each opening its details
    const items = allItems;
    const details = hasDetails(spec);
    const picked = new Map<string, Row>();
    for (const raw of Array.isArray(value) ? (value as unknown[]) : []) {
      if (typeof raw === "string") picked.set(raw, {});
      else if (raw && typeof raw === "object" && typeof (raw as Row).value === "string") picked.set((raw as Row).value as string, asRow(raw));
    }
    const emit = (next: Map<string, Row>) => {
      const ordered = items.filter((o) => next.has(o.value));
      onChange(details ? ordered.map((o) => ({ ...(next.get(o.value) as Row), value: o.value })) : ordered.map((o) => o.value));
    };
    const max = spec.max ?? items.length;
    if (spec.display === "dual" && !details) {
      // the value is the list of the chosen values IN THE ORDER the person put them (the server keeps that order for this display)
      return (
        <div className="ctl ctl-items">
          {/* le groupe nommé est celui de DualList : un second, de même nom, serait annoncé deux fois */}
          <DualList
            id={id}
            labelledBy={`${id}-l`}
            options={items}
            value={[...picked.keys()]}
            onChange={(next) => onChange(next)}
            disabled={disabled}
            max={spec.max}
            invalid={Boolean(error)}
            availableLabel={spec.available_label}
            chosenLabel={spec.chosen_label}
          />
          {(spec.min || field.required) && (
            <p className="hint">
              <FormIcon name="boxes" size={14} /> au moins {Math.max(spec.min ?? 0, field.required ? 1 : 0)}
            </p>
          )}
        </div>
      );
    }
    const dropdown = spec.display === "dropdown";
    const seed = (v: string): Row =>
      details
        ? seedOf(
            spec,
            items.find((o) => o.value === v),
          )
        : {};
    const toggle = (v: string, on: boolean) => {
      const n = new Map(picked);
      if (on) n.set(v, seed(v));
      else n.delete(v);
      emit(n);
    };
    return (
      // biome-ignore lint/a11y/useSemanticElements: rôle explicite conservé ; l'élément natif changerait la mise en forme
      <div className="ctl ctl-items" role="group" aria-labelledby={`${id}-l`}>
        {dropdown && (
          <OptionPicker
            id={id}
            items={items}
            selected={[...picked.keys()]}
            multiple
            placeholder={spec.placeholder}
            disabled={disabled}
            invalid={Boolean(error)}
            max={spec.max}
            onToggle={toggle}
          />
        )}
        {items.map((o, i) => {
          if (dropdown && !(picked.has(o.value) && details && detailsOf(spec, o).some((p) => !isBlock(p.type)))) return null;
          const on = picked.has(o.value);
          const row = picked.get(o.value) ?? {};
          const open = on && details && detailsOf(spec, o).some((p) => !isBlock(p.type));
          const closed = foldedItems[o.value] === true;
          return (
            <div key={o.value} className={`ctl-item${on ? " on" : ""}${open && closed ? " folded" : ""}`}>
              {!dropdown && o.group && o.group !== items[i - 1]?.group && <p className="opk-group">{o.group}</p>}
              <div className="ctl-ihead">
                <label className="fb-choice">
                  <input
                    type="checkbox"
                    id={!dropdown && i === 0 ? id : undefined}
                    disabled={disabled || o.disabled || (!on && picked.size >= max)}
                    checked={on}
                    onChange={(e) => {
                      const n = new Map(picked);
                      if (e.target.checked) n.set(o.value, seed(o.value));
                      else n.delete(o.value);
                      emit(n);
                    }}
                  />{" "}
                  {o.label || o.value}
                </label>
                {open && (
                  <button
                    type="button"
                    className="ctl-fold fb-ibtn"
                    aria-expanded={!closed}
                    aria-controls={`${id}-d${i}`}
                    aria-label={`${closed ? "Déplier" : "Replier"} les détails de ${o.label || o.value}`}
                    title={closed ? "Déplier les détails" : "Replier les détails"}
                    onClick={() => setFoldedItems((f) => ({ ...f, [o.value]: !closed }))}
                  >
                    <FormIcon name="chevron" />
                  </button>
                )}
              </div>
              {open && (
                <div id={`${id}-d${i}`} className="ctl-details" hidden={closed}>
                  {formOf(
                    detailsOf(spec, o),
                    row,
                    (next) => {
                      const n = new Map(picked);
                      n.set(o.value, next);
                      emit(n);
                    },
                    `i${i}`,
                  )}
                </div>
              )}
            </div>
          );
        })}
        <p className="hint">
          <FormIcon name="boxes" size={14} /> {picked.size} coché(s)
          {spec.min || field.required ? ` · au moins ${Math.max(spec.min ?? 0, field.required ? 1 : 0)}` : ""}
          {spec.max ? ` · au plus ${spec.max}` : ""}
        </p>
      </div>
    );
  };
  return (
    <Scope.Provider value={scope}>
      {render()}
      {status}
    </Scope.Provider>
  );
}
