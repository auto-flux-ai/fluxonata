import { Children, cloneElement, createContext, type CSSProperties, isValidElement, useCallback, useContext, type ReactNode, useEffect, useEffectEvent, useId, useRef, useState } from "react";
import { ControlInput } from "./ControlInput";
import { DualList } from "./DualList";
import { FormIcon, IconButton, IconLabel } from "./FormIcon";
import { bands, membersOf, orderedFields, readingOrder, sectionOrder, topFields, visibleRows } from "./layout";
import { submitView, visibleState, type SubmitView } from "./logic";
import { waitingFor } from "./serviceParams";
import { useChartRows } from "./charts/useChartRows";
import { canLoad, fillValue, textOf, type State } from "./rules";
import { styleProps } from "./style";
import { isBlock, type FieldOption, type FormDefinition, type FormField, type Layout } from "./types";
import { Chart } from "./charts/Chart";
import "./forms.css";

/** Asks the server (which asks the service, through a connection) for the options of a dynamic list, or for the whole
 *  value a custom control is pre-filled with. */
export type LookupFn = (fieldKey: string, params: Record<string, string>, kind?: "options" | "prefill", slot?: string) => Promise<unknown>;
type Values = Record<string, unknown>;

/** Shows every field whatever its rules say (the CSS designer: a field a rule hides could not be picked and dressed). Read by the forms
 * nested in a group or a repeated list too, so they follow the outer form. */
const ShowAll = createContext(false);
/** A dynamic list tells the form which options it loaded: their labels serve `{champ.label}` in the rules (the form it sits in collects them). */
const OptionLabels = createContext<((key: string, options: FieldOption[]) => void) | null>(null);

interface Props {
  definition: FormDefinition;
  values: Values;
  onChange: (v: Values) => void;
  errors?: Record<string, string>;
  disabled?: boolean;
  /** Loads the options of a dynamic list; absent in the builder's preview, which then explains it. */
  lookup?: LookupFn;
  /** Rendered after the sections, inside the form's own style (the submit buttons, so they follow its look). A function receives what the
   * submit button's conditions say (label, blocked); with plain content the buttons are simply disabled while blocked. The zone is left out
   * when a condition hides the button. */
  children?: ReactNode | ((submit: SubmitView) => ReactNode);
  /** prefix of the ids of the inputs (a form nested in another one, or repeated, needs its own) */
  idPrefix?: string;
  /** Every field is shown, the rules that hide them left aside (their other effects, such as a value filled in, stay). */
  showAll?: boolean;
  /** one line of a table: the fields side by side in order, a cell kept (empty) for a hidden one, their labels left to the header */
  inline?: boolean;
}

const MAX_AUTO = 25;

/** The form a person fills in: sections laid out on a 12-column grid, the fields hidden by their rules left out, dressed in
 * the form's style. Used by the public page, the launch pages and the builder's preview, so what is previewed is what is shown. */
export function DefinitionForm(props: Props) {
  const all = useContext(ShowAll) || props.showAll === true;
  return <ShowAll.Provider value={all}><FormBody {...props} showAll={all} /></ShowAll.Provider>;
}

function FormBody({ definition, values, onChange, errors = {}, disabled, lookup, children, idPrefix = "", inline, showAll }: Props) {
  const [dynamic, setDynamic] = useState<Record<string, Record<string, string>>>({});
  const report = useCallback((key: string, options: FieldOption[]) => {
    setDynamic((prev) => {
      const next = { ...prev[key], ...Object.fromEntries(options.map((o) => [o.value, o.label || o.value])) }; // what was seen stays (a search narrows the list)
      return JSON.stringify(next) === JSON.stringify(prev[key] ?? {}) ? prev : { ...prev, [key]: next };
    });
  }, []);
  const state = visibleState(definition, values, dynamic);
  const { states, kept } = state;
  const shown = showAll ? new Set(orderedFields(definition).map((f) => f.key)) : state.shown;
  const submit = submitView(definition, kept, state.names);
  const auto = useRef(0); // corrections made by the rules since the last typing or since things settled
  const set = (key: string, v: unknown) => { auto.current = 0; onChange({ ...values, [key]: v }); };
  const look = styleProps(definition.style);
  // a value that the rules no longer allow (the choices were limited) is cleared rather than silently kept
  useEffect(() => {
    let next: Values | null = null;
    for (const f of orderedFields(definition)) {
      const fill = states.get(f.key)?.fill;
      if (fill != null) {  // a rule fills the field: show what the server will keep. Also when the same rule hides it: that is how a rule empties what was typed before the field went away (the server drops a hidden field's value anyway)
        const want = fillValue(f.type, fill);
        if (values[f.key] !== want) next = { ...(next ?? values), [f.key]: want };
        continue;
      }
      if (f.compute && shown.has(f.key)) {  // calculated: show what the server will keep
        const want = kept[f.key];
        if (values[f.key] !== want && !(want === undefined && values[f.key] === undefined)) { const n = { ...(next ?? values) }; if (want === undefined) delete n[f.key]; else n[f.key] = want; next = n; }
        continue;
      }
      const allowed = states.get(f.key)?.options;
      const v = values[f.key];
      if (!allowed || v === undefined || v === "" || (Array.isArray(v) && v.length === 0)) continue;
      const picked = Array.isArray(v) ? v : [v];
      if (picked.some((x) => !allowed.includes(String(x)))) next = { ...(next ?? values), [f.key]: Array.isArray(v) ? picked.filter((x) => allowed.includes(String(x))) : "" };
    }
    // Rules that keep contradicting each other (a value filled with « b » when it is « a » and with « a » when it is « b ») would never settle:
    // after MAX_AUTO corrections in a row, the form stops correcting until the next typing.
    if (!next) auto.current = 0;
    else if (auto.current < MAX_AUTO) { auto.current++; onChange(next); }
  });
  const scope = `fb-x-${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  return (
    <OptionLabels.Provider value={report}>
    <div className={`${look.className}${definition.css ? ` ${scope}` : ""}`} style={look.style}>
      {/* The author's CSS is nested under this form's own class: the server only ever stores a validated, canonical text, and
          the browser reads it as nested rules, so nothing can reach outside the form. */}
      {definition.css && <style>{`.${scope} {\n${definition.css}\n}`}</style>}
      {definition.sections.map((s, i) => {
        const everyField = readingOrder(topFields(s.fields)); // what sits in the grid of the section: the groups hold their fields themselves
        const fields = everyField.filter((f) => shown.has(f.key));
        if (inline) {
          const cols = sectionOrder(s.fields).filter((f) => !isBlock(f.type));
          return (
            <div key={s.id ?? i} className="fb-grid fb-inline" style={{ gridTemplateColumns: `repeat(${cols.length}, minmax(9rem, 1fr))` }}>
              {cols.map((f) => (
                <div key={f.key} className="fb-cell" data-key={f.key} data-type={f.type}>
                  {shown.has(f.key) && <FieldInput field={f} state={states.get(f.key)} value={values[f.key]} values={values} error={errors[f.key]} disabled={disabled} lookup={lookup} idPrefix={idPrefix} onChange={(v) => set(f.key, v)} />}
                </div>
              ))}
            </div>
          );
        }
        if (fields.length === 0 && s.fields.length > 0) return null;
        const cell = (f: FormField, l: Layout | undefined, col0 = 0) => {
          const h = l?.height ?? 1;
          const at = { "--c": (l?.col ?? 1) - col0, "--s": l?.span ?? 12, "--r": l?.row ?? 1, "--h": h } as CSSProperties;
          if (f.type === "group") {
            const mine = readingOrder(membersOf(s.fields, f.key));
            const open = mine.filter((m) => shown.has(m.key));
            if (open.length === 0) return null; // a frame with nothing inside is not drawn
            const inner = visibleRows(open, mine);
            return (
              <div key={f.key} className="fb-cell" style={at} data-key={f.key} data-type="group">
                <Group field={{ ...f, label: states.get(f.key)?.label ?? f.label }}>
                  <div className="fb-grid">{open.map((m) => cell(m, inner.get(m.key)))}</div>
                </Group>
              </div>
            );
          }
          return (
            <div key={f.key} className={`fb-cell${h > 1 ? " fb-tall" : ""}`} style={at} data-key={f.key} data-type={f.type}>
              {isBlock(f.type) ? <Block field={{ ...f, label: states.get(f.key)?.label ?? f.label }} values={values} lookup={lookup} /> : <FieldInput field={f} state={states.get(f.key)} value={values[f.key]} values={values} error={errors[f.key]} disabled={disabled} lookup={lookup} idPrefix={idPrefix} onChange={(v) => set(f.key, v)} />}
            </div>
          );
        };
        const cut = bands(everyField);
        // Columns whose rows do not line up are stacks of their own: what appears in one (a long list…) never moves the fields of the other.
        // A section without such columns keeps its single grid, as designed.
        if (cut.some((b) => b.stacks)) {
          return (
            <fieldset key={s.id ?? i} className="fb-section">
              {s.title && <legend>{s.title}</legend>}
              {s.description && <p className="hint">{s.description}</p>}
              {cut.map((b) => {
                const mineOf = (st: FormField[]) => st.filter((f) => shown.has(f.key));
                if (!b.stacks) {
                  const mine = mineOf(b.fields);
                  if (mine.length === 0) return null;
                  const rows = visibleRows(mine, b.fields);
                  return <div key={(b.fields[0] as FormField).key} className="fb-grid">{mine.map((f) => cell(f, rows.get(f.key)))}</div>;
                }
                return (
                  <div key={(b.fields[0] as FormField).key} className="fb-grid">
                    {b.stacks.map((st) => {
                      const mine = mineOf(st);
                      if (mine.length === 0) return null;
                      const rows = visibleRows(mine, st);
                      const lo = Math.min(...st.map((f) => (f.layout as Layout).col));
                      const hi = Math.max(...st.map((f) => (f.layout as Layout).col + (f.layout as Layout).span - 1));
                      return (
                        <div key={(st[0] as FormField).key} className="fb-stack" style={{ "--c": lo, "--s": hi - lo + 1 } as CSSProperties}>
                          <div className="fb-grid" style={{ gridTemplateColumns: `repeat(${hi - lo + 1}, minmax(0, 1fr))` }}>
                            {mine.map((f) => cell(f, rows.get(f.key), lo - 1))}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                );
              })}
            </fieldset>
          );
        }
        const rows = visibleRows(fields, everyField); // the fields under a hidden one move up into its place
        return (
          <fieldset key={s.id ?? i} className="fb-section">
            {s.title && <legend>{s.title}</legend>}
            {s.description && <p className="hint">{s.description}</p>}
            <div className="fb-grid">
              {fields.map((f) => cell(f, rows.get(f.key)))}
            </div>
          </fieldset>
        );
      })}
      {children && submit.visible && (
        <>
          <div className="fb-actions">{typeof children === "function" ? children(submit) : submit.blocked ? Children.map(children, (c) => (isValidElement<{ disabled?: boolean }>(c) && c.type === "button" ? cloneElement(c, { disabled: true }) : c)) : children}</div>
          {submit.blocked && submit.message && <p className="hint fb-submit-hint" role="status">{submit.message}</p>}
        </>
      )}
    </div>
    </OptionLabels.Provider>
  );
}

/** A frame around some fields: a title, and a button that folds it when the designer asked for one (the fields stay mounted, so what was
 * typed in a folded group is kept). */
function Group({ field, children }: { field: FormField; children: ReactNode }) {
  const [folded, setFolded] = useState(field.collapsible === true && field.collapsed === true);
  const id = useId();
  const title = field.label;
  return (
    <fieldset className={`fb-group${folded ? " fb-folded" : ""}`} aria-label={title || undefined}>
      {(title || field.collapsible) && (
        <div className="fb-group-head">
          {field.collapsible ? (
            <button type="button" className="fb-group-toggle" aria-expanded={!folded} aria-controls={`${id}-body`} onClick={() => setFolded(!folded)}>
              <FormIcon name={folded ? "right" : "down"} size={14} />
              <span className="fb-group-title">{title}</span>
            </button>
          ) : (
            <span className="fb-group-title">{title}</span>
          )}
        </div>
      )}
      <div className="fb-group-body" id={`${id}-body`} hidden={folded}>{children}</div>
    </fieldset>
  );
}

/** A chart: the rows a workflow computed for it, else those a web service gives it (asked of the server), else the ones written in the form. */
function ChartBlock({ field, chart, values, lookup }: { field: FormField; chart: NonNullable<FormField["chart"]>; values: Values; lookup?: LookupFn }) {
  const held = Array.isArray(values[field.key]);
  const served = useChartRows(field.key, field.prefill, values, lookup, held);
  const data = held ? values[field.key] : served.rows;
  return (
    <>
      <Chart config={chart} data={data} title={field.label} />
      {field.prefill && !lookup && !held && <p className="hint">Ce graphique lit ses lignes depuis « {field.prefill.connection} » dans le formulaire publié.</p>}
      {served.loading && <p className="hint" role="status">Chargement des données…</p>}
      {served.error && <p className="hint" role="status">{served.error}</p>}
    </>
  );
}

/** Plain text only: whatever a designer types is shown as text, never as markup. */
function Block({ field, values, lookup }: { field: FormField; values: Values; lookup?: LookupFn }) {
  if (field.type === "chart") return field.chart ? <ChartBlock field={field} chart={field.chart} values={values} lookup={lookup} /> : null;
  if (field.type === "heading") {
    const Tag = (`h${field.level ?? 3}`) as "h2" | "h3" | "h4";
    return <Tag className="fb-heading">{field.label}</Tag>;
  }
  if (field.type === "paragraph") return <p className="fb-paragraph">{field.label}</p>;
  return <hr className="fb-divider" />;
}

function useOptions(field: FormField, values: Values, search: string, lookup?: LookupFn) {
  const [state, setState] = useState<{ options: FieldOption[]; loading: boolean; error: string }>({ options: field.options ?? [], loading: false, error: "" });
  const seq = useRef(0);
  const source = field.source;
  const params: Record<string, string> = {};
  for (const p of source?.params ?? []) params[p] = p === "q" ? search : values[p] === undefined || values[p] === null ? "" : String(values[p]);
  const signature = JSON.stringify(params);
  const waiting = waitingFor(source, values);
  const waitKey = waiting.join(",");
  useEffect(() => {
    if (!source || !lookup) return;
    const mine = ++seq.current;
    if (waitKey) { setState({ options: [], loading: false, error: "" }); return; }
    setState((s) => ({ ...s, loading: true, error: "" }));
    const timer = window.setTimeout(() => {
      lookup(field.key, JSON.parse(signature) as Record<string, string>)
        .then((options) => { if (mine === seq.current) setState({ options: options as FieldOption[], loading: false, error: "" }); })
        .catch((e: unknown) => { if (mine === seq.current) setState({ options: [], loading: false, error: e instanceof Error ? e.message : "La liste n'a pas pu être chargée." }); });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [field.key, source, lookup, signature, waitKey]);
  // sans service, les options sont celles du champ À CET INSTANT (un sous-champ d'un contrôle les reçoit de son emplacement, après le premier affichage)
  return source ? { ...state, waiting } : { options: field.options ?? [], loading: false, error: "", waiting };
}

interface FieldProps { idPrefix?: string; field: FormField; state?: State; value: unknown; values: Values; error?: string; disabled?: boolean; lookup?: LookupFn; onChange: (v: unknown) => void }

function FieldInput({ field: base, state, value, values, error, disabled: lockedByForm, lookup, onChange, idPrefix = "" }: FieldProps) {
  // a rule may put the field in read-only: shown with its value, not editable (a presentation effect: the server does not enforce it)
  const disabled = lockedByForm || Boolean(state?.readonly);
  // the rules may change the texts, make the field obligatory or limit its choices
  const field: FormField = { ...base, label: state?.label ?? base.label, help: state?.help ?? base.help, placeholder: state?.placeholder ?? base.placeholder, required: state?.required ?? base.required };
  const id = `${idPrefix}fb-${field.key}`;
  const [search, setSearch] = useState("");
  const loaded = useOptions(base, values, search, lookup);
  const { loading, error: loadError, waiting } = loaded;
  const report = useContext(OptionLabels);
  useEffect(() => {
    if (base.source && report && loaded.options.length > 0) report(base.key, loaded.options);
  }, [base.source, base.key, report, loaded.options]);
  // A list that depends on another field: what was chosen under the previous value of that field is no longer offered, so it is dropped
  // (otherwise the old members of another group would stay ticked, invisible, and be sent).
  const dependent = Boolean(lookup) && (base.source?.params ?? []).some((p) => p !== "q");
  // la purge des choix périmés ne dépend que de l'état de chargement des options
  const purgeStale = useEffectEvent((offeredValues: string[]) => {
    const offered = new Set(offeredValues);
    if (Array.isArray(value)) {
      const kept = (value as string[]).filter((v) => offered.has(v));
      if (kept.length !== value.length) onChange(kept);
    } else if (typeof value === "string" && value !== "" && !offered.has(value)) onChange("");
  });
  useEffect(() => {
    if (!dependent || loading || loadError) return;
    purgeStale(loaded.options.map((o) => o.value));
  }, [dependent, loading, loadError, loaded.options]);
  const options = state?.options ? loaded.options.filter((o) => (state.options as string[]).includes(o.value)) : loaded.options;
  // « valeur par défaut » : le choix présélectionné (écrit dans le champ, ou repris d'un autre). Il suit ce champ tant que la personne n'a pas choisi elle-même ;
  // rien n'est présélectionné quand la liste ne propose pas cette valeur.
  const wanted = base.default_from !== undefined ? textOf(values[base.default_from]) : (base.default ?? "");
  const offeredKey = options.map((o) => o.value).join("\u0001");
  const preselected = useRef<string | undefined>(undefined);
  const chosenByPerson = useRef(false);
  const pick = (v: unknown) => { chosenByPerson.current = true; onChange(v); };
  const applyDefault = useEffectEvent(() => {
    const defaultable = base.default !== undefined || base.default_from !== undefined;
    if (!defaultable || lockedByForm || state?.readonly || loading || chosenByPerson.current) return;
    const have = typeof value === "string" ? value : "";
    if (have !== "" && have !== preselected.current) return; // a value that is not ours (typed, restored): left alone
    const want = wanted !== "" && options.some((o) => o.value === wanted) ? wanted : "";
    if (want !== have) onChange(want);
    preselected.current = want || undefined;
  });
  // biome-ignore lint/correctness/useExhaustiveDependencies: l'événement lit toujours les dernières valeurs ; seuls la valeur voulue et les choix offerts le relancent
  useEffect(() => applyDefault(), [wanted, offeredKey, loading]);
  const describedBy = [field.help ? `${id}-help` : "", error ? `${id}-err` : ""].filter(Boolean).join(" ") || undefined;
  const filled = state?.fill != null || Boolean(base.compute) || Boolean(base.locked);  // filled by a rule: shown, not editable (the server keeps the rule's value)
  const common = { id, disabled: disabled || filled, readOnly: filled || undefined, "aria-describedby": describedBy, "aria-invalid": error ? true : undefined, "aria-required": field.required || undefined };
  const text = typeof value === "string" ? value : "";
  const label = <>{field.label}{field.required && <span aria-hidden="true" className="fb-req"> *</span>}</>;
  const choice = (o: FieldOption) => o.label || o.value;
  let control: ReactNode;
  switch (field.type) {
    case "textarea": control = <textarea {...common} rows={4} value={text} placeholder={field.placeholder} onChange={(e) => onChange(e.target.value)} />; break;
    case "number": control = <input {...common} type="number" min={field.min} max={field.max} step="any" value={typeof value === "number" ? value : ""} placeholder={field.placeholder} onChange={(e) => onChange(e.target.value === "" ? undefined : Number(e.target.value))} />; break;
    case "email": control = <input {...common} type="email" autoComplete="email" value={text} placeholder={field.placeholder} onChange={(e) => onChange(e.target.value)} />; break;
    case "date": control = <input {...common} type="date" value={text} onChange={(e) => onChange(e.target.value)} />; break;
    case "select": control = (
      <select {...common} value={text} onChange={(e) => pick(e.target.value)}>
        <option value="">Choisir…</option>
        {options.map((o) => <option key={o.value} value={o.value}>{choice(o)}</option>)}
      </select>); break;
    case "combobox": control = (
      <>
        <input {...common} aria-expanded="false" list={`${id}-list`} autoComplete="off" value={search !== "" || !text ? search : (options.find((o) => o.value === text)?.label ?? text)} placeholder={field.placeholder ?? "Tapez pour chercher…"}
          onChange={(e) => { setSearch(e.target.value); const m = options.find((o) => choice(o) === e.target.value || o.value === e.target.value); pick(m ? m.value : ""); }} />
        <datalist id={`${id}-list`}>{options.map((o) => <option key={o.value} value={choice(o)} />)}</datalist>
      </>); break;
    case "radio": control = (
      <div role="radiogroup" aria-labelledby={`${id}-l`} aria-describedby={describedBy} className="fb-choices">
        {options.map((o, i) => <label key={o.value} className="fb-choice"><input type="radio" name={id} id={i === 0 ? id : undefined} disabled={disabled} checked={value === o.value} onChange={() => pick(o.value)} /> {choice(o)}</label>)}
      </div>); break;
    case "checkbox": control = <label className="fb-choice"><input {...common} type="checkbox" checked={value === true} onChange={(e) => onChange(e.target.checked)} /> {field.placeholder || "Oui"}</label>; break;
    case "checkbox_list": {
      const picked = Array.isArray(value) ? (value as string[]) : [];
      if (field.display === "dual") { control = <DualList id={id} labelledBy={`${id}-l`} describedBy={describedBy} options={options} value={picked} onChange={onChange} disabled={disabled} invalid={Boolean(error)} availableLabel={field.available_label} chosenLabel={field.chosen_label} />; break; }
      control = (
        // biome-ignore lint/a11y/useSemanticElements: rôle explicite conservé ; l'élément natif changerait la mise en forme
        <div role="group" aria-labelledby={`${id}-l`} aria-describedby={describedBy} className="fb-choices">
          {options.map((o, i) => <label key={o.value} className="fb-choice"><input type="checkbox" id={i === 0 ? id : undefined} disabled={disabled} checked={picked.includes(o.value)} onChange={(e) => onChange(e.target.checked ? [...picked, o.value] : picked.filter((p) => p !== o.value))} /> {choice(o)}</label>)}
        </div>); break; }
    case "custom": control = <ControlInput field={field} id={id} value={value} values={values} lookup={lookup} allow={{ options: canLoad(base, state, "options"), prefill: canLoad(base, state, "prefill") }} error={error} disabled={disabled} onChange={onChange} />; break;
    case "datagrid": control = <Grid field={field} id={id} value={value} disabled={disabled} onChange={onChange} />; break;
    default: control = <input {...common} type="text" value={text} placeholder={field.placeholder} onChange={(e) => onChange(e.target.value)} />;
  }
  const labelled = field.type === "radio" || field.type === "checkbox_list" || field.type === "datagrid" || field.type === "custom";
  return (
    <div className={`field fb-field${error ? " has-error" : ""}`}>
      {labelled ? <span id={`${id}-l`} className="fb-label">{label}</span> : <label htmlFor={id}>{label}</label>}
      {control}
      {field.source && !lookup && <p className="hint">Liste dynamique : les choix sont chargés depuis {field.source.connection_from ? `la connexion choisie par « ${field.source.connection_from} »` : `« ${field.source.connection} »`} dans le formulaire publié.</p>}
      {waiting.length > 0 && !loading && <p className="hint" role="status">Les choix apparaîtront quand « {waiting.join(", ")} » sera renseigné.</p>}
      {loading && <p className="hint" role="status">Chargement de la liste…</p>}
      {loadError && <p className="hint" role="status">{loadError}</p>}
      {field.help && <p id={`${id}-help`} className="hint">{field.help}</p>}
      {error && <p id={`${id}-err`} role="alert" className="field-error">{error}</p>}
    </div>
  );
}

type Row = Record<string, string | number | undefined>;

function Grid({ field, id, value, disabled, onChange }: { field: FormField; id: string; value: unknown; disabled?: boolean; onChange: (v: unknown) => void }) {
  const cols = field.columns ?? [];
  const rows: Row[] = Array.isArray(value) ? (value as Row[]) : [];
  const setCell = (r: number, k: string, v: string | number | undefined) => onChange(rows.map((row, i) => (i === r ? { ...row, [k]: v } : row)));
  return (
    <div className="fb-grid-table table-wrap">
      <table className="adm-table">
        <caption className="sr-only">{field.label}</caption>
        <thead><tr>{cols.map((c) => <th key={c.key} scope="col">{c.label || c.key}</th>)}<th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>
          {rows.map((row, r) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: liste affichée en entier, sans réordonnancement ni état par ligne
            <tr key={r}>
              {cols.map((c, ci) => (
                <td key={c.key}><input id={r === 0 && ci === 0 ? id : undefined} disabled={disabled} aria-label={`${c.label || c.key}, ligne ${r + 1}`} type={c.type === "number" ? "number" : "text"} step="any" value={row[c.key] ?? ""}
                  onChange={(e) => setCell(r, c.key, c.type === "number" ? (e.target.value === "" ? undefined : Number(e.target.value)) : e.target.value)} /></td>
              ))}
              <td><IconButton icon="trash" danger disabled={disabled} label={`Supprimer la ligne ${r + 1}`} onClick={() => onChange(rows.filter((_, i) => i !== r))} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <button type="button" disabled={disabled || rows.length >= 100} onClick={() => onChange([...rows, {}])}><IconLabel icon="plus">Ajouter une ligne</IconLabel></button>
    </div>
  );
}
