import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { useApp } from "../context";
import { COMPUTABLE } from "./calc";
import { DEFAULTABLE, DefaultPicker } from "./DefaultPicker";
import { controlIcon, fieldForControl, MODES, producesOf, slotKind, type ControlCard, type SlotDecl } from "./controls";
import { NestedLinkOverlay } from "./NestedLinkOverlay";
import { LinesField } from "./LinesField";
import { connectionLabel } from "./serviceParams";
import { ChoiceSourceOverlay, ServiceOverlay } from "./ServiceOverlay";
import { FormIcon, IconLabel, type FormIconName } from "./FormIcon";
import { describeEffect, sentence } from "./rules";
import { RulesOverlay } from "./rules/RulesOverlay";
import { ChartProperties } from "./charts/ChartProperties";
import {
  CHOICE_TYPES,
  FIELD_TYPES,
  PART_TYPES,
  PRODUCES,
  isBlock,
  type DataFieldType,
  type DataSource,
  type FieldOption,
  type FieldType,
  type FormField,
  type GridColumn,
  isFieldLink,
  serviceOf,
} from "./types";

export interface InputInfo {
  name: string;
  type: string;
  required: boolean;
}

const optionsToText = (o?: FieldOption[]) => (o ?? []).map((x) => (x.label && x.label !== x.value ? `${x.value} | ${x.label}` : x.value)).join("\n");
function textToOptions(t: string): FieldOption[] {
  return t
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => {
      const [value, ...rest] = l.split("|");
      const label = rest.join("|").trim();
      return { value: (value ?? "").trim(), ...(label ? { label } : {}) };
    });
}
const columnsToText = (c?: GridColumn[]) => (c ?? []).map((x) => `${x.key} | ${x.label ?? ""} | ${x.type ?? "text"}`).join("\n");
function textToColumns(t: string): GridColumn[] {
  return t
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => {
      const [key = "", label = "", type = "text"] = l.split("|").map((p) => p.trim());
      return { key, ...(label ? { label } : {}), type: type === "number" ? "number" : "text" };
    });
}

/** the sub-fields of a control that may take their value from a slot (see `value_from`) */
const VALUE_TYPES: FieldType[] = ["text", "textarea", "number", "email", "date"];

interface Props {
  field: FormField;
  earlier: FormField[] /** fields a formula may read (a loop through a calculated value is refused) */;
  calcFields?: FormField[];
  inputs: InputInfo[];
  connections: string[];
  onChange: (f: FormField) => void /** a sub-field of a custom control: no workflow input, no dynamic list */;
  part?: boolean /** a sub-field of a control: the slots of that control (named places the form plugs a service into) */;
  slots?: Record<string, SlotDecl>;
}

/** The properties of one field: what it asks, how it is bound to the workflow, its choices and when it is shown. */
export function FieldProperties({ field, earlier, calcFields, inputs, connections, onChange, part, slots }: Props) {
  const { workspace } = useApp();
  const published = useQuery({
    queryKey: ["control-library-published", workspace.slug],
    enabled: field.type === "custom",
    queryFn: () => api<{ results: ControlCard[] }>(`/workspaces/${workspace.slug}/control-library/?published=1`),
  });
  const [rulesOpen, setRulesOpen] = useState<false | "rules" | "calc">(false);
  const [serviceOpen, setServiceOpen] = useState(false);
  const [linkOpen, setLinkOpen] = useState(false);
  const [choiceOpen, setChoiceOpen] = useState(false);
  const set = (patch: Partial<FormField>) => onChange({ ...field, ...patch });
  const isChoice = CHOICE_TYPES.includes(field.type);
  const dynamic = field.source !== undefined;
  const input = inputs.find((i) => i.name === field.key);
  const produced = field.type === "custom" && field.control ? producesOf(field.control.spec) : PRODUCES[field.type as DataFieldType];
  const mismatch = !isBlock(field.type) && input && input.type !== produced && !(input.type === "integer" && field.type === "number");
  const setType = (type: FieldType) => {
    const next: FormField = { ...field, type };
    delete next.min;
    delete next.max;
    if (type !== "checkbox_list") {
      delete next.display;
      delete next.available_label;
      delete next.chosen_label;
    }
    if (type !== "select" && type !== "radio" && type !== "combobox") delete next.options_from;
    if (!VALUE_TYPES.includes(type)) delete next.value_from;
    if (!DEFAULTABLE.includes(type)) {
      delete next.default;
      delete next.default_from;
    }
    const firstSlot = Object.keys(slots ?? {}).find((n) => slotKind(slots, n) === "list");
    if (part && type === "combobox" && firstSlot) {
      delete next.options;
      next.options_from = next.options_from ?? firstSlot;
    } // une liste avec recherche d'un contrôle lit toujours un emplacement
    if (!CHOICE_TYPES.includes(type)) {
      delete next.options;
      delete next.source;
    } else if (!next.options && !next.source && !next.options_from) next.options = [{ value: "option-1", label: "Option 1" }];
    if (type === "datagrid") next.columns = field.columns ?? [{ key: "colonne1", label: "Colonne 1", type: "text" }];
    else delete next.columns;
    onChange(next);
  };
  const upgrade =
    field.type === "custom" && field.control
      ? (published.data?.results ?? []).find((c) => c.slug === field.control?.ref && c.published && c.published.version !== field.control.version)
      : undefined;
  const src: DataSource = field.source ?? { connection: "", path: "/" };
  const label = (key: string) => earlier.find((f) => f.key === key)?.label || key;
  const canCalc = (COMPUTABLE as string[]).includes(field.type);
  const count = (field.rules?.length ?? 0) + (field.visible_if && !field.rules?.length ? 1 : 0);
  const rule = (
    <fieldset>
      <legend>
        <FormIcon name="rule" size={14} /> {canCalc ? "Conditions, règles et calcul" : "Conditions et règles"}
      </legend>
      {(field.rules ?? []).slice(0, 3).map((r, i) => (
        <p key={r.id ?? i} className="fb-rsum" title={`Quand ${sentence(r.when, label)} → ${r.then.map((e) => describeEffect(e)).join(", ")}`}>
          <strong>{i + 1}.</strong> {r.name || `Quand ${sentence(r.when, label)}`}
        </p>
      ))}
      {(field.rules?.length ?? 0) > 3 && <p className="hint">… et {(field.rules?.length ?? 0) - 3} autre(s)</p>}
      {field.visible_if && !field.rules?.length && (
        <p className="fb-rsum">
          Règle d'affichage : <code>{field.visible_if}</code>
        </p>
      )}
      {field.compute && (
        <p className="fb-rsum" title="Valeur calculée à partir des autres champs : elle n'est pas modifiable">
          <strong>Calcul :</strong> <code>{field.compute}</code>
        </p>
      )}
      {count === 0 && <p className="hint">Aucune condition : le champ est toujours affiché.</p>}
      <button type="button" className="primary fp-rules-btn" onClick={() => setRulesOpen("rules")} aria-haspopup="dialog">
        <IconLabel icon="rule">
          {count
            ? `Gérer les conditions (${count})`
            : field.compute
              ? "Gérer les conditions et le calcul"
              : canCalc
                ? "Ajouter des conditions ou un calcul"
                : "Ajouter des conditions"}
        </IconLabel>
      </button>
      {rulesOpen && (
        <RulesOverlay field={field} earlier={earlier} calcFields={calcFields} tab={rulesOpen} onApply={onChange} onClose={() => setRulesOpen(false)} />
      )}
    </fieldset>
  );
  if (field.type === "chart") {
    return (
      <div>
        <ChartProperties field={field} connections={connections} onChange={onChange} />
        {rule}
      </div>
    );
  }
  if (isBlock(field.type)) {
    return (
      <div>
        {field.type === "heading" && (
          <div className="field">
            <label htmlFor="fp-label">Texte du titre</label>
            <input id="fp-label" value={field.label} onChange={(e) => set({ label: e.target.value })} maxLength={160} />
          </div>
        )}
        {field.type === "paragraph" && (
          <div className="field">
            <label htmlFor="fp-label">Texte</label>
            <textarea id="fp-label" rows={5} value={field.label} onChange={(e) => set({ label: e.target.value })} maxLength={2000} />
            <p className="hint">Du texte simple : aucune mise en forme n'est interprétée.</p>
          </div>
        )}
        {field.type === "heading" && (
          <div className="field">
            <label htmlFor="fp-level">Niveau du titre</label>
            <select id="fp-level" value={field.level ?? 3} onChange={(e) => set({ level: Number(e.target.value) as 2 | 3 | 4 })}>
              <option value={2}>Grand</option>
              <option value={3}>Moyen</option>
              <option value={4}>Petit</option>
            </select>
          </div>
        )}
        {field.type === "divider" && <p className="hint">Un trait horizontal pour séparer deux parties.</p>}
        {field.type === "group" && (
          <>
            <div className="field">
              <label htmlFor="fp-label">Titre du groupe</label>
              <input id="fp-label" value={field.label} onChange={(e) => set({ label: e.target.value })} maxLength={160} />
              <p className="hint">Facultatif. Le cadre se met en forme dans Apparence → Avancé (CSS) : « Groupes (le cadre) ».</p>
            </div>
            <div className="adm-rule">
              <input
                id="fp-collapsible"
                type="checkbox"
                checked={field.collapsible === true}
                onChange={(e) => set(e.target.checked ? { collapsible: true } : { collapsible: undefined, collapsed: undefined })}
              />
              <label htmlFor="fp-collapsible">Repliable (un bouton le replie et le déplie)</label>
            </div>
            {field.collapsible === true && (
              <div className="adm-rule">
                <input
                  id="fp-collapsed"
                  type="checkbox"
                  checked={field.collapsed === true}
                  onChange={(e) => set({ collapsed: e.target.checked || undefined })}
                />
                <label htmlFor="fp-collapsed">Replié au départ</label>
              </div>
            )}
            <p className="hint">Masquer le groupe (règle ci-dessous) masque tous ses champs : leurs valeurs ne sont pas envoyées.</p>
          </>
        )}
        {rule}
      </div>
    );
  }
  return (
    <div className="fp">
      <Sec id="content" title="Contenu" icon="design">
        <div className="field">
          <label htmlFor="fp-label">Libellé</label>
          <input id="fp-label" value={field.label} onChange={(e) => set({ label: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="fp-key">{part ? "Clé du sous-champ" : "Entrée du workflow"}</label>
          {inputs.length > 0 ? (
            <select id="fp-key" value={field.key} onChange={(e) => set({ key: e.target.value })}>
              {!input && <option value={field.key}>{field.key} (inconnue)</option>}
              {inputs.map((i) => (
                <option key={i.name} value={i.name}>
                  {i.name} ({i.type}
                  {i.required ? ", obligatoire" : ""})
                </option>
              ))}
            </select>
          ) : (
            <input id="fp-key" value={field.key} onChange={(e) => set({ key: e.target.value })} />
          )}
          {!input && inputs.length > 0 && (
            <p className="hint field-error" role="status">
              Le workflow n'a pas d'entrée « {field.key} » : la publication sera refusée.
            </p>
          )}
          {mismatch && (
            <p className="hint field-error" role="status">
              Ce champ produit « {produced} », le workflow attend « {input?.type} ».
            </p>
          )}
        </div>
        <div className="field">
          <label htmlFor="fp-type">{field.type === "custom" ? "Contrôle" : "Type de champ"}</label>
          {field.type === "custom" && field.control ? (
            <p id="fp-type" className="fb-rsum">
              <FormIcon name={controlIcon(field.control.icon)} size={14} /> <strong>{field.control.name ?? field.control.ref}</strong>{" "}
              <span className="hint">
                v{field.control.version} · {MODES.find((m) => m.id === field.control?.spec.mode)?.label}
              </span>
            </p>
          ) : (
            <select id="fp-type" value={field.type} onChange={(e) => setType(e.target.value as FieldType)}>
              {FIELD_TYPES.filter(
                (t) => t.group !== "content" && (!part || PART_TYPES.includes(t.type) || (t.type === "combobox" && Object.keys(slots ?? {}).length > 0)),
              ).map((t) => (
                <option key={t.type} value={t.type}>
                  {t.label}
                </option>
              ))}
            </select>
          )}
          {upgrade && (
            <button
              type="button"
              className="rl-small"
              onClick={() =>
                onChange({
                  ...fieldForControl(upgrade as Required<Pick<ControlCard, "slug" | "published">>, field.key),
                  label: field.label,
                  required: field.required,
                  help: field.help,
                  layout: field.layout,
                  rules: field.rules,
                  visible_if: field.visible_if,
                  ...(field.options && upgrade.published?.spec.items_editable ? { options: field.options } : {}),
                  ...(field.source && upgrade.published?.spec.dynamic ? { source: field.source } : {}),
                  ...(field.prefill ? { prefill: field.prefill } : {}),
                  ...(field.sources && upgrade.published?.spec.slots ? { sources: field.sources } : {}),
                })
              }
            >
              <IconLabel icon="redo">{`Passer à la version ${upgrade.published?.version}`}</IconLabel>
            </button>
          )}
        </div>
        <div className="field">
          <label htmlFor="fp-help">Aide sous le champ</label>
          <input id="fp-help" value={field.help ?? ""} onChange={(e) => set({ help: e.target.value })} />
        </div>
        {["text", "textarea", "email", "number", "combobox"].includes(field.type) && (
          <div className="field">
            <label htmlFor="fp-ph">Texte d'exemple</label>
            <input id="fp-ph" value={field.placeholder ?? ""} onChange={(e) => set({ placeholder: e.target.value })} />
          </div>
        )}
        {field.type === "checkbox" && (
          <div className="field">
            <label htmlFor="fp-ph">Texte à côté de la case</label>
            <input id="fp-ph" value={field.placeholder ?? ""} onChange={(e) => set({ placeholder: e.target.value })} />
          </div>
        )}
        {field.type === "custom" && field.control?.spec.items_editable && (
          <fieldset>
            <legend>Choix de la liste</legend>
            <div className="field">
              <label htmlFor="fp-opts">Une option par ligne : valeur | libellé</label>
              <LinesField
                key={`${field.key}-opts`}
                id="fp-opts"
                rows={5}
                items={field.options}
                toText={optionsToText}
                fromText={textToOptions}
                onItems={(options) => set({ options })}
              />
            </div>
          </fieldset>
        )}
        {field.type === "custom" && field.control && !part && (
          <fieldset>
            <legend>
              <FormIcon name="link" size={14} /> Données depuis un service
            </legend>
            {field.source && (
              <p className="fb-rsum" title={field.source.path}>
                <strong>Options :</strong> {connectionLabel(field.source)} · <code>{field.source.path}</code>
              </p>
            )}
            {field.prefill && (
              <p className="fb-rsum" title={field.prefill.path}>
                <strong>Valeur préremplie :</strong> {field.prefill.connection || "(connexion ?)"} · <code>{field.prefill.path}</code>
              </p>
            )}
            {Object.entries(field.control.spec.slots ?? {}).map(([name, slot]) => {
              const src = field.sources?.[name];
              const link = src && isFieldLink(src) ? src : undefined;
              const call = serviceOf(src);
              const what = slotKind(field.control?.spec.slots, name) === "value" ? "valeur" : "liste";
              return link ? (
                <p key={name} className="fb-rsum" title={link.field}>
                  <strong>
                    {slot.label || name} ({what}) :
                  </strong>{" "}
                  champ « {label(link.field)} »{link.locked ? " · verrouillé" : ""}
                </p>
              ) : call ? (
                <p key={name} className="fb-rsum" title={call.path}>
                  <strong>
                    {slot.label || name} ({what}) :
                  </strong>{" "}
                  {connectionLabel(call)} · <code>{call.path}</code>
                  {call.locked ? " · verrouillé" : ""}
                </p>
              ) : (
                <p key={name} className="field-error" role="alert">
                  <FormIcon name="warn" size={14} /> « {slot.label || name} » : emplacement à lier à un champ ou à un service.
                </p>
              );
            })}
            {!field.source && !field.prefill && !field.control.spec.slots && (
              <p className="hint">Aucun service : {field.control.spec.dynamic ? "options fixes du contrôle, valeur saisie." : "la valeur est saisie."}</p>
            )}
            <button type="button" onClick={() => setServiceOpen(true)} aria-haspopup="dialog">
              <IconLabel icon="link">
                {field.control.spec.slots && Object.keys(field.control.spec.slots).length > 0
                  ? "Lier les emplacements"
                  : field.source || field.prefill || field.sources
                    ? "Gérer les données d'un service"
                    : "Lire les données d'un service"}
              </IconLabel>
            </button>
            {serviceOpen && (
              <ServiceOverlay field={field} fields={earlier} connections={connections} onApply={onChange} onClose={() => setServiceOpen(false)} />
            )}
          </fieldset>
        )}
        {part && field.type === "custom" && field.control && Object.keys(field.control.spec.slots ?? {}).length > 0 && (
          <fieldset>
            <legend>
              <FormIcon name="link" size={14} /> Emplacements du contrôle imbriqué
            </legend>
            <p className="hint">
              Ce contrôle n'appelle aucun service : chacun de ses emplacements est alimenté par un emplacement du contrôle qui le contient (le formulaire ne
              relie que ceux-là).
            </p>
            {Object.entries(field.control.spec.slots ?? {}).map(([name, sl]) => {
              const to = field.slot_map?.[name];
              return to ? (
                <p key={name} className="fb-rsum">
                  <strong>{sl.label || name}</strong> →{" "}
                  {to.startsWith("@")
                    ? `valeur du sous-champ « ${earlier.find((f) => f.key === to.slice(1))?.label || to.slice(1)} »`
                    : `emplacement « ${slots?.[to]?.label || to} »`}
                </p>
              ) : (
                <p key={name} className="field-error" role="alert">
                  <FormIcon name="warn" size={14} /> « {sl.label || name} » : emplacement à lier.
                </p>
              );
            })}
            <button type="button" onClick={() => setLinkOpen(true)} aria-haspopup="dialog">
              <IconLabel icon="link">Lier les emplacements</IconLabel>
            </button>
            {linkOpen && <NestedLinkOverlay field={field} slots={slots ?? {}} siblings={earlier} onApply={onChange} onClose={() => setLinkOpen(false)} />}
          </fieldset>
        )}
        {part && VALUE_TYPES.includes(field.type) && Object.keys(slots ?? {}).some((n) => slotKind(slots, n) === "value") && (
          <fieldset>
            <legend>
              <FormIcon name="link" size={14} /> Valeur depuis un emplacement
            </legend>
            <div className="field">
              <label htmlFor="fp-vfrom">Valeur reprise d'un emplacement</label>
              <select
                id="fp-vfrom"
                value={field.value_from ?? ""}
                onChange={(e) => {
                  const n = { ...field };
                  if (e.target.value) n.value_from = e.target.value;
                  else delete n.value_from;
                  onChange(n);
                }}
              >
                <option value="">Saisie libre (aucun emplacement)</option>
                {Object.entries(slots ?? {})
                  .filter(([n]) => slotKind(slots, n) === "value")
                  .map(([n, s]) => (
                    <option key={n} value={n}>
                      Emplacement « {s.label || n} »
                    </option>
                  ))}
              </select>
              {field.value_from && (
                <p className="hint">
                  Le formulaire qui utilise ce contrôle lie l'emplacement « {field.value_from} » à un champ ou à un service, et peut verrouiller la valeur.
                </p>
              )}
            </div>
          </fieldset>
        )}
        {isChoice && (
          <fieldset>
            <legend>Choix proposés</legend>
            {!part && (
              <div className="field field-inline">
                <input
                  id="fp-dyn"
                  type="checkbox"
                  checked={dynamic}
                  onChange={(e) => {
                    const n = { ...field };
                    if (e.target.checked) {
                      delete n.options;
                      n.source = { connection: connections[0] ?? "", path: "/" };
                    } else {
                      delete n.source;
                      n.options = [{ value: "option-1", label: "Option 1" }];
                    }
                    onChange(n);
                  }}
                />
                <label htmlFor="fp-dyn">Liste dynamique (alimentée par un service)</label>
              </div>
            )}
            {part &&
              (field.type === "select" || field.type === "radio" || field.type === "combobox") &&
              Object.keys(slots ?? {}).some((n) => slotKind(slots, n) === "list") && (
                <div className="field">
                  <label htmlFor="fp-from">Origine des options</label>
                  <select
                    id="fp-from"
                    value={field.options_from ?? ""}
                    onChange={(e) => {
                      const n = { ...field };
                      if (e.target.value) {
                        delete n.options;
                        n.options_from = e.target.value;
                      } else {
                        delete n.options_from;
                        n.options = [{ value: "option-1", label: "Option 1" }];
                      }
                      onChange(n);
                    }}
                  >
                    {field.type !== "combobox" && <option value="">Options fixes (écrites ici)</option>}
                    {Object.entries(slots ?? {})
                      .filter(([name]) => slotKind(slots, name) === "list")
                      .map(([name, s]) => (
                        <option key={name} value={name}>
                          Emplacement « {s.label || name} » (lu par le formulaire)
                        </option>
                      ))}
                  </select>
                  {field.options_from && (
                    <p className="hint">
                      Le contrôle ne porte aucun appel : le formulaire qui l'utilise relie l'emplacement « {field.options_from} » à un service (sa propre
                      connexion).
                    </p>
                  )}
                </div>
              )}
            {field.options_from ? null : !dynamic ? (
              <div className="field">
                <label htmlFor="fp-opts">Une option par ligne : valeur | libellé</label>
                <LinesField
                  key={`${field.key}-opts`}
                  id="fp-opts"
                  rows={5}
                  items={field.options}
                  toText={optionsToText}
                  fromText={textToOptions}
                  onItems={(options) => set({ options })}
                />
              </div>
            ) : (
              <>
                <p className="fb-rsum" title={src.path}>
                  <strong>Service :</strong> {connectionLabel(src)} · <code>{src.path}</code>
                </p>
                <p className="hint">
                  {[
                    src.items_as === "entries" ? "clés d'un objet" : src.items_path ? `liste « ${src.items_path} »` : "réponse = liste",
                    src.where ? "filtrée" : "",
                    src.label_expr ? "libellé calculé" : "",
                    src.sort ? "triée" : "",
                    src.params?.length ? `lit ${src.params.join(", ")}` : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                <button type="button" onClick={() => setChoiceOpen(true)} aria-haspopup="dialog">
                  <IconLabel icon="link">Configurer la liste dynamique</IconLabel>
                </button>
                {choiceOpen && <ChoiceSourceOverlay field={field} connections={connections} onApply={onChange} onClose={() => setChoiceOpen(false)} />}
              </>
            )}
            {DEFAULTABLE.includes(field.type) && <DefaultPicker field={field} others={earlier} slots={slots} part={Boolean(part)} onChange={onChange} />}
            {field.type === "checkbox_list" && (
              <div className="field">
                <label htmlFor="fp-display">Affichage</label>
                <select
                  id="fp-display"
                  value={field.display ?? "list"}
                  onChange={(e) =>
                    set(e.target.value === "dual" ? { display: "dual" } : { display: undefined, available_label: undefined, chosen_label: undefined })
                  }
                >
                  <option value="list">Cases à cocher</option>
                  <option value="dual">Liste double</option>
                </select>
                {field.display === "dual" && <p className="hint">Avec la recherche de chaque côté ; la valeur remise au workflow suit l'ordre choisi.</p>}
              </div>
            )}
            {field.type === "checkbox_list" && field.display === "dual" && (
              <>
                <div className="field">
                  <label htmlFor="fp-dual-left">Titre de la colonne de gauche</label>
                  <input
                    id="fp-dual-left"
                    value={field.available_label ?? ""}
                    maxLength={60}
                    placeholder="Disponibles"
                    onChange={(e) => set({ available_label: e.target.value || undefined })}
                  />
                </div>
                <div className="field">
                  <label htmlFor="fp-dual-right">Titre de la colonne de droite</label>
                  <input
                    id="fp-dual-right"
                    value={field.chosen_label ?? ""}
                    maxLength={60}
                    placeholder="Sélectionnés"
                    onChange={(e) => set({ chosen_label: e.target.value || undefined })}
                  />
                </div>
              </>
            )}
          </fieldset>
        )}
        {field.type === "datagrid" && (
          <div className="field">
            <label htmlFor="fp-cols">Colonnes, une par ligne : clé | libellé | text ou number</label>
            <LinesField
              key={`${field.key}-cols`}
              id="fp-cols"
              rows={4}
              items={field.columns}
              toText={columnsToText}
              fromText={textToColumns}
              onItems={(columns) => set({ columns })}
            />
          </div>
        )}
      </Sec>
      <Sec id="validation" title="Validation" icon="check">
        <div className="field field-inline">
          <input id="fp-req" type="checkbox" checked={Boolean(field.required)} onChange={(e) => set({ required: e.target.checked })} />
          <label htmlFor="fp-req">Obligatoire</label>
        </div>
        {field.type === "number" && (
          <div className="fb-rule" style={{ gridTemplateColumns: "1fr 1fr" }}>
            <div className="field">
              <label htmlFor="fp-min">Minimum</label>
              <input
                id="fp-min"
                type="number"
                value={field.min ?? ""}
                onChange={(e) => set({ min: e.target.value === "" ? undefined : Number(e.target.value) })}
              />
            </div>
            <div className="field">
              <label htmlFor="fp-max">Maximum</label>
              <input
                id="fp-max"
                type="number"
                value={field.max ?? ""}
                onChange={(e) => set({ max: e.target.value === "" ? undefined : Number(e.target.value) })}
              />
            </div>
          </div>
        )}
      </Sec>
      <Sec id="logic" title="Logique" icon="rule" badge={count || undefined}>
        {rule}
      </Sec>
    </div>
  );
}

const secKey = (id: string) => `fluxonata.fieldprops.${id}`;
/** A foldable group of properties (native <details>: keyboard and screen readers for free); open or closed is remembered per group. */
function Sec({ id, title, icon, badge, children }: { id: string; title: string; icon: FormIconName; badge?: number; children: React.ReactNode }) {
  const [open, setOpen] = useState(() => {
    try {
      return localStorage.getItem(secKey(id)) !== "closed";
    } catch {
      return true;
    }
  });
  return (
    <details
      className="fp-sec"
      open={open}
      onToggle={(e) => {
        const o = (e.currentTarget as HTMLDetailsElement).open;
        setOpen(o);
        try {
          localStorage.setItem(secKey(id), o ? "open" : "closed");
        } catch {
          /* preference only */
        }
      }}
    >
      <summary>
        <FormIcon name={icon} size={16} />
        <span>{title}</span>
        {badge !== undefined && <span className="pt-badge">{badge}</span>}
      </summary>
      <div className="fp-body">{children}</div>
    </details>
  );
}
