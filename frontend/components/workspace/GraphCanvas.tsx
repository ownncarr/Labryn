'use client';

/**
 * The pipeline, as a graph you can work on.
 *
 * Hand-rolled SVG plus CSS transforms, the way `Sparkline.tsx` and
 * `BarChart.tsx` are — no graph library is installed and none is added for
 * this. Six runtime dependencies stay six.
 *
 * Three things this drawing refuses to do:
 *
 * 1. **It never shows an argument VALUE.** A compute node's args are generated
 *    Python, and the server does not send them — only `argNames`. What is
 *    MISSING comes from `problems`, written by the capability's own schema, so
 *    the canvas reports the gap without ever holding the body.
 * 2. **It never draws an untested claim like dataflow.** `needs` is enforced by
 *    the runtime; a `Relationship` is something the user asserted and nothing
 *    has measured. Solid arrow versus dashed, and the dashed one is labelled
 *    with a question.
 * 3. **It never says "ready" on its own authority.** `ready` is the server's,
 *    derived from `problems`, and `problems` already includes what the RUN will
 *    refuse and not only what `validate()` checks.
 */

import React, { useCallback, useMemo, useRef, useState } from 'react';

import type { GraphEnvelope, Placed } from '@/lib/graph';
import { NODE_W, NODE_H, claimLabel, edgePath, extent, layout } from '@/lib/graph';

/** Each kind's accent, taken from the tokens this app already uses for
 *  measured / projected / caution rather than a new palette. */
const KIND_ACCENT: Record<string, string> = {
  source: 'var(--measured)',
  shape: 'var(--projected)',
  model: 'var(--accent)',
  measure: 'var(--measured)',
  relate: 'var(--caution)',
  signal: 'var(--caution)',
};

interface Props {
  data: GraphEnvelope;
  selected: string | null;
  onSelect: (nodeId: string | null) => void;
  /** Set while a connect gesture is in progress: the node the edge starts at. */
  connectingFrom: string | null;
  zoom: number;
  /** Where the user dropped a node, in canvas units. Omitted makes the canvas
   *  read-only, which is what the preview wants. */
  onMove?: (nodeId: string, x: number, y: number) => void;
  /** Make `target` consume `source`'s output. Dragged port to node on the
   *  canvas; the inspector's Connect button calls the same thing. */
  onLink?: (source: string, target: string) => void;
}

export const GraphCanvas: React.FC<Props> = ({
  data,
  selected,
  onSelect,
  connectingFrom,
  zoom,
  onMove,
  onLink,
}) => {
  /**
   * DRAGGING, and the two things that make it feel right rather than merely work.
   *
   * 1. THE NODE FOLLOWS THE POINTER DURING THE GESTURE, from local state, so
   *    it does not wait on a round trip. `onMove` fires once on release; a
   *    PATCH per pointermove would be hundreds of writes per drag.
   * 2. A DRAG IS NOT A CLICK. The node is also a button that selects, so a
   *    gesture that moved more than a few pixels suppresses the click that
   *    follows it — otherwise every drop re-selects and the inspector jumps.
   *
   * Pointer events, not mouse: one code path covers trackpad, mouse and touch,
   * and `setPointerCapture` keeps the gesture alive when the pointer leaves the
   * node, which is exactly when a fast drag would otherwise drop it.
   */
  const [dragging, setDragging] = useState<{
    id: string; dx: number; dy: number; x: number; y: number; moved: boolean;
  } | null>(null);
  const suppressClick = useRef(false);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const panOrigin = useRef<{ clientX: number; clientY: number; x: number; y: number } | null>(null);
  const panned = useRef(false);

  const startPan = (event: React.PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 || (event.target as Element).closest('button')) return;
    panOrigin.current = { clientX: event.clientX, clientY: event.clientY, ...pan };
    panned.current = false;
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const movePan = (event: React.PointerEvent<HTMLDivElement>) => {
    const origin = panOrigin.current;
    if (!origin) return;
    const x = origin.x + event.clientX - origin.clientX;
    const y = origin.y + event.clientY - origin.clientY;
    if (Math.abs(x - origin.x) > 3 || Math.abs(y - origin.y) > 3) panned.current = true;
    setPan({ x, y });
  };

  const stopPan = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!panOrigin.current) return;
    panOrigin.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  };

  const onPointerDown = useCallback(
    (e: React.PointerEvent, p: Placed) => {
      if (!onMove || e.button !== 0) return;
      e.stopPropagation();
      (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
      // Divide by zoom: the canvas is CSS-scaled, so pointer pixels are not
      // canvas units. Without this a node lags the cursor at 60% and outruns
      // it at 140%.
      setDragging({
        id: p.id,
        dx: e.clientX / zoom - p.x,
        dy: e.clientY / zoom - p.y,
        x: p.x,
        y: p.y,
        moved: false,
      });
    },
    [onMove, zoom],
  );

  const onPointerMove = useCallback(
    (e: React.PointerEvent) => {
      // READ THE EVENT BEFORE THE UPDATER RUNS. This used to reach for
      // `e.currentTarget.dataset.nodeId` INSIDE `setDragging`, and React runs
      // that callback later — by which time `currentTarget` is null. Every
      // move threw, the gesture never recorded a position, and the drop had
      // nothing to save: the node did not move and no PATCH was sent.
      // `dragging.id` already says which node this is, so the DOM was never
      // needed for it.
      const px = e.clientX;
      const py = e.clientY;
      setDragging((d) => {
        if (!d) return d;
        const x = px / zoom - d.dx;
        const y = py / zoom - d.dy;
        // 3px of slop so a click with a shaky hand stays a click.
        const moved = d.moved || Math.abs(x - d.x) > 3 || Math.abs(y - d.y) > 3;
        return { ...d, x, y, moved };
      });
    },
    [zoom],
  );

  /**
   * WIRING, ON THE CANVAS.
   *
   * Connecting used to require selecting a node, finding `Connect` in the
   * inspector, then clicking a second node — three steps in two panels, and
   * the reason the canvas looked like it had no way to join anything up. A
   * port you can drag from is where everyone now looks for this.
   *
   * The port is on the node's RIGHT edge because `needs` is dataflow and this
   * canvas lays rank out left to right: dragging rightward is dragging
   * downstream, which is the direction the arrow will point.
   */
  const [linking, setLinking] = useState<{ from: string; x: number; y: number } | null>(
    null,
  );

  const startLink = useCallback(
    (e: React.PointerEvent, p: Placed) => {
      if (!onLink) return;
      // The port sits on top of the node; without this the node starts moving
      // under the connection gesture.
      e.stopPropagation();
      e.preventDefault();
      setLinking({ from: p.id, x: p.x + NODE_W, y: p.y + NODE_H / 2 });
    },
    [onLink],
  );

  // Tracked on the SURFACE, not the port: the pointer leaves the port
  // immediately, and a listener that lives on the thing you dragged off stops
  // hearing about the gesture the moment it matters.
  const onSurfaceMove = useCallback(
    (e: React.PointerEvent) => {
      if (!linking) return;
      const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
      const x = (e.clientX - box.left) / zoom;
      const y = (e.clientY - box.top) / zoom;
      setLinking((l) => (l ? { ...l, x, y } : l));
    },
    [linking, zoom],
  );

  const finishLink = useCallback(
    (targetId: string | null) => {
      const l = linking;
      setLinking(null);
      // A link to itself is the one edge the engine refuses outright, so it is
      // not worth a round trip to be told so.
      if (l && onLink && targetId && targetId !== l.from) onLink(l.from, targetId);
    },
    [linking, onLink],
  );

  const onPointerUp = useCallback(
    (e: React.PointerEvent) => {
      // THE UPDATER ONLY CLEARS STATE. `onMove` used to be called INSIDE the
      // `setDragging` callback, and React runs that during the render phase —
      // so the parent's `setBusy` ran while `GraphCanvas` was rendering and
      // React reported "Cannot update a component while rendering a different
      // component". It is the same mistake as reading `e.currentTarget` in
      // there: a state updater is for computing the next state, and anything
      // with an effect belongs outside it.
      //
      // `dragging` is read from the render closure, which is correct here —
      // the pointer-up handler was created in the same render that drew the
      // node at that position, so it sees the gesture it is ending.
      const d = dragging;
      if (d?.moved && onMove) {
        suppressClick.current = true;
        // Negative coordinates are allowed: a canvas has no origin the user
        // agreed to, and clamping would drag nodes back under the cursor.
        onMove(d.id, Math.round(d.x), Math.round(d.y));
      }
      setDragging(null);
      try {
        (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId);
      } catch {
        /* the capture is already gone; releasing twice is not an error worth raising */
      }
    },
    [dragging, onMove],
  );

  const placed = useMemo(() => layout(data.graph.nodes), [data.graph.nodes]);
  const byId = useMemo(() => new Map(placed.map((p) => [p.id, p])), [placed]);
  const size = useMemo(() => extent(placed), [placed]);

  const entry = new Set(data.graph.entryNodes);
  const terminal = new Set(data.graph.terminalNodes);

  if (!placed.length) {
    return (
      <div className="empty-state">
        <span className="empty-state-title">No nodes yet</span>
        <p className="empty-state-body">
          A pipeline starts with a source — the node that brings the data in. Add one
          from the palette, then chain what happens to it.
        </p>
      </div>
    );
  }

  return (
    <div
      className="relative h-full w-full overflow-hidden p-6"
      role="region"
      aria-label="Pipeline canvas; drag empty space or use arrow keys to pan"
      tabIndex={0}
      onPointerDown={startPan}
      onPointerMove={movePan}
      onPointerUp={stopPan}
      onPointerCancel={stopPan}
      onKeyDown={(event) => {
        const offsets: Record<string, [number, number]> = {
          ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60],
        };
        const offset = offsets[event.key];
        if (!offset) return;
        event.preventDefault();
        setPan((position) => ({ x: position.x + offset[0], y: position.y + offset[1] }));
      }}
      onClick={() => {
        if (panned.current) {
          panned.current = false;
          return;
        }
        onSelect(null);
      }}
    >
      <div
        className="relative"
        onPointerMove={onSurfaceMove}
        // Released over nothing: the gesture ends and no edge is made. Without
        // this a half-drawn line stayed on screen until the next click.
        onPointerUp={() => finishLink(null)}
        style={{
          width: size.w,
          height: size.h,
          // The whole drawing scales as one, so edges and cards can never
          // disagree about where a node is.
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
          transformOrigin: '0 0',
        }}
      >
        <svg
          width={size.w}
          height={size.h}
          className="pointer-events-none absolute left-0 top-0 overflow-visible"
          aria-hidden
        >
          <defs>
            <marker
              id="lab-arrow"
              viewBox="0 0 8 8"
              refX="7"
              refY="4"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 8 4 L 0 8 z" fill="var(--line-strong, var(--line))" />
            </marker>
          </defs>

          {/* Dataflow. The runtime enforces these. */}
          {placed.flatMap((p) =>
            p.needs
              .map((dep) => byId.get(dep))
              .filter((from): from is Placed => Boolean(from))
              .map((from) => (
                <path
                  key={`${from.id}->${p.id}`}
                  d={edgePath(from, p)}
                  fill="none"
                  stroke="var(--line-strong, var(--line))"
                  strokeWidth={1.5}
                  markerEnd="url(#lab-arrow)"
                />
              )),
          )}

          {/* Influence CLAIMS. Dashed, because nothing has measured them.
              Drawing these like dataflow would put an assertion on screen in
              the visual language reserved for things the runtime guarantees. */}
          {data.graph.relationships.map((r) => {
            const from = byId.get(r.source);
            const to = byId.get(r.target);
            if (!from || !to) return null;
            return (
              <path
                key={`claim-${r.source}-${r.target}`}
                d={edgePath(from, to)}
                fill="none"
                stroke="var(--caution)"
                strokeWidth={1.25}
                strokeDasharray="5 4"
                opacity={0.8}
              >
                <title>{claimLabel(r)}</title>
              </path>
            );
          })}
          {/* THE LINE BEING DRAWN. Dashed while it is a proposal — it becomes
              a solid arrow only once the server accepts the edge, so an edge
              that will be refused never looks established for a moment. */}
          {linking && (
            <path
              d={`M ${byId.get(linking.from)
                ? (byId.get(linking.from) as Placed).x + NODE_W
                : linking.x} ${byId.get(linking.from)
                ? (byId.get(linking.from) as Placed).y + NODE_H / 2
                : linking.y} L ${linking.x} ${linking.y}`}
              fill="none"
              stroke="var(--accent)"
              strokeWidth={1.5}
              strokeDasharray="4 4"
              strokeLinecap="round"
              opacity={0.85}
            />
          )}
        </svg>

        {placed.map((p) => {
          const accent = KIND_ACCENT[p.kind] ?? 'var(--text-muted)';
          const isSelected = p.id === selected;
          return (
            <button
              key={p.id}
              data-node-id={p.id}
              onClick={(e) => {
                e.stopPropagation();
                // The drop that just happened is not a selection. Cleared here
                // rather than on a timer, so the very next real click works.
                if (suppressClick.current) {
                  suppressClick.current = false;
                  return;
                }
                onSelect(p.id);
              }}
              onPointerDown={(e) => onPointerDown(e, p)}
              onPointerMove={onPointerMove}
              onPointerUp={(e) => {
                // A release over a node while a line is in flight is the other
                // end of the wire; otherwise it is the end of a drag.
                if (linking) {
                  e.stopPropagation();
                  finishLink(p.id);
                  return;
                }
                onPointerUp(e);
              }}
              onPointerCancel={onPointerUp}
              className="absolute flex flex-col items-start gap-1 rounded-[var(--radius-md)] border p-2 text-left"
              style={{
                left: dragging?.id === p.id ? dragging.x : p.x,
                top: dragging?.id === p.id ? dragging.y : p.y,
                // No colour transition while dragging: a 200ms ease on a
                // property that changes every frame reads as lag.
                transition: dragging?.id === p.id ? 'none' : 'border-color var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease)',
                cursor: onMove ? (dragging?.id === p.id ? 'grabbing' : 'grab') : 'pointer',
                // Lift the node being moved above its neighbours and stop the
                // browser claiming the gesture as a scroll.
                zIndex: dragging?.id === p.id ? 2 : undefined,
                touchAction: onMove ? 'none' : undefined,
                width: NODE_W,
                minHeight: NODE_H,
                borderColor: isSelected ? accent : 'var(--line)',
                background: 'var(--surface, rgba(255,255,255,0.03))',
                boxShadow: isSelected ? `0 0 0 1px ${accent}` : undefined,
                outline: connectingFrom === p.id ? `1px dashed ${accent}` : undefined,
              }}
              aria-pressed={isSelected}
            >
              {/* THE OUTPUT PORT. Drag from here to another node to make that
                  node consume this one's output. It is a `span` inside the
                  button rather than a sibling because it must sit on the
                  node's edge and move with it; the gesture stops propagation
                  so the node does not start dragging underneath. */}
              {onLink && (
                <span
                  role="button"
                  aria-label={`Connect from ${p.title}`}
                  title="Drag to another node to connect"
                  onPointerDown={(e) => startLink(e, p)}
                  className="graph-port"
                  style={{ background: accent }}
                />
              )}
              <div className="flex w-full items-center gap-1.5">
                <span
                  className="state-dot shrink-0"
                  style={{ background: accent }}
                  aria-hidden
                />
                <span className="t-2xs font-mono text-[var(--text-faint)]">{p.kind}</span>
                {entry.has(p.id) && <span className="tag">entry</span>}
                {terminal.has(p.id) && <span className="tag">end</span>}
              </div>
              <span className="t-sm w-full truncate text-[var(--text-primary)]">
                {p.title}
              </span>
              <div className="flex w-full flex-wrap items-center gap-1">
                {p.capability ? (
                  <span className="t-2xs truncate font-mono text-[var(--text-muted)]">
                    {p.capability}
                  </span>
                ) : (
                  // Not an error and not decoration: a node with no capability
                  // is a normal state of a graph being built, and it is also
                  // exactly why `problems` is non-empty.
                  <span className="tag tag-withheld">no capability yet</span>
                )}
                {/* A hand-named input file is refused at RUN time, so it is
                    marked at design time rather than discovered at 3am. */}
                {p.pinnedInput && <span className="tag tag-over">pinned path</span>}
                {p.ownInputEffective && <span className="tag">own input</span>}
                {p.credentials.length > 0 && (
                  <span className="tag">
                    {p.credentials.length} key{p.credentials.length === 1 ? '' : 's'}
                  </span>
                )}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
};

export default GraphCanvas;
