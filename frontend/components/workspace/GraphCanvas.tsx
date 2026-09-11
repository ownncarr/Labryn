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

import React, { useMemo } from 'react';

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
}

export const GraphCanvas: React.FC<Props> = ({
  data,
  selected,
  onSelect,
  connectingFrom,
  zoom,
}) => {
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
      className="relative h-full w-full overflow-auto p-6"
      onClick={() => onSelect(null)}
    >
      <div
        className="relative"
        style={{
          width: size.w * zoom,
          height: size.h * zoom,
          // The whole drawing scales as one, so edges and cards can never
          // disagree about where a node is.
          transform: `scale(${zoom})`,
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
        </svg>

        {placed.map((p) => {
          const accent = KIND_ACCENT[p.kind] ?? 'var(--text-muted)';
          const isSelected = p.id === selected;
          return (
            <button
              key={p.id}
              onClick={(e) => {
                e.stopPropagation();
                onSelect(p.id);
              }}
              className="absolute flex flex-col items-start gap-1 rounded-[var(--radius-md)] border p-2 text-left transition-colors"
              style={{
                left: p.x,
                top: p.y,
                width: NODE_W,
                minHeight: NODE_H,
                borderColor: isSelected ? accent : 'var(--line)',
                background: 'var(--surface, rgba(255,255,255,0.03))',
                boxShadow: isSelected ? `0 0 0 1px ${accent}` : undefined,
                outline: connectingFrom === p.id ? `1px dashed ${accent}` : undefined,
              }}
              aria-pressed={isSelected}
            >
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
