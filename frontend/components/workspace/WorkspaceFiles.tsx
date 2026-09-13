'use client';

/**
 * The workspace, as files.
 *
 * A workspace used to be a label on a row: the user saw a chat transcript and
 * had to take it on trust that anything had been recorded. For a product whose
 * claim is that its conclusions can be checked, state the reader cannot see is
 * state the reader cannot check.
 *
 * So the research state is written to `.labrynn` files next to the data, and
 * this renders them. Two rules it follows and does not re-derive:
 *
 *   EXPORTABILITY IS THE SERVER'S ANSWER. `folder.exportable` is read, never
 *   inferred from the folder name or the suffix. The rule lives in
 *   `boundaries.export_lane`; a copy here would drift, and the way it would
 *   drift is a download button that 403s.
 *
 *   ORDER IS THE SERVER'S ANSWER. Research state comes first and its files
 *   arrive in reading order — what was asked, what the data is, what was
 *   decided, what was found. Sorting here would tell the story backwards.
 */
import React from 'react';
import { FileText, Database, Lock, Loader2, ChevronRight } from 'lucide-react';

import {
  fetchWorkspaceFilesAPI,
  fetchWorkspaceFileAPI,
  type WorkspaceFolder,
} from '@/lib/api';
import { GraphPreview } from './GraphPreview';

const LABRYNN = '.labrynn';

/** Bytes, at the precision a person reads. */
function size(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const WorkspaceFiles: React.FC<{
  projectId: string;
  /** Bumped by the caller when a run advances, so the tree refetches. */
  revision?: number;
}> = ({ projectId, revision = 0 }) => {
  const [tree, setTree] = React.useState<WorkspaceFolder[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [open, setOpen] = React.useState<string | null>(null);
  const [preview, setPreview] = React.useState<{
    path: string;
    content: string;
    truncated: boolean;
  } | null>(null);
  const [previewError, setPreviewError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let cancelled = false;
    setError(null);
    fetchWorkspaceFilesAPI(projectId)
      .then((t) => !cancelled && setTree(t))
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      cancelled = true;
    };
  }, [projectId, revision]);

  const show = React.useCallback(
    async (path: string) => {
      if (open === path) {
        setOpen(null);
        setPreview(null);
        return;
      }
      setOpen(path);
      setPreview(null);
      setPreviewError(null);
      try {
        const f = await fetchWorkspaceFileAPI(projectId, path);
        setPreview({ path, content: f.content, truncated: f.truncated });
      } catch (e) {
        setPreviewError(e instanceof Error ? e.message : String(e));
      }
    },
    [projectId, open],
  );

  if (error) {
    // An unread tree and an empty one are different facts, and a workspace
    // with files in it must never render as one with none.
    return (
      <p className="t-sm px-1" style={{ color: 'var(--caution)' }}>
        {error} This list is unread, not empty.
      </p>
    );
  }
  if (tree === null) {
    return (
      <p className="t-sm flex items-center gap-2 px-1 text-[var(--text-muted)]">
        <Loader2 className="h-3 w-3 animate-spin" />
        Reading the workspace…
      </p>
    );
  }

  const populated = tree.filter((f) => f.files.length > 0);
  if (populated.length === 0) {
    return (
      <p className="t-sm px-1 text-[var(--text-muted)]">
        Nothing written yet. Files appear here as the investigation runs.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      {populated.map((folder) => (
        <section key={folder.folder}>
          <h4 className="t-mono mb-1 flex items-center gap-1.5 px-1 uppercase tracking-wide text-[var(--text-faint)]">
            {folder.folder}
            {!folder.exportable && (
              <span title="Stays in Labrynn — your data and results download normally">
                <Lock className="h-3 w-3" aria-label="not downloadable" />
              </span>
            )}
          </h4>
          <ul className="space-y-px">
            {folder.files.map((file) => {
              const isState = file.name.endsWith(LABRYNN);
              const isOpen = open === file.path;
              return (
                <li key={file.path}>
                  <button
                    type="button"
                    onClick={() => show(file.path)}
                    aria-expanded={isOpen}
                    className="t-sm flex w-full items-center gap-1.5 rounded-[var(--radius)] px-1.5 py-1 text-left hover:bg-[var(--surface-hover)]"
                  >
                    <ChevronRight
                      className={`h-3 w-3 shrink-0 text-[var(--text-faint)] transition-transform ${
                        isOpen ? 'rotate-90' : ''
                      }`}
                    />
                    {isState ? (
                      <FileText className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
                    ) : (
                      <Database className="h-3.5 w-3.5 shrink-0 text-[var(--text-faint)]" />
                    )}
                    <span className="truncate text-[var(--text-secondary)]">{file.name}</span>
                    <span className="t-mono ml-auto shrink-0 text-[var(--text-faint)]">
                      {size(file.size)}
                    </span>
                  </button>

                  {isOpen && (
                    <div className="mt-1 mb-2 ml-4 rounded-[var(--radius)] border border-[var(--line-faint)] p-2">
                      {previewError ? (
                        <p className="t-sm" style={{ color: 'var(--caution)' }}>
                          {previewError}
                        </p>
                      ) : preview?.path !== file.path ? (
                        <p className="t-sm flex items-center gap-2 text-[var(--text-muted)]">
                          <Loader2 className="h-3 w-3 animate-spin" />
                          Reading…
                        </p>
                      ) : (
                        <>
                          {file.kind === 'dependency_graph' ||
                          file.kind === 'knowledge_graph' ? (
                            // A graph shown as JSON is a graph nobody reads.
                            // `GraphPreview` renders what the ENGINE decided —
                            // it re-derives nothing, because the tiering is a
                            // judgement and a second copy of it here would be
                            // the one that drifts.
                            <div className="max-h-72 overflow-auto">
                              <GraphPreview kind={file.kind} content={preview.content} />
                            </div>
                          ) : (
                            <pre className="t-mono max-h-72 overflow-auto whitespace-pre-wrap break-words text-[var(--text-secondary)]">
                              {preview.content}
                            </pre>
                          )}
                          {preview.truncated && (
                            <p className="t-sm mt-1 text-[var(--text-faint)]">
                              Shown to the preview limit — this file continues.
                            </p>
                          )}
                        </>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
};

export default WorkspaceFiles;
