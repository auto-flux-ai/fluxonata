import { useState, type ReactNode } from "react";
import { HelpTip } from "../components/HelpTip";
import { Overlay } from "../components/Overlay";
import { slotKind, type ControlPrefill, type ControlSpec } from "./controls";
import { FormIcon } from "./FormIcon";
import { ModeTabs } from "./ModeTabs";
import { CallCard, ServiceTry, ShapingCard, SpotsCard } from "./ServiceFields";
import { withChooser } from "./serviceParams";
import { isFieldLink, type DataSource, type FormField, type SlotSource } from "./types";

/** the form fields whose value a slot that offers a value may take */
const READABLE = ["text", "textarea", "number", "email", "date", "select", "radio", "combobox"];

interface Props {
  field: FormField;
  /** the other fields of the form (a slot that offers a value may take the value of one of them) */
  fields?: FormField[];
  connections: string[];
  onApply: (next: FormField) => void;
  onClose: () => void;
}
const valid = (c: { connection: string; path: string; connection_from?: string; connections?: Record<string, string> } | undefined): boolean => {
  if (!c) return true;
  const connected =
    c.connection_from === undefined ? c.connection.trim() !== "" : c.connection_from.trim() !== "" && Object.keys(c.connections ?? {}).length > 0;
  return connected && c.path.startsWith("/");
};

/** « Données depuis un service », in a window centred on the screen like the conditions: what the FIELD reads from a web service (the
 * control is reused by many forms, which each read their own): its options (if the control takes them) and/or its pre-filled value.
 * Each reading is tried on a sample reply, without any call. Nothing changes until « Appliquer ». */
export function ServiceOverlay({ field, fields = [], connections, onApply, onClose }: Props) {
  const spec = field.control?.spec;
  const canOptions = Boolean(spec?.dynamic);
  const slotNames = Object.keys(spec?.slots ?? {});
  const [tab, setTab] = useState<string>(canOptions ? "options" : slotNames[0] ? `slot:${slotNames[0]}` : "prefill");
  const [source, setSource] = useState<DataSource | undefined>(field.source);
  const [sources, setSources] = useState<Record<string, SlotSource>>(field.sources ?? {});
  const [prefill, setPrefill] = useState<ControlPrefill | undefined>(field.prefill);
  if (!spec) return null;
  const initial = { connection: connections[0] ?? "", path: "/" };
  const slotOk = (n: string): boolean => {
    const src = sources[n];
    return src !== undefined && (isFieldLink(src) ? src.field !== "" : valid(src));
  };
  const slotsDone = slotNames.every(slotOk);
  const candidates = fields.filter((f) => f.key !== field.key && READABLE.includes(f.type));
  const ok = valid(source) && valid(prefill) && slotsDone;
  const apply = () => {
    const { source: _s, prefill: _p, sources: _m, ...rest } = field;
    const plugged = Object.fromEntries(slotNames.map((n) => [n, isFieldLink(sources[n]) ? sources[n] : withChooser(sources[n] as DataSource)]));
    onApply({
      ...rest,
      ...(source ? { source: withChooser(source) } : {}),
      ...(prefill ? { prefill } : {}),
      ...(slotNames.length > 0 ? { sources: plugged } : {}),
    });
    onClose();
  };
  const tabs = [
    ...(canOptions ? [{ id: "options", label: `Options${source ? " ✓" : ""}`, icon: "list2" as const }] : []),
    ...slotNames.map((n) => ({ id: `slot:${n}`, label: `${spec?.slots?.[n]?.label || n}${slotOk(n) ? " ✓" : ""}`, icon: "link" as const })),
    { id: "prefill", label: `Valeur préremplie${prefill ? " ✓" : ""}`, icon: "wand" as const },
  ];
  return (
    <Overlay
      variant="modal"
      wide
      title={`Lier les emplacements — « ${field.label || field.key} »`}
      onClose={onClose}
      footer={
        <>
          <button type="button" onClick={onClose}>
            Annuler
          </button>
          <button type="button" className="primary" onClick={apply} disabled={!ok}>
            Appliquer
          </button>
        </>
      }
    >
      <div className="sv-top">
        <div className="cc-tabs">
          <ModeTabs label="Données du champ" active={tab} onChange={(t) => setTab(t)} tabs={tabs} />
        </div>
        <HelpTip label="Aide : données depuis un service">
          Propre à ce formulaire : le contrôle est réutilisable, chaque formulaire lit son propre service, par une connexion de l'espace (aucun secret côté
          navigateur). Rien n'est modifié avant « Appliquer ».
        </HelpTip>
        {!ok && (
          <span role="alert" className="field-error sv-bad">
            <FormIcon name="warn" size={14} />{" "}
            {slotsDone ? "Connexion et chemin (« / … ») requis" : "Reliez chaque emplacement à un service (connexion et chemin « / … »)"}
          </span>
        )}
      </div>
      {tab.startsWith("slot:") && slotNames.includes(tab.slice(5)) ? (
        <SlotPane
          key={tab}
          name={tab.slice(5)}
          spec={spec}
          value={sources[tab.slice(5)]}
          candidates={candidates}
          connections={connections}
          initial={initial}
          onChange={(v) => setSources((m) => ({ ...m, [tab.slice(5)]: v }))}
        />
      ) : tab === "options" && canOptions ? (
        <div className="sv-pane">
          <div className="sv-switch field field-inline">
            <input
              id="fp-src-on"
              type="checkbox"
              className="adm-switch"
              checked={Boolean(source)}
              onChange={(e) => setSource(e.target.checked ? { ...initial } : undefined)}
            />
            <label htmlFor="fp-src-on">Options lues depuis un service</label>
            <HelpTip label="Aide : options">
              En plus des options fixes du contrôle. Les valeurs reçues d'un service ne sont contrôlées que dans leur forme : le workflow doit les traiter comme
              non vérifiées.
            </HelpTip>
          </div>
          {source && (
            <ReadingTabs
              idPrefix="fp-options"
              kind="options"
              spec={spec}
              value={source}
              connections={connections}
              onChange={(v) => setSource(v as DataSource)}
            />
          )}
        </div>
      ) : (
        <div className="sv-pane">
          <div className="sv-switch field field-inline">
            <input
              id="fp-pre-on"
              type="checkbox"
              className="adm-switch"
              checked={Boolean(prefill)}
              onChange={(e) => setPrefill(e.target.checked ? { ...initial } : undefined)}
            />
            <label htmlFor="fp-pre-on">Valeur préremplie par un service</label>
            <HelpTip label="Aide : valeur préremplie">
              La personne peut modifier la valeur. Une réponse qui ne respecte pas le contrôle est refusée en entier.
            </HelpTip>
          </div>
          {prefill && (
            <ReadingTabs
              idPrefix="fp-prefill"
              kind="prefill"
              spec={spec}
              value={prefill}
              connections={connections}
              onChange={(v) => setPrefill(v as ControlPrefill)}
            />
          )}
        </div>
      )}
    </Overlay>
  );
}

type ReadStep = "call" | "read" | "shape" | "try";

/** One reading of a service, one step per tab (the call, where to read in the reply, how to shape it, a try on a sample reply): short panes
 * instead of one long page. The panes stay mounted so a pasted sample survives a change of tab. */
function ReadingTabs({
  idPrefix,
  kind,
  spec,
  value,
  connections,
  onChange,
}: {
  idPrefix: string;
  kind: "options" | "prefill";
  spec: ControlSpec;
  value: DataSource | ControlPrefill;
  connections: string[];
  onChange: (v: DataSource | ControlPrefill) => void;
}) {
  const [step, setStep] = useState<ReadStep>("call");
  const opt = kind === "options";
  const src = value as DataSource;
  const shaped = opt && Boolean(src.items_as === "entries" || src.where || src.label_expr || src.sort);
  const ok = valid(value);
  const tabs = [
    { id: "call", label: `Appel${ok ? "" : " ⚠"}`, icon: "link" as const },
    { id: "read", label: "Réponse", icon: "search" as const },
    ...(opt ? [{ id: "shape", label: `Mise en forme${shaped ? " ✓" : ""}`, icon: "sort" as const }] : []),
    { id: "try", label: "Essai", icon: "play" as const },
  ];
  const pane = (id: ReadStep, children: ReactNode) => (
    <div className="sv-step" role="tabpanel" hidden={step !== id} style={step === id ? undefined : { display: "none" }}>
      {children}
    </div>
  );
  return (
    <div className="sv-reading">
      <div className="cc-tabs sv-steps">
        <ModeTabs label="Étapes de la lecture" active={step} onChange={(t) => setStep(t as ReadStep)} tabs={tabs} />
      </div>
      {pane("call", <CallCard idPrefix={idPrefix} value={value} connections={connections} onChange={onChange} choices={opt} />)}
      {pane("read", <SpotsCard idPrefix={idPrefix} kind={kind} value={value} onChange={onChange} />)}
      {opt && pane("shape", <ShapingCard idPrefix={idPrefix} value={src} onChange={(v) => onChange(v)} />)}
      {pane("try", <ServiceTry kind={kind} spec={spec} config={value} />)}
    </div>
  );
}

/** What the preview of a reading needs from a control; a plain choice field has none, so it is tried as an empty, dynamic choice. */
const CHOICE_SPEC: ControlSpec = { version: 1, mode: "choice", parts: [], dynamic: true };

type ChoiceTab = "call" | "read" | "shape" | "try";

/** « Liste dynamique » of a plain choice field (list, radio buttons, search box, boxes), in the same centred window as the services of a
 * custom control: one tab per step: the call, where to read in the reply, how to shape it, and a try on a sample reply (no call is made).
 * The panes stay mounted so a pasted sample survives a change of tab. Nothing changes until « Appliquer ». */
export function ChoiceSourceOverlay({ field, connections, onApply, onClose }: Props) {
  const [tab, setTab] = useState<ChoiceTab>("call");
  const [source, setSource] = useState<DataSource>(field.source ?? { connection: connections[0] ?? "", path: "/" });
  const ok = valid(source);
  const shaped = Boolean(source.items_as === "entries" || source.where || source.label_expr || source.sort);
  const apply = () => {
    onApply({ ...field, source: withChooser(source) });
    onClose();
  };
  const tabs = [
    { id: "call", label: `Appel${ok ? "" : " ⚠"}`, icon: "link" as const },
    { id: "read", label: "Réponse", icon: "search" as const },
    { id: "shape", label: `Mise en forme${shaped ? " ✓" : ""}`, icon: "sort" as const },
    { id: "try", label: "Essai", icon: "play" as const },
  ];
  // `hidden` seul ne suffit pas : `.sv-pane { display: grid }` l'emporte sur la feuille de style du navigateur, tous les panneaux resteraient affichés
  const pane = (id: ChoiceTab, children: ReactNode) => (
    <div className="sv-pane" role="tabpanel" hidden={tab !== id} style={tab === id ? undefined : { display: "none" }}>
      {children}
    </div>
  );
  return (
    <Overlay
      variant="modal"
      wide
      title={`Liste dynamique — « ${field.label || field.key} »`}
      onClose={onClose}
      footer={
        <>
          <button type="button" onClick={onClose}>
            Annuler
          </button>
          <button type="button" className="primary" onClick={apply} disabled={!ok}>
            Appliquer
          </button>
        </>
      }
    >
      <div className="sv-top">
        <div className="cc-tabs">
          <ModeTabs label="Étapes de la liste dynamique" active={tab} onChange={(t) => setTab(t as ChoiceTab)} tabs={tabs} />
        </div>
        <HelpTip label="Aide : liste dynamique">
          Les choix sont lus dans un service au moment où la personne remplit le formulaire. Propre à ce formulaire : le serveur appelle le service par une
          connexion de l'espace (aucun secret côté navigateur). Les valeurs reçues ne sont contrôlées que dans leur forme : le workflow doit les traiter comme
          non vérifiées. Rien n'est modifié avant « Appliquer ».
        </HelpTip>
        {!ok && (
          <span role="alert" className="field-error sv-bad">
            <FormIcon name="warn" size={14} /> Connexion et chemin (« / … ») requis
          </span>
        )}
      </div>
      {pane("call", <CallCard idPrefix="fp-choice" value={source} connections={connections} onChange={(v) => setSource(v as DataSource)} choices />)}
      {pane("read", <SpotsCard idPrefix="fp-choice" kind="options" value={source} onChange={(v) => setSource(v as DataSource)} />)}
      {pane("shape", <ShapingCard idPrefix="fp-choice" value={source} onChange={setSource} />)}
      {pane("try", <ServiceTry kind="options" spec={CHOICE_SPEC} config={source} />)}
    </Overlay>
  );
}

/** One slot of the control: what fills it. A slot that gives a LIST reads a service; a slot that gives ONE VALUE reads another field of the form or a
 * service (then its only result). A value may be locked: the sub-fields plugged into it cannot be edited (the server checks it again). */
function SlotPane({
  name,
  spec,
  value,
  candidates,
  connections,
  initial,
  onChange,
}: {
  name: string;
  spec: ControlSpec;
  value: SlotSource | undefined;
  candidates: FormField[];
  connections: string[];
  initial: DataSource;
  onChange: (v: SlotSource) => void;
}) {
  const asValue = slotKind(spec.slots, name) === "value";
  const label = spec.slots?.[name]?.label || name;
  const link = value !== undefined && isFieldLink(value);
  const locked = value?.locked === true;
  const lock = (on: boolean) => onChange(link ? { ...value, locked: on || undefined } : { ...(value ?? initial), locked: on || undefined });
  return (
    <div className="sv-pane">
      <header className="sv-slot">
        <span className="sv-slot-ic">
          <FormIcon name="link" size={20} />
        </span>
        <div className="sv-slot-tx">
          <h4>
            Emplacement « {label} » · {asValue ? "une valeur" : "une liste"}
          </h4>
          {asValue ? (
            <p>
              Les sous-champs reliés à cet emplacement en reçoivent la valeur : celle d'un autre champ du formulaire, ou le résultat d'un appel à un service (un
              seul résultat attendu : s'il y en a plusieurs, rien n'est rempli et un message le dit).
            </p>
          ) : (
            <>
              <p>Lu par sa propre connexion (une connexion par emplacement). Les valeurs choisies sont comparées à ce que le service a réellement proposé.</p>
              <p className="sv-slot-tip">
                <FormIcon name="search" size={14} /> Avec <code>{"{q}"}</code> dans le chemin (et « q » dans les champs lus), la liste se recherche à la frappe
                : le sous-champ relié doit être une « liste avec recherche ».
              </p>
            </>
          )}
        </div>
      </header>
      {asValue && (
        <>
          <div className="cc-tabs sv-steps">
            <ModeTabs
              label={`Origine de la valeur de « ${label} »`}
              active={link ? "field" : "call"}
              onChange={(t) =>
                onChange(
                  t === "field"
                    ? { field: candidates[0]?.key ?? "", ...(locked ? { locked: true } : {}) }
                    : { ...initial, ...(locked ? { locked: true } : {}) },
                )
              }
              tabs={[
                { id: "field", label: "Champ du formulaire", icon: "link" },
                { id: "call", label: "Appel à un service", icon: "wand" },
              ]}
            />
          </div>
          <div className="sv-switch field field-inline">
            <input id={`fp-lock-${name}`} type="checkbox" className="adm-switch" checked={locked} onChange={(e) => lock(e.target.checked)} />
            <label htmlFor={`fp-lock-${name}`}>Verrouiller : la valeur n'est pas modifiable</label>
            <HelpTip label="Aide : verrouiller">
              Le sous-champ est en lecture seule et le serveur refuse une autre valeur que celle de la source (le champ choisi, ou ce que le service a répondu).
              Sans verrou, la valeur est une proposition que la personne peut changer.
            </HelpTip>
          </div>
        </>
      )}
      {link ? (
        <div className="field">
          <label htmlFor={`fp-from-${name}`}>Champ du formulaire dont on reprend la valeur</label>
          <select
            id={`fp-from-${name}`}
            value={value.field}
            aria-invalid={!value.field || undefined}
            onChange={(e) => onChange({ ...value, field: e.target.value })}
          >
            <option value="">(à choisir)</option>
            {candidates.map((f) => (
              <option key={f.key} value={f.key}>
                {f.label || f.key}
              </option>
            ))}
          </select>
          {candidates.length === 0 && <p className="hint">Aucun autre champ (texte, nombre, date, liste…) dans ce formulaire.</p>}
        </div>
      ) : (
        <ReadingTabs
          idPrefix={`fp-slot-${name}`}
          kind="options"
          spec={CHOICE_SPEC}
          value={(value as DataSource | undefined) ?? { ...initial }}
          connections={connections}
          onChange={(v) => onChange({ ...(v as DataSource), ...(locked ? { locked: true } : {}) })}
        />
      )}
    </div>
  );
}
