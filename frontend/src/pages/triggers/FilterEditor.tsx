import { useState } from "react";
import { useWsMutation, useWsQuery } from "../../lib";

/** Filtre d'éléments (flux RSS / Atom, flux continus) : le même objet versionné que le serveur valide (`itemfilter.py`). */
export type Cond = { field: string; op: string; value?: unknown; case?: boolean; accents?: boolean };
export type Rule = Cond | { all: Rule[] } | { any: Rule[] } | { not: Rule };
export interface Filter {
  version: 1;
  rule?: Rule;
  scoring?: { rule: Rule; points: number }[];
  min_score?: number;
}
interface Operator {
  op: string;
  kind: string;
  arity: "one" | "list" | "none";
}
interface Check {
  valid: boolean;
  problems: { path: string; message: string }[];
  results: { passed: boolean; score: number; why: string[] }[];
}

const OP_LABEL: Record<string, string> = {
  contains: "contient",
  not_contains: "ne contient pas",
  contains_any: "contient l'un de",
  contains_all: "contient tous",
  contains_none: "ne contient aucun de",
  word: "contient le mot",
  equals: "est égal à",
  not_equals: "n'est pas égal à",
  starts_with: "commence par",
  ends_with: "finit par",
  in: "est parmi",
  matches: "correspond à l'expression",
  exists: "existe",
  empty: "est vide",
  longer_than: "fait au moins (caractères)",
  gt: ">",
  gte: "≥",
  lt: "<",
  lte: "≤",
  newer_than: "date de moins de (secondes)",
  older_than: "date de plus de (secondes)",
};
const FIELDS = ["title", "summary", "content", "text", "link", "author", "categories", "published", "data", "json."];
export const EMPTY_FILTER: Filter = { version: 1 };
export const newCond = (): Cond => ({ field: "title", op: "contains", value: "" });

const isGroup = (r: Rule): r is { all: Rule[] } | { any: Rule[] } => "all" in r || "any" in r;
const isNot = (r: Rule): r is { not: Rule } => "not" in r;

function CondEditor({ rule, onChange, ops, id }: { rule: Cond; onChange: (r: Cond) => void; ops: Operator[]; id: string }) {
  const spec = ops.find((o) => o.op === rule.op);
  const list = Array.isArray(rule.value) ? (rule.value as unknown[]).join("\n") : "";
  return (
    <div className="flt-cond">
      <input aria-label="Champ" list={`${id}-fields`} value={rule.field} onChange={(e) => onChange({ ...rule, field: e.target.value })} />
      <datalist id={`${id}-fields`}>
        {FIELDS.map((f) => (
          <option key={f} value={f} />
        ))}
      </datalist>
      <select
        aria-label="Opérateur"
        value={rule.op}
        onChange={(e) => {
          const next = ops.find((o) => o.op === e.target.value);
          onChange({
            ...rule,
            op: e.target.value,
            value:
              next?.arity === "none"
                ? undefined
                : next?.arity === "list"
                  ? []
                  : typeof rule.value === "string" || typeof rule.value === "number"
                    ? rule.value
                    : "",
          });
        }}
      >
        {ops.map((o) => (
          <option key={o.op} value={o.op}>
            {OP_LABEL[o.op] ?? o.op}
          </option>
        ))}
      </select>
      {spec?.arity === "list" ? (
        <textarea
          aria-label="Valeurs (une par ligne)"
          rows={2}
          value={list}
          placeholder="une valeur par ligne"
          onChange={(e) =>
            onChange({
              ...rule,
              value: e.target.value
                .split("\n")
                .map((s) => s.trim())
                .filter(Boolean),
            })
          }
        />
      ) : spec?.arity === "none" ? null : (
        <input
          aria-label="Valeur"
          type={spec?.kind === "number" || spec?.kind === "date" ? "number" : "text"}
          value={String(rule.value ?? "")}
          onChange={(e) => onChange({ ...rule, value: spec?.kind === "number" || spec?.kind === "date" ? Number(e.target.value) : e.target.value })}
        />
      )}
      <label className="flt-opt">
        <input type="checkbox" checked={!!rule.case} onChange={(e) => onChange({ ...rule, case: e.target.checked || undefined })} /> casse
      </label>
      <label className="flt-opt">
        <input type="checkbox" checked={!!rule.accents} onChange={(e) => onChange({ ...rule, accents: e.target.checked || undefined })} /> accents
      </label>
    </div>
  );
}

/** Une règle : une condition, un groupe (tous / au moins un) ou une négation, imbriqués. */
export function RuleEditor({
  rule,
  onChange,
  onRemove,
  ops,
  id,
  depth = 0,
}: {
  rule: Rule;
  onChange: (r: Rule) => void;
  onRemove?: () => void;
  ops: Operator[];
  id: string;
  depth?: number;
}) {
  const remove = onRemove && (
    <button type="button" className="btn-s" aria-label="Retirer cette règle" onClick={onRemove}>
      ✕
    </button>
  );
  if (isNot(rule)) {
    return (
      <div className="flt-box flt-not">
        <div className="flt-head">
          <strong>NON</strong>
          {remove}
        </div>
        <RuleEditor rule={rule.not} ops={ops} id={`${id}n`} depth={depth + 1} onChange={(r) => onChange({ not: r })} onRemove={() => onChange(rule.not)} />
      </div>
    );
  }
  if (isGroup(rule)) {
    const kind = "all" in rule ? "all" : "any";
    const children = "all" in rule ? rule.all : rule.any;
    const set = (next: Rule[], k = kind) => onChange(k === "all" ? { all: next } : { any: next });
    return (
      <div className="flt-box">
        <div className="flt-head">
          <select aria-label="Combinaison" value={kind} onChange={(e) => set(children, e.target.value as "all" | "any")}>
            <option value="all">Toutes ces conditions (ET)</option>
            <option value="any">Au moins une (OU)</option>
          </select>
          {remove}
        </div>
        {children.map((c, i) => (
          <RuleEditor
            // biome-ignore lint/suspicious/noArrayIndexKey: règles sans identifiant propre ; la liste est affichée en entier
            key={i}
            rule={c}
            ops={ops}
            id={`${id}-${i}`}
            depth={depth + 1}
            onChange={(r) => set(children.map((x, j) => (j === i ? r : x)))}
            onRemove={() => set(children.filter((_, j) => j !== i))}
          />
        ))}
        <div className="flt-add">
          <button type="button" className="btn-s" onClick={() => set([...children, newCond()])}>
            + Condition
          </button>
          {depth < 4 && (
            <button type="button" className="btn-s" onClick={() => set([...children, { all: [newCond()] }])}>
              + Groupe
            </button>
          )}
          {depth < 4 && (
            <button type="button" className="btn-s" onClick={() => set([...children, { not: newCond() }])}>
              + Négation
            </button>
          )}
        </div>
      </div>
    );
  }
  return (
    <div className="flt-line">
      <CondEditor rule={rule} ops={ops} id={id} onChange={onChange} />
      {remove}
    </div>
  );
}

/** L'éditeur du filtre : règle obligatoire, règles notées (points) avec score minimal, et vérification par le serveur sur un élément d'exemple. */
export function FilterEditor({ value, onChange, idPrefix = "flt" }: { value: Filter; onChange: (f: Filter) => void; idPrefix?: string }) {
  const meta = useWsQuery<{ operators: Operator[] }>("filter-operators", "/poll-triggers/filter-check/");
  const ops = meta.data?.operators ?? [];
  const check = useWsMutation<{ filter: Filter; items: Record<string, unknown>[] }, Check>("POST", "/poll-triggers/filter-check/");
  const [sample, setSample] = useState({ title: "", summary: "", categories: "" });
  const hasRule = !!value.rule;
  const run = () =>
    check.mutate({
      filter: value,
      items: [
        {
          title: sample.title,
          summary: sample.summary,
          content: "",
          categories: sample.categories
            .split(",")
            .map((c) => c.trim())
            .filter(Boolean),
          published: new Date().toISOString(),
        },
      ],
    });
  const verdict = check.data?.results[0];
  return (
    <fieldset className="flt-editor">
      <legend>Filtre des éléments</legend>
      <p className="hint">Sans règle, tous les éléments nouveaux sont retenus. Les éléments écartés sont mémorisés : ils ne sont pas réévalués.</p>
      {hasRule && value.rule ? (
        <RuleEditor
          rule={value.rule}
          ops={ops}
          id={`${idPrefix}-r`}
          onChange={(r) => onChange({ ...value, rule: r })}
          onRemove={() => {
            const { rule: _drop, ...rest } = value;
            onChange(rest);
          }}
        />
      ) : (
        <button type="button" className="btn-s" onClick={() => onChange({ ...value, rule: { all: [newCond()] } })}>
          + Ajouter une règle
        </button>
      )}
      <details className="flt-scoring" open={!!value.scoring?.length}>
        <summary>Points (facultatif) : classer les éléments au lieu de seulement les écarter</summary>
        {(value.scoring ?? []).map((s, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: règles notées sans identifiant propre
          <div key={i} className="flt-score">
            <RuleEditor
              rule={s.rule}
              ops={ops}
              id={`${idPrefix}-s${i}`}
              onChange={(r) => onChange({ ...value, scoring: (value.scoring ?? []).map((x, j) => (j === i ? { ...x, rule: r } : x)) })}
            />
            <label>
              Points{" "}
              <input
                aria-label="Points"
                type="number"
                value={s.points}
                min={-100}
                max={100}
                onChange={(e) => onChange({ ...value, scoring: (value.scoring ?? []).map((x, j) => (j === i ? { ...x, points: Number(e.target.value) } : x)) })}
              />
            </label>
            <button
              type="button"
              className="btn-s"
              aria-label="Retirer cette règle notée"
              onClick={() => onChange({ ...value, scoring: (value.scoring ?? []).filter((_, j) => j !== i) })}
            >
              ✕
            </button>
          </div>
        ))}
        <button type="button" className="btn-s" onClick={() => onChange({ ...value, scoring: [...(value.scoring ?? []), { rule: newCond(), points: 1 }] })}>
          + Règle notée
        </button>
        {!!value.scoring?.length && (
          <label className="flt-min">
            Score minimal{" "}
            <input
              aria-label="Score minimal"
              type="number"
              value={value.min_score ?? 0}
              onChange={(e) => onChange({ ...value, min_score: Number(e.target.value) })}
            />
          </label>
        )}
      </details>
      <details className="flt-test">
        <summary>Tester le filtre sur un élément d'exemple</summary>
        <div className="field">
          <label htmlFor={`${idPrefix}-t`}>Titre</label>
          <input id={`${idPrefix}-t`} value={sample.title} onChange={(e) => setSample({ ...sample, title: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor={`${idPrefix}-s`}>Résumé</label>
          <input id={`${idPrefix}-s`} value={sample.summary} onChange={(e) => setSample({ ...sample, summary: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor={`${idPrefix}-c`}>Catégories (séparées par des virgules)</label>
          <input id={`${idPrefix}-c`} value={sample.categories} onChange={(e) => setSample({ ...sample, categories: e.target.value })} />
        </div>
        <button type="button" onClick={run} disabled={check.isPending}>
          Vérifier
        </button>
        {check.data && !check.data.valid && (
          <ul role="alert" className="field-error">
            {check.data.problems.map((p) => (
              <li key={`${p.path}${p.message}`}>
                <code>{p.path || "filtre"}</code> : {p.message}
              </li>
            ))}
          </ul>
        )}
        {check.data?.valid && verdict && (
          <div role="status" className={verdict.passed ? "ok-text" : "field-error"}>
            <strong>{verdict.passed ? "✔ L'élément serait retenu" : "✖ L'élément serait écarté"}</strong>
            {verdict.score ? ` (score ${verdict.score})` : ""}
            <ul>
              {verdict.why.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </div>
        )}
      </details>
    </fieldset>
  );
}
