'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Database,
  Upload,
  Download,
  FileSpreadsheet,
  Loader2,
  AlertTriangle,
  FileText,
  RefreshCw,
  Inbox,
  Lock,
} from 'lucide-react';

import type { Listing, ProjectSource } from '@/lib/api';
import { BACKEND } from '@/lib/api';
import { useLabryn } from '@/lib/store';

type Tab = 'source' | 'upload' | 'download';

interface WorkspaceFile {
  name: string;
  path: string;
  size: number;
}
interface FolderNode {
  folder: string;
  files: WorkspaceFile[];
}

const API = BACKEND;

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * Extensions the harness refuses to hand over.
 *
 * `GET /download` answers HTTP 403 with a written sentence — the pipeline does
 * not leave Labrynn — and the UI offered a plain `<a download>` anyway, so the
 * browser silently saved a file named `r7_repro.py` containing that JSON. The
 * rule is the founder's, so it belongs in front of the click, with its reason.
 * ponytail: mirrored from the server's own guard; if that list grows, this one
 * has to follow, which is why the sentence names the rule rather than the list.
 */
const RUNNABLE = /\.(py|js|mjs|ts|jl|r|do|sh|bat|ps1|cmd|makefile|ya?ml)$/i;
const isRunnable = (name: string) => RUNNABLE.test(name) || /^makefile$/i.test(name);

const TABS: { id: Tab; label: string; icon: React.ElementType }[] = [
  { id: 'source', label: 'Source', icon: Database },
  { id: 'upload', label: 'Upload', icon: Upload },
  { id: 'download', label: 'Download', icon: Download },
];

export const SourcesPanel: React.FC = () => {
  const { activeProject, updateDataset } = useLabryn();
  const [tab, setTab] = useState<Tab>('source');
  const [tree, setTree] = useState<FolderNode[]>([]);
  /** Set when the tree could not be READ. "Nothing produced yet" and "I could
   *  not ask" are different facts; this panel used to print the first for both. */
  const [treeError, setTreeError] = useState<string | null>(null);
  const [loadingTree, setLoadingTree] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // The selected pill is one object that travels between tabs rather than
  // vanishing here and reappearing there — the eye keeps hold of it, so the
  // switch explains itself. Segments are equal-width, so its position is
  // index × 100% and needs no DOM measurement.
  // `direction` is captured at the moment of the switch so the incoming panel
  // enters from the side its tab sits on.
  const [direction, setDirection] = useState<'left' | 'right'>('right');
  const tabIndex = TABS.findIndex((t) => t.id === tab);
  const goToTab = (next: Tab) => {
    setDirection(TABS.findIndex((t) => t.id === next) >= tabIndex ? 'right' : 'left');
    setTab(next);
  };

  const projectId = activeProject?.id;
  const dataset = activeProject?.dataset ?? null;

  const [listing, setListing] = useState<Listing<ProjectSource> | null>(null);
  const sources = listing?.rows ?? [];

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    void (async () => {
      const { fetchProjectSourcesListing } = await import('@/lib/api');
      const result = await fetchProjectSourcesListing(projectId);
      if (!cancelled) setListing(result);
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId, dataset?.fileName, tab]);

  const loadTree = useCallback(async () => {
    if (!projectId) return;
    setLoadingTree(true);
    setTreeError(null);
    try {
      const res = await fetch(`${API}/api/workspace/${projectId}/files`);
      if (!res.ok) {
        setTree([]);
        setTreeError(
          res.status === 404
            ? 'This workspace no longer exists on the server.'
            : `The workspace could not be listed (HTTP ${res.status}).`
        );
        return;
      }
      setTree(await res.json());
    } catch {
      setTree([]);
      setTreeError(`Could not reach the harness on ${API}.`);
    } finally {
      setLoadingTree(false);
    }
  }, [projectId]);

  useEffect(() => {
    if (tab === 'download') void loadTree();
  }, [tab, loadTree, activeProject?.steps.length]);

  const upload = async (file: File | undefined | null) => {
    if (!file || !projectId) return;
    setUploading(true);
    setError(null);
    try {
      const { uploadDatasetToBackend } = await import('@/lib/api');
      const profile = await uploadDatasetToBackend(file, projectId);
      updateDataset(profile);
      goToTab('source');
    } catch (e) {
      // "is the backend running?" was appended to EVERY error, including a
      // clean HTTP 400 in which the harness had just told the user exactly what
      // was wrong with line 3 of their file. Blaming connectivity for an answer
      // is the empty-vs-failed confusion running backwards, and it sends the
      // reader to restart a server that is working perfectly.
      const status = (e as { status?: number } | null)?.status;
      setError(
        e instanceof Error
          ? status
            ? e.message
            : `${e.message} — is the backend running on ${API}?`
          : 'Upload failed.'
      );
      // A rejected file leaves the workspace on the Upload tab with the reason
      // in front of it, rather than switching to a Source tab that has nothing
      // to show. `goToTab('source')` only runs on success.
    } finally {
      setUploading(false);
    }
  };

  const enterClass = direction === 'right' ? 'animate-from-right' : 'animate-from-left';

  /** Is this tab showing a NOTICE rather than content?
   *
   *  `.empty-state` is `min-height: 100%` plus padding and vertically centred,
   *  so inside an `overflow-y-auto` region it produces a scrollbar for a pane
   *  that has nothing to scroll to — a scroll gesture that moves a sentence a
   *  few pixels and springs back. The scroll is right for a source LIST and
   *  wrong for "no source attached", so it is switched rather than removed. */
  const showingNotice =
    tab === 'source' && ((!!listing?.error && !dataset) || (!dataset && sources.length === 0));

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Tabs */}
      <div className="pane-header flex shrink-0 items-center">
        {/* w-fit + three 1fr tracks: every segment takes the width of the
            widest label, so the control has one repeating geometry and the
            pill's travel is index x 100%. */}
        <div
          className="tab-strip grid w-fit grid-cols-3"
          role="tablist"
          style={
            {
              '--tab-count': TABS.length,
              '--tab-index': tabIndex,
            } as React.CSSProperties
          }
        >
          <span className="tab-indicator" aria-hidden />
          {TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              role="tab"
              aria-selected={tab === id}
              onClick={() => goToTab(id)}
              data-active={tab === id}
              className="tab t-sm flex items-center justify-center gap-1 px-2 py-1"
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>
        {tab === 'download' && (
          <button
            onClick={() => void loadTree()}
            title="Refresh"
            className="btn-ghost animate-fade-in ml-auto p-1"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loadingTree ? 'animate-spin' : ''}`} />
          </button>
        )}
      </div>

      {/* `overflow-y-auto` stays in BOTH cases: `overflow-hidden` would clip the
          notice's own button in a short panel, which is worse than a scrollbar.
          Instead the notice is centred by this container and released from
          `.empty-state`'s `min-height: 100%`, so it takes its natural height
          and there is nothing to scroll — the bar disappears because the
          overflow is gone, not because scrolling was switched off. */}
      <div
        className={`min-h-0 flex-1 overflow-y-auto p-1 ${
          showingNotice ? 'flex items-center justify-center' : ''
        }`}
      >
        {error && (
          <div className="notice-warn animate-fade-in t-sm mb-2 px-2 py-2">
            <AlertTriangle className="mt-1 h-3.5 w-3.5 shrink-0 opacity-80" />
            <span>{error}</span>
          </div>
        )}

        {/* One keyed wrapper per tab: the panel enters from the side its tab
            sits on, so switching reads as movement along the strip. */}
        <div key={tab} className={`${enterClass} ${showingNotice ? 'w-full' : 'h-full'}`}>
          {/* -------------------------------------------------------------- */}
          {tab === 'source' &&
            (listing?.error && !dataset ? (
              <div className="empty-state empty-state--fit">
                <span className="empty-state-glyph">
                  <AlertTriangle className="h-4.5 w-4.5" strokeWidth={1.5} />
                </span>
                <span className="empty-state-title">Could not read the sources</span>
                <p className="empty-state-body">{listing.error}</p>
              </div>
            ) : !dataset && sources.length === 0 ? (
              <div className="empty-state empty-state--fit">
                <span className="empty-state-glyph">
                  <Database className="h-4.5 w-4.5" strokeWidth={1.5} />
                </span>
                <span className="empty-state-title">No source attached</span>
                <p className="empty-state-body">
                  Labrynn only reasons about data it has profiled. Attach a file and its
                  columns become available to the agent.
                </p>
                <button
                  onClick={() => goToTab('upload')}
                  className="raised t-sm mt-1 rounded-[var(--radius)] px-2 py-1 text-[var(--text-secondary)]"
                >
                  Upload a dataset
                </button>
              </div>
            ) : (
              <div className="space-y-2">
                {(sources.length > 1 || !dataset) && (
                  <div className="space-y-1">
                    <div className="t-eyebrow px-1 pb-1">Sources in this workspace</div>
                    {sources.map((src) => (
                      <div key={src.path} className="row-quiet ">
                        <div className="flex items-baseline gap-2">
                          <span className="t-sm truncate text-[var(--text-secondary)]">
                            {src.name}
                          </span>
                          <span className="t-mono min-w-0 flex-1 truncate text-[var(--text-faint)]">
                            {formatBytes(src.sizeBytes)}
                          </span>
                          {src.attached && (
                            <span className="t-2xs shrink-0 text-[var(--text-muted)]">
                              profiled
                            </span>
                          )}
                        </div>
                        {/* Origin, when there is one. A figure with no citable
                            source is not usable in a paper, and an uploaded file
                            having no URL is a different fact from an unknown
                            one — so this line is absent rather than empty. */}
                        {src.url && (
                          <div className="t-2xs mt-1 truncate font-mono text-[var(--text-faint)]">
                            {src.url}
                            {src.fetchedAt ? ` · fetched ${src.fetchedAt.slice(0, 16)}` : ''}
                            {src.licence ? ` · ${src.licence}` : ''}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {dataset && (
                <div className="raised flex items-center gap-2 rounded-[var(--radius)] px-2 py-2">
                  <FileSpreadsheet className="h-4 w-4 shrink-0 text-[var(--text-secondary)]" />
                  <div className="min-w-0 flex-1">
                    <div className="t-sm truncate text-[var(--text-primary)]">
                      {dataset.fileName}
                    </div>
                    {/* Defensive: the document-ingest path persists a profile
                        with none of these four fields, and `.toLocaleString()`
                        on undefined takes the whole panel down. A missing count
                        is shown as missing, never as zero. */}
                    <div className="t-mono text-[var(--text-muted)]">
                      {typeof dataset.rowCount === 'number'
                        ? `${dataset.rowCount.toLocaleString()} rows`
                        : 'row count not recorded'}
                      {typeof dataset.columnCount === 'number'
                        ? ` · ${dataset.columnCount} cols`
                        : ''}
                      {typeof dataset.fileSize === 'number'
                        ? ` · ${formatBytes(dataset.fileSize)}`
                        : ''}
                    </div>
                  </div>
                  {dataset.targetCandidate && (
                    <span className="t-mono shrink-0 rounded-[var(--radius-sm)] bg-[var(--surface-3)] px-1 py-1 text-[var(--text-secondary)]">
                      target: {dataset.targetCandidate}
                    </span>
                  )}
                </div>
                )}

                {/* Guarded on `dataset`, not on the file list. A file that
                    FAILED to profile still exists on disk, so `sources.length`
                    is non-zero and the empty state above is skipped — leaving
                    the header "COLUMNS THE AGENT CAN REFERENCE" standing over an
                    empty table with no way forward. There is always a way
                    forward now: the files are listed, and Upload is one press
                    away. */}
                {!dataset ? (
                  <div className="empty-state">
                    <span className="empty-state-glyph">
                      <Database className="h-4.5 w-4.5" strokeWidth={1.5} />
                    </span>
                    <span className="empty-state-title">Nothing profiled yet</span>
                    <p className="empty-state-body">
                      {sources.length === 1
                        ? 'The file above is in this workspace but has not been read into columns — profiling is what makes it referenceable.'
                        : 'These files are in this workspace but none has been read into columns yet.'}
                    </p>
                    <button
                      onClick={() => goToTab('upload')}
                      className="raised t-sm mt-1 rounded-[var(--radius)] px-2 py-1 text-[var(--text-secondary)]"
                    >
                      Upload a dataset
                    </button>
                  </div>
                ) : (
                <div>
                  <div className="t-eyebrow mb-1">Columns the agent can reference</div>
                  {/* Numeric columns are tabular so the null counts form a
                      straight edge — a column that jitters as values change
                      reads as unreliable data. */}
                  <div className="overflow-hidden rounded-[var(--radius)] border border-[var(--line-faint)]">
                    <table className="tabular w-full text-left">
                      <thead>
                        <tr className="bg-[var(--surface-1)]">
                          <th className="t-eyebrow px-2 py-1 font-semibold uppercase text-[var(--text-muted)]">
                            Column
                          </th>
                          <th className="t-eyebrow px-2 py-1 font-semibold uppercase text-[var(--text-muted)]">
                            Type
                          </th>
                          <th className="t-eyebrow px-2 py-1 text-right font-semibold uppercase text-[var(--text-muted)]">
                            Nulls
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {(dataset?.columns ?? []).map((c) => (
                          <tr
                            key={c.name}
                            className="border-t border-[var(--line-faint)] transition-colors hover:bg-[rgba(255,255,255,0.022)]"
                          >
                            <td className="t-xs max-w-0 truncate px-2 py-1 text-[var(--text-secondary)]">
                              {c.name}
                            </td>
                            <td className="t-mono px-2 py-1 text-[var(--text-muted)]">
                              {c.type}
                            </td>
                            <td className="t-mono px-2 py-1 text-right text-[var(--text-muted)]">
                              {c.nullCount}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
                )}
              </div>
            ))}

          {/* -------------------------------------------------------------- */}
          {tab === 'upload' && (
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                void upload(e.dataTransfer.files?.[0]);
              }}
              className={`flex h-full min-h-[160px] flex-col items-center justify-center gap-2 rounded-[var(--radius-lg)] border border-dashed p-5 text-center transition-[background-color,border-color,transform] duration-200 ${
                dragActive
                  ? 'scale-[1.01] border-[var(--accent)] bg-[var(--accent-dim)]'
                  : 'border-[var(--line-strong)]'
              }`}
            >
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,.tsv,.json,.jsonl,.parquet"
                className="hidden"
                onChange={(e) => void upload(e.target.files?.[0])}
              />
              {uploading ? (
                <>
                  <Loader2 className="h-5 w-5 animate-spin text-[var(--text-secondary)]" />
                  <span className="empty-state-title">Uploading and profiling…</span>
                  <p className="empty-state-body">
                    Reading types, ranges and null counts. Nothing is shown until it has
                    actually been measured.
                  </p>
                </>
              ) : (
                <>
                  <span className="empty-state-glyph">
                    <Upload className="h-4.5 w-4.5" strokeWidth={1.5} />
                  </span>
                  <span className="empty-state-title">
                    {dragActive ? 'Release to attach' : 'Drop a file here'}
                  </span>
                  <button
                    onClick={() => fileInputRef.current?.click()}
                    className="raised t-sm rounded-[var(--radius)] px-2 py-1 text-[var(--text-secondary)]"
                  >
                    Browse files
                  </button>
                  <p className="t-mono text-[var(--text-faint)]">
                    CSV · TSV · JSON · JSONL · Parquet
                  </p>
                </>
              )}
            </div>
          )}

          {/* -------------------------------------------------------------- */}
          {tab === 'download' &&
            (loadingTree ? (
              <div className="empty-state">
                <Loader2 className="h-4 w-4 animate-spin text-[var(--text-muted)]" />
              </div>
            ) : treeError ? (
              <div className="empty-state">
                <span className="empty-state-glyph">
                  <AlertTriangle className="h-4.5 w-4.5" strokeWidth={1.5} />
                </span>
                <span className="empty-state-title">Could not read the workspace</span>
                <p className="empty-state-body">
                  {treeError} Nothing here is missing — this list was never read.
                </p>
              </div>
            ) : tree.every((f) => f.files.length === 0) ? (
              <div className="empty-state">
                <span className="empty-state-glyph">
                  <Inbox className="h-4.5 w-4.5" strokeWidth={1.5} />
                </span>
                <span className="empty-state-title">Nothing produced yet</span>
                <p className="empty-state-body">
                  Datasets, plots and reports written by the sandbox land here the moment
                  a step produces one.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {tree.some((folder) => folder.files.some((f) => isRunnable(f.name))) && (
                  <p className="t-2xs text-[var(--text-faint)]">
                    Scripts are listed but not downloadable: the pipeline does not leave Labrynn
                    — it is saved here and re-run here. Your data, results, figures and reports
                    download normally.
                  </p>
                )}
                {tree
                  .filter((folder) => folder.files.length > 0)
                  .map((folder) => (
                    <div key={folder.folder}>
                      <div className="t-eyebrow mb-1">{folder.folder}</div>
                      <div className="space-y-1">
                        {folder.files.map((f) =>
                          isRunnable(f.name) ? (
                            <div
                              key={f.path}
                              title="The pipeline stays in the harness"
                              className="flex items-center gap-2 px-2 py-2 opacity-55"
                            >
                              <Lock className="h-3.5 w-3.5 shrink-0 text-[var(--text-faint)]" />
                              <span className="t-sm min-w-0 flex-1 truncate text-[var(--text-muted)]">
                                {f.name}
                              </span>
                              <span className="t-2xs shrink-0 text-[var(--text-faint)]">
                                stays in the harness
                              </span>
                            </div>
                          ) : (
                            <a
                              key={f.path}
                              href={`${API}/api/workspace/${projectId}/download?path=${encodeURIComponent(f.path)}`}
                              download={f.name}
                              className="row-quiet group flex items-center gap-2 "
                            >
                              <FileText className="h-3.5 w-3.5 shrink-0 text-[var(--text-faint)] transition-colors group-hover:text-[var(--text-secondary)]" />
                              <span className="t-sm min-w-0 flex-1 truncate text-[var(--text-secondary)]">
                                {f.name}
                              </span>
                              <span className="t-mono shrink-0 text-[var(--text-faint)]">
                                {formatBytes(f.size)}
                              </span>
                              <Download className="h-3.5 w-3.5 shrink-0 text-[var(--text-faint)] transition-colors group-hover:text-[var(--text-primary)]" />
                            </a>
                          )
                        )}
                      </div>
                    </div>
                  ))}
              </div>
            ))}
        </div>
      </div>
    </div>
  );
};
