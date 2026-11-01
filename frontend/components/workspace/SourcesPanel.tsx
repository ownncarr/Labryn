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
import type { WorkspaceFolder } from '@/lib/api';
import { useLabryn } from '@/lib/store';
import type { DatasetProfile } from '@/types/labryn';

type Tab = 'source' | 'upload' | 'download';

/* THE SHAPES ARE `lib/api.ts`'s, NOT A SECOND COPY.
   A local `WorkspaceFile` declared here carried three fields — name, path,
   size — while the server sends seven, and the one it dropped was `exportable`.
   So this panel could not see the fact that decides whether a file may leave,
   and fell back to guessing from the filename: research state got a download
   link pointing at a route that answers 403.

   That is the drift this codebase keeps paying for, in its smallest form. The
   envelope is declared once, where it is fetched. */
type FolderNode = WorkspaceFolder;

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
  const { activeProject, updateDataset, openFile } = useLabryn();
  const [tab, setTab] = useState<Tab>('source');
  const [tree, setTree] = useState<FolderNode[]>([]);
  /** Set when the tree could not be READ. "Nothing produced yet" and "I could
   *  not ask" are different facts; this panel used to print the first for both. */
  const [treeError, setTreeError] = useState<string | null>(null);
  const [loadingTree, setLoadingTree] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [sourceUrl, setSourceUrl] = useState('');
  const [importing, setImporting] = useState(false);
  const [sourceRevision, setSourceRevision] = useState(0);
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
  const stored = activeProject?.dataset ?? null;

  /* THE PROFILE ON THE ROW IS NOT ALWAYS A PROFILE.
     Measured on the live store: `f04-fd967135` carries
     `{fileName: gearsets.csv, fileSize: 0, rowCount: 0, columnCount: 0,
     columns: []}` for a file the files listing says is 374 B with eight
     columns, and `GET /api/datasets/profile?path=data\gearsets.csv` returns
     all eight. The row was written before the file was read. So a stored
     profile with no columns is treated as UNREAD, and the real one is fetched
     off the attached source's own `path` (opaque — it carries a backslash).
     Three states, three renders: reading, could-not-read (with the server's
     sentence), profiled. A zero never stands in for any of them. */
  const [live, setLive] = useState<{ path: string; profile: DatasetProfile | null; error: string | null } | null>(null);
  const storedUnread = !!stored && !(stored.columns?.length > 0);
  const dataset: DatasetProfile | null =
    stored && !storedUnread ? stored : live?.profile ?? (stored ? { ...stored, columns: [] } : null);
  const profileState: 'ok' | 'reading' | 'failed' | 'none' = !storedUnread && stored
    ? 'ok'
    : live?.profile
      ? 'ok'
      : live?.error
        ? 'failed'
        : stored || live
          ? 'reading'
          : 'none';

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
  }, [projectId, stored?.fileName, tab, sourceRevision]);

  useEffect(() => {
    const attached = sources.find((s) => s.attached) ?? sources[0];
    if (!projectId || !storedUnread || !attached || live?.path === attached.path) return;
    let cancelled = false;
    setLive({ path: attached.path, profile: null, error: null });
    void (async () => {
      try {
        const { fetchDatasetProfileAPI } = await import('@/lib/api');
        const profile = await fetchDatasetProfileAPI(projectId, attached.path);
        if (!cancelled) setLive({ path: attached.path, profile, error: null });
      } catch (e) {
        if (!cancelled)
          setLive({
            path: attached.path,
            profile: null,
            error: e instanceof Error ? e.message : 'The file could not be profiled.',
          });
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, storedUnread, sources]);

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
      if (!profile.referenceOnly) updateDataset(profile);
      setSourceRevision((revision) => revision + 1);
      goToTab('source');
      if (profile.referenceOnly) openFile({ path: `data/${profile.fileName}`, name: profile.fileName });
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

  const importUrl = async () => {
    if (!projectId || !sourceUrl.trim()) return;
    setImporting(true);
    setError(null);
    try {
      const response = await fetch(`${API}/api/projects/${projectId}/sources/import`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: sourceUrl.trim() }),
      });
      if (!response.ok) {
        const body = await response.json();
        throw new Error(body.detail || `Import failed (HTTP ${response.status}).`);
      }
      const imported: { kind: string; path: string; profile?: DatasetProfile } = await response.json();
      if (imported.profile) updateDataset(imported.profile);
      setSourceUrl('');
      setSourceRevision((revision) => revision + 1);
      goToTab('source');
      if (imported.kind === 'document') {
        openFile({ path: imported.path, name: imported.path.split('/').pop() || imported.path });
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The source could not be imported.');
    } finally {
      setImporting(false);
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
  /** The tree with everything that cannot leave taken out, and how many that
   *  was. `exportable === false` is the SERVER's statement; `isRunnable` is the
   *  older filename check kept for payloads written before the field existed. */
  const downloadable = tree.map((folder) => ({
    ...folder,
    files: folder.files.filter((f) => f.exportable !== false && !isRunnable(f.name)),
  }));
  const withheld =
    tree.reduce((n, f) => n + f.files.length, 0) -
    downloadable.reduce((n, f) => n + f.files.length, 0);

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
      {/* AND `overflow-x-hidden`, so one long value can never make the whole
          card scroll sideways. Vertical scrolling is the panel working as
          intended; horizontal scrolling inside a rail is always a layout that
          gave up. Anything genuinely too wide truncates at the element that
          owns it, which is where the full value can still be offered on hover. */}
      <div
        className={`min-h-0 flex-1 overflow-y-auto overflow-x-hidden p-1 ${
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
                  Add a paper, document, or dataset to this workspace.
                </p>
                <button
                  onClick={() => goToTab('upload')}
                  className="raised t-sm mt-1 rounded-[var(--radius)] px-2 py-1 text-[var(--text-secondary)]"
                >
                  Add a source
                </button>
              </div>
            ) : (
              <div className="space-y-2">
                {sources.length > 0 && (
                  <div className="space-y-1">
                    <div className="t-eyebrow px-1 pb-1">Sources in this workspace</div>
                    {sources.map((src) => (
                      <button
                        key={src.path}
                        type="button"
                        onClick={() => openFile({ path: src.path, name: src.name })}
                        className="row-quiet w-full text-left hover:bg-[var(--surface-2)]"
                      >
                        <div className="flex items-baseline gap-2">
                          <span className="t-sm truncate text-[var(--text-secondary)]">
                            {src.name}
                          </span>
                          <span className="t-mono min-w-0 flex-1 truncate text-[var(--text-faint)]">
                            {formatBytes(src.sizeBytes)}
                          </span>
                          {/* ATTACHED AND PROFILED ARE DIFFERENT FACTS, and
                              this badge said "profiled" for the first of them —
                              so the panel showed `winequality-red.csv · profiled`
                              directly above "Nothing profiled yet", which is a
                              self-contradiction on one screen.

                              `attached` is `f.name == attached_name` in
                              `sources.py`: this is the file the project names as
                              its dataset. Being read into columns is a separate
                              event, and the row already carries the only honest
                              evidence of it — `columnCount`, which that module
                              says is "only known for the profiled file". */}
                          {src.columnCount ? (
                            <span className="t-2xs shrink-0 text-[var(--measured)]">
                              profiled
                            </span>
                          ) : src.attached ? (
                            <span className="t-2xs shrink-0 text-[var(--text-muted)]">
                              attached
                            </span>
                          ) : null}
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
                      </button>
                    ))}
                  </div>
                )}

                {dataset && dataset.columnCount > 0 && (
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
                    {/* NEVER A ZERO FOR A FIGURE THAT WAS NOT READ. This line
                        printed `0 rows · 0 cols · 0 B` under a file the same
                        panel listed at 374 B — a fabricated measurement
                        standing in for an unread row. Each state has its own
                        words now. */}
                    <div className="t-mono text-[var(--text-muted)]">
                      {profileState === 'reading' ? (
                        <span className="flex items-center gap-1">
                          <Loader2 className="h-3 w-3 animate-spin" /> reading the file into columns…
                        </span>
                      ) : profileState === 'failed' ? (
                        <span style={{ color: 'var(--caution)' }}>not profiled — {live?.error}</span>
                      ) : (
                        <>
                          {typeof dataset.rowCount === 'number'
                            ? `${dataset.rowCount.toLocaleString()} rows`
                            : 'row count not recorded'}
                          {typeof dataset.columnCount === 'number'
                            ? ` · ${dataset.columnCount} cols`
                            : ''}
                          {typeof dataset.fileSize === 'number' && dataset.fileSize > 0
                            ? ` · ${formatBytes(dataset.fileSize)}`
                            : ''}
                        </>
                      )}
                    </div>
                  </div>
                  {/* `shrink-0` ON AN UNBOUNDED STRING PUSHED THE CARD WIDE.
                      A target candidate is a COLUMN NAME, and a column name can
                      be anything the file's header row happens to contain — on
                      a semicolon-delimited CSV read as one column it is the
                      whole header, hundreds of characters. Refusing to shrink
                      made the panel scroll sideways instead of the name
                      truncating. It may shrink now, and it truncates, and the
                      full value is on `title` for anyone who needs it. */}
                  {dataset.targetCandidate && (
                    <span
                      title={dataset.targetCandidate}
                      className="t-mono min-w-0 max-w-[14ch] truncate rounded-[var(--radius-sm)] bg-[var(--surface-3)] px-1 py-1 text-[var(--text-secondary)]"
                    >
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
                {profileState === 'reading' ? (
                  <div className="empty-state empty-state--fit">
                    <Loader2 className="h-4 w-4 animate-spin text-[var(--text-muted)]" />
                    <p className="empty-state-body">Reading {dataset?.fileName} into columns.</p>
                  </div>
                ) : profileState === 'failed' ? (
                  <div className="empty-state empty-state--fit">
                    <span className="empty-state-glyph">
                      <AlertTriangle className="h-4.5 w-4.5" strokeWidth={1.5} />
                    </span>
                    <span className="empty-state-title">Could not read the columns</span>
                    <p className="empty-state-body">
                      {live?.error} The file is still in the workspace — this is unread, not empty.
                    </p>
                  </div>
                ) : !dataset ? (
                  <div className="empty-state">
                    <span className="empty-state-glyph">
                      <Database className="h-4.5 w-4.5" strokeWidth={1.5} />
                    </span>
                    <span className="empty-state-title">Nothing profiled yet</span>
                    <p className="empty-state-body">
                      {sources.some((source) => /\.(pdf|docx)$/i.test(source.name))
                        ? 'The paper is ready to read. Add its dataset to test the method.'
                        : 'These files are here, but no dataset has been profiled yet.'}
                    </p>
                    <button
                      onClick={() => goToTab('upload')}
                      className="raised t-sm mt-1 rounded-[var(--radius)] px-2 py-1 text-[var(--text-secondary)]"
                    >
                      Add a source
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
              className={`flex min-h-[160px] flex-col items-center justify-center gap-2 rounded-[var(--radius-lg)] border border-dashed p-5 text-center transition-[background-color,border-color,transform] duration-200 ${
                dragActive
                  ? 'scale-[1.01] border-[var(--accent)] bg-[var(--accent-dim)]'
                  : 'border-[var(--line-strong)]'
              }`}
            >
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,.tsv,.data,.names,.json,.jsonl,.parquet,.pdf,.docx,.xlsx,.xlsm,.md,.txt"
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
                    Data, papers, and documents
                  </p>
                </>
              )}
            </div>
          )}

          {tab === 'upload' && (
            <div className="mt-3 flex gap-2">
              <input
                type="url"
                value={sourceUrl}
                onChange={(event) => setSourceUrl(event.target.value)}
                onKeyDown={(event) => { if (event.key === 'Enter') void importUrl(); }}
                placeholder="Or paste a direct paper or dataset URL"
                aria-label="Source URL"
                className="field min-w-0 flex-1 px-2 py-1"
              />
              <button
                type="button"
                onClick={() => void importUrl()}
                disabled={importing || !sourceUrl.trim()}
                className="raised t-sm rounded-[var(--radius)] px-3 py-1 disabled:opacity-50"
              >
                {importing ? 'Fetching…' : 'Fetch'}
              </button>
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
            ) : downloadable.every((f) => f.files.length === 0) ? (
              // EMPTY MEANS NOTHING DOWNLOADABLE, not nothing at all. A
              // workspace holding only research state has files and none that
              // may leave, and the notice above still says how many.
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
                {/* DOWNLOAD LISTS WHAT CAN BE DOWNLOADED.
                    Non-exportable files were shown here as locked rows reading
                    "stays in the harness" — a whole section of a tab called
                    Download devoted to files that cannot be. The boundary is
                    worth stating once, and it is stated in the note below when
                    something has actually been withheld; a list of padlocks is
                    not a statement, it is a tab arguing with its own name.
                    They remain visible in the workspace rail, which is where
                    what the workspace HOLDS belongs. */}
                {withheld > 0 && (
                  <p className="t-2xs text-[var(--text-faint)]">
                    {withheld} file{withheld === 1 ? '' : 's'} not shown: Labrynn&rsquo;s own
                    record of the work, and the pipeline, stay in the harness. Your data,
                    results, figures and reports download normally.
                  </p>
                )}
                {downloadable
                  .filter((folder) => folder.files.length > 0)
                  .map((folder) => (
                    <div key={folder.folder}>
                      <div className="t-eyebrow mb-1">{folder.folder}</div>
                      <div className="space-y-1">
                        {/* THE SERVER SAYS WHICH FILES MAY LEAVE, and this read
                            its own guess instead. `isRunnable` is a filename
                            suffix check, so research state (`*.labrynn`) failed
                            it and was rendered as an ordinary download link —
                            pointing at a route that answers 403, because those
                            files are the harness's record and are deliberately
                            not exportable.

                            `exportable` exists for exactly this and the list
                            already sends it: "Stated explicitly rather than
                            inferred by the client from the suffix: the reason
                            these cannot be downloaded is a product decision,
                            and the UI has to be able to SAY it rather than
                            present a button that 403s."

                            `!== false` rather than a bare falsy test: a payload
                            written before the field existed omits it, and an
                            absent flag must not silently lock every file. */}
                        {folder.files.map((f) =>
                          f.exportable === false || isRunnable(f.name) ? (
                            <div
                              key={f.path}
                              title="Labrynn's own record of the work. Your data, results and reports download normally."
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
