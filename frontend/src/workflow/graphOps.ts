import type { Action, JsonSchema } from "../api";
import type { EdgeLabel, Graph, GraphEdge, GraphNode, Issue, Junction, NodeType } from "./types";
import { NODE_LABELS } from "./types";
import { cleanRoute, type Face } from "./edgeRoute";
import staticOutputs from "./staticOutputs.json";
import { tomorrowAt8 } from "./scheduleTime";

export const emptyGraph = (): Graph => ({ inputs: { type: "object", properties: {}, required: [] }, variables: [], form: null, notes: [], nodes: [], edges: [], outputs: {} });

export function uniqueId(graph: Graph, base: string): string {
  const root = base.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^[0-9]/, "n$&").slice(0, 24) || "etape";
  const ids = new Set(graph.nodes.map((n) => n.id));
  if (!ids.has(root)) return root;
  let i = 2;
  while (ids.has(`${root}_${i}`)) i++;
  return `${root}_${i}`;
}

export function defaultNode(graph: Graph, type: NodeType, action?: Action): GraphNode {
  const base = type === "action" && action ? action.slug : type;
  const node: GraphNode = {
    id: uniqueId(graph, base),
    type,
    name: type === "action" && action ? action.name : NODE_LABELS[type],
  };
  if (type === "action" && action) {
    node.action = action.slug;
    node.inputs = {};
    const props = action.latest_version?.input_schema.properties ?? {};
    for (const [k, p] of Object.entries(props)) if (p.default !== undefined) node.inputs[k] = p.default;
  }
  if (type === "condition") node.expr = "";
  if (type === "switch") node.cases = [{ id: "cas_1", expr: "" }, { id: "cas_2", expr: "" }];
  if (type === "wait") node.seconds = 60;
  if (type === "transform") Object.assign(node, { op: "filter", items: "", where: "" });
  if (type === "model") Object.assign(node, { title: "", markdown: "# Titre du document\n\nBonjour **{{ inputs.nom }}**,\n\n- premier point\n- second point\n" });
  if (type === "file") Object.assign(node, { format: "pdf", filename: "rapport", title: "Rapport", content: "" });
  if (type === "cache") Object.assign(node, { operation: "read", key: "", on_missing: "empty" });
  if (type === "schedule") Object.assign(node, { workflow: "", when: "at", at: tomorrowAt8(), timezone: "Europe/Paris", on_past: "fail", inputs: {} });
  if (type === "agent") Object.assign(node, { goal: "", tools: [], provider: "", mode: "test", approval: "effectful", max_steps: 5 });
  if (type === "smtp") Object.assign(node, { connection: "", mode: "test", to: "", cc: "", subject: "", body: "" });
  if (type === "ask") Object.assign(node, { title: "", form: undefined });
  if (type === "http_public") Object.assign(node, { url: "", method: "GET", mode: "test", timeout_seconds: 15 });
  if (type === "feed") Object.assign(node, { url: "", mode: "test", max_items: 50, only_matching: true });
  if (type === "vault") Object.assign(node, { vault: "", mode: "test", operation: "search", prefix: "", contains: "" });
  if (type === "sftp") Object.assign(node, { connection: "", mode: "test", operation: "list", path: "/" });
  if (type === "ssh") Object.assign(node, { connection: "", jumps: [], mode: "test", session: "exec", commands: [{ run: "" }], stop_on_error: true, timeout_seconds: 60 });
  if (type === "ldap") Object.assign(node, { connection: "", mode: "test", filter: "(objectClass=person)", attributes: ["cn", "mail"], scope: "sub", max_rows: 100 });
  if (type === "sql") Object.assign(node, { connection: "", mode: "test", statement: "SELECT 1 AS n", max_rows: 100, timeout_seconds: 15 });
  if (type === "http") Object.assign(node, { method: "GET", path: "/", connection: "", mode: "test", timeout_seconds: 15 });
  if (type === "approval") node.title = "";
  if (type === "while") Object.assign(node, { workflow: "", inputs: {}, condition: "", max_iterations: 10, delay_seconds: 0 });
  if (type === "foreach") Object.assign(node, { max_iterations: 10, concurrency: 1, item_input: "item", items: "" });
  if (type === "script") Object.assign(node, { language: "python", script: "# Écrivez votre code ici. Les entrées liées sont des variables ; déclarez vos sorties dans l'onglet Sorties.\nresultat = \"ok\"\nSystem.log(\"terminé\")\n", bindings: {}, outputs: [{ name: "resultat", type: "string" }], timeout_seconds: 60 });
  if (type === "ansible")
    Object.assign(node, {
      playbook: "- name: Mon playbook\n  hosts: all\n  gather_facts: false\n  tasks:\n    - name: Qui suis-je ?\n      ansible.builtin.command: id -un\n      changed_when: false\n",
      roles: [],
      required_tags: [],
      connections: {},
      inputs: { inventory_ref: "", known_hosts: "", check: true },
      timeout_seconds: 300,
    });
  if (type === "throw") Object.assign(node, { code: "ERREUR", message: "" });
  if (type === "ai") Object.assign(node, { provider: "", prompt: "", output_schema: { type: "object", required: ["resultat"], properties: { resultat: { type: "string", title: "Résultat" } } } });
  return node;
}

export const GRID_X = 200; // horizontal flow: left to right
export const GRID_Y = 120;

/** New nodes go to the right of the selected one (or after the last node), avoiding an occupied slot. */
function placeNext(graph: Graph, afterId?: string): { x: number; y: number } {
  const after = graph.nodes.find((n) => n.id === afterId);
  const taken = new Set(graph.nodes.map((n) => `${n.ui?.x}:${n.ui?.y}`));
  let pos = after?.ui ? { x: after.ui.x + GRID_X, y: after.ui.y } : { x: Math.max(-GRID_X, ...graph.nodes.map((n) => n.ui?.x ?? 0)) + GRID_X, y: 0 };
  while (taken.has(`${pos.x}:${pos.y}`)) pos = { x: pos.x, y: pos.y + GRID_Y };
  return pos;
}

/** Gives a position to the nodes that have none (steps proposed by the AI assistant): right of their first predecessor,
 *  on a free slot. Existing nodes never move. */
export function placeNewNodes(graph: Graph): Graph {
  if (graph.nodes.length > 0 && graph.nodes.every((n) => !n.ui)) {
    // nothing is placed yet (a draft written by the AI, an import, a workflow published without layout): lay the whole diagram out
    const pos = layeredPositions(graph);
    return placeNewNodes({ ...graph, nodes: graph.nodes.map((n) => ({ ...n, ui: pos.get(n.id) ?? { x: 0, y: 0 } })) });
  }
  const placed: GraphNode[] = graph.nodes.filter((n) => n.ui);
  for (const n of graph.nodes.filter((x) => !x.ui)) {
    const pred = graph.edges.find((e) => e.to === n.id && placed.some((p) => p.id === e.from))?.from;
    placed.push({ ...n, ui: placeNext({ ...graph, nodes: placed }, pred) });
  }
  const byId = new Map(placed.map((n) => [n.id, n]));
  const nodes = graph.nodes.map((n) => byId.get(n.id) ?? n);
  // notes without a position go above the schema, side by side
  const top = Math.min(0, ...nodes.map((n) => n.ui?.y ?? 0)) - 140;
  const left = Math.min(0, ...nodes.map((n) => n.ui?.x ?? 0));
  const loose = (graph.notes ?? []).filter((n) => !n.ui);
  const notes = (graph.notes ?? []).map((n) => (n.ui ? n : { ...n, ui: { x: left + loose.indexOf(n) * 220, y: top } }));
  return { ...graph, nodes, ...(graph.notes ? { notes } : {}) };
}

/** Adds a node; when `afterId` is given it is connected from that node with the proper label.
 *  Inserted in a line: a step that has exactly ONE outgoing link (and is not a decision or a choice, where the branch must be picked)
 *  hands that link over to the new node, which takes its place between the two (A → B becomes A → new → B). */
export function addNode(graph: Graph, node: GraphNode, afterId?: string): Graph {
  const withUi = { ...node, ui: node.ui ?? placeNext(graph, afterId) };
  const next: Graph = { ...graph, nodes: [...graph.nodes, withUi] };
  if (afterId) {
    const src = graph.nodes.find((n) => n.id === afterId);
    if (!src) return next;
    const out = graph.edges.filter((e) => e.from === afterId);
    const onlyOne = out.length === 1 && src.type !== "condition" && src.type !== "switch" ? out[0] : undefined;
    if (onlyOne && onlyOne.to !== withUi.id) {
      const rest = { ...next, edges: next.edges.filter((e) => e !== onlyOne) };
      const linked = connect(rest, afterId, withUi.id, defaultLabel(rest, src));
      return connect(linked, withUi.id, onlyOne.to, defaultLabel(linked, withUi));
    }
    return connect(next, afterId, withUi.id, defaultLabel(next, src));
  }
  return next;
}

export function defaultLabel(graph: Graph, src: GraphNode): EdgeLabel {
  const used = graph.edges.filter((e) => e.from === src.id).map((e) => e.label);
  if (src.type === "switch") return [...(src.cases ?? []).map((c) => c.id), "default"].find((l) => !used.includes(l)) ?? "default";
  if (src.type !== "condition") return "next";
  return used.includes("true") ? "false" : "true";
}

/** Les identifiants des points « Début » et « Fin » affichés sur le canevas (ils ne sont pas des étapes). */
export const START_ID = "__start__";
export const END_ID = "__end__";

/** Relie « Début » à une étape : possible seulement si l'étape n'a aucun lien d'entrée (c'est ce qui en fait une étape de départ). */
export function canLinkStart(graph: Graph, id: string): boolean {
  return graph.nodes.some((n) => n.id === id) && !graph.edges.some((e) => e.to === id);
}
export function linkStart(graph: Graph, id: string): Graph {
  return canLinkStart(graph, id) ? setDetached(graph, "start", id, false) : graph;
}
/** Relie une étape à « Fin » : possible seulement si l'étape n'a aucun lien de sortie. */
export function canLinkEnd(graph: Graph, id: string): boolean {
  return graph.nodes.some((n) => n.id === id) && !graph.edges.some((e) => e.from === id);
}
export function linkEnd(graph: Graph, id: string): Graph {
  return canLinkEnd(graph, id) ? setDetached(graph, "end", id, false) : graph;
}

/** Marque (ou démarque) une étape comme volontairement sans lien d'entrée (`start`) ou de sortie (`end`). */
function setDetached(graph: Graph, side: "start" | "end", id: string, on: boolean): Graph {
  const cur = graph.detached?.[side] ?? [];
  if (cur.includes(id) === on) return graph;
  const list = on ? [...cur, id] : cur.filter((i) => i !== id);
  const { detached: _d, ...rest } = graph;
  void _d;
  const merged = { ...graph.detached, [side]: list };
  if (!list.length) delete merged[side];
  return Object.keys(merged).length ? { ...rest, detached: merged } : rest;
}

export function connect(graph: Graph, from: string, to: string, label: EdgeLabel = "next"): Graph {
  if (from === to) return graph;
  if (graph.edges.some((e) => e.from === from && e.to === to)) return graph;
  const edge: GraphEdge = label === "next" ? { from, to } : { from, to, label };
  return setDetached(setDetached({ ...graph, edges: [...graph.edges, edge] }, "start", to, false), "end", from, false);
}

/** Supprime un lien. Une étape qui perd ainsi sa dernière entrée (ou sortie) reste sans lien : elle n'est pas rattachée d'office à « Début » (ou « Fin »). */
export function disconnect(graph: Graph, from: string, to: string): Graph {
  if (from === START_ID) return setDetached(graph, "start", to, true); // le lien « Début → étape »
  if (to === END_ID) return setDetached(graph, "end", from, true); // le lien « étape → Fin »
  const edges = graph.edges.filter((e) => !(e.from === from && e.to === to));
  if (edges.length === graph.edges.length) return graph;
  let next: Graph = { ...graph, edges };
  if (!edges.some((e) => e.to === to)) next = setDetached(next, "start", to, true);
  if (!edges.some((e) => e.from === from)) next = setDetached(next, "end", from, true);
  return next;
}

export function relabel(graph: Graph, from: string, to: string, label: EdgeLabel): Graph {
  return {
    ...graph,
    edges: graph.edges.map((e) => (e.from === from && e.to === to ? { from, to, ...(label === "next" ? {} : { label }), ...(e.ui ? { ui: e.ui } : {}) } : e)),
  };
}

/** Règle le tracé orthogonal d'un lien (ses coordonnées : voir `edgeRoute.ts`), ou le remet en automatique (null, ou rien de valide). Les anciens
 *  réglages (`cx`, tracé libre) disparaissent ; les faces choisies pour le lien sont gardées. */
export function setEdgeRoute(graph: Graph, from: string, to: string, route: number[] | null): Graph {
  const kept = route ? cleanRoute(route) : undefined;
  return {
    ...graph,
    edges: graph.edges.map((e) => {
      if (e.from !== from || e.to !== to) return e;
      const { ui, ...rest } = e;
      const next = { ...(kept ? { route: kept } : {}), ...(ui?.sf && ui.tf ? { sf: ui.sf, tf: ui.tf } : {}) };
      return Object.keys(next).length ? { ...rest, ui: next } : rest;
    }),
  };
}

/** Fixe la face de départ et d'arrivée d'un lien (haut, droite, bas, gauche), ou les remet en choix automatique (null). Le tracé réglé à la main
 *  est abandonné : il ne correspond plus aux nouvelles faces. */
export function setEdgePorts(graph: Graph, from: string, to: string, sf: Face | null, tf: Face | null): Graph {
  return {
    ...graph,
    edges: graph.edges.map((e) => {
      if (e.from !== from || e.to !== to) return e;
      const { ui: _ui, ...rest } = e;
      void _ui;
      return sf && tf ? { ...rest, ui: { sf, tf } } : rest;
    }),
  };
}

/** Les points de jonction d'un schéma : posés à la main (déplacés), ils vivent dans `junctions` ; `x` et `y` sont leur centre. */
export const isJunctionId = (id: string): boolean => id.startsWith("junction_") || id.startsWith("__auto:");

export function nextJunctionId(graph: Graph): string {
  const used = new Set((graph.junctions ?? []).map((j) => j.id));
  let i = 1;
  while (used.has(`junction_${i}`)) i++;
  return `junction_${i}`;
}

/** Pose un point de jonction (le premier déplacement d'un point automatique) ; un seul par point de connexion : un autre pour le même est remplacé. */
export function addJunction(graph: Graph, spec: Omit<Junction, "id">): Graph {
  const others = (graph.junctions ?? []).filter((j) => !(j.node === spec.node && j.role === spec.role && j.face === spec.face));
  return { ...graph, junctions: [...others, { ...spec, id: nextJunctionId({ ...graph, junctions: others }), x: Math.round(spec.x), y: Math.round(spec.y) }] };
}

export function moveJunction(graph: Graph, id: string, x: number, y: number): Graph {
  return { ...graph, junctions: (graph.junctions ?? []).map((j) => (j.id === id ? { ...j, x: Math.round(x), y: Math.round(y) } : j)) };
}

/** Inverse un point de jonction (double-clic) : l'entrée verte passe de gauche à droite et les sorties rouges de droite à gauche, et inversement. */
export function flipJunction(graph: Graph, id: string): Graph {
  return {
    ...graph,
    junctions: (graph.junctions ?? []).map((j) => {
      if (j.id !== id) return j;
      const { flip, ...rest } = j;
      return flip ? rest : { ...rest, flip: true };
    }),
  };
}

/** Retire des points de jonction : leurs liens reprennent le tracé automatique. */
export function removeJunctions(graph: Graph, ids: string[]): Graph {
  const drop = new Set(ids);
  const kept = (graph.junctions ?? []).filter((j) => !drop.has(j.id));
  const { junctions: _j, ...rest } = graph;
  void _j;
  return kept.length ? { ...rest, junctions: kept } : rest;
}

/** Remembers where the person put the virtual « Début » or « Fin » node. */
export function moveEndpoint(graph: Graph, which: "start" | "end", x: number, y: number): Graph {
  return { ...graph, layout: { ...graph.layout, [which]: { x: Math.round(x), y: Math.round(y) } } };
}

/** Removes a node and its links. A node with exactly ONE outgoing link is a passage: each step that led to it is linked to its successor,
 *  keeping the label of the link it had (A → X → B becomes A → B, a decision branch stays the same branch). With several outgoing links
 *  nothing can be guessed: the links are simply dropped. */
export function removeNode(graph: Graph, id: string): Graph {
  const incoming = graph.edges.filter((e) => e.to === id && e.from !== id);
  const outgoing = graph.edges.filter((e) => e.from === id && e.to !== id);
  let next: Graph = { ...graph, nodes: graph.nodes.filter((n) => n.id !== id), edges: graph.edges.filter((e) => e.from !== id && e.to !== id) };
  next = setDetached(setDetached(next, "start", id, false), "end", id, false);
  if (graph.junctions?.some((j) => j.node === id)) next = removeJunctions(next, graph.junctions.filter((j) => j.node === id).map((j) => j.id));
  const target = outgoing.length === 1 ? outgoing[0] : undefined;
  if (target) for (const e of incoming) next = connect(next, e.from, target.to, e.label ?? "next");
  return next;
}

export function duplicateNode(graph: Graph, id: string): { graph: Graph; newId: string } | null {
  const src = graph.nodes.find((n) => n.id === id);
  if (!src) return null;
  const newId = uniqueId(graph, src.id.replace(/_\d+$/, ""));
  const copy: GraphNode = { ...structuredClone(src), id: newId, name: `${src.name} (copie)`, ui: { x: (src.ui?.x ?? 0) + 60, y: (src.ui?.y ?? 0) + 60 } };
  return { graph: { ...graph, nodes: [...graph.nodes, copy] }, newId };
}

/** Applies a patch to one step. A key patched to `undefined` is REMOVED (not kept as an invisible `undefined`), so the local graph is exactly what is serialized and saved. */
export function updateNode(graph: Graph, id: string, patch: Partial<GraphNode>): Graph {
  const apply = (n: GraphNode): GraphNode => {
    const merged: Record<string, unknown> = { ...n, ...patch };
    for (const k of Object.keys(patch)) if (merged[k] === undefined) delete merged[k];
    return merged as unknown as GraphNode;
  };
  return { ...graph, nodes: graph.nodes.map((n) => (n.id === id ? apply(n) : n)) };
}

export function moveNode(graph: Graph, id: string, x: number, y: number): Graph {
  return updateNode(graph, id, { ui: { x, y } });
}

/** Topological order, or null when the graph has a cycle. */
export function topoOrder(graph: Graph): string[] | null {
  const indeg = new Map(graph.nodes.map((n) => [n.id, 0]));
  for (const e of graph.edges) indeg.set(e.to, (indeg.get(e.to) ?? 0) + 1);
  const queue = graph.nodes.filter((n) => (indeg.get(n.id) ?? 0) === 0).map((n) => n.id);
  const order: string[] = [];
  while (queue.length) {
    const cur = queue.shift() as string;
    order.push(cur);
    for (const e of graph.edges) {
      if (e.from !== cur) continue;
      const d = (indeg.get(e.to) ?? 0) - 1;
      indeg.set(e.to, d);
      if (d === 0) queue.push(e.to);
    }
  }
  return order.length === graph.nodes.length ? order : null;
}

export function wouldCreateCycle(graph: Graph, from: string, to: string): boolean {
  return topoOrder({ ...graph, edges: [...graph.edges, { from, to }] }) === null;
}

export function ancestors(graph: Graph, id: string): Set<string> {
  const result = new Set<string>();
  const stack = [id];
  while (stack.length) {
    const cur = stack.pop() as string;
    for (const e of graph.edges) if (e.to === cur && !result.has(e.from)) { result.add(e.from); stack.push(e.from); }
  }
  return result;
}

/** Layers per band: a longer chain is folded onto the next band (below) so the diagram keeps a readable shape instead of a very long strip. */
export const BAND_LAYERS = 14;

/** Layered layout, no external dependency: layers by longest path from the entries, order inside a layer by barycentre sweeps (fewer
 *  crossings), each node centred on its predecessors (then on its successors), long chains folded onto bands stacked vertically. */
export function layeredPositions(graph: Graph, bandLayers = BAND_LAYERS): Map<string, { x: number; y: number }> {
  const order = topoOrder(graph) ?? graph.nodes.map((n) => n.id);
  const ids = new Set(graph.nodes.map((n) => n.id));
  const preds = new Map<string, string[]>(), succs = new Map<string, string[]>();
  for (const id of ids) { preds.set(id, []); succs.set(id, []); }
  for (const e of graph.edges) if (ids.has(e.from) && ids.has(e.to) && e.from !== e.to) { preds.get(e.to)?.push(e.from); succs.get(e.from)?.push(e.to); }
  const level = new Map<string, number>();
  for (const id of order) level.set(id, Math.max(-1, ...(preds.get(id) ?? []).map((p) => level.get(p) ?? 0)) + 1);
  const depth = Math.max(0, ...level.values()) + 1;
  const layers: string[][] = Array.from({ length: depth }, () => []);
  for (const n of graph.nodes) layers[level.get(n.id) ?? 0]?.push(n.id);

  // 1. order inside each layer: barycentre of the neighbours' rank, a few sweeps down then up
  const rank = new Map<string, number>();
  const rerank = (l: string[]) => { l.forEach((id, i) => { rank.set(id, i); }); };
  layers.forEach(rerank);
  const mean = (xs: number[], fallback: number) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : fallback);
  const sweep = (idxs: number[], nb: Map<string, string[]>) => {
    for (const li of idxs) {
      const l = layers[li] ?? [];
      const key = new Map(l.map((id) => [id, mean((nb.get(id) ?? []).map((m) => rank.get(m) ?? 0), rank.get(id) ?? 0)]));
      l.sort((a, b) => (key.get(a) ?? 0) - (key.get(b) ?? 0) || (rank.get(a) ?? 0) - (rank.get(b) ?? 0));
      rerank(l);
    }
  };
  const down = layers.map((_, i) => i), up = [...down].reverse();
  for (let i = 0; i < 4; i++) { sweep(down.slice(1), preds); sweep(up.slice(1), succs); }

  // 2. vertical position: centred on the predecessors (the first layer of a band starts afresh), neighbours never closer than GRID_Y
  const y = new Map<string, number>();
  const place = (l: string[], want: (id: string, i: number) => number) => {
    const ws = l.map(want);
    const ys: number[] = [];
    ws.forEach((w, i) => { ys.push(i === 0 ? w : Math.max(w, (ys[i - 1] ?? 0) + GRID_Y)); });
    const shift = mean(ws.map((w, i) => w - (ys[i] ?? w)), 0); // pushed apart: recentre the layer on what its nodes wanted
    l.forEach((id, i) => { y.set(id, (ys[i] ?? 0) + shift); });
  };
  layers.forEach((l, li) => { place(l, (id, i) => (li % bandLayers === 0 ? i * GRID_Y : mean((preds.get(id) ?? []).filter((p) => y.has(p)).map((p) => y.get(p) ?? 0), i * GRID_Y))); });
  for (let li = depth - 2; li >= 0; li--) {
    if (li % bandLayers === bandLayers - 1) continue; // the next layer is on another band
    const l = layers[li] ?? [];
    place(l, (id, i) => { const ss = (succs.get(id) ?? []).filter((m) => (level.get(m) ?? 0) === li + 1); return ss.length ? mean(ss.map((m) => y.get(m) ?? 0), i * GRID_Y) : (y.get(id) ?? i * GRID_Y); });
  }

  // 3. bands: x by layer inside the band, bands stacked below one another
  const out = new Map<string, { x: number; y: number }>();
  let top = 0;
  for (let b = 0; b * bandLayers < depth; b++) {
    const members = layers.slice(b * bandLayers, (b + 1) * bandLayers).flat();
    const lo = Math.min(...members.map((id) => y.get(id) ?? 0)), hi = Math.max(...members.map((id) => y.get(id) ?? 0));
    for (const id of members) out.set(id, { x: ((level.get(id) ?? 0) % bandLayers) * GRID_X, y: Math.round(top + (y.get(id) ?? 0) - lo) });
    top += hi - lo + GRID_Y * 1.5;
  }
  return out;
}

/** « Organiser automatiquement »: a fresh layout (forgets the hand-placed endpoints and bent lines). */
export function autoLayout(graph: Graph): Graph {
  const pos = layeredPositions(graph);
  const { layout: _layout, junctions: _junctions, ...rest } = graph;
  void _layout;
  void _junctions; // les points de jonction posés à la main reviennent à leur place automatique
  return {
    ...rest,
    edges: graph.edges.map(({ ui: _ui, ...e }) => { void _ui; return e; }),
    nodes: graph.nodes.map((n) => ({ ...n, ui: pos.get(n.id) ?? { x: 0, y: 0 } })),
  };
}

export type OutputField = { path: string; label: string; type?: string | string[] };

/** What each guaranteed output is called in the editor. The list of fields itself comes from the validator (`staticOutputs.json`, generated from `STATIC_OUTPUTS`). */
const OUTPUT_LABELS: Record<string, Record<string, string>> = {
  condition: { result: "résultat" },
  switch: { result: "cas retenu" },
  approval: { approved: "approuvé", decided_by: "décidé par", comment: "commentaire" },
  foreach: { results: "résultats", count: "nombre d'éléments" },
  race: { winner: "branche gagnante (identifiant)", winner_name: "branche gagnante (nom)", value: "valeur de la branche gagnante" },
  wait_resume: { resumed: "reprise effectuée", payload: "données reçues à la reprise" },
  schedule: { id: "identifiant du lancement programmé", workflow: "workflow programmé", version: "version", run_at: "date de lancement (UTC)", run_at_local: "date de lancement (fuseau du nœud)", immediate: "lancé tout de suite (date déjà passée)" },
  model: { title: "titre", markdown: "texte Markdown rempli", html: "HTML du modèle", text: "texte brut", images: "images utilisées (identifiants)" },
  file: { file: "fichier (référence)", name: "nom du fichier", size: "taille (octets)" },
  cache: { found: "valeur trouvée", value: "valeur", version: "version", age_seconds: "âge (secondes)", key: "clé", rebuilt: "reconstruit par le workflow producteur", written: "écrit", size_bytes: "taille (octets)", expires_at: "expire le", deleted: "supprimé" },
  smtp: { sent: "envoyé", simulated: "simulé (mode test)", recipients: "nombre de destinataires", message_id: "identifiant du message" },
  feed: { title: "titre du flux", format: "format (rss, atom)", link: "lien du flux", items: "éléments (titre, lien, résumé, date, catégories, retenu, raisons)", count: "nombre rendu", read: "nombre lu", filtered: "nombre écarté", simulated: "simulé (mode test)" },
  vault: { vault: "coffre", mount: "point de montage", path: "chemin", version: "version", keys: "clés", items: "description de chaque clé (type, taille, certificat)", refs: "références à placer dans une requête HTTP", entries: "entrées trouvées", count: "nombre", truncated: "tronqué", simulated: "simulé (mode test)" },
  sftp: { operation: "opération", path: "chemin", content: "contenu", file: "fichier", entries: "fichiers", count: "nombre", simulated: "simulé (mode test)" },
  ldap: { rows: "entrées", count: "nombre", truncated: "tronqué", simulated: "simulé (mode test)" },
  sql: { rows: "lignes", count: "nombre de lignes", columns: "colonnes", truncated: "tronqué", simulated: "simulé (mode test)" },
  ask: { answers: "réponses (un champ par clé du formulaire)", answered_by: "personne qui a répondu", answered_at: "date de la réponse", turn: "numéro de la question" },
  http_public: { status: "code HTTP", ok: "succès (2xx)", body: "réponse", headers: "en-têtes", file: "fichier", simulated: "simulé (mode test)" },
  http: { status: "code HTTP", ok: "succès (2xx)", body: "réponse", headers: "en-têtes", file: "fichier", simulated: "simulé (mode test)" },
  while: { iterations: "répétitions", results: "résultats", last: "dernier résultat", stopped: "raison de l'arrêt" },
  agent: { answer: "réponse", iterations: "tours", steps: "étapes de l'agent", stopped: "raison de l'arrêt", simulated: "simulé (mode test)" },
  ssh: {
    status: "statut", results: "résultats (par commande ou étape)", failed_step: "étape en échec", error_type: "type d'erreur", uncertain: "résultat incertain",
    connected: "connexion établie", simulated: "simulé (mode test)", duration_ms: "durée (ms)", hops: "serveurs traversés", error: "erreur (type, message)",
    truncated: "sortie tronquée", failed_count: "éléments en échec", session: "type de session",
  },
};
const STATIC_OUTPUTS = staticOutputs as Record<string, Record<string, string | null>>;
/** Ce que lit l'étape suivante d'un « Playbook Ansible » (les mêmes champs que le serveur, `catalog/ansible_inline.py`). */
const ANSIBLE_OUTPUTS: Record<string, string> = { ok: "boolean", check: "boolean", hosts: "integer", stats: "object", totals: "object", tasks: "array", data: "object" };
const ANSIBLE_OUTPUT_LABELS: Record<string, string> = { ok: "réussi", check: "mode vérification", hosts: "machines", stats: "bilan par machine", totals: "totaux", tasks: "tâches", data: "données publiées" };
/** The useful fields first: the order of `OUTPUT_LABELS` (what people reach for), then any other field the validator knows, alphabetically. */
const fieldsFor = (n: GraphNode, kind: string): OutputField[] => {
  const rank = Object.keys(OUTPUT_LABELS[kind] ?? {});
  const at = (k: string) => (rank.includes(k) ? rank.indexOf(k) : rank.length);
  return Object.entries(STATIC_OUTPUTS[kind] ?? {})
    .sort(([a], [b]) => at(a) - at(b) || a.localeCompare(b))
    .map(([k, t]) => ({ path: `steps.${n.id}.output.${k}`, label: `${n.name} → ${OUTPUT_LABELS[kind]?.[k] ?? k}`, ...(t ? { type: t } : {}) }));
};

function fieldsOfNode(n: GraphNode, actions: Action[]): OutputField[] {
  if (n.type === "action") {
    const act = actions.find((a) => a.slug === n.action);
    const props: Record<string, JsonSchema> = act?.latest_version?.output_schema.properties ?? {};
    return Object.entries(props).map(([k, p]) => ({ path: `steps.${n.id}.output.${k}`, label: `${n.name} → ${p.title ?? k}`, type: p.type }));
  }
  if (n.type === "transform") return n.op === "set" ? Object.keys(n.fields ?? {}).map((k) => ({ path: `steps.${n.id}.output.${k}`, label: `${n.name} → ${k}` })) : [
    { path: `steps.${n.id}.output.items`, label: `${n.name} → éléments`, type: "array" },
    { path: `steps.${n.id}.output.count`, label: `${n.name} → nombre`, type: "integer" },
  ];
  if (n.type === "wait") return n.resume === "webhook" || n.resume === "form" ? fieldsFor(n, "wait_resume") : [];
  if (n.type === "ansible") return Object.entries(ANSIBLE_OUTPUTS).map(([k, t]) => ({ path: `steps.${n.id}.output.${k}`, label: `${n.name} → ${ANSIBLE_OUTPUT_LABELS[k] ?? k}`, type: t }));
  if (n.type === "script") return (n.outputs ?? []).map((o) => ({ path: `steps.${n.id}.output.${o.name}`, label: `${n.name} → ${o.name}`, type: o.type }));
  if (n.type === "ai") return Object.entries(n.output_schema?.properties ?? {}).map(([k, p]) => ({ path: `steps.${n.id}.output.${k}`, label: `${n.name} → ${p.title ?? k}`, type: p.type }));
  return fieldsFor(n, n.type);
}

/** The output variables of one step, as `steps.<id>.output.<field>` paths (what the next steps and the workflow outputs can read). */
export function nodeOutputFields(n: GraphNode, actions: Action[]): OutputField[] {
  return fieldsOfNode(n, actions);
}

function baseFields(graph: Graph): OutputField[] {
  const inputs = Object.entries(graph.inputs.properties ?? {}).map(([k, p]) => ({ path: `inputs.${k}`, label: `Entrée « ${p.title ?? k} »`, type: p.type }));
  const vars = (graph.variables ?? []).map((v) => ({ path: `vars.${v.name}`, label: `Variable « ${v.name} »`, type: v.type as string }));
  const all: OutputField[] = inputs.length ? [{ path: "inputs", label: "Toutes les entrées du workflow", type: "object" }] : [];
  return [...all, ...inputs, ...vars];
}

/** Variables a node may reference: workflow inputs/variables + outputs of the steps upstream of it. */
export function availableVariables(graph: Graph, nodeId: string, actions: Action[]): OutputField[] {
  const up = ancestors(graph, nodeId);
  return [...baseFields(graph), ...graph.nodes.filter((n) => up.has(n.id)).flatMap((n) => fieldsOfNode(n, actions))];
}

/** Every value available at the end of the workflow (used for the workflow outputs). */
export function allVariables(graph: Graph, actions: Action[]): OutputField[] {
  return [...baseFields(graph), ...graph.nodes.flatMap((n) => fieldsOfNode(n, actions))];
}

export function typeCompatible(source?: string | string[], target?: string | string[]): boolean {
  if (!source || !target) return true;
  const s = new Set(Array.isArray(source) ? source : [source]);
  const t = new Set(Array.isArray(target) ? target : [target]);
  if (s.has("integer")) s.add("number");
  return [...s].some((x) => t.has(x));
}

const isEmpty = (v: unknown) => v === undefined || v === null || v === "";

/** Instant client-side checks (the server remains authoritative). */
export function clientValidate(graph: Graph, actions: Action[]): Issue[] {
  const issues: Issue[] = [];
  if (graph.nodes.length === 0) return issues;
  if (topoOrder(graph) === null)
    issues.push({ node: null, level: "error", code: "cycle", message: "Le workflow contient un cycle. Utilisez une étape « Pour chaque » pour répéter." });
  for (const n of graph.nodes) {
    if (!n.name.trim()) issues.push({ node: n.id, level: "warning", code: "missing_name", message: "Donnez un nom à cette étape." });
    const incoming = graph.edges.filter((e) => e.to === n.id).length;
    if (incoming > 1 && n.type !== "join" && n.type !== "race")
      issues.push({ node: n.id, level: "error", code: "implicit_join", message: "Plusieurs flux arrivent ici : ajoutez une étape « Jonction »." });
    if (n.type === "action") {
      const act = actions.find((a) => a.slug === n.action);
      if (!act) { issues.push({ node: n.id, level: "error", code: "unknown_action", message: "Action introuvable dans le catalogue." }); continue; }
      const schema = act.latest_version?.input_schema;
      for (const key of schema?.required ?? [])
        if (isEmpty(n.inputs?.[key]))
          issues.push({ node: n.id, level: "error", code: "missing_param", message: `Paramètre obligatoire manquant : ${schema?.properties?.[key]?.title ?? key}.` });
    }
    if (n.type === "ansible") {
      if (n.ai_review) issues.push({ node: n.id, level: "error", code: "ai_review_required", message: "Playbook écrit par un assistant : relisez le playbook, ses rôles et sa cible, puis confirmez « J'ai relu ce playbook » dans l'onglet Playbook." });
      if (!(n.playbook ?? "").trim()) issues.push({ node: n.id, level: "error", code: "empty_playbook", message: "Le playbook est vide." });
      if ((n.required_tags ?? []).length === 0) issues.push({ node: n.id, level: "error", code: "missing_runner_tags", message: "Indiquez au moins une étiquette de runner : seuls les runners qui la portent jouent le playbook." });
      if (!n.connections?.ssh) issues.push({ node: n.id, level: "warning", code: "missing_connection", message: "Choisissez la connexion SSH (clé ou mot de passe) : sans elle, aucune machine distante n'est atteignable." });
      if (isEmpty(n.inputs?.inventory_ref) && isEmpty(n.inputs?.inventory)) issues.push({ node: n.id, level: "error", code: "bad_inventory", message: "Choisissez l'inventaire des machines." });
      if (isEmpty(n.inputs?.known_hosts)) issues.push({ node: n.id, level: "error", code: "missing_param", message: "Renseignez les clés d'hôtes (known_hosts) : la connexion SSH refuse toute machine inconnue." });
    }
    if (n.type === "script" && !(n.script ?? "").trim()) issues.push({ node: n.id, level: "error", code: "empty_script", message: "Le script est vide." });
    if (n.type === "script" && n.ai_review) issues.push({ node: n.id, level: "error", code: "ai_review_required", message: "Script écrit par l'IA : relisez le code, testez-le, puis confirmez « J'ai relu ce code » dans l'éditeur de script." });
    if (n.type === "throw" && !(n.message ?? "").trim()) issues.push({ node: n.id, level: "warning", code: "missing_message", message: "Indiquez le message de l'exception." });
    if (n.type === "switch") {
      const cases = n.cases ?? [];
      if (cases.length === 0) issues.push({ node: n.id, level: "error", code: "missing_cases", message: "Un choix multiple a besoin d'au moins un cas." });
      for (const c of cases) if (!c.expr.trim()) issues.push({ node: n.id, level: "error", code: "missing_expr", message: `Le cas « ${c.id} » n'a pas de condition.` });
      if (new Set(cases.map((c) => c.id)).size !== cases.length) issues.push({ node: n.id, level: "error", code: "bad_case", message: "Deux cas ont le même identifiant." });
    }
    if (n.type === "condition" && !(n.expr ?? "").trim()) issues.push({ node: n.id, level: "error", code: "missing_expr", message: "La condition est vide." });
    if (n.type === "ai" && n.skill !== undefined) {
      // library skill: the task is the skill's; its inputs and the provider (node or skill default) are checked by the server
      if (!n.skill.trim()) issues.push({ node: n.id, level: "error", code: "missing_skill", message: "Choisissez un skill de la bibliothèque (ou passez en tâche libre)." });
    } else if (n.type === "ai") {
      if (!(n.prompt ?? "").trim()) issues.push({ node: n.id, level: "error", code: "missing_prompt", message: "Décrivez la tâche confiée à l'IA." });
      if (!(n.provider ?? "").trim()) issues.push({ node: n.id, level: "error", code: "unknown_provider", message: "Choisissez un fournisseur d'IA." });
    }
    if (n.type === "agent" && (!(n.goal ?? "").trim() || (n.tools ?? []).length === 0)) issues.push({ node: n.id, level: "error", code: "bad_agent", message: "Décrivez l'objectif de l'agent et choisissez au moins un outil." });
    if (n.type === "smtp" && !n.connection) issues.push({ node: n.id, level: "error", code: "missing_connection", message: "Choisissez la connexion (type « Serveur SMTP »)." });
    if (n.type === "smtp" && (!(n.to ?? "").trim() || !(n.subject ?? "").trim() || !(String(n.body ?? "").trim() || (n.body_model ?? "").trim()))) issues.push({ node: n.id, level: "error", code: "bad_smtp", message: "Indiquez le destinataire, l'objet et le corps du message (ou un modèle de document)." });
    if (n.type === "ask" && !n.form) issues.push({ node: n.id, level: "error", code: "missing_form", message: "Choisissez le formulaire à afficher." });
    if (n.type === "http_public" && !n.url) issues.push({ node: n.id, level: "error", code: "missing_url", message: "Indiquez l'adresse du service." });
    if (n.type === "feed" && !n.url) issues.push({ node: n.id, level: "error", code: "missing_url", message: "Indiquez l'adresse du flux." });
    if (n.type === "vault" && !n.vault) issues.push({ node: n.id, level: "error", code: "missing_vault", message: "Choisissez le coffre." });
    if (n.type === "vault" && n.operation === "read" && !n.path) issues.push({ node: n.id, level: "error", code: "bad_vault", message: "Indiquez le chemin de l'entrée à lire." });
    if (n.type === "sftp" && !n.connection) issues.push({ node: n.id, level: "error", code: "missing_connection", message: "Choisissez la connexion (type « Serveur SFTP »)." });
    if (n.type === "ssh" && !n.connection) issues.push({ node: n.id, level: "error", code: "missing_connection", message: "Choisissez la connexion cible (type « Serveur SSH »)." });
    if (n.type === "ssh" && (n.session ?? "exec") === "exec" && typeof n.commands !== "string" && !(Array.isArray(n.commands) ? n.commands : []).some((c) => (typeof c === "string" ? c : (c?.run ?? "")).trim())) issues.push({ node: n.id, level: "error", code: "bad_ssh", message: "Indiquez au moins une commande." });
    if (n.type === "ssh" && n.session === "shell" && !(n.steps ?? []).length) issues.push({ node: n.id, level: "error", code: "bad_ssh", message: "Indiquez au moins une étape de session." });
    if (n.type === "ssh" && (n.jumps ?? []).some((j) => !(typeof j === "string" ? j : j?.connection))) issues.push({ node: n.id, level: "error", code: "bad_ssh", message: "Choisissez une connexion pour chaque rebond (ou retirez-le)." });
    if (n.type === "ldap" && !n.connection) issues.push({ node: n.id, level: "error", code: "missing_connection", message: "Choisissez la connexion (type « Annuaire LDAP »)." });
    if (n.type === "sql" && !n.connection) issues.push({ node: n.id, level: "error", code: "missing_connection", message: "Choisissez la connexion (type « Base PostgreSQL »)." });
    if (n.type === "http" && !n.connection) issues.push({ node: n.id, level: "error", code: "missing_connection", message: "Choisissez la connexion (type « Service HTTP ») utilisée par la requête." });
    if (n.type === "approval" && !(n.title ?? "").trim()) issues.push({ node: n.id, level: "error", code: "missing_title", message: "Indiquez ce qui doit être approuvé." });
    if (n.type === "foreach" && !(n.max_iterations && n.max_iterations >= 1 && n.max_iterations <= 100))
      issues.push({ node: n.id, level: "error", code: "unbounded_loop", message: "Une boucle doit borner ses itérations (1 à 100)." });
  }
  return issues;
}

export function mergeIssues(client: Issue[], server: Issue[]): Issue[] {
  const seen = new Set<string>();
  return [...client, ...server].filter((i) => {
    const key = `${i.node}|${i.code}|${i.message}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** One-line summary shown on the node (business wording, not JSON). */
export function summarize(n: GraphNode, actions: Action[]): string {
  switch (n.type) {
    case "action": {
      const act = actions.find((a) => a.slug === n.action);
      const filled = Object.values(n.inputs ?? {}).filter((v) => !isEmpty(v)).length;
      return `${act?.name ?? n.action ?? "Action ?"} · ${filled} paramètre(s) renseigné(s)`;
    }
    case "condition": return n.expr ? `Si ${n.expr}` : "Condition à définir";
    case "switch": return `${(n.cases ?? []).length} cas + sinon`;
    case "script": return `${n.language === "javascript" ? "JavaScript" : "Python"} · ${(n.script ?? "").split("\n").find((l) => l.trim() && !l.trim().startsWith("#")) ?? "script vide"}`.slice(0, 70);
    case "ansible": return `Playbook · ${(n.roles ?? []).length} rôle(s) · ${n.inputs?.check === true ? "[vérification] " : ""}${(n.playbook ?? "").split("\n").find((l) => l.trim().startsWith("- name:"))?.replace(/^\s*- name:\s*/, "") ?? "playbook vide"}`.slice(0, 70);
    case "throw": return n.message ? `Lève : ${n.message}` : "Exception à définir";
    case "agent": return `${n.mode === "reel" ? "" : "[test] "}Agent · ${(n.tools ?? []).length} outil(s)`;
    case "smtp": return `${n.mode === "reel" ? "" : "[test] "}E-mail à ${n.to || "?"} : ${n.subject || "objet à saisir"}`.slice(0, 70);
    case "ask": return `Question : ${n.title ?? ""}`.slice(0, 70);
    case "http_public": return `${n.mode === "reel" ? "" : "[test] "}${n.method ?? "GET"} ${n.url ?? ""}`.slice(0, 70);
    case "feed": return `${n.mode === "reel" ? "" : "[test] "}Flux ${n.url ?? ""}`.slice(0, 70);
    case "vault": return `${n.mode === "reel" ? "" : "[test] "}Coffre ${n.vault ?? ""} ${n.operation === "read" ? n.path ?? "" : n.contains ?? n.prefix ?? ""}`.slice(0, 70);
    case "sftp": return `${n.mode === "reel" ? "" : "[test] "}SFTP ${n.operation ?? "list"} ${n.path ?? ""}`.slice(0, 70);
    case "ssh": return `${n.mode === "reel" ? "" : "[test] "}SSH ${(n.jumps ?? []).length ? `via ${(n.jumps ?? []).length} rebond(s) ` : ""}${n.session === "shell" ? `session · ${(n.steps ?? []).length} étape(s)` : `${typeof n.commands === "string" ? "liste dynamique" : `${(n.commands ?? []).length} commande(s)`}`}`.slice(0, 70);
    case "ldap": return `${n.mode === "reel" ? "" : "[test] "}Annuaire ${n.filter ?? ""}`.slice(0, 70);
    case "sql": return `${n.mode === "reel" ? "" : "[test] "}${(n.statement ?? "").replace(/\s+/g, " ").slice(0, 50) || "requête à saisir"}`;
    case "http": if (n.integration) return `${n.mode === "reel" ? "" : "[test] "}${n.integration} · ${n.operation ?? "?"}`; return `${n.mode === "reel" ? "" : "[test] "}${n.method ?? "GET"} ${n.connection || "?"}${n.path ?? ""}`.slice(0, 70);
    case "transform": return `${({ filter: "Filtrer", map: "Transformer", sort: "Trier", group: "Regrouper", unique: "Dédoublonner", merge: "Fusionner", limit: "Limiter", set: "Définir", split: "Scinder", chunk: "Lots" } as Record<string, string>)[n.op ?? ""] ?? "Transformer"} ${n.items ?? ""}`.trim().slice(0, 70);
    case "model": return `Modèle · ${(n.title || (n.markdown ?? "").split("\n").find((l) => l.trim())?.replace(/^#+\s*/, "") || "vide").slice(0, 60)}`;
    case "file": return `Fichier ${(n.format ?? "text").toUpperCase()} · ${n.filename ?? "?"}`;
    case "cache": return `Cache · ${({ read: "lire", write: "écrire", delete: "supprimer" } as Record<string, string>)[n.operation ?? "read"] ?? "lire"} ${n.key ?? ""}`.trim().slice(0, 70);
    case "schedule": return n.when === "in" ? `Programmer ${n.workflow ?? "?"} dans ${n.delay_seconds ?? "?"} s` : `Programmer ${n.workflow ?? "?"} le ${(n.at ?? "?").replace("T", " à ").slice(0, 40)}`;
    case "wait": {
      const lim = n.until !== undefined ? `jusqu'au ${n.until.replace("T", " à ").slice(0, 40)}` : `${n.seconds ?? "?"} s`;
      return n.resume === "webhook" ? `Attendre un appel HTTP (max ${lim})` : n.until !== undefined ? `Pause ${lim}` : `Attendre ${lim}`;
    }
    case "approval": return n.title ? `Demander : ${n.title}` : "Approbation à définir";
    case "foreach": return `Pour chaque élément (max ${n.max_iterations ?? "?"})`;
    case "ai": return n.skill ? `Skill IA : ${n.skill} (${n.provider || "fournisseur par défaut"})` : n.prompt ? `IA (${n.provider || "fournisseur ?"}) : ${n.prompt.slice(0, 40)}` : "Étape IA à définir";
    case "while": return `Répéter ${n.workflow || "?"} tant que ${(n.condition ?? "").slice(0, 30) || "?"} (max ${n.max_iterations ?? "?"})`;
    case "subworkflow": return `Appelle ${n.workflow ?? "?"}`;
    default: return "Attend tous les flux entrants";
  }
}

/** Les étapes qui se terminent normalement : sans lien sortant autre que « En cas d'erreur » (ce lien n'est pas une sortie normale, une étape qui n'a que lui finit quand même sans erreur), et non détachées de la fin. Le canevas leur dessine la flèche vers Fin. */
export function endSteps(graph: Graph): GraphNode[] {
  const hasOut = new Set(graph.edges.filter((e) => e.label !== "error").map((e) => e.from));
  return graph.nodes.filter((n) => !hasOut.has(n.id) && !graph.detached?.end?.includes(n.id));
}
