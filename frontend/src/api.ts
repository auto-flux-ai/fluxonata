export interface ApiError {
  status: number;
  code: string;
  message: string;
  details: Record<string, unknown> | null;
}

function cookie(name: string): string {
  return document.cookie.split("; ").find((c) => c.startsWith(`${name}=`))?.split("=")[1] ?? "";
}

export async function api<T>(path: string, init: Omit<RequestInit, "headers" | "body"> & { json?: unknown; form?: FormData; headers?: Record<string, string> } = {}): Promise<T> {
  const method = init.method ?? (init.json !== undefined || init.form ? "POST" : "GET");
  const headers: Record<string, string> = { Accept: "application/json", ...init.headers };
  if (init.json !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    if (!cookie("csrftoken")) await fetch("/api/v1/auth/csrf/", { credentials: "same-origin" });
    headers["X-CSRFToken"] = cookie("csrftoken");
  }
  const res = await fetch(`/api/v1${path}`, {
    ...init,
    method,
    headers,
    credentials: "same-origin",
    body: init.form ?? (init.json !== undefined ? JSON.stringify(init.json) : undefined),
  });
  if (res.status === 204) return undefined as T;
  const body = (await res.json().catch(() => ({}))) as { error?: { code: string; message: string; details: Record<string, unknown> | null } };
  if (!res.ok) {
    const e: ApiError = {
      status: res.status,
      code: body.error?.code ?? "error",
      message: body.error?.message ?? "Erreur",
      details: body.error?.details ?? null,
    };
    throw e;
  }
  return body as T;
}

export interface Workspace {
  slug: string;
  name: string;
  role: string;
  permissions: string[];
  environments: { kind: string; name: string }[];
}
export interface Me {
  username: string;
  email?: string;
  must_change_password?: boolean;
  sso_only?: boolean;
  is_platform_admin: boolean;
  workspaces: Workspace[];
}
export interface JsonSchema {
  type?: string | string[];
  title?: string;
  description?: string;
  default?: unknown;
  examples?: unknown[];
  enum?: unknown[];
  minimum?: number;
  maximum?: number;
  minLength?: number;
  maxLength?: number;
  format?: string;
  writeOnly?: boolean;
  required?: string[];
  properties?: Record<string, JsonSchema>;
}
export interface ContractField { name: string; title: string; type: string; required: boolean; description: string; default: unknown; has_default: boolean; limits: string }
/** What an action does, takes and returns, as the server states it (and what is still missing from it). */
export interface Contract {
  summary: string; inputs: ContractField[]; inputs_note: string; outputs: ContractField[]; outputs_note: string;
  effects: { side_effects: string; idempotent: boolean; network_policy: string; needs_connections: string[] };
  complete: boolean; problems: string[];
}
export interface ActionVersion {
  version: string;
  contract?: Contract;
  input_schema: JsonSchema;
  output_schema: JsonSchema;
  license: string;
  side_effects: string;
  idempotent: boolean;
  examples: Record<string, unknown>[];
}
export interface Action {
  slug: string;
  name: string;
  description: string;
  domain: string;
  folder: string;
  tags: string[];
  owner: string | null;
  status: string;
  deprecation_reason?: string;
  contract_complete?: boolean | null;
  latest_version: ActionVersion | null;
}
export interface Execution {
  id: string;
  action: { slug: string; name: string; version: string; output_schema: JsonSchema };
  environment: string;
  requested_by: string | null;
  status: "queued" | "running" | "succeeded" | "failed";
  status_label: string;
  inputs: Record<string, unknown>;
  result: Record<string, unknown> | null;
  error: { code: string; message: string; next_step?: string } | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  attempt_count: number;
  runner_name?: string | null;
  events?: { seq: number; type: string; message: string; created_at: string }[];
  attempts?: { number: number; status: string; logs: string }[];
}
export interface Page<T> {
  results: T[];
  count?: number;
  next?: string | null;
}

export interface WorkflowSummary {
  slug: string;
  name: string;
  folder: string;
  tags?: string[];
  description: string;
  owner: string | null;
  deprecation_reason?: string;
  draft_revision: number;
  updated_at: string;
  deprecated: boolean;
  in_catalog?: boolean;
  error_workflow?: string;
  success_workflow?: string;
  mcp_exposed?: boolean;
  /** Runner imposé aux actions et scripts de ce workflow (null : choix automatique) ; `runner_force_children` : aussi à ses sous-workflows. */
  runner?: string | null;
  runner_name?: string | null;
  runner_force_children?: boolean;
  /** Concurrent (défaut) : lancements simultanés ; séquentiel : un seul à la fois, les suivants attendent (statut « queued »). */
  run_mode?: "concurrent" | "sequential";
  cache_key?: string;
  cache_ttl_seconds?: number | null;
  cache_sensitive?: boolean;
  folder_level?: "view" | "run" | "edit" | null; // level in a private folder (null: the folder is not private to this person)
  latest_version: { version: string; created_at: string; changelog: string; input_schema: JsonSchema; form?: import("./workflow/types").FormDef | null; input_form?: import("./forms/types").FormDefinition | null } | null;
}
/** Une version publiée d'un workflow (liste `/workflows/<slug>/versions/`). */
export interface WorkflowVersionInfo { version: string; created_at: string; changelog?: string; input_schema: JsonSchema }
export interface WorkflowDetail extends WorkflowSummary {
  draft_graph: import("./workflow/types").Graph;
}
export interface IntegrationParam { name: string; label: string; in: "path" | "query" | "body" | "header"; type: "string" | "text" | "integer" | "number" | "boolean" | "object" | "array"; required?: boolean; example?: unknown; default?: unknown; help?: string }
export interface IntegrationOp { id: string; name: string; description: string; method: string; path: string; params: IntegrationParam[] }
export interface Integration { slug: string; name: string; category: string; description: string; connection: { kind: string; config: Record<string, string>; setup: string; also?: { kind: string; label: string; config: Record<string, string>; setup: string }[] }; operations: IntegrationOp[] }
export interface StepRun {
  node_id: string;
  name: string;
  node_type: string;
  status: string;
  status_label: string;
  attempt: number;
  output: Record<string, unknown> | null;
  error: { code: string; message: string; next_step?: string } | null;
  resume_url?: string | null;
  available_at: string | null;
  started_at: string;
  finished_at: string | null;
  approval_id: number | null;
  /** Attente d'une approbation : jusqu'à maintenant tant qu'elle est en attente, jusqu'à la décision ensuite. */
  approval_wait?: { status: string; requested_at: string; decided_at: string | null; decided_by: string | null; seconds: number } | null;
  execution_id: string | null;
  child_run_ids: string[];
  logs?: string;
}
export interface RunEvent {
  seq: number;
  type: string;
  node_id: string;
  message: string;
  created_at: string;
}
/** Sous-workflow listé sous l'exécution qui l'a lancé : étape appelante et, pour une boucle, rang de l'itération. */
export interface ChildRun extends WorkflowRun {
  step_name: string;
  child_index: number | null;
}
export interface WorkflowRun {
  id: string;
  workflow: { slug: string; version: string; name: string };
  environment: string;
  requested_by: string | null;
  status: "queued" | "running" | "compensating" | "succeeded" | "failed" | "cancelled";
  status_label: string;
  inputs: Record<string, unknown>;
  outputs: Record<string, unknown> | null;
  error: { code: string; message: string; next_step?: string; failed_step?: string; compensation?: { step: string; status: string }[] } | null;
  created_at: string;
  finished_at: string | null;
  needs_decision: boolean;
  /** A lancé des sous-workflows (étape Workflow, boucles) : la liste les replie sous cette ligne. */
  has_children?: boolean;
  /** Lancée par une planification (et non à la main, par un webhook…). */
  scheduled?: boolean;
  cancel_requested: boolean;
  /** Runner imposé à cette exécution (réglage du workflow ou hérité du parent), figé au lancement ; null : choix automatique. */
  runner?: { name: string; inherited: boolean } | null;
  steps?: StepRun[];
  events?: RunEvent[];
  graph?: { nodes: { id: string; name: string; type: string; ui: { x: number; y: number } | null }[]; edges: { from: string; to: string; label?: string; ui?: { cx?: number; points?: { x: number; y: number }[] } }[]; notes?: { id: string; text: string; ui: { x: number; y: number } }[]; layout?: { start?: { x: number; y: number }; end?: { x: number; y: number } } | null };
  inspector?: RunInspector;
  runtime?: { image?: string; digest?: string | null };
}
/** Values shown by the variable inspector (secrets already masked by the server). */
export interface RunInspector {
  start: { inputs: Record<string, unknown>; constants: Record<string, unknown> };
  nodes: Record<string, { inputs: Record<string, unknown> | null }>;
  end: { outputs: Record<string, unknown> | null };
}
export interface Approval {
  id: number;
  title: string;
  instructions: string;
  /** Object of the request, and its body in Markdown (both written in the workflow step). */
  subject: string;
  body: string;
  status: "pending" | "approved" | "rejected";
  requested_by: string | null;
  decided_by: string | null;
  comment: string;
  created_at: string;
  decided_at: string | null;
  run_id: string;
  workflow: string;
  context: Record<string, unknown>;
  can_decide: boolean;
  /** Groupe réservé à cette demande (vide pour une demande d'avant les groupes d'approbation). */
  group_name?: string;
  /** Pourquoi la personne ne peut pas décider : hors du groupe d'approbation, ou sa propre demande. */
  blocked_by?: "group" | "self" | null;
}

/** Every page of a paginated list (the API pages by 50): screens that show a whole list must not silently truncate it. */
/** Reads every page of a list. Offset pagination is not stable while items are inserted between two pages: a page then
 *  repeats an item (and misses another). Duplicates are detected by `slug`/`id` and the whole read is started again. */
export async function apiAll<T>(path: string, cap = 2000): Promise<Page<T>> {
  for (let attempt = 0; ; attempt++) {
    const results: T[] = [];
    let offset = 0;
    let count: number | undefined;
    for (;;) {
      const sep = path.includes("?") ? "&" : "?";
      const page = await api<Page<T>>(`${path}${sep}limit=500&offset=${offset}`);
      results.push(...page.results);
      offset += page.results.length;
      count = page.count ?? results.length;
      if (!page.next || page.results.length === 0 || results.length >= cap) break;
    }
    const keys = results.map((r) => { const o = r as { slug?: string; id?: string | number }; return o.slug ?? o.id; }).filter((k) => k !== undefined);
    if (new Set(keys).size === keys.length || attempt >= 2) return { results, count, next: null };
  }
}

export interface AiSkillVersion {
  version: string;
  instructions: string;
  input_schema: JsonSchema;
  output_schema: JsonSchema;
  default_provider: string;
  changelog: string;
  digest: string;
  created_at: string;
}
export interface AiSkill {
  slug: string;
  name: string;
  description: string;
  folder: string;
  tags?: string[];
  owner: string | null;
  status: "active" | "deprecated" | "proposed";
  deprecation_reason: string;
  latest_version: AiSkillVersion | null;
  versions?: AiSkillVersion[];
}
