'use client';

import React, { useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import {
  ArrowUp,
  Paperclip,
  X,
  FileSpreadsheet,
  FolderGit2,
  Loader2,
  AlertTriangle,
} from 'lucide-react';

import { useLabryn } from '@/lib/store';
import { SocraticFramingModal } from '@/components/socratic/SocraticFramingModal';

/** Starting points. Deliberately domain-neutral: Labrynn works on the data you
 *  attach, so these describe shapes of question rather than pretending to know
 *  the user's business. */
const STARTERS = [
  'What drives the outcome column in this dataset?',
  'Which features are most associated with the target?',
  'Find data quality problems before I model this',
  'Compare these two files and explain what changed',
];

/** A short, human workspace name from the first question asked. */
function titleFor(objective: string): string {
  const cleaned = objective.replace(/\s+/g, ' ').trim();
  if (cleaned.length <= 42) return cleaned || 'New workspace';
  return `${cleaned.slice(0, 42).trimEnd()}…`;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function WelcomePage() {
  const router = useRouter();
  const {
    projects,
    activeProject,
    selectProject,
    updateObjective,
    updateDataset,
    createProjectAsync,
  } = useLabryn();

  const [prompt, setPrompt] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const canSubmit = prompt.trim().length > 0 && !busy;

  const autoGrow = () => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 260)}px`;
  };

  const attach = (f: File | undefined | null) => {
    if (!f) return;
    setError(null);
    setFile(f);
  };

  const submit = async () => {
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    try {
      const objective = prompt.trim();

      // Every workspace is created server-side, so it is persisted and can be
      // deleted. There is deliberately no default workspace to fall back on.
      const projectId = activeProject?.id ?? (await createProjectAsync(titleFor(objective), objective));
      updateObjective(objective);

      // Upload before navigating so the workspace opens with a real,
      // backend-profiled dataset rather than an optimistic placeholder.
      if (file) {
        const { uploadDatasetToBackend } = await import('@/lib/api');
        const profile = await uploadDatasetToBackend(file, projectId);
        updateDataset(profile);
      }
      router.push('/analysis');
    } catch (e) {
      setError(
        e instanceof Error
          ? `${e.message} — is the backend running on http://localhost:8000?`
          : 'Could not reach the Labrynn backend on http://localhost:8000.'
      );
      setBusy(false);
    }
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void submit();
    }
  };

  const recent = projects.slice(0, 4);

  return (
    <div
      className="h-full w-full overflow-y-auto"
      onDragOver={(e) => {
        e.preventDefault();
        setDragActive(true);
      }}
      onDragLeave={() => setDragActive(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragActive(false);
        attach(e.dataTransfer.files?.[0]);
      }}
    >
      <div className="mx-auto flex min-h-full w-full max-w-3xl flex-col justify-center px-6 py-16">
        {/* Heading */}
        <div className="mb-9 text-center">
          <h1 className="text-[34px] leading-tight font-semibold tracking-[-0.02em] text-[var(--text-primary)] sm:text-[40px]">
            What are we investigating?
          </h1>
          <p className="mx-auto mt-3 max-w-md text-[15px] leading-relaxed text-[var(--text-secondary)]">
            Attach a dataset and describe the question. Labrynn profiles it, forms
            hypotheses, and tests them in a sandbox.
          </p>
        </div>

        {/* Composer */}
        <div
          className={`composer-raised ${dragActive ? 'border-[var(--line-strong)]' : ''}`}
        >
          {file && (
            <div className="flex items-center gap-2.5 border-b border-[#22262f] px-4 py-2.5">
              <FileSpreadsheet className="h-4 w-4 shrink-0 text-[var(--text-secondary)]" />
              <span className="truncate text-[13px] text-[var(--text-primary)]">{file.name}</span>
              <span className="shrink-0 font-mono text-[11px] text-[var(--text-muted)]">
                {formatBytes(file.size)}
              </span>
              <button
                onClick={() => setFile(null)}
                aria-label="Remove attached file"
                className="ml-auto rounded p-1 text-[var(--text-muted)] transition-colors hover:bg-[#1e222c] hover:text-[var(--text-primary)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          <textarea
            ref={textareaRef}
            value={prompt}
            onChange={(e) => {
              setPrompt(e.target.value);
              autoGrow();
            }}
            onKeyDown={onKeyDown}
            rows={2}
            placeholder={
              dragActive ? 'Drop the file to attach it…' : 'Ask a question about your data…'
            }
            className="max-h-[260px] w-full resize-none bg-transparent px-4 pt-4 pb-2 text-[15px] leading-relaxed text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />

          <div className="flex items-center gap-2 px-3 pb-3">
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,.tsv,.json,.jsonl,.parquet"
              className="hidden"
              onChange={(e) => attach(e.target.files?.[0])}
            />
            <button
              onClick={() => fileInputRef.current?.click()}
              className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[13px] text-[var(--text-secondary)] transition-colors hover:bg-[#1e222c] hover:text-[var(--text-primary)]"
            >
              <Paperclip className="h-4 w-4" />
              <span>Attach data</span>
            </button>

            <span className="ml-auto hidden font-mono text-[11px] text-[var(--text-faint)] sm:inline">
              CSV · TSV · JSON · Parquet
            </span>

            <button
              onClick={() => void submit()}
              disabled={!canSubmit}
              aria-label="Start investigation"
              className={`flex h-8 w-8 items-center justify-center rounded-lg transition-colors ${
                canSubmit
                  ? 'btn-primary'
                  : 'cursor-not-allowed bg-[var(--surface-4)] text-[var(--text-faint)]'
              }`}
            >
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <ArrowUp className="h-4 w-4" />
              )}
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-900/40 bg-amber-950/20 px-3.5 py-2.5 text-[13px] text-amber-200/90">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400/80" />
            <span>{error}</span>
          </div>
        )}

        {/* Starters */}
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          {STARTERS.map((s) => (
            <button
              key={s}
              onClick={() => {
                setPrompt(s);
                requestAnimationFrame(() => {
                  textareaRef.current?.focus();
                  autoGrow();
                });
              }}
              className="raised rounded-full px-3.5 py-1.5 text-[13px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              {s}
            </button>
          ))}
        </div>

        {/* Recent workspaces */}
        {recent.length > 0 && (
          <div className="mt-14">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-[11px] font-medium uppercase tracking-[0.08em] text-[var(--text-muted)]">
                Recent workspaces
              </span>
              <Link
                href="/projects"
                className="text-[12px] text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]"
              >
                View all
              </Link>
            </div>
            <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
              {recent.map((p) => (
                <button
                  key={p.id}
                  onClick={() => {
                    selectProject(p.id);
                    router.push('/analysis');
                  }}
                  className="card card-interactive group flex items-center gap-3 px-3.5 py-3 text-left"
                >
                  <FolderGit2 className="h-4 w-4 shrink-0 text-[var(--text-muted)] transition-colors group-hover:text-[var(--text-secondary)]" />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[13.5px] text-[var(--text-primary)]">{p.name}</div>
                    <div className="truncate text-[12px] text-[var(--text-muted)]">
                      {p.objective || 'No objective set'}
                    </div>
                  </div>
                  <span className="shrink-0 font-mono text-[10.5px] uppercase tracking-wide text-[var(--text-faint)]">
                    {p.status}
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      <SocraticFramingModal />
    </div>
  );
}
