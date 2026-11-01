'use client';

/**
 * The node designer.
 *
 * The user's ask, verbatim: "the user should be able to edit, construct, or do
 * anything for any node of the entire pipeline… Its legit a n8n. Add a visual
 * editor, when users can press on the nodes and enter the instruction, enter
 * links, enter their intent, or mention one of their model."
 *
 * Everything on this screen writes through `app/api/graph.py`, which is the
 * SAME engine the design conversation writes through — `pipeline_graph`, one
 * draft per project, one validator. There is no second notion of a pipeline
 * here. That matters in a way a mockup would hide: the agent can be editing
 * this draft while this page is open, which is why every write carries
 * `ifRevision` and a 409 is a normal, expected answer that arrives as a
 * sentence.
 *
 * Two promises the screen keeps:
 *
 * * **"Ready" is the server's word, never this page's.** `ready` is derived
 *   from `problems`, and `problems` already includes what the RUN will refuse —
 *   not only what `validate()` checks. A designer told "ready" by a client that
 *   only counted filled-in fields would find out at 3am.
 * * **No generated code is on this screen, at any point.** Argument values are
 *   not sent by the server and are not requested. The pipeline is a core part
 *   of Labrynn; running it outside Labrynn is not physically possible, and it
 *   is not something this editor quietly exports either.
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Check, Loader2, Minus, Plus, RefreshCw } from 'lucide-react';

import GraphCanvas from '@/components/workspace/GraphCanvas';
import { ChatPanel } from '@/components/workspace/ChatPanel';
import NodeInspector from '@/components/workspace/NodeInspector';
import type { GraphEnvelope, NodeEdit } from '@/lib/graph';
import {
  GraphRefused,
  addEdge,
  addNode,
  deleteNode,
  instructNode,
  patchNode,
  readGraph,
  setMeta,
} from '@/lib/graph';
import { useLabryn } from '@/lib/store';

const ZOOM_STEP = 0.15;
const ZOOM_MIN = 0.5;
const ZOOM_MAX = 1.6;

function useLatestRevision() {
  const ref = useRef<string | null>(null);
  const read = useCallback(() => ref.current, []);
  const write = useCallback((value: string) => { ref.current = value; }, []);
  return useMemo(() => ({ read, write }), [read, write]);
}

export default function DesignPage() {
  const { activeProject } = useLabryn();
  const projectId = activeProject?.id ?? null;

  const [data, setData] = useState<GraphEnvelope | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [connectingFrom, setConnectingFrom] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1);
  const [name, setName] = useState('');
  const [side, setSide] = useState<'chat' | 'node' | 'checks'>('chat');
  const revision = useLatestRevision();

  const load = useCallback(async () => {
    if (!projectId) return;
    setBusy(true);
    try {
      const next = await readGraph(projectId);
      revision.write(next.revision);
      setData(next);
      setName(next.graph.name);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The designer could not be reached.');
    } finally {
      setBusy(false);
    }
  }, [projectId, revision]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!projectId || side !== 'chat') return;
    const timer = window.setInterval(async () => {
      const observedRevision = revision.read();
      try {
        const next = await readGraph(projectId);
        if (observedRevision !== revision.read()) return;
        if (next.revision !== revision.read()) {
          revision.write(next.revision);
          setData(next);
          if (document.activeElement?.getAttribute('aria-label') !== 'Pipeline name') {
            setName(next.graph.name);
          }
        }
      } catch {
        return;
      }
    }, 2500);
    return () => window.clearInterval(timer);
  }, [projectId, side, revision]);

  /**
   * Every write goes through here.
   *
   * A refusal is kept and SHOWN rather than swallowed: the engine's sentences
   * ("a 'shape' node cannot be first: it has nothing to work on") are the
   * product, and this is the only place they can reach a user on this screen.
   * A refused write leaves the stored draft untouched, so there is nothing to
   * roll back locally — but the graph is re-read anyway on a 409, because a
   * revision conflict means somebody else's version is the real one.
   */
  /**
   * THE NEWEST REVISION, not the one this render closed over.
   *
   * `mutate` read `data.revision` out of its closure, so two writes issued
   * before a re-render both sent the SAME revision and the second was refused
   * with "this draft has changed since you read it". Dragging made that
   * ordinary rather than rare: a drag is a write, and two drags in quick
   * succession are two writes inside one render.
   *
   * A ref is the right shape because the revision is not view state — nothing
   * renders it, every write needs the latest, and a value that must not be a
   * render behind is exactly what a ref is for.
   */
  const mutate = async (fn: (rev: string) => Promise<GraphEnvelope>, opts?: { quiet?: boolean }) => {
      const rev = revision.read();
      if (!rev) return;
      // QUIET WRITES DO NOT RAISE THE BUSY FLAG. A position is not a structural
      // edit: flipping `busy` on every drop disabled the inspector and dimmed
      // the canvas for the length of a round trip, which is what made dragging
      // feel like it was fighting back.
      if (!opts?.quiet) setBusy(true);
      setRefusal(null);
      try {
        const next = await fn(rev);
        // Written BEFORE the state update so a write issued from the same tick
        // already sees it.
        revision.write(next.revision);
        setData(next);
      } catch (e) {
        if (e instanceof GraphRefused) {
          setRefusal(e.message);
          if (/revision|changed/i.test(e.message)) void load();
        } else {
          setError(e instanceof Error ? e.message : 'The write did not go through.');
        }
      } finally {
        if (!opts?.quiet) setBusy(false);
      }
    };

  const onSelect = (nodeId: string | null) => {
    // A click while connecting is the SECOND half of the gesture: the node
    // picked is the source whose output the selected node will consume.
    if (connectingFrom && nodeId && nodeId !== connectingFrom) {
      const target = connectingFrom;
      setConnectingFrom(null);
      void mutate((rev) => addEdge(projectId!, rev, { source: nodeId, target }));
      return;
    }
    setConnectingFrom(null);
    setSelected(nodeId);
    if (nodeId) setSide('node');
    setRefusal(null);
  };

  if (!projectId) {
    return (
      <div className="app-ground flex h-full w-full items-center justify-center p-3">
        <div className="empty-state">
          <span className="empty-state-title">Open a workspace first</span>
          <p className="empty-state-body">
            A pipeline is designed inside a workspace, because its draft, its datasets
            and its models all belong to one.
          </p>
        </div>
      </div>
    );
  }

  const node = data?.graph.nodes.find((n) => n.id === selected) ?? null;
  const kinds = data ? Object.keys(data.kinds) : [];

  return (
    <div className="app-ground flex h-full w-full flex-col gap-2 overflow-hidden p-3 lg:flex-row">
      <div className="pane flex min-h-0 flex-1 flex-col lg:w-[70%]">
        <div className="pane-header flex shrink-0 flex-wrap items-center gap-2">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            onBlur={() => {
              if (data && name !== data.graph.name) {
                void mutate((rev) => setMeta(projectId, rev, { name }));
              }
            }}
            className="input-quiet t-sm max-w-[16rem]"
            placeholder="Untitled pipeline"
            aria-label="Pipeline name"
          />
          {busy && <Loader2 className="h-3 w-3 animate-spin text-[var(--text-faint)]" />}
          {data && (
            // Never computed here. `ready` is derived server-side from
            // `problems`, which already covers what the RUN refuses.
            <span className={`tag ${data.ready ? 'tag-measured' : 'tag-withheld'}`}>
              {data.ready ? (
                <>
                  <Check className="h-3 w-3" strokeWidth={2} /> runnable
                </>
              ) : (
                `${data.problems.length} to fix`
              )}
            </span>
          )}
          <div className="ml-auto flex items-center gap-1">
            <button
              onClick={() => setZoom((z) => Math.max(ZOOM_MIN, z - ZOOM_STEP))}
              className="chip-quiet"
              aria-label="Zoom out"
            >
              <Minus className="h-3 w-3" strokeWidth={1.5} />
            </button>
            <span className="t-2xs w-9 text-center font-mono text-[var(--text-faint)]">
              {Math.round(zoom * 100)}%
            </span>
            <button
              onClick={() => setZoom((z) => Math.min(ZOOM_MAX, z + ZOOM_STEP))}
              className="chip-quiet"
              aria-label="Zoom in"
            >
              <Plus className="h-3 w-3" strokeWidth={1.5} />
            </button>
            <button onClick={() => void load()} className="chip-quiet" aria-label="Re-read">
              <RefreshCw className="h-3 w-3" strokeWidth={1.5} />
            </button>
          </div>
        </div>

        {/* The palette. Read from the server's `kinds`, so it offers what this
            build actually has — a hand-listed palette is what `pipeline_graph`
            already paid for once, when three whole kinds offered nothing
            runnable and no graph-built pipeline could run at all. */}
        <div className="flex shrink-0 flex-wrap items-center gap-1 border-b border-[var(--line-faint)] px-3 py-2">
          <span className="t-2xs text-[var(--text-faint)]">Add</span>
          {kinds.map((k) => (
            <button
              key={k}
              onClick={() =>
                void mutate((rev) =>
                  addNode(projectId, rev, { kind: k, title: `New ${k}` }),
                )
              }
              className="chip-quiet t-2xs font-mono"
              disabled={busy}
            >
              + {k}
            </button>
          ))}
        </div>

        <div className="min-h-0 flex-1">
          {error ? (
            <div className="empty-state">
              <span className="empty-state-glyph">
                <AlertTriangle className="h-5 w-5" strokeWidth={1.5} />
              </span>
              <span className="empty-state-title">Could not read the design</span>
              <p className="empty-state-body">{error}</p>
            </div>
          ) : data ? (
            <GraphCanvas
              data={data}
              selected={selected}
              onSelect={onSelect}
              connectingFrom={connectingFrom}
              zoom={zoom}
              // ONE WRITE PER DROP, not per frame. The canvas moves the node
              // locally during the gesture and calls this once on release, so a
              // drag costs a single PATCH and a single revision bump.
              onMove={(nodeId, x, y) =>
                void mutate(
                  (rev) => patchNode(projectId, rev, nodeId, { x, y }),
                  { quiet: true },
                )
              }
              // Dragged port to node. The SAME write the inspector's Connect
              // button makes — one way for an edge to come into being, two
              // gestures that reach it.
              onLink={(source, target) =>
                void mutate((rev) => addEdge(projectId, rev, { source, target }))
              }
            />
          ) : null}
        </div>
      </div>

      <div className="pane flex min-h-0 flex-col lg:w-[30%] lg:flex-none">
        <div className="pane-header flex shrink-0 gap-1">
          {(['chat', 'node', 'checks'] as const).map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setSide(item)}
              className={`chip-quiet capitalize ${side === item ? 'text-[var(--text-primary)]' : ''}`}
              aria-pressed={side === item}
            >
              {item}
              {item === 'checks' && data ? ` (${data.problems.length})` : ''}
            </button>
          ))}
        </div>
        {side === 'chat' ? (
          <div className="min-h-0 flex-1"><ChatPanel /></div>
        ) : side === 'node' ? (
        <div className="min-h-0 flex-1 overflow-y-auto">
          {node && data ? (
            <NodeInspector
              data={data}
              node={node}
              busy={busy}
              refusal={refusal}
              connecting={connectingFrom === node.id}
              onConnect={() => setConnectingFrom(node.id)}
              onSave={(edit: NodeEdit) =>
                void mutate((rev) => patchNode(projectId, rev, node.id, edit))
              }
              // The node's own conversation. It writes through the server's own
              // graph helpers, so what comes back is the same readback every
              // other write on this screen returns.
              onInstruct={async (message) => {
                const rev = revision.read();
                if (!rev) return { reply: 'That draft is not loaded yet.', changed: [] };
                const out = await instructNode(projectId, rev, node.id, message);
                revision.write(out.revision);
                setData(out);
                return { reply: out.reply, changed: out.changed };
              }}
              onDelete={() => {
                setSelected(null);
                void mutate((rev) => deleteNode(projectId, rev, node.id));
              }}
            />
          ) : (
            <div className="empty-state">
              <span className="empty-state-title">Pick a node</span>
              <p className="empty-state-body">
                Click any node to say what it should do, which links it should read,
                which model it should use, and where its data comes from.
              </p>
            </div>
          )}
        </div>
        ) : (
        <div className="min-h-0 flex-1">
          <div className="flex h-full min-h-0 flex-col">
            <div className="pane-header flex shrink-0 items-center gap-2">
              <span className="t-sm font-medium text-[var(--text-secondary)]">
                What is still wrong
              </span>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto px-3 py-2">
              {!data ? null : data.problems.length === 0 ? (
                <p className="t-2xs text-[var(--measured)]">
                  Nothing. This pipeline will run.
                </p>
              ) : (
                <ul className="flex flex-col gap-1.5">
                  {data.problems.map((p) => (
                    <li key={p} className="t-2xs text-[var(--text-muted)]">
                      {p}
                    </li>
                  ))}
                </ul>
              )}
              {refusal && !node && (
                <p className="t-2xs mt-2 text-[var(--over)]">{refusal}</p>
              )}
            </div>
          </div>
        </div>
        )}
      </div>
    </div>
  );
}
