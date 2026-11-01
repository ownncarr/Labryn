'use client';

/**
 * One open file, in the editor area.
 *
 * WHY A TAB AND NOT AN EXPANDER. Files used to open inline in the rail: a
 * 17rem column showing a fragment of a 53KB evidence ledger, with the file
 * list pushed down out of view. That is a preview, not a reading surface, and
 * research state is meant to be read — it is the record a user checks a
 * conclusion against.
 *
 * THE REFUSAL IS THE PRODUCT'S SENTENCE, NOT THE STATUS CODE. `.labrynn` files
 * are deliberately not exportable, and the rail reported that as
 * "That file could not be read (HTTP 403)" — which reads as a fault in the
 * product rather than a decision by it. The server already answers with a
 * written reason; this shows that, and says plainly that the file is readable
 * here even though it does not leave.
 */

import React, { useEffect, useState } from 'react';
import Image from 'next/image';
import { AlertTriangle, Loader2, Lock } from 'lucide-react';

import { BACKEND, fetchWorkspaceFileAPI, type OpenFile } from '@/lib/api';
import { GraphPreview } from '@/components/workspace/GraphPreview';
import { DataTable, parseTable } from '@/components/workspace/DataTable';

/** Delimited data, when the file is that. The parse is tried only on files
 *  whose name says so; a `.txt` that happens to contain commas is text. */
const TABULAR = /\.(csv|tsv)$/i;

/** A `.labrynn` envelope, when the file is one. Rendering the raw JSON of a
 *  graph is showing somebody the source of a picture. */
function graphKind(name: string): 'knowledge' | 'dependency' | null {
  if (name.startsWith('knowledge_graph')) return 'knowledge';
  if (name.startsWith('dependency_graph')) return 'dependency';
  return null;
}

/** Pretty-print an envelope, and leave anything else exactly as it came.
 *  A file the user opens to CHECK something must not be reformatted into
 *  something they have to trust was equivalent. */
function present(text: string): string {
  const trimmed = text.trimStart();
  if (!trimmed.startsWith('{') && !trimmed.startsWith('[')) return text;
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
}

export const FileViewer: React.FC<{ projectId: string; file: OpenFile }> = ({
  projectId,
  file,
}) => {
  const [text, setText] = useState<string | null>(null);
  const [truncated, setTruncated] = useState(false);
  const [agentAuthored, setAgentAuthored] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (/\.(pdf|png)$/i.test(file.name)) return;
    // Keyed by path (below), so a NEW file gets a fresh component rather than
    // this one clearing its own state synchronously — which is a second render
    // before the fetch has said anything, and is what the lint rule is about.
    const reader = /\.docx$/i.test(file.name)
      ? fetch(`${BACKEND}/api/workspace/${projectId}/document-text?path=${encodeURIComponent(file.path)}`)
          .then(async (response) => {
            if (!response.ok) throw new Error(`This document could not be read (HTTP ${response.status}).`);
            return response.json() as Promise<{ content: string; truncated: boolean; agentAuthored?: boolean }>;
          })
      : fetchWorkspaceFileAPI(projectId, file.path);
    reader
      .then((f) => {
        if (cancelled) return;
        setError(null);
        setText(f.content);
        setTruncated(f.truncated);
        setAgentAuthored(Boolean(f.agentAuthored));
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      cancelled = true;
    };
  }, [projectId, file.path, file.name]);

  if (/\.pdf$/i.test(file.name)) {
    return (
      <div className="min-h-0 flex-1 bg-[var(--surface-1)]">
        <iframe
          title={file.name}
          src={`${BACKEND}/api/workspace/${projectId}/paper?path=${encodeURIComponent(file.path)}`}
          className="h-full w-full border-0"
        />
      </div>
    );
  }

  if (/\.png$/i.test(file.name)) {
    return (
      <div className="relative min-h-0 flex-1 bg-[var(--surface-1)]">
        <Image
          unoptimized
          fill
          sizes="100vw"
          src={`${BACKEND}/api/workspace/${projectId}/plot?path=${encodeURIComponent(file.path)}`}
          alt={file.name}
          className="object-contain p-4"
        />
      </div>
    );
  }

  if (error) {
    // The server's own sentence. It explains a decision, so it is shown as one
    // — a lock rather than a warning triangle, which is what a fault looks like.
    const refused = /not exportable|pipeline internals/i.test(error);
    return (
      <div className="empty-state">
        <span className="empty-state-glyph">
          {refused ? (
            <Lock className="h-5 w-5" strokeWidth={1.5} />
          ) : (
            <AlertTriangle className="h-5 w-5" strokeWidth={1.5} />
          )}
        </span>
        <span className="empty-state-title">
          {refused ? 'This one stays in the harness' : 'That file could not be read'}
        </span>
        <p className="empty-state-body">{error}</p>
      </div>
    );
  }

  if (text === null) {
    return (
      <div className="empty-state">
        <Loader2 className="h-5 w-5 animate-spin text-[var(--text-faint)]" strokeWidth={1.5} />
        <p className="empty-state-body">Reading {file.name}.</p>
      </div>
    );
  }

  const kind = graphKind(file.name);
  const authorshipNotice = agentAuthored ? (
    <p className="t-xs shrink-0 border-b border-[var(--line-faint)] px-3 py-2 text-[var(--text-secondary)]">
      Agent-authored file. Its contents are not independently verified by being saved here.
    </p>
  ) : null;
  if (kind) {
    return (
      <div className="min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-hidden p-3">
        {authorshipNotice}
        <GraphPreview kind={kind} content={text} />
        <details className="mt-3 rounded-[var(--radius)] border border-[var(--line-faint)]">
          <summary className="t-xs cursor-pointer px-3 py-2 text-[var(--text-secondary)]">
            Read the recorded contents
          </summary>
          <pre className="t-xs max-h-[40rem] overflow-y-auto overflow-x-hidden whitespace-pre-wrap [overflow-wrap:anywhere] border-t border-[var(--line-faint)] p-3 font-mono text-[var(--text-secondary)]">
            {present(text)}
          </pre>
          {truncated && (
            <p className="t-2xs border-t border-[var(--line-faint)] px-3 py-2 text-[var(--text-faint)]">
              This is the beginning of the file; the viewer did not read all of it.
            </p>
          )}
        </details>
      </div>
    );
  }

  // A CSV IS A TABLE, not a monospace block of commas. `parseTable` returns
  // null for anything that is not a rectangle, and that falls through to the
  // bytes below — a table with silently dropped cells is the worse failure.
  const table = TABULAR.test(file.name) ? parseTable(text, file.name) : null;
  if (table) {
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        {authorshipNotice}
        <DataTable data={table} name={file.name} />
        {truncated && (
          <p className="t-2xs shrink-0 border-t border-[var(--line-faint)] px-3 py-2 text-[var(--text-faint)]">
            This is the beginning of the file — it is longer than the viewer shows, so the
            row count above is a floor.
          </p>
        )}
      </div>
    );
  }

  return (
    <div className="min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
      {authorshipNotice}
      <pre className="t-xs whitespace-pre-wrap [overflow-wrap:anywhere] p-3 font-mono text-[var(--text-secondary)]">
        {present(text)}
      </pre>
      {truncated && (
        // Said, not silently cut. A reader checking a figure against a ledger
        // has to know the ledger did not end where the screen did.
        <p className="t-2xs border-t border-[var(--line-faint)] px-3 py-2 text-[var(--text-faint)]">
          This is the beginning of the file — it is longer than the viewer shows.
        </p>
      )}
    </div>
  );
};

export default FileViewer;
