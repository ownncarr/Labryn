'use client';

/**
 * The work bench — execute mode's screen.
 *
 * Everything this workspace has produced, in one list, with the controls to
 * run and test it BY HAND. No agent takes part here, and that is not a
 * convention of this page: `PATCH /api/projects/{id}/mode` puts the workspace
 * in execute mode and the chat and workflow routes refuse with 409. This page
 * is what execute mode is for, not what enforces it.
 *
 * Every action on this screen goes to a capability that declares
 * `requires.llm = False`. That is checked, not asserted:
 * `test_modes.py::test_every_replayable_capability_is_permitted` fails if a
 * replayable capability ever starts needing a model, because the bench could
 * then not run a saved pipeline.
 *
 * Two endpoints here had existed with no caller at all. `POST
 * /api/saved-models/{id}/score` is what saving a model is FOR, and the
 * browser had never called it — `artifactPath` is stripped from
 * `GET /api/models` on purpose, so the UI could see a model and had no way to
 * use one.
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { AlertTriangle, Check, Database, Loader2, Play, Workflow, X } from 'lucide-react';

import type {
  Listing,
  ProjectSource,
  ResourceIndex,
  ResourceRow,
  ScoreResult,
  PipelineRun,
} from '@/lib/api';
import { pipelineFailure, pipelineResults } from '@/lib/api';
import { scrubPaths } from '@/lib/redact';
import { useLabryn } from '@/lib/store';

const NONE = '—';

function fmtBytes(n: number): string {
  if (!n) return NONE;
  const units = ['B', 'KB', 'MB', 'GB'];
  let v = n;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${v < 10 && i > 0 ? v.toFixed(1) : Math.round(v)} ${units[i]}`;
}

/** What a resource's own row says about it. One fact per kind, and the fact
 *  chosen is the one that decides whether you can USE it: where a dataset came
 *  from, what a model predicts and whether it can score, how long a pipeline
 *  is. */
function detailLine(r: ResourceRow): string {
  if (r.kind === 'dataset') {
    const size = typeof r.detail.sizeBytes === 'number' ? fmtBytes(r.detail.sizeBytes) : NONE;
    return `${r.originKnown ? r.origin : 'origin unrecorded'} · ${size}`;
  }
  if (r.kind === 'model') {
    const target = r.detail.targetColumn ? `predicts ${r.detail.targetColumn}` : 'target unrecorded';
    // `scoreable` is the exact predicate for "can this score new data": a
    // fitted artefact was kept and the file still exists. 21 live rows are
    // false WITH a real score, so it says nothing about whether a score
    // exists — which is why it is a separate clause and not a dash.
    return `${target} · ${r.detail.scoreable ? 'can score new data' : 'no kept artefact'}`;
  }
  const steps = typeof r.detail.stepCount === 'number' ? r.detail.stepCount : 0;
  return `${steps} step${steps === 1 ? '' : 's'} · v${r.detail.version ?? NONE}`;
}

type Outcome =
  | { state: 'idle' }
  | { state: 'running' }
  | { state: 'done'; text: string; measured: boolean }
  | { state: 'failed'; text: string };

export default function BenchPage() {
  const { activeProject, activeProjectId, projects, projectsError } = useLabryn();
  const [made, setMade] = useState<ResourceIndex | null>(null);
  const [sources, setSources] = useState<Listing<ProjectSource> | null>(null);
  /** Which file each row will run against. Per row, not per page: a bench
   *  whose whole point is "same steps, different data" cannot have one global
   *  dataset — that is the exact constraint the pipeline runtime has and the
   *  one this screen must not repeat in its UI. */
  const [against, setAgainst] = useState<Record<string, string>>({});
  const [outcome, setOutcome] = useState<Record<string, Outcome>>({});

  const inExecute = (activeProject?.mode ?? 'build') === 'execute';

  useEffect(() => {
    if (!activeProjectId) return;
    let cancelled = false;
    void (async () => {
      const { fetchResourcesAPI, fetchProjectSourcesListing } = await import('@/lib/api');
      const [idx, src] = await Promise.all([
        // `produced: false` — you run a pipeline against a file you uploaded
        // at least as often as against one Labrynn made.
        fetchResourcesAPI({ projectId: activeProjectId, produced: false }),
        fetchProjectSourcesListing(activeProjectId),
      ]);
      if (!cancelled) {
        setMade(idx);
        setSources(src);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeProjectId]);

  const byKind = useMemo(() => {
    const rows = made?.rows ?? [];
    return {
      pipeline: rows.filter((r) => r.kind === 'pipeline'),
      model: rows.filter((r) => r.kind === 'model'),
      dataset: rows.filter((r) => r.kind === 'dataset'),
    };
  }, [made]);

  const files = sources?.rows ?? [];
  const keyOf = (r: ResourceRow) => `${r.kind}:${r.ref}`;

  const runPipeline = useCallback(
    async (r: ResourceRow) => {
      const key = keyOf(r);
      const path = against[key] || files[0]?.path;
      if (!path) return;
      setOutcome((o) => ({ ...o, [key]: { state: 'running' } }));
      try {
        const { runPipelineAPI } = await import('@/lib/api');
        const run: PipelineRun = await runPipelineAPI(r.ref, {
          datasetPath: path,
          projectId: r.projectId,
        });
        const failure = pipelineFailure(run);
        if (failure) {
          setOutcome((o) => ({
            ...o,
            [key]: { state: 'failed', text: scrubPaths(failure.error) },
          }));
          return;
        }
        const steps = pipelineResults(run).length;
        setOutcome((o) => ({
          ...o,
          [key]: {
            state: 'done',
            // Every figure here came from the run. The duration is measured;
            // the step count is what actually executed, not what was planned,
            // because the harness sends no plan total.
            text: `${steps} step${steps === 1 ? '' : 's'} ran${
              typeof run.durationSec === 'number' ? ` in ${run.durationSec}s` : ''
            }`,
            measured: true,
          },
        }));
      } catch (e) {
        setOutcome((o) => ({
          ...o,
          [key]: {
            state: 'failed',
            text: e instanceof Error ? e.message : 'That run could not be started',
          },
        }));
      }
    },
    [against, files]
  );

  const scoreModel = useCallback(
    async (r: ResourceRow) => {
      const key = keyOf(r);
      const path = against[key] || files[0]?.path;
      if (!path) return;
      setOutcome((o) => ({ ...o, [key]: { state: 'running' } }));
      try {
        const { scoreModelAPI } = await import('@/lib/api');
        const res: ScoreResult = await scoreModelAPI(r.ref, path);
        // `rowsScored` and nothing else. No accuracy is reported, because
        // scoring a new file has no labels to be right about — printing one
        // would be inventing the thing this whole product refuses to invent.
        const warn = res.warnings?.length ? ` · ${res.warnings.length} warning(s)` : '';
        setOutcome((o) => ({
          ...o,
          [key]: {
            state: 'done',
            text: `${res.rowsScored.toLocaleString()} rows scored${warn}`,
            measured: true,
          },
        }));
      } catch (e) {
        setOutcome((o) => ({
          ...o,
          [key]: {
            state: 'failed',
            text: e instanceof Error ? e.message : 'That model could not score this file',
          },
        }));
      }
    },
    [against, files]
  );

  if (!activeProjectId) {
    return (
      <div className="app-ground">
        <div className="page-shell">
          <div className="empty-state">
            <Database className="empty-state-glyph" />
            <p className="empty-state-title">No workspace open</p>
            <p className="empty-state-body">
              The bench lists what one workspace has produced. Pick one from the switcher above.
            </p>
          </div>
        </div>
      </div>
    );
  }

  const Row: React.FC<{ row: ResourceRow; action?: 'run' | 'score' }> = ({ row, action }) => {
    const key = keyOf(row);
    const state = outcome[key] ?? { state: 'idle' };
    // A model with no kept artefact cannot score, and the control says so
    // rather than failing on click. A button that offers something it will
    // refuse has told the user the wrong thing twice.
    const blocked = row.kind === 'model' && !row.detail.scoreable;
    const busy = state.state === 'running';

    return (
      <div className="row-quiet grid grid-cols-1 gap-2 lg:grid-cols-[minmax(0,1fr)_minmax(0,16rem)_auto]">
        <div className="min-w-0">
          <div className="t-sm truncate font-mono text-[var(--text-secondary)]">{row.name}</div>
          <div className="t-2xs mt-[0.15rem] font-mono text-[var(--text-faint)]">
            {detailLine(row)}
          </div>
          {state.state === 'done' && (
            <div className="t-2xs mt-1 flex items-baseline gap-1 font-mono">
              <Check className="h-3 w-3 shrink-0" style={{ color: 'var(--measured)' }} />
              <span style={{ color: 'var(--measured)' }}>{state.text}</span>
            </div>
          )}
          {state.state === 'failed' && (
            <div className="notice-warn t-2xs mt-1 px-2 py-1">
              <X className="mt-[0.15rem] h-3 w-3 shrink-0 opacity-80" />
              <span>{state.text}</span>
            </div>
          )}
        </div>

        {action && (
          <label className="min-w-0">
            <span className="sr-only">Run against</span>
            <select
              aria-label={`Run ${row.name} against`}
              value={against[key] ?? files[0]?.path ?? ''}
              onChange={(e) => setAgainst((a) => ({ ...a, [key]: e.target.value }))}
              disabled={files.length === 0 || busy}
              className="inset-well t-2xs w-full px-2 py-1 font-mono text-[var(--text-secondary)]"
            >
              {files.length === 0 ? (
                <option value="">no file in this workspace</option>
              ) : (
                files.map((f) => (
                  <option key={f.path} value={f.path}>
                    {f.name}
                  </option>
                ))
              )}
            </select>
          </label>
        )}

        {action && (
          <button
            onClick={() => (action === 'run' ? void runPipeline(row) : void scoreModel(row))}
            disabled={blocked || busy || files.length === 0}
            title={
              blocked
                ? 'This candidate was cross-validated and discarded, so there is no fitted artefact to score with.'
                : undefined
            }
            className="btn-projected t-2xs flex shrink-0 items-center gap-1 px-2 py-1"
          >
            {busy ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <Play className="h-3 w-3" />
            )}
            {action === 'run' ? 'Run' : 'Score'}
          </button>
        )}
      </div>
    );
  };

  return (
    <div className="app-ground">
      <div className="page-shell flex min-h-full flex-col gap-4 pb-4">
        <div>
          <h1 className="t-xl text-[var(--text-primary)]">The bench</h1>
          <p className="t-sm mt-1 max-w-[68ch] text-[var(--text-muted)]">
            Everything {activeProject?.name || 'this workspace'} has produced, and the controls to
            run it yourself.{' '}
            {inExecute ? (
              <>
                This workspace is in <span className="font-mono">execute</span> mode: the chat and
                investigation routes refuse, so nothing here can start the agent.
              </>
            ) : (
              <>
                This workspace is in <span className="font-mono">build</span> mode. The bench works
                either way — switching to <span className="font-mono">execute</span> in the bar
                above is what stops the agent taking part.
              </>
            )}
          </p>
        </div>

        {projectsError && (
          <div className="notice-warn t-sm px-3 py-2">
            <AlertTriangle className="mt-1 h-3.5 w-3.5 shrink-0 opacity-80" />
            <span>{projectsError} The workspaces are unread, not gone.</span>
          </div>
        )}
        {made?.error && (
          <div className="notice-warn t-sm px-3 py-2">
            <AlertTriangle className="mt-1 h-3.5 w-3.5 shrink-0 opacity-80" />
            <span>{made.error} This is not an empty bench — it is an unread one.</span>
          </div>
        )}

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <section className="pane flex flex-col">
            <header className="pane-header shrink-0">
              <div className="section-head">
                <span className="label">Pipelines</span>
                <span className="qualifier">
                  {made ? `${byKind.pipeline.length} saved` : 'reading'}
                </span>
              </div>
            </header>
            <div className="min-h-0 flex-1 overflow-y-auto p-1">
              {!made ? (
                <div className="flex items-center gap-2 p-3">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--text-faint)]" />
                </div>
              ) : byKind.pipeline.length === 0 ? (
                <p className="t-2xs px-2 py-3 font-mono text-[var(--text-faint)]">
                  nothing saved in this workspace yet
                </p>
              ) : (
                byKind.pipeline.map((r) => <Row key={keyOf(r)} row={r} action="run" />)
              )}
            </div>
          </section>

          <section className="pane flex flex-col">
            <header className="pane-header shrink-0">
              <div className="section-head">
                <span className="label">Models</span>
                <span className="qualifier">{made ? `${byKind.model.length} kept` : 'reading'}</span>
              </div>
            </header>
            <div className="min-h-0 flex-1 overflow-y-auto p-1">
              {!made ? (
                <div className="flex items-center gap-2 p-3">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--text-faint)]" />
                </div>
              ) : byKind.model.length === 0 ? (
                <p className="t-2xs px-2 py-3 font-mono text-[var(--text-faint)]">
                  nothing trained in this workspace yet
                </p>
              ) : (
                byKind.model.map((r) => <Row key={keyOf(r)} row={r} action="score" />)
              )}
            </div>
          </section>

          <section className="pane flex flex-col">
            <header className="pane-header shrink-0">
              <div className="section-head">
                <span className="label">Datasets</span>
                <span className="qualifier">
                  {made ? `${byKind.dataset.length} here` : 'reading'}
                </span>
              </div>
            </header>
            <div className="min-h-0 flex-1 overflow-y-auto p-1">
              {byKind.dataset.map((r) => (
                <Row key={keyOf(r)} row={r} />
              ))}
            </div>
          </section>
        </div>

        {/* Autorun and schedules are NOT here yet, and the reason is worth
            stating on the screen rather than leaving as a missing button.
            `PipelineConfig.schedule` is stored, validated, and fires nothing —
            its own `NOT_YET_REASONS` entry says so. The scheduler that DOES
            exist drives signals, and a signal is a pipeline plus a number it
            tracks, so scheduling a pipeline here means choosing which measured
            figure the schedule watches. */}
        <section className="pane shrink-0">
          <header className="pane-header">
            <div className="section-head">
              <span className="label">Autorun and schedules</span>
              <span className="qualifier">one figure, watched</span>
            </div>
          </header>
          <div className="p-3">
            {/* This said "not wired yet" and "nothing fires from it", which was
                true when it was written and is FALSE now:
                `POST /api/projects/{id}/pipelines/{id}/schedule` puts a saved
                pipeline on the signals scheduler. A panel telling the user
                something is unbuilt when it works is rule 6 exactly inverted,
                and `test_bench.py` was mechanically pinning the false sentence
                — so the copy could not be corrected without the test, and the
                two land together.

                No control here yet, deliberately: scheduling needs a slug, an
                interval and WHICH measured figure to watch, and a form that
                guesses any of those would schedule the wrong thing quietly.
                That is the next increment, and saying so is not the same as
                claiming the mechanism is missing. */}
            <p className="t-sm max-w-[68ch] text-[var(--text-muted)]">
              A pipeline can be put on a schedule, and a schedule <em>watches one measured
              figure</em> rather than merely firing: that is what makes it a monitor you can
              act on instead of a run nobody reads. It reuses the scheduler this machine
              already has — a due clock, a floor on how often a pipeline may re-run, and one
              refresh at a time so a train step cannot saturate the box.
            </p>
            <p className="t-sm mt-2 max-w-[68ch] text-[var(--text-muted)]">
              Setting one up needs three things a form must not guess: a permanent name, a
              cadence, and which figure of which step the schedule tracks. Until that form
              exists, ask Labrynn to schedule a pipeline in build mode.
            </p>
          </div>
        </section>
      </div>
    </div>
  );
}
