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
} from 'lucide-react';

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

const API = 'http://localhost:8000';

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

const TABS: { id: Tab; label: string; icon: React.ElementType }[] = [
  { id: 'source', label: 'Source', icon: Database },
  { id: 'upload', label: 'Upload', icon: Upload },
  { id: 'download', label: 'Download', icon: Download },
];

export const SourcesPanel: React.FC = () => {
  const { activeProject, updateDataset } = useLabryn();
  const [tab, setTab] = useState<Tab>('source');
  const [tree, setTree] = useState<FolderNode[]>([]);
  const [loadingTree, setLoadingTree] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const projectId = activeProject?.id;
  const dataset = activeProject?.dataset ?? null;

  const loadTree = useCallback(async () => {
    if (!projectId) return;
    setLoadingTree(true);
    try {
      const res = await fetch(`${API}/api/workspace/${projectId}/files`);
      setTree(res.ok ? await res.json() : []);
    } catch {
      setTree([]);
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
      setTab('source');
    } catch (e) {
      setError(
        e instanceof Error
          ? `${e.message} — is the backend running on ${API}?`
          : 'Upload failed.'
      );
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Tabs */}
      <div className="pane-header flex h-11 shrink-0 items-center gap-1 px-2">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => setTab(id)}
            data-active={tab === id}
            className="tab flex items-center gap-1.5 px-2.5 py-1.5 text-[12px]"
          >
            <Icon className="h-3.5 w-3.5" />
            {label}
          </button>
        ))}
        {tab === 'download' && (
          <button
            onClick={() => void loadTree()}
            title="Refresh"
            className="ml-auto rounded-md p-1.5 text-[var(--text-muted)] transition-colors hover:bg-[var(--surface-2)] hover:text-[var(--text-secondary)]"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loadingTree ? 'animate-spin' : ''}`} />
          </button>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        {error && (
          <div className="mb-3 flex items-start gap-2 rounded-lg border border-amber-900/40 bg-amber-950/20 px-3 py-2 text-[12px] text-amber-200/90">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400/80" />
            <span>{error}</span>
          </div>
        )}

        {/* ---------------------------------------------------------------- */}
        {tab === 'source' && (
          <>
            {!dataset ? (
              <div className="pt-8 text-center">
                <p className="text-[12.5px] text-[var(--text-muted)]">No source attached.</p>
                <button
                  onClick={() => setTab('upload')}
                  className="mt-2 text-[12.5px] text-[var(--text-secondary)] underline underline-offset-2 transition-colors hover:text-[var(--text-primary)]"
                >
                  Upload a dataset
                </button>
              </div>
            ) : (
              <div className="space-y-3">
                <div className="flex items-center gap-2.5 rounded-lg border border-[var(--line)] bg-[var(--surface-1)] px-3 py-2.5">
                  <FileSpreadsheet className="h-4 w-4 shrink-0 text-[var(--text-secondary)]" />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[12.5px] text-[var(--text-primary)]">{dataset.fileName}</div>
                    <div className="font-mono text-[10.5px] text-[var(--text-muted)]">
                      {dataset.rowCount.toLocaleString()} rows · {dataset.columnCount} cols ·{' '}
                      {formatBytes(dataset.fileSize)}
                    </div>
                  </div>
                  {dataset.targetCandidate && (
                    <span className="shrink-0 rounded bg-[var(--surface-3)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-secondary)]">
                      target: {dataset.targetCandidate}
                    </span>
                  )}
                </div>

                <div>
                  <div className="mb-1.5 text-[10.5px] font-medium uppercase tracking-[0.07em] text-[var(--text-muted)]">
                    Columns the agent can reference
                  </div>
                  <div className="overflow-hidden rounded-lg border border-[var(--line-faint)]">
                    <table className="w-full text-left text-[11.5px]">
                      <thead>
                        <tr className="bg-[var(--surface-1)] text-[var(--text-muted)]">
                          <th className="px-2.5 py-1.5 font-medium">Column</th>
                          <th className="px-2.5 py-1.5 font-medium">Type</th>
                          <th className="px-2.5 py-1.5 text-right font-medium">Nulls</th>
                        </tr>
                      </thead>
                      <tbody>
                        {dataset.columns.map((c) => (
                          <tr key={c.name} className="border-t border-[var(--line-faint)]">
                            <td className="truncate px-2.5 py-1.5 text-[var(--text-secondary)]">{c.name}</td>
                            <td className="px-2.5 py-1.5 font-mono text-[10.5px] text-[var(--text-muted)]">
                              {c.type}
                            </td>
                            <td className="px-2.5 py-1.5 text-right font-mono text-[10.5px] text-[var(--text-muted)]">
                              {c.nullCount}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}
          </>
        )}

        {/* ---------------------------------------------------------------- */}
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
            className={`flex h-full min-h-[160px] flex-col items-center justify-center rounded-xl border border-dashed transition-colors ${
              dragActive ? 'border-slate-500 bg-[var(--surface-2)]' : 'border-[var(--line-strong)]'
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
                <p className="mt-2 text-[12.5px] text-[var(--text-secondary)]">Uploading and profiling…</p>
              </>
            ) : (
              <>
                <Upload className="h-5 w-5 text-[var(--text-muted)]" />
                <p className="mt-2 text-[12.5px] text-[var(--text-secondary)]">Drop a file here</p>
                <button
                  onClick={() => fileInputRef.current?.click()}
                  className="mt-2 rounded-lg border border-[var(--line-strong)] px-3 py-1.5 text-[12px] text-[var(--text-secondary)] transition-colors hover:border-[var(--line-strong)] hover:bg-[var(--surface-2)]"
                >
                  Browse files
                </button>
                <p className="mt-2.5 font-mono text-[10.5px] text-[var(--text-faint)]">
                  CSV · TSV · JSON · JSONL · Parquet
                </p>
              </>
            )}
          </div>
        )}

        {/* ---------------------------------------------------------------- */}
        {tab === 'download' && (
          <>
            {loadingTree ? (
              <div className="flex justify-center pt-10">
                <Loader2 className="h-4 w-4 animate-spin text-[var(--text-muted)]" />
              </div>
            ) : tree.every((f) => f.files.length === 0) ? (
              <p className="pt-10 text-center text-[12.5px] text-[var(--text-muted)]">
                No artifacts yet. Datasets, plots and reports appear here as the agent produces them.
              </p>
            ) : (
              <div className="space-y-3.5">
                {tree
                  .filter((folder) => folder.files.length > 0)
                  .map((folder) => (
                    <div key={folder.folder}>
                      <div className="mb-1.5 text-[10.5px] font-medium uppercase tracking-[0.07em] text-[var(--text-muted)]">
                        {folder.folder}
                      </div>
                      <div className="space-y-1">
                        {folder.files.map((f) => (
                          <a
                            key={f.path}
                            href={`${API}/api/workspace/${projectId}/download?path=${encodeURIComponent(f.path)}`}
                            download={f.name}
                            className="group flex items-center gap-2.5 rounded-lg border border-[var(--line-faint)] px-2.5 py-2 transition-colors hover:border-[var(--line-strong)] hover:bg-[var(--surface-1)]"
                          >
                            <FileText className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
                            <span className="min-w-0 flex-1 truncate text-[12px] text-[var(--text-secondary)]">
                              {f.name}
                            </span>
                            <span className="shrink-0 font-mono text-[10px] text-[var(--text-faint)]">
                              {formatBytes(f.size)}
                            </span>
                            <Download className="h-3.5 w-3.5 shrink-0 text-[var(--text-faint)] transition-colors group-hover:text-[var(--text-secondary)]" />
                          </a>
                        ))}
                      </div>
                    </div>
                  ))}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
};
