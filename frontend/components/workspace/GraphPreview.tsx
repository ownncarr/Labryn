'use client';

/**
 * The two graphs, rendered as something a person can read.
 *
 * WHY NOT A NODE-LINK DIAGRAM. Two reasons, and the second is the real one.
 * The sidebar is a narrow column and a force-directed blob is illegible in it.
 * But more importantly, an arrow between two columns READS AS MECHANISM
 * whatever the label on it says, and this product measures association and
 * refuses to claim cause — `graph.CAUSAL_EDGE_KINDS` is empty by construction
 * for exactly that reason. Drawing the arrows anyway would put back in the UI
 * the claim the engine declines to make. A tiered list says more, more
 * honestly, in less space.
 *
 * THE RANKING IS NOT RE-DERIVED HERE. `dependency_graph.to_dict()` writes its
 * own `drivers` into the file, because the tiering is a JUDGEMENT — what was
 * measured about an edge outranks how big it is — and a second copy of that
 * judgement in another language is the drift this codebase keeps paying for.
 * This component displays what the engine decided; it decides nothing.
 *
 * AND THE CAVEAT TRAVELS WITH THE ROW. `whyNotCausal` is rendered per item,
 * not as a footnote or a tooltip, because legends are not read and a tooltip
 * is not read either. It is the sentence the measuring module itself wrote.
 */
import React from 'react';
import { AlertTriangle, Ban, Check, CircleHelp, Minus } from 'lucide-react';

/** One row of `drivers`, as `dependency_graph.drivers_of` writes it. */
interface Driver {
  column: string;
  relation: string;
  strength: number | null;
  n?: number | null;
  conditionedOn?: string[];
  actionable?: boolean | null;
  whyNotCausal?: string;
  usable?: boolean;
}

interface GraphBody {
  nodes?: { id: string; kind: string; label?: string; attrs?: Record<string, unknown> }[];
  edges?: { source: string; target: string; kind: string }[];
  counts?: { nodes: number; edges: number };
  targets?: string[];
  drivers?: Record<string, Driver[]>;
  usableDrivers?: Record<string, string[]>;
  unanswered?: string[];
  unusedSources?: string[];
}

/**
 * How each tier reads. Ordered as the engine orders them, and each carries the
 * SENTENCE a reader needs rather than a colour they have to decode.
 */
const TIERS: Record<string, { label: string; tone: string; icon: React.ReactNode }> = {
  survives_conditioning: {
    label: 'held up when other columns were held fixed',
    tone: 'var(--positive, #1a7f5a)',
    icon: <Check className="h-3 w-3" aria-hidden />,
  },
  associates_with: {
    label: 'moves with it — nothing has been held fixed',
    tone: 'var(--text-secondary)',
    icon: <Minus className="h-3 w-3" aria-hidden />,
  },
  precedes: {
    label: 'comes first in time — ordering, not cause',
    tone: 'var(--text-secondary)',
    icon: <Minus className="h-3 w-3" aria-hidden />,
  },
  vanishes_under_conditioning: {
    label: 'checked, and it was not real',
    tone: 'var(--text-muted)',
    icon: <Ban className="h-3 w-3" aria-hidden />,
  },
  leaks_into: {
    label: 'downstream of the target — cannot be a handle',
    tone: 'var(--caution)',
    icon: <AlertTriangle className="h-3 w-3" aria-hidden />,
  },
  suspected_leak: {
    label: 'almost perfect — probably the target restated',
    tone: 'var(--caution)',
    icon: <AlertTriangle className="h-3 w-3" aria-hidden />,
  },
  unusable: {
    label: 'quarantined — constant, or a row identifier',
    tone: 'var(--text-muted)',
    icon: <Ban className="h-3 w-3" aria-hidden />,
  },
};

const NODE_KINDS: Record<string, string> = {
  intent: 'asked',
  goal: 'wants',
  question: 'asked itself',
  hypothesis: 'proposed',
  test: 'tested',
  finding: 'found',
  claim: 'read elsewhere',
  source: 'source',
  artifact: 'built',
};

/** The `.labrynn` envelope's body, or null when it is not one. */
function parseBody(content: string): GraphBody | null {
  try {
    const raw = JSON.parse(content);
    const body = raw && typeof raw === 'object' && 'body' in raw ? raw.body : raw;
    return body && typeof body === 'object' ? (body as GraphBody) : null;
  } catch {
    return null;
  }
}

const DependencyView: React.FC<{ body: GraphBody }> = ({ body }) => {
  const [openRow, setOpenRow] = React.useState<string | null>(null);
  const targets = body.targets ?? [];

  if (targets.length === 0) {
    return (
      <p className="t-sm text-[var(--text-muted)]">
        {body.counts?.edges
          ? `${body.counts.edges} measured relation(s), but nothing has been named as the ` +
            'thing to move — so there is nothing to rank them against yet.'
          : 'Nothing measured yet. This is not the finding that the columns are unrelated; ' +
            'nothing has looked.'}
      </p>
    );
  }

  return (
    <div className="space-y-3">
      {targets.map((target) => {
        const drivers = body.drivers?.[target] ?? [];
        const usable = body.usableDrivers?.[target] ?? [];
        return (
          <div key={target}>
            <p className="t-sm mb-1.5 text-[var(--text-secondary)]">
              What bears on <span className="t-mono text-[var(--accent)]">{target}</span>
            </p>

            {drivers.length > 0 && usable.length === 0 && (
              // A ranking whose every entry is disqualified is not a ranking.
              // Saying so is the finding; showing an ordered list invites
              // acting on whichever bad option happens to sit at the top.
              <p
                className="t-sm mb-1.5 rounded-[var(--radius)] px-1.5 py-1"
                style={{ color: 'var(--caution)', background: 'var(--surface-hover)' }}
              >
                No usable handle found. Every column measured against{' '}
                <span className="t-mono">{target}</span> is disqualified — leaked,
                quarantined, or checked and found not real. Read this as a finding, not
                as an order.
              </p>
            )}

            <ul className="space-y-1">
              {drivers.map((d) => {
                const tier = TIERS[d.relation] ?? {
                  label: d.relation.replace(/_/g, ' '),
                  tone: 'var(--text-secondary)',
                  icon: <CircleHelp className="h-3 w-3" aria-hidden />,
                };
                const key = `${target}:${d.column}`;
                const isOpen = openRow === key;
                return (
                  <li key={key}>
                    <button
                      type="button"
                      onClick={() => setOpenRow(isOpen ? null : key)}
                      aria-expanded={isOpen}
                      className="flex w-full items-start gap-1.5 rounded-[var(--radius)] px-1.5 py-1 text-left hover:bg-[var(--surface-hover)]"
                    >
                      <span className="mt-0.5 shrink-0" style={{ color: tier.tone }}>
                        {tier.icon}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="t-mono block truncate text-[var(--text-secondary)]">
                          {d.column}
                        </span>
                        <span className="t-sm block" style={{ color: tier.tone }}>
                          {tier.label}
                        </span>
                        {d.conditionedOn && d.conditionedOn.length > 0 && (
                          <span className="t-sm block text-[var(--text-faint)]">
                            held fixed: {d.conditionedOn.join(', ')}
                          </span>
                        )}
                      </span>
                      {d.strength != null && (
                        <span className="t-mono shrink-0 tabular-nums text-[var(--text-faint)]">
                          {d.strength.toFixed(2)}
                        </span>
                      )}
                    </button>
                    {isOpen && (
                      <div className="mt-0.5 ml-5 space-y-1 border-l border-[var(--line-faint)] pl-2">
                        {d.whyNotCausal && (
                          <p className="t-sm text-[var(--text-muted)]">{d.whyNotCausal}</p>
                        )}
                        <p className="t-sm text-[var(--text-faint)]">
                          {d.n != null ? `measured over ${d.n.toLocaleString()} rows · ` : ''}
                          {d.actionable == null
                            ? 'nobody has said whether this can be changed'
                            : d.actionable
                              ? 'you said this can be changed'
                              : 'you said this cannot be changed'}
                        </p>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </div>
  );
};

const KnowledgeView: React.FC<{ body: GraphBody }> = ({ body }) => {
  const nodes = body.nodes ?? [];
  const unanswered = new Set(body.unanswered ?? []);
  const order = ['intent', 'goal', 'question', 'hypothesis', 'test', 'finding', 'claim', 'artifact'];
  const grouped = order
    .map((kind) => ({ kind, items: nodes.filter((n) => n.kind === kind) }))
    .filter((g) => g.items.length > 0);

  if (grouped.length === 0) {
    return (
      <p className="t-sm text-[var(--text-muted)]">
        Nothing recorded yet. This fills in as the conversation goes.
      </p>
    );
  }

  return (
    <div className="space-y-2">
      {grouped.map(({ kind, items }) => (
        <div key={kind}>
          <p className="t-mono uppercase tracking-wide text-[var(--text-faint)]">
            {NODE_KINDS[kind] ?? kind}
          </p>
          <ul className="space-y-0.5">
            {items.map((n) => {
              const open = kind === 'question' && unanswered.has(n.label ?? '');
              return (
                <li key={n.id} className="t-sm flex items-start gap-1.5 px-1">
                  <span className="min-w-0 flex-1 text-[var(--text-secondary)]">
                    {n.label || n.id}
                  </span>
                  {open && (
                    // The single most useful thing this graph surfaces: in any
                    // flat record an answered and an unanswered question look
                    // identical.
                    <span
                      className="t-sm shrink-0"
                      style={{ color: 'var(--caution)' }}
                      title="raised and never answered"
                    >
                      unanswered
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      {(body.unusedSources ?? []).length > 0 && (
        <p className="t-sm text-[var(--text-faint)]">
          Fetched and never used: {(body.unusedSources ?? []).join(', ')}
        </p>
      )}
    </div>
  );
};

export const GraphPreview: React.FC<{ kind: string; content: string }> = ({ kind, content }) => {
  const body = React.useMemo(() => parseBody(content), [content]);

  if (!body) {
    // An unreadable file is not an empty one, and must not render as one.
    return (
      <p className="t-sm" style={{ color: 'var(--caution)' }}>
        This graph file could not be read as one. It is on disk and unread, not empty.
      </p>
    );
  }

  return (
    <div className="space-y-2">
      {kind === 'dependency_graph' ? (
        <DependencyView body={body} />
      ) : (
        <KnowledgeView body={body} />
      )}
      <p className="t-sm border-t border-[var(--line-faint)] pt-1.5 text-[var(--text-faint)]">
        {kind === 'dependency_graph'
          ? 'These columns move together. Nothing here has changed a column and watched ' +
            'what happened, so none of it is a claim about cause.'
          : 'How this investigation got from what you asked to what it reported.'}
      </p>
    </div>
  );
};

export default GraphPreview;
