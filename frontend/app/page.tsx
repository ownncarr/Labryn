'use client';

import React, { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import {
  ArrowUp,
  X,
  FileSpreadsheet,
  Loader2,
  AlertTriangle,
} from 'lucide-react';

import { BACKEND } from '@/lib/api';
import type { Listing, SavedModel, SavedPipeline } from '@/lib/api';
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

/** One shelf on the right: a titled pane with a scrolling list, or an honest
 *  empty state. Both halves use the same component so they cannot drift apart,
 *  and so an empty shelf still holds its half instead of letting the other
 *  sprawl into it. */
const ShelfPane: React.FC<{
  title: string;
  href?: string;
  emptyTitle: string;
  empty: string;
  /** Set when the list could not be READ. An empty shelf and a failed request
   *  are two different facts, and the user acts on them differently: one means
   *  "make one", the other means "the harness is not answering". */
  error?: string | null;
  loading?: boolean;
  rows: { key: string; name: string; meta: string; sub: string; onClick: () => void }[];
}> = ({ title, href, emptyTitle, empty, error, loading, rows }) => (
  <section className="pane flex min-h-0 flex-col">
    <header className="pane-header flex shrink-0 items-baseline justify-between px-3.5 py-2.5">
      <span className="t-eyebrow">{title}</span>
      {rows.length > 0 &&
        (href ? (
          <Link
            href={href}
            className="t-sm text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]"
          >
            {rows.length} · view all
          </Link>
        ) : (
          <span className="t-sm text-[var(--text-faint)]">{rows.length}</span>
        ))}
    </header>
    <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
      {error ? (
        <div className="flex h-full flex-col items-center justify-center px-6 text-center">
          <AlertTriangle className="h-4 w-4 text-[var(--caution)] opacity-80" />
          <p className="t-md mt-2 font-semibold text-[var(--text-secondary)]">
            Could not read this list
          </p>
          <p className="t-sm mt-1.5 max-w-[34ch] leading-relaxed text-[var(--text-muted)]">
            {error} This shelf is not empty — it is unread.
          </p>
        </div>
      ) : loading ? (
        <div className="flex h-full items-center justify-center">
          <Loader2 className="h-4 w-4 animate-spin text-[var(--text-faint)]" />
        </div>
      ) : rows.length === 0 ? (
        <div className="flex h-full flex-col items-center justify-center px-6 text-center">
          <p className="t-lg font-semibold text-[var(--text-secondary)]">{emptyTitle}</p>
          <p className="t-sm mt-2 max-w-[34ch] leading-relaxed text-[var(--text-muted)]">
            {empty}
          </p>
        </div>
      ) : (
        <div className="flex flex-col gap-0.5">
          {rows.map((r) => (
            <button
              key={r.key}
              onClick={r.onClick}
              className="row-quiet flex items-baseline gap-2 px-2.5 py-2 text-left"
            >
              {/* `shrink-0 truncate` was a contradiction: the item refused to
                  shrink, so `text-overflow: ellipsis` had no constrained width
                  to act on — 8 of 61 rows rendered a 673px name inside a 520px
                  button, hard-clipped at the pane edge with `v1 · N steps`
                  pushed outside the panel and never seen. It shrinks now, and
                  keeps at most 60% so the sub-label always has somewhere to go. */}
              <span className="t-md min-w-0 max-w-[60%] truncate text-[var(--text-secondary)]">
                {r.name}
              </span>
              <span className="t-sm min-w-0 flex-1 truncate text-[var(--text-faint)]">{r.sub}</span>
              {r.meta && (
                <span className="t-sm shrink-0 font-mono text-[var(--text-faint)]">{r.meta}</span>
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  </section>
);

export default function WelcomePage() {
  const router = useRouter();
  const {
    projects,
    selectProject,
    updateObjective,
    updateDataset,
    createProjectAsync,
    sendTurn,
    projectsError,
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

      // This screen always starts something NEW. Reusing activeProject here
      // meant returning home from a workspace and asking an unrelated question
      // silently appended to it, mixing two investigations in one history.
      // To continue existing work you pick it from the switcher, which opens
      // the workspace directly. Created server-side so it persists and can be
      // deleted; there is deliberately no default workspace to fall back on.
      const projectId = await createProjectAsync(titleFor(objective), objective);
      updateObjective(objective, projectId);

      // Upload BEFORE the first turn, so the agent sees the dataset when it
      // decides what this message needs. Sending first would make it answer
      // "attach a file" about a file the user already attached.
      if (file) {
        const { uploadDatasetToBackend } = await import('@/lib/api');
        const profile = await uploadDatasetToBackend(file, projectId);
        updateDataset(profile, projectId);
      }

      // Actually SEND the first message. This screen used to only name the
      // workspace after it and navigate; the workspace then rendered the
      // objective as a chat bubble, so it looked like a message had been sent
      // when the agent had never seen it — the "I typed hi and got no reply"
      // bug. sendTurn takes the id explicitly because React has not committed
      // the new activeProjectId yet.
      await sendTurn(projectId, objective);
      router.push('/analysis');
    } catch (e) {
      setError(
        e instanceof Error
          ? `${e.message} — is the backend running on ${BACKEND}?`
          : `Could not reach the Labrynn backend on ${BACKEND}.`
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

  // Saved pipelines and models, across every workspace — this screen is not
  // scoped to one. Both degrade to [] rather than blocking the page: the
  // composer is what this screen is for.
  const [pipelines, setPipelines] = useState<Listing<SavedPipeline> | null>(null);
  const [models, setModels] = useState<Listing<SavedModel> | null>(null);
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const { fetchAllPipelinesAPI, fetchAllModelsAPI } = await import('@/lib/api');
      const [ps, ms] = await Promise.all([fetchAllPipelinesAPI(), fetchAllModelsAPI()]);
      if (!cancelled) {
        setPipelines(ps);
        setModels(ms);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    // The same ground the workspace uses. Without it the shelf panes faded out
    // into a page of exactly their own value at the foot, so they had nothing
    // to sit ON and the right-hand column read as two rules rather than two
    // objects. The ground is what makes the gaps read as space.
    <div
      className="app-ground h-full w-full overflow-y-auto"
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
      {/* One column, one width. Everything below the hero shares these edges:
          the previous layout centred a wide h1 over a 34ch paragraph over
          ragged centred chips over a two-column grid, so nothing lined up with
          anything and the screen read as messy AND empty at once. */}
      {/* A wide shell with a narrow composer inside it. A single 38rem ribbon
          left ~380px of dead space down both sides on a normal screen; the
          answer is to put real content there, not to shrink further. */}
      {/* 60/40. The left column is the whole point of the screen and keeps a
          readable measure; the right column is what you already have — saved
          pipelines above, saved models below, split evenly. Below lg it stacks,
          because two 40%-of-a-phone columns are two unusable columns. */}
      <div className="grid h-full min-h-[38rem] w-full grid-cols-1 grid-rows-[auto_1fr] gap-5 p-5 lg:grid-cols-[3fr_2fr] lg:grid-rows-1">
        {/* Left: vertically centred inside its own cell, on one measure so the
            hero, composer and starters share both edges. */}
        <div className="flex min-h-0 flex-col justify-center">
          <div className="mx-auto w-full max-w-[44rem]">
        {/* Heading. Display tracking is tight (-0.03em) because letters read
            too far apart as they grow; the subtitle sits back at body tracking. */}
            <div className="mb-6 text-center">
          <h1 className="t-display text-[var(--text-primary)]">What are we investigating?</h1>
          <p className="t-md mx-auto mt-3 max-w-[50ch] text-pretty text-[var(--text-secondary)]">
            Attach a dataset and describe the question. Labrynn profiles it, forms
            hypotheses, and tests them in a sandbox.
          </p>
        </div>

        {/* Composer — the single most prominent object on this screen. Focus
            physically lifts it off the page rather than only recolouring a
            border, so the eye is told where it now is. */}
            <div>
        <div
          className={`composer-raised composer-focus-lift relative ${
            dragActive ? 'border-[var(--line-strong)] ring-1 ring-[rgba(255,255,255,0.22)]' : ''
          }`}
          style={{ opacity: busy ? 0.72 : 1, transition: 'opacity var(--dur) var(--spring)' }}
        >
          {file && (
            <div className="animate-fade-in flex items-center gap-2.5 border-b border-[var(--line-faint)] px-4 py-2.5">
              <FileSpreadsheet className="h-4 w-4 shrink-0 text-[var(--text-secondary)]" />
              <span className="t-md truncate text-[var(--text-primary)]">{file.name}</span>
              <span className="t-mono shrink-0 text-[var(--text-muted)]">
                {formatBytes(file.size)}
              </span>
              <button
                onClick={() => setFile(null)}
                aria-label="Remove attached file"
                className="btn-ghost ml-auto p-1"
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
            className="t-base block max-h-[260px] w-full resize-none bg-transparent py-3 pl-4 pr-14 text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />

          {/* The file input stays (drag-and-drop and the empty-state button in
              the workspace both use it); the visible "Attach data" button and the
              format tags are gone — they crowded a composer whose one job is to
              take a question. */}
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,.tsv,.json,.jsonl,.parquet"
            className="hidden"
            onChange={(e) => attach(e.target.files?.[0])}
          />

          <button
            onClick={() => void submit()}
            disabled={!canSubmit}
            aria-label="Start investigation"
            className={`absolute bottom-2 right-2 flex h-8 w-8 items-center justify-center rounded-full transition-all duration-150 ${
              canSubmit
                ? 'btn-primary opacity-100'
                : 'cursor-not-allowed bg-transparent text-[var(--text-faint)] opacity-40'
            }`}
          >
            {busy ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <ArrowUp className="h-3.5 w-3.5" />
            )}
          </button>
        </div>

        {/* The composer used to stay fully inviting while the harness was
            unreachable, so the user found out by typing a question and pressing
            Enter. The list request has already failed by then; say so. */}
        {projectsError && !error && (
          <div className="notice-warn t-sm mt-3 px-3.5 py-2">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 opacity-80" />
            <span>
              The harness is not answering, so a question sent now will not reach it.
              {' '}Your existing workspaces are unread, not gone.
            </span>
          </div>
        )}

        {error && (
          <div className="notice-warn animate-fade-in t-md mt-3 px-3.5 py-2.5">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 opacity-80" />
            <span>{error}</span>
          </div>
        )}
        </div>

        {/* Starters. Suggestions, not commands — so they are quiet chips, not
            raised buttons competing with the composer for "press me". They
            arrive in sequence, left to right, which is the order you read them. */}
            <div className="mt-2.5 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          {STARTERS.map((s, i) => (
            <button
              key={s}
              onClick={() => {
                setPrompt(s);
                requestAnimationFrame(() => {
                  textareaRef.current?.focus();
                  autoGrow();
                });
              }}
              style={{ animationDelay: `${60 + i * 45}ms` }}
              className="row-quiet animate-fade-in t-sm flex min-h-[2.6rem] items-center px-3 py-2 text-left text-[var(--text-muted)]"
            >
              {s}
            </button>
          ))}
        </div>

        {/* Recent workspaces. One column on the same edges as everything above,
            so the page has a single spine. A two-column grid put a status label
            an inch from the name it described and left a ragged right edge. */}
        {/* The workspace list failed to load. Saying nothing here is what let
            a machine with fifty workspaces render as a fresh install. */}
        {recent.length === 0 && projectsError && (
          <div className="notice-warn t-sm mt-6 px-3.5 py-2.5">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 opacity-80" />
            <span>{projectsError} Your existing workspaces are unread, not gone.</span>
          </div>
        )}

        {recent.length > 0 && (
            <div className="mt-6">
            <div className="mb-1.5 flex items-baseline justify-between px-1">
              <span className="t-eyebrow">Recent</span>
              <Link
                href="/projects"
                className="t-sm text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]"
              >
                View all
              </Link>
            </div>
            <div className="flex flex-col gap-0.5">
              {recent.map((p) => (
                <button
                  key={p.id}
                  onClick={() => {
                    selectProject(p.id);
                    router.push('/analysis');
                  }}
                  className="row-quiet group flex items-baseline gap-2.5 px-3 py-2 text-left"
                >
                  <span className="t-md min-w-0 max-w-[55%] truncate text-[var(--text-secondary)] transition-colors group-hover:text-[var(--text-primary)]">
                    {p.name}
                  </span>
                  {/* The objective sits beside the name, not under it: a second
                      line per row doubled the block's height to say very little. */}
                  <span className="t-sm min-w-0 flex-1 truncate text-[var(--text-faint)]">
                    {p.objective || 'No objective set'}
                  </span>
                  <span className="flex shrink-0 items-center gap-1.5">
                    <span
                      className="h-1.5 w-1.5 rounded-full"
                      style={{
                        background:
                          p.status === 'ready'
                            ? 'var(--ok)'
                            : p.status === 'analyzing'
                              ? 'var(--accent)'
                              : 'var(--text-faint)',
                      }}
                    />
                    {/* A bare coloured dot said nothing to anyone who did not
                        hover it. The word costs eight characters. */}
                    <span className="t-2xs w-[5.5ch] text-[var(--text-faint)]">
                      {p.status === 'analyzing' ? 'running' : p.status}
                    </span>
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}
          </div>
        </div>

        {/* Right: two halves of exactly the same height as the left column. */}
        <div className="grid min-h-0 grid-rows-2 gap-5">
          <ShelfPane
            title="Saved pipelines"
            href="/pipelines"
            error={pipelines?.error}
            loading={!pipelines}
            emptyTitle="Build your first pipeline"
            // The value is repeatability WITHOUT a conversation: same steps, new
            // data, one click. Not portability — the pipeline stays in the
            // harness, which is the one promise this copy must not break.
            empty="Ask Labrynn to turn an investigation into a pipeline. After that it runs on demand — same steps, new data, no need to explain yourself again — and the results are yours to take."
            rows={(pipelines?.rows ?? []).map((p) => ({
              key: `${p.pipelineId}-${p.version}`,
              name: p.name || p.pipelineId,
              meta: `v${p.version} · ${p.steps.length} step${p.steps.length === 1 ? '' : 's'}`,
              sub: p.projectName || p.projectId,
              // Straight to the re-run screen, not into the chat that made it.
              // Re-running without a conversation is the entire point.
              onClick: () => router.push(`/pipelines?id=${encodeURIComponent(p.pipelineId)}`),
            }))}
          />
          <ShelfPane
            title="Saved models"
            href="/models"
            error={models?.error}
            loading={!models}
            emptyTitle="Train your first model"
            empty="Attach a dataset and ask for a baseline. Labrynn cross-validates every candidate against a dummy, so you find out what the signal is actually worth."
            rows={(models?.rows ?? []).map((m, i) => ({
              key: m.id || `${m.name}-${i}`,
              name: m.name || m.algorithm || 'Model',
              // The API sends `metricScore`; this read `cvScore`, which it has
              // never sent, so every row showed a status word where its number
              // should be.
              // A blank is indistinguishable from a render bug, and /models
              // already answers this same question with an em dash. One fact,
              // one answer, on both screens.
              meta:
                typeof m.metricScore === 'number'
                  ? m.metricScore.toFixed(3)
                  : m.rejectionReason
                    ? 'not run'
                    : '—',
              sub: m.projectName || m.projectId,
              onClick: () => {
                selectProject(m.projectId);
                router.push('/analysis');
              },
            }))}
          />
        </div>
      </div>

      <SocraticFramingModal />
    </div>
  );
}
