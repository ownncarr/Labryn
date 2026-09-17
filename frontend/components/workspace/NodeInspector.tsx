'use client';

/**
 * Click a node; say what it should do.
 *
 * This is the panel the whole editor exists for: the instruction, the intent,
 * the links, and which model a node should use all get written HERE, into
 * `note`, and the agent reads them when it turns the design into steps.
 *
 * What it deliberately does not offer:
 *
 * * **The argument values.** `_public_node` strips them and sends `argNames`,
 *   because a compute node's args are generated Python and Labrynn never shows
 *   the user generated code. So arguments are listed by NAME, and what is
 *   missing is read off `problems` — the capability's own schema wrote those
 *   sentences.
 * * **Changing the kind.** The server refuses it, and correctly: kind decides
 *   which capabilities are legal and which args are required, so changing it in
 *   place would leave the capability and args already on the node invalid. The
 *   panel says that rather than showing a control that 400s.
 * * **A capability the kind may not run.** The palette is the server's
 *   `kinds` map, and an entry the runtime cannot execute yet is shown with the
 *   engine's own reason rather than silently offered.
 */

import React, { useEffect, useState } from 'react';
import { Loader2, Trash2 } from 'lucide-react';

import type { GraphEnvelope, GraphNode, NodeEdit } from '@/lib/graph';

interface Props {
  data: GraphEnvelope;
  node: GraphNode;
  busy: boolean;
  /** Rejected writes arrive as the engine's own sentence — "a 'shape' node
   *  cannot be first: it has nothing to work on" IS the product. */
  refusal: string | null;
  onSave: (edit: NodeEdit) => void;
  onDelete: () => void;
  onConnect: () => void;
  connecting: boolean;
  /** Say what this node should do, in words. Resolves with the model's reply
   *  and which fields it actually moved. */
  onInstruct: (message: string) => Promise<{ reply: string; changed: string[] }>;
}

/** Problems that name THIS node. `validate()` writes `node 'spot' (…)` and
 *  quotes the id, so the match is on the quoted id and not on a substring of
 *  the title, which can be any words at all. */
function problemsFor(problems: string[], id: string): string[] {
  return problems.filter((p) => p.includes(`'${id}'`) || p.includes(`"${id}"`));
}

export const NodeInspector: React.FC<Props> = ({
  data,
  node,
  busy,
  refusal,
  onSave,
  onDelete,
  onConnect,
  connecting,
  onInstruct,
}) => {
  const [ask, setAsk] = useState('');
  const [asking, setAsking] = useState(false);
  const [said, setSaid] = useState<{ reply: string; changed: string[] } | null>(null);

  const send = async () => {
    const message = ask.trim();
    if (!message) return;
    setAsking(true);
    try {
      const out = await onInstruct(message);
      setSaid(out);
      // Cleared only on success: a failed send leaves the words in the box so
      // the user can retry without retyping them.
      setAsk('');
    } finally {
      setAsking(false);
    }
  };

  const [title, setTitle] = useState(node.title);
  const [capability, setCapability] = useState(node.capability);
  const [note, setNote] = useState(node.note);
  const [ownInput, setOwnInput] = useState(node.ownInput);

  // Re-seed when a different node is selected, or when the server hands back a
  // node that differs from what was typed — the agent edits this same draft
  // through the design conversation while this panel is open.
  useEffect(() => {
    setTitle(node.title);
    setCapability(node.capability);
    setNote(node.note);
    setOwnInput(node.ownInput);
  }, [node.id, node.title, node.capability, node.note, node.ownInput]);

  // A DIFFERENT NODE IS A DIFFERENT CONVERSATION. Without this, selecting the
  // next node kept the last one's reply under the box, describing a change
  // made somewhere else.
  useEffect(() => {
    setSaid(null);
    setAsk('');
  }, [node.id]);

  const palette = data.kinds[node.kind] ?? [];
  const chosen = palette.find((p) => p.capability === capability);
  const mine = problemsFor(data.problems, node.id);
  const dirty =
    title !== node.title ||
    capability !== node.capability ||
    note !== node.note ||
    ownInput !== node.ownInput;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="pane-header flex shrink-0 items-center gap-2">
        <span className="t-sm font-medium text-[var(--text-secondary)]">Node</span>
        <span className="t-2xs font-mono text-[var(--text-faint)]">{node.id}</span>
        {busy && <Loader2 className="h-3 w-3 animate-spin text-[var(--text-faint)]" />}
        <button
          onClick={onDelete}
          className="chip-quiet ml-auto"
          title="Remove this node"
          disabled={busy}
        >
          <Trash2 className="h-3 w-3" strokeWidth={1.5} />
        </button>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3">
        {refusal && (
          <p className="t-2xs rounded-[var(--radius-sm)] border border-[var(--over-line)] bg-[var(--over-dim)] p-2 text-[var(--over)]">
            {refusal}
          </p>
        )}

        {mine.length > 0 && (
          <div>
            <p className="t-2xs pb-1 text-[var(--caution)]">What is still wrong with it</p>
            <ul className="flex flex-col gap-1">
              {mine.map((p) => (
                <li key={p} className="t-2xs text-[var(--text-muted)]">
                  {p}
                </li>
              ))}
            </ul>
          </div>
        )}

        <label className="flex flex-col gap-1">
          <span className="t-2xs text-[var(--text-faint)]">Title</span>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="input-quiet t-sm"
            placeholder="What this step is"
          />
        </label>

        <div className="flex flex-col gap-1">
          <span className="t-2xs text-[var(--text-faint)]">
            Kind — fixed. Delete and re-add to change it.
          </span>
          <span className="t-sm font-mono text-[var(--text-muted)]">{node.kind}</span>
        </div>

        <label className="flex flex-col gap-1">
          <span className="t-2xs text-[var(--text-faint)]">Runs</span>
          <select
            value={capability}
            onChange={(e) => setCapability(e.target.value)}
            className="input-quiet t-sm"
          >
            <option value="">— not chosen yet —</option>
            {palette.map((p) => (
              <option key={p.capability} value={p.capability}>
                {p.capability}
                {p.runnable ? '' : ' (cannot run yet)'}
              </option>
            ))}
          </select>
          {/* The engine's own sentence, not a generic warning. A control that
              will refuse must say why before it is used, not after. */}
          {chosen && !chosen.runnable && (
            <span className="t-2xs text-[var(--caution)]">{chosen.reason}</span>
          )}
        </label>

        <label className="flex flex-col gap-1">
          <span className="t-2xs text-[var(--text-faint)]">
            Instruction — what this node should do, which links to read, which model to
            use. The agent reads this when it builds the step.
          </span>
          <textarea
            value={note}
            onChange={(e) => setNote(e.target.value)}
            rows={5}
            className="input-quiet t-sm resize-y"
            placeholder="e.g. Read the daily close from the two links below and align it to month end. Use the churn model saved as mdl-3."
          />
        </label>

        {/* Only offered when the capability HAS a dataset argument. On a
            capability that takes no dataset, `ownInput` is a switch that
            records a value nothing reads — and this codebase calls a
            decorative setting "a lie with a checkbox next to it". */}
        {node.datasetArg && (
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              checked={ownInput}
              onChange={(e) => setOwnInput(e.target.checked)}
              className="mt-0.5"
            />
            <span className="t-2xs text-[var(--text-muted)]">
              Reads its own input per run, rather than the one file the run was given.
              {node.pinnedInput && (
                <>
                  {' '}
                  <span className="text-[var(--over)]">
                    This node currently names a file by hand, which the run refuses.
                  </span>
                </>
              )}
            </span>
          </label>
        )}

        <div className="flex flex-col gap-1">
          <span className="t-2xs text-[var(--text-faint)]">
            Arguments — names only. Values are generated code and never leave the
            harness.
          </span>
          <div className="flex flex-wrap gap-1">
            {node.argNames.length ? (
              node.argNames.map((a) => (
                <span key={a} className="tag">
                  {a}
                </span>
              ))
            ) : (
              <span className="t-2xs text-[var(--text-faint)]">none set</span>
            )}
          </div>
        </div>

        <div className="flex flex-col gap-1">
          <span className="t-2xs text-[var(--text-faint)]">Consumes</span>
          <div className="flex flex-wrap items-center gap-1">
            {node.needs.length ? (
              node.needs.map((d) => (
                <span key={d} className="tag font-mono">
                  {d}
                </span>
              ))
            ) : (
              <span className="t-2xs text-[var(--text-faint)]">nothing yet</span>
            )}
            <button onClick={onConnect} className="chip-quiet t-2xs" disabled={busy}>
              {connecting ? 'pick the source node…' : 'connect an input'}
            </button>
          </div>
        </div>
      </div>

      {/* TELL IT WHAT THIS NODE IS FOR.
          The panel above requires you to already know which capability you
          want and what it is called. This is the same edit in your own words —
          and it is the same write: the model proposes fields, the server
          applies them through `node.validate()` exactly as the panel does, so
          nothing can be set here that could not be set above. */}
      <div className="shrink-0 border-t border-[var(--line-faint)] p-2">
        {said && (
          <div className="mb-2">
            <p className="t-xs text-[var(--text-secondary)]">{said.reply}</p>
            <div className="mt-1 flex flex-wrap gap-1">
              {said.changed.length ? (
                // WHAT MOVED, named. A panel that silently redraws makes the
                // reader diff it by eye against their memory of it.
                said.changed.map((f) => (
                  <span key={f} className="tag tag-measured font-mono">
                    {f}
                  </span>
                ))
              ) : (
                <span className="tag">nothing changed</span>
              )}
            </div>
          </div>
        )}
        <div className="inset-well flex items-center gap-1">
          <input
            value={ask}
            onChange={(e) => setAsk(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && ask.trim() && !asking) {
                e.preventDefault();
                void send();
              }
            }}
            placeholder="Tell Labrynn what this node should do…"
            disabled={busy || asking}
            className="t-sm min-w-0 flex-1 bg-transparent px-2 py-1.5 text-[var(--text-primary)] outline-none placeholder:text-[var(--text-faint)]"
          />
          <button
            onClick={() => void send()}
            disabled={!ask.trim() || busy || asking}
            className="chip-quiet t-2xs mr-1 shrink-0"
          >
            {asking ? '…' : 'Send'}
          </button>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2 border-t border-[var(--line-faint)] p-2">
        <button
          onClick={() => onSave({ title, capability, note, ownInput })}
          disabled={!dirty || busy}
          className="chip-quiet t-sm"
        >
          Save
        </button>
        {dirty && <span className="t-2xs text-[var(--text-faint)]">unsaved</span>}
      </div>
    </div>
  );
};

export default NodeInspector;
