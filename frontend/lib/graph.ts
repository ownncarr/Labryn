/**
 * The pipeline designer's client: the draft graph, its problems, and where to
 * draw each node.
 *
 * Two things here are deliberate and neither is obvious.
 *
 * **Layout is derived until somebody moves a node.** `needs` gives every node
 * a rank, and rank gives it a place — so a graph nobody has arranged draws
 * itself, and a node can never sit somewhere its dependencies contradict.
 *
 * The server DOES store coordinates now (`pipeline_graph.Node.x/y`, both or
 * neither), and they win where they exist. The earlier note here said storing
 * them would be a fact that drifts from the graph; the resolution is that a
 * position drifting is the whole point of a canvas — the user put it there —
 * and nothing in `validate()` or `problems` may read one, so a moved box can
 * never change whether the pipeline runs. Clearing both puts a node back under
 * automatic layout.
 *
 * **`needs` and `relationships` are not the same edge and must never be drawn
 * the same way.** `needs` is dataflow: this node consumes that node's output,
 * and the runtime enforces it. A `Relationship` is a CLAIM the user made about
 * two series influencing each other, carrying a `verdict` that starts at
 * `untested`. Drawing an untested claim as a solid dataflow arrow would put a
 * measurement on screen that nobody measured — the exact fabrication this
 * codebase is built to refuse. They render as different strokes, and an
 * untested one is worded as a question.
 */

import { BACKEND } from '@/lib/api';

/** One node as `_public_node` serves it. Note `argNames` and NOT `args`:
 *  a compute node's argument values are generated Python, and Labrynn never
 *  shows the user generated code. Which args are MISSING comes from
 *  `problems`, written by the capability's own schema. */
export interface GraphNode {
  id: string;
  kind: string;
  title: string;
  capability: string;
  needs: string[];
  credentials: string[];
  ownInput: boolean;
  note: string;
  argNames: string[];
  /** "DATASET" (the run's file) or "INPUT:<node id>" (that node's output), or
   *  null — which alone answers two different questions, so the server also
   *  sends the two below. */
  binding: string | null;
  /** null only when the capability takes no dataset at all. */
  datasetArg: string | null;
  /** True when this node names its input file by hand, which the run refuses. */
  pinnedInput: boolean;
  ownInputEffective: boolean;
  /** Where the designer dragged it, or absent for automatic layout. Absent and
   *  0 are different: 0 is the top-left corner, absent is "nobody has moved
   *  this". The server omits the pair entirely rather than sending nulls. */
  x?: number | null;
  y?: number | null;
}

/** A CLAIM about influence, with the harness's verdict on it kept separate
 *  from the user's words. `claim` is what the user said; `verdict` is what was
 *  measured, and `untested` means nothing has been. */
export interface GraphEdge {
  source: string;
  target: string;
  claim: string;
  verdict: string;
  note: string;
  evidence: unknown;
}

export interface PaletteEntry {
  capability: string;
  runnable: boolean;
  /** Present only when `runnable` is false: why this build cannot run it. */
  reason?: string;
}

export interface GraphEnvelope {
  projectId: string;
  /** Send back as `ifRevision` on the next write. Served on every response so
   *  a client never has to re-read in order to write again. */
  revision: string;
  graph: {
    name: string;
    objective: string;
    nodes: GraphNode[];
    relationships: GraphEdge[];
    entryNodes: string[];
    terminalNodes: string[];
  };
  /** Empty means runnable. Never summarised away — `ready` is derived from it. */
  problems: string[];
  ready: boolean;
  readOnly: string[];
  describe: string;
  config: {
    settings: Record<string, unknown>;
    /** Settings this build records and never reads. A page that renders
     *  `settings` without this shows live switches that do nothing. */
    unenforced: Record<string, string>;
    enforced: string[];
    modes: string[];
    describe: string;
  };
  kinds: Record<string, PaletteEntry[]>;
}

/* ---------------------------------------------------------------------------
 * Layout
 * ------------------------------------------------------------------------ */

export const NODE_W = 184;
export const NODE_H = 76;
const COL_GAP = 84;
const ROW_GAP = 28;

export interface Placed extends GraphNode {
  x: number;
  y: number;
  /** How many steps of dataflow are upstream of this node. */
  rank: number;
}

/**
 * Rank every node by its LONGEST path from an entry, then stack ranks in
 * columns.
 *
 * Longest and not shortest: a node that consumes both a raw load and a
 * three-step transform belongs beside the transform, or its arrows point
 * backwards. `needs` is a DAG by construction — `pipeline_graph.add_edge`
 * refuses a cycle — but this does not trust that, because a stale client
 * holding a graph the server has since changed is a normal state and an
 * infinite loop in a renderer is not a recoverable one. Anything still
 * unranked after a full pass is placed in the last column rather than dropped:
 * a node that vanishes from the canvas is worse than one drawn in an odd place.
 */
export function layout(nodes: GraphNode[]): Placed[] {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const rank = new Map<string, number>();

  // Iterate to a fixed point, bounded by the node count: with N nodes the
  // longest possible chain is N-1 edges, so N passes settle it or the graph
  // has a cycle the server should never have stored.
  for (let pass = 0; pass < nodes.length + 1; pass += 1) {
    let moved = false;
    for (const n of nodes) {
      const upstream = n.needs.filter((d) => byId.has(d));
      const r = upstream.length
        ? Math.max(...upstream.map((d) => (rank.get(d) ?? 0) + 1))
        : 0;
      if (rank.get(n.id) !== r) {
        rank.set(n.id, r);
        moved = true;
      }
    }
    if (!moved) break;
  }

  const maxRank = nodes.length ? Math.max(...nodes.map((n) => rank.get(n.id) ?? 0)) : 0;
  const columns = new Map<number, GraphNode[]>();
  for (const n of nodes) {
    const r = Math.min(rank.get(n.id) ?? maxRank, maxRank);
    const col = columns.get(r) ?? [];
    col.push(n);
    columns.set(r, col);
  }

  const out: Placed[] = [];
  for (const [r, col] of [...columns.entries()].sort((a, b) => a[0] - b[0])) {
    col.forEach((n, i) => {
      // A PLACED NODE KEEPS ITS PLACE. Both coordinates or neither — the
      // server enforces that pairing, and honouring half of one here would
      // draw a dragged node at y=0 on a canvas somebody arranged by hand.
      const placed = typeof n.x === 'number' && typeof n.y === 'number';
      out.push({
        ...n,
        rank: r,
        x: placed ? (n.x as number) : r * (NODE_W + COL_GAP),
        y: placed ? (n.y as number) : i * (NODE_H + ROW_GAP),
      });
    });
  }
  return out;
}

/** The drawing's own size, so the canvas can centre and fit it. */
export function extent(placed: Placed[]): { w: number; h: number } {
  if (!placed.length) return { w: NODE_W, h: NODE_H };
  return {
    w: Math.max(...placed.map((p) => p.x)) + NODE_W,
    h: Math.max(...placed.map((p) => p.y)) + NODE_H,
  };
}

/** Where an edge leaves one card and where it arrives at the next.
 *  Right edge to left edge, at each card's vertical middle. */
export function edgePath(from: Placed, to: Placed): string {
  const x1 = from.x + NODE_W;
  const y1 = from.y + NODE_H / 2;
  const x2 = to.x;
  const y2 = to.y + NODE_H / 2;
  const bend = Math.max(24, (x2 - x1) / 2);
  return `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`;
}

/** How an influence claim should read on screen.
 *
 * Mirrors `Relationship.as_claim` on the server: while a claim is untested it
 * is worded as a QUESTION, because that is what it is. A tested one states its
 * verdict. The server's version is the one that goes into prose; this one
 * labels the edge, and both say the same thing on purpose. */
export function claimLabel(e: GraphEdge): string {
  return e.verdict === 'untested'
    ? `does ${e.source} ${e.claim} ${e.target}? — untested`
    : `${e.verdict}: ${e.source} → ${e.target}`;
}

/* ---------------------------------------------------------------------------
 * Reads and writes
 * ------------------------------------------------------------------------ */

const base = (projectId: string) =>
  `${BACKEND}/api/projects/${encodeURIComponent(projectId)}/graph`;

/** Every refusal on this router is a written sentence — "a 'shape' node cannot
 *  be first: it has nothing to work on" IS the product. Flattening one into
 *  "request failed" throws away the whole reason the engine wrote it. */
export class GraphRefused extends Error {}

async function call(url: string, init?: RequestInit): Promise<GraphEnvelope> {
  const res = await fetch(url, {
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json', ...init?.headers } : init?.headers,
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const said = body && typeof body.detail === 'string' ? body.detail : null;
    throw new GraphRefused(said ?? `The designer answered HTTP ${res.status}.`);
  }
  return body as GraphEnvelope;
}

export const readGraph = (projectId: string) => call(base(projectId));

/** Writes carry `ifRevision`, which the server checks. Two editors on one
 *  graph is not hypothetical here: the agent writes the same draft through the
 *  design conversation while this page is open. A 409 is the correct outcome
 *  and it arrives as the engine's own sentence. */
const write = (projectId: string, path: string, method: string, revision: string, body?: unknown) =>
  call(`${base(projectId)}${path}?ifRevision=${encodeURIComponent(revision)}`, {
    method,
    body: body === undefined ? undefined : JSON.stringify(body),
  });

/** What an instruction to one node answered with: the graph, plus what the
 *  model said and which fields it actually moved. */
export interface InstructResult extends GraphEnvelope {
  reply: string;
  changed: string[];
}

/**
 * Say what one node should DO, in words.
 *
 * IT SENDS `ifRevision`, and the note here used to argue it should not: "this
 * call reads the draft server-side and writes in the same request, so there is
 * no window". There is — the widest one in the module. A model call sits
 * between that read and that write, and the design conversation edits the same
 * draft, so a node added while it was thinking was erased behind a 200.
 */
export const instructNode = (p: string, rev: string, nodeId: string, message: string) =>
  call(
    `${base(p)}/nodes/${encodeURIComponent(nodeId)}/instruct?ifRevision=${encodeURIComponent(rev)}`,
    { method: 'POST', body: JSON.stringify({ message }) },
  ) as Promise<InstructResult>;

export const setMeta = (p: string, rev: string, body: { name?: string; objective?: string }) =>
  write(p, '', 'PATCH', rev, body);

export const addNode = (
  p: string,
  rev: string,
  body: {
    kind: string;
    title?: string;
    capability?: string;
    needs?: string[];
    first?: boolean;
    ownInput?: boolean;
    note?: string;
  },
) => write(p, '/nodes', 'POST', rev, body);

/** Edit one node. `args` and `credentials` REPLACE rather than merge: a merge
 *  cannot express removing one, and clearing a field set by mistake is the
 *  commonest edit there is.
 *
 *  `kind` is not here because the server will not take it, and the server is
 *  right: kind decides which capabilities a node may run and which arguments
 *  are required, so changing it in place would leave the capability and args
 *  already on the node silently invalid. Delete and re-add. */
export interface NodeEdit {
  title?: string;
  capability?: string;
  /** Where a node's instruction, its intent, and the model it should use get
   *  written. */
  note?: string;
  credentials?: string[];
  ownInput?: boolean;
  args?: Record<string, unknown>;
  /** Where the designer dropped it. Sent as a PAIR — the server refuses half a
   *  position — and `null, null` returns the node to automatic layout. */
  x?: number | null;
  y?: number | null;
}

export const patchNode = (p: string, rev: string, nodeId: string, body: NodeEdit) =>
  write(p, `/nodes/${encodeURIComponent(nodeId)}`, 'PATCH', rev, body);

export const deleteNode = (p: string, rev: string, nodeId: string) =>
  write(p, `/nodes/${encodeURIComponent(nodeId)}`, 'DELETE', rev);

/** Make `target` consume `source`'s output — a DATAFLOW edge, i.e. an entry in
 *  `target.needs`. It is not a `Relationship`: relationships are claims about
 *  influence carrying a measured verdict, and this router cannot write one. A
 *  cycle is refused by the engine, which removes the edge again before it
 *  re-raises, so a refusal leaves the stored draft exactly as it was. */
export const addEdge = (p: string, rev: string, body: { source: string; target: string }) =>
  write(p, '/edges', 'POST', rev, body);

export const deleteEdge = (p: string, rev: string, source: string, target: string) =>
  write(
    p,
    `/edges?source=${encodeURIComponent(source)}&target=${encodeURIComponent(target)}`,
    'DELETE',
    rev,
  );

export const putConfig = (p: string, rev: string, settings: Record<string, unknown>) =>
  write(p, '/config', 'PUT', rev, settings);
