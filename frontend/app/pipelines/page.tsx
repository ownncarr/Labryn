'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Check,
  HelpCircle,
  Loader2,
  Play,
  Repeat,
  Workflow,
  X as XIcon,
} from 'lucide-react';

import { pipelineFailure, pipelineResults } from '@/lib/api';
import type {
  Listing,
  PipelineRun,
  PipelineStepResult,
  ProjectSource,
  SavedPipeline,
} from '@/lib/api';
import { cleanOutput, scrubPaths } from '@/lib/redact';
import { useLabryn } from '@/lib/store';

/**
 * Design once, keep using.
 *
 * The whole product promise, and until now it had no interface: a pipeline was
 * a row nothing could create and nothing could run. This screen is the other
 * half — pick a saved pipeline, pick a dataset, run it, watch it, read the
 * result, with no chat turn anywhere in the path.
 *
 * There is no model in this flow by design. A re-run that consults an LLM is a
 * new investigation wearing the old one's name, and would not be reproducible.
 *
 * API contract this is written against (see the report):
 *   GET  /api/projects/pipelines/all            -> SavedPipeline[]      (exists)
 *   GET  /api/projects/{pid}/sources            -> ProjectSource[]      (exists)
 *   POST /api/pipelines/{plid}/run  {datasetPath, projectId?, version?}
 *                                               -> PipelineRun
 *   GET  /api/pipelines/{plid}/runs             -> PipelineRun[]
 * The last two are being added alongside this. Until they land the Run button
 * reports exactly that, rather than spinning.
 */
/** When a run happened, in the reader's own timezone.
 *
 * `startedAt` and `finishedAt` are on every run row and this page rendered
 * neither, under a comment asserting the row carried no timestamp — so nine
 * runs of one pipeline were nine identical lines and you could not find the one
 * you had just made. */
function runWhen(run: PipelineRun): string {
  const iso = run.startedAt || run.finishedAt;
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const sameDay = d.toDateString() === new Date().toDateString();
  const time = d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  return sameDay
    ? `today ${time}`
    : `${d.toLocaleDateString(undefined, { day: '2-digit', month: 'short' })} ${time}`;
}

/** A step's outcome as the wire actually carries it — `ok` is declared
 *  non-optional in lib/api.ts, which is exactly the guarantee that did not
 *  hold for `gate.confidence`. */
const ok = (st: PipelineStepResult): boolean | undefined =>
  (st as { ok?: boolean }).ok;

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function PipelinesPage() {
  const { projects, projectsError } = useLabryn();

  const [listing, setListing] = useState<Listing<SavedPipeline> | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  // Which workspace's data to run it against. Defaults to the workspace the
  // pipeline came from, but the point of a pipeline is that it does not have
  // to stay there.
  const [dataProjectId, setDataProjectId] = useState<string>('');
  const [sources, setSources] = useState<Listing<ProjectSource> | null>(null);
  const [datasetPath, setDatasetPath] = useState<string>('');

  const [run, setRun] = useState<PipelineRun | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [history, setHistory] = useState<Listing<PipelineRun> | null>(null);
  /** A `?id=` that matches no saved pipeline. Named, not swallowed. */
  const [missingId, setMissingId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const { fetchAllPipelinesAPI } = await import('@/lib/api');
      const result = await fetchAllPipelinesAPI();
      if (cancelled) return;
      setListing(result);
      // ?id= arrives from the home shelf. Read from location rather than
      // useSearchParams so this page needs no Suspense boundary.
      //
      // A link that names a pipeline gets THAT pipeline or nothing. This fell
      // back to `rows[0]` when the id was stale or wrong, so a bookmarked or
      // shared link silently selected a different pipeline and the Run button
      // — one click away, already primed with a dataset — ran it.
      const wanted = new URLSearchParams(window.location.search).get('id');
      const pick = wanted
        ? result.rows.find((p) => p.pipelineId === wanted)
        : result.rows[0];
      if (pick) {
        setSelectedId(pick.pipelineId);
        setDataProjectId(pick.projectId);
      } else if (wanted) {
        setMissingId(wanted);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const selected = listing?.rows.find((p) => p.pipelineId === selectedId) || null;

  // Sources for the chosen workspace.
  useEffect(() => {
    if (!dataProjectId) return;
    let cancelled = false;
    setSources(null);
    setDatasetPath('');
    void (async () => {
      const { fetchProjectSourcesListing } = await import('@/lib/api');
      const result = await fetchProjectSourcesListing(dataProjectId);
      if (cancelled) return;
      setSources(result);
      const first = result.rows.find((r) => r.attached) || result.rows[0];
      if (first) setDatasetPath(first.path);
    })();
    return () => {
      cancelled = true;
    };
  }, [dataProjectId]);

  const loadHistory = useCallback(async (pipelineId: string) => {
    const { fetchPipelineRunsAPI } = await import('@/lib/api');
    setHistory(await fetchPipelineRunsAPI(pipelineId));
  }, []);

  useEffect(() => {
    setRun(null);
    setRunError(null);
    setHistory(null);
    if (selectedId) void loadHistory(selectedId);
  }, [selectedId, loadHistory]);

  /** Run it. Sync in the common case; polled when the server queues it. */
  const start = async () => {
    if (!selected || !datasetPath) return;
    setStarting(true);
    setRunError(null);
    setRun(null);
    try {
      const { runPipelineAPI, fetchPipelineRunsAPI } = await import('@/lib/api');
      let current = await runPipelineAPI(selected.pipelineId, {
        datasetPath,
        projectId: dataProjectId,
        version: selected.version,
      });
      setRun(current);

      // A queued run is answered before it finishes. Poll its own run row —
      // and give up out loud rather than polling forever, which is the same
      // permanent-spinner failure this codebase already had once.
      for (let i = 0; current.status === 'running' && i < 60; i += 1) {
        await new Promise((r) => setTimeout(r, 1500));
        const runs = await fetchPipelineRunsAPI(selected.pipelineId);
        const fresh = runs.rows.find((r) => r.runId === current.runId);
        if (!fresh) break;
        current = fresh;
        setRun(current);
      }
      if (current.status === 'running') {
        setRunError(
          'The run is still going after 90 seconds. It has not failed — reload this page to pick it up.'
        );
      }
      void loadHistory(selected.pipelineId);
    } catch (e) {
      setRunError(e instanceof Error ? e.message : 'The run could not be started.');
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="app-ground flex h-full w-full flex-col overflow-y-auto lg:overflow-hidden">
      {/* `max-w-6xl` (1152px) left ~200px dead on a 1365px window while the
          list column was too narrow for its own titles. Wider cap, and the
          columns now share the viewport height and scroll INTERNALLY, so the
          shelf is as tall as the page instead of stopping at 70vh with empty
          ground beneath it. */}
      <div className="mx-auto flex w-full max-w-[100rem] flex-col px-6 py-5 lg:min-h-0 lg:flex-1">
        <header className="mb-4 shrink-0">
          <h1 className="t-xl text-[var(--text-primary)]">Saved pipelines</h1>
          <p className="t-sm mt-1.5 max-w-[68ch] leading-relaxed text-[var(--text-secondary)]">
            The steps of an investigation you already approved, on data you choose now. No
            conversation, no model in the loop — the same operations in the same order, so two
            runs differ only where the data differs.
          </p>
        </header>

        <div className="grid grid-cols-1 gap-5 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,23rem)_minmax(0,1fr)]">
          {/* -------------------------------------------------- the shelf */}
          <section className="pane flex min-h-[16rem] flex-col lg:h-full lg:min-h-0">
            <header className="pane-header flex shrink-0 items-baseline justify-between px-3.5 py-2.5">
              <span className="t-eyebrow">Pipelines</span>
              {listing && !listing.error && (
                <span className="t-sm text-[var(--text-faint)]">{listing.rows.length}</span>
              )}
            </header>
            <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
              {listing === null ? (
                <div className="flex h-full items-center justify-center">
                  <Loader2 className="h-4 w-4 animate-spin text-[var(--text-faint)]" />
                </div>
              ) : listing.error ? (
                <div className="empty-state">
                  <span className="empty-state-glyph">
                    <AlertTriangle className="h-4.5 w-4.5" strokeWidth={1.5} />
                  </span>
                  <span className="empty-state-title">Could not read the list</span>
                  <p className="empty-state-body">{listing.error}</p>
                </div>
              ) : listing.rows.length === 0 ? (
                <div className="empty-state">
                  <span className="empty-state-glyph">
                    <Workflow className="h-4.5 w-4.5" strokeWidth={1.5} />
                  </span>
                  <span className="empty-state-title">Nothing saved yet</span>
                  <p className="empty-state-body">
                    Finish an investigation, then ask Labrynn to save it as a pipeline. It
                    stays in the harness — this is where you re-run it.
                  </p>
                </div>
              ) : (
                <div className="flex flex-col gap-0.5">
                  {listing.rows.map((p) => (
                    <button
                      key={p.pipelineId}
                      onClick={() => {
                        setSelectedId(p.pipelineId);
                        setDataProjectId(p.projectId);
                      }}
                      data-active={p.pipelineId === selectedId}
                      className={`row-quiet px-2.5 py-2 text-left ${
                        p.pipelineId === selectedId ? 'bg-[rgba(255,255,255,0.055)]' : ''
                      }`}
                    >
                      {/* The workspace comes FIRST and is never truncated. 27
                          pipelines promoted from one investigation share a
                          name, so a single truncated title rendered 27 rows
                          reading "Fit a logistic regression predicting
                          churned…" — identical, and the only distinguishing
                          field was the workspace at the END of the meta line,
                          exactly where `truncate` cut it. A list you cannot
                          tell apart is a list you cannot use. */}
                      <div className="t-2xs flex items-baseline gap-1.5 font-mono text-[var(--text-faint)]">
                        <span className="truncate text-[var(--text-secondary)]">
                          {p.projectName || p.projectId}
                        </span>
                        <span className="shrink-0">
                          v{p.version} · {p.steps.length} step
                          {p.steps.length === 1 ? '' : 's'}
                        </span>
                      </div>
                      {/* Two lines, wrapped rather than cut: the tail of a
                          pipeline's name is usually the part that identifies
                          it. */}
                      <div className="t-sm mt-0.5 line-clamp-2 leading-snug text-[var(--text-secondary)]">
                        {p.name || p.pipelineId}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </section>

          {/* -------------------------------------------------- run it */}
          <section className="min-w-0 space-y-5 lg:h-full lg:overflow-y-auto lg:pr-1">
            {!selected ? (
              <div className="pane empty-state">
                <span className="empty-state-title">
                  {missingId ? 'That pipeline is not here' : 'No pipeline selected'}
                </span>
                <p className="empty-state-body">
                  {missingId
                    ? `Nothing saved has the id ${missingId} — it may have been deleted, or belong to another install. Pick one on the left; nothing has been selected for you, because running the wrong pipeline is worse than running none.`
                    : 'Pick one on the left to re-run it.'}
                </p>
              </div>
            ) : (
              <>
                <div className="pane p-4">
                  <div className="t-eyebrow mb-1.5">Steps this will run</div>
                  <ol className="space-y-1">
                    {selected.steps.map((st, i) => (
                      <li key={i} className="t-sm flex gap-2 text-[var(--text-secondary)]">
                        <span className="text-[var(--text-faint)]">{i + 1}.</span>
                        <span className="min-w-0 truncate">
                          {st.label || st.capability || 'step'}
                        </span>
                      </li>
                    ))}
                  </ol>

                  <div className="mt-4 grid grid-cols-1 gap-3 border-t border-[var(--line-faint)] pt-4 sm:grid-cols-2">
                    <label className="block">
                      <span className="t-eyebrow mb-1.5 block">Workspace</span>
                      {/* An empty picker is not the same fact as an unreadable
                          one, and picking a dataset is the whole screen. */}
                      {projects.length === 0 && projectsError && (
                        <p className="t-sm px-1 py-1.5" style={{ color: 'var(--caution)' }}>
                          {projectsError}
                        </p>
                      )}
                      <select
                        value={dataProjectId}
                        onChange={(e) => setDataProjectId(e.target.value)}
                        className="t-sm w-full rounded-[var(--radius)] border border-[var(--line)] bg-[var(--surface-2)] px-2.5 py-1.5 text-[var(--text-secondary)] outline-none"
                      >
                        {projects.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name || p.id}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label className="block">
                      <span className="t-eyebrow mb-1.5 block">Dataset</span>
                      {sources === null ? (
                        <div className="t-sm px-1 py-1.5 text-[var(--text-faint)]">Reading…</div>
                      ) : sources.error ? (
                        <div className="t-sm px-1 py-1.5" style={{ color: 'var(--caution)' }}>
                          {sources.error}
                        </div>
                      ) : sources.rows.length === 0 ? (
                        <div className="t-sm px-1 py-1.5 text-[var(--text-muted)]">
                          This workspace has no files to run on.
                        </div>
                      ) : (
                        <select
                          value={datasetPath}
                          onChange={(e) => setDatasetPath(e.target.value)}
                          className="t-sm w-full rounded-[var(--radius)] border border-[var(--line)] bg-[var(--surface-2)] px-2.5 py-1.5 text-[var(--text-secondary)] outline-none"
                        >
                          {sources.rows.map((src) => (
                            <option key={src.path} value={src.path}>
                              {src.name} · {formatBytes(src.sizeBytes)}
                              {src.rowCount ? ` · ${src.rowCount.toLocaleString()} rows` : ''}
                            </option>
                          ))}
                        </select>
                      )}
                    </label>
                  </div>

                  <div className="mt-3.5 flex items-center gap-2.5">
                    <button
                      onClick={() => void start()}
                      disabled={!datasetPath || starting}
                      className="btn-primary t-sm flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 disabled:opacity-40"
                    >
                      {starting ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Play className="h-3.5 w-3.5" />
                      )}
                      {starting ? 'Running…' : 'Run on this data'}
                    </button>
                    <span className="t-sm text-[var(--text-faint)]">
                      Same steps, new data. Nothing is asked of a model.
                    </span>
                  </div>

                  {runError && (
                    <div className="notice-warn t-sm mt-3 px-3 py-2">
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 opacity-80" />
                      <span>{runError}</span>
                    </div>
                  )}
                </div>

                {run && <RunReport run={run} />}

                <div className="pane p-4">
                  <div className="t-eyebrow mb-2">Previous runs</div>
                  {history === null ? (
                    <div className="t-sm text-[var(--text-faint)]">Reading…</div>
                  ) : history.error ? (
                    <p className="t-sm" style={{ color: 'var(--caution)' }}>
                      {history.error}
                    </p>
                  ) : history.rows.length === 0 ? (
                    <p className="t-sm text-[var(--text-muted)]">
                      This pipeline has not been run yet.
                    </p>
                  ) : (
                    <div className="flex flex-col gap-0.5">
                      {/* WHEN comes first, because that is what the reader is
                          scanning for: "the one I just ran". Then the file, how
                          far it got, how long it took, and its id. */}
                      {history.rows.map((r) => {
                        const why = pipelineFailure(r);
                        const when = runWhen(r);
                        return (
                          <div key={r.runId} className="row-quiet px-2.5 py-2">
                            <div className="flex items-baseline gap-3">
                              <span className="t-2xs w-[11ch] shrink-0 font-mono text-[var(--text-secondary)]">
                                {when || '—'}
                              </span>
                              <span className="t-sm min-w-0 flex-1 truncate text-[var(--text-muted)]">
                                {r.datasetPath ? scrubPaths(r.datasetPath) : '—'}
                                {typeof r.datasetRowCount === 'number'
                                  ? ` · ${r.datasetRowCount.toLocaleString()} rows`
                                  : ''}
                              </span>
                              {/* The DENOMINATOR is how many steps the pipeline
                                  has, and `results[]` only holds the ones that
                                  reported — live run `plrun-5ceb009d7a` died at
                                  step 1 of 3 and carries one result, so this
                                  read "1/1": a complete run. An unknown total
                                  is a question mark, never the numerator. */}
                              <span className="t-2xs shrink-0 font-mono text-[var(--text-faint)]">
                                {r.stepsRun ?? pipelineResults(r).length}/{r.stepsTotal ?? '?'}
                              </span>
                              <span className="t-2xs w-[6ch] shrink-0 text-right font-mono text-[var(--text-faint)]">
                                {typeof r.durationSec === 'number' ? `${r.durationSec.toFixed(2)}s` : ''}
                              </span>
                              <span
                                className="t-2xs w-[8ch] shrink-0 text-right"
                                style={{
                                  color:
                                    r.status === 'complete'
                                      ? 'var(--text-muted)'
                                      : 'var(--caution)',
                                }}
                              >
                                {r.status}
                              </span>
                              <span className="t-2xs shrink-0 font-mono text-[var(--text-faint)]">
                                {r.runId.replace(/^plrun-/, '')}
                              </span>
                            </div>
                            {why && (
                              // `cleanOutput`, not `scrubPaths`. scrubPaths only
                              // reduces a host path to a filename — it leaves the
                              // stack frame and the SOURCE LINE the frame echoes,
                              // which is how this page came to print
                              // `model = LogisticRegression(...).fit(X, y)`.
                              <div className="t-2xs mt-0.5 truncate" style={{ color: 'var(--caution)' }}>
                                {cleanOutput(why.error)}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}

/** What the run did, step by step. A failed step says so on its own line —
 *  a run is not a single pass/fail, and reporting it as one is how "complete"
 *  came to mean "stopped".
 *
 *  This read `run.steps` and `run.error`, neither of which the backend has ever
 *  sent: the steps are in `results[]` and the reason is on the step that failed,
 *  alongside an `errorClass` and a written `remediation`. Both reads came back
 *  undefined, so the page rendered the single word "failed" over a payload that
 *  already said what to do about it. */
const RunReport: React.FC<{ run: PipelineRun }> = ({ run }) => {
  const failed = run.status !== 'complete' && run.status !== 'running';
  const steps = pipelineResults(run);
  const failure = pipelineFailure(run);
  // `results[]` holds the steps that REPORTED, so a run that died at step 2 of
  // 5 carries two of them. Defaulting the total to that length turned every
  // dead run into "2 of 2 steps" — a completed one. When the server does not
  // say how many there were, say so.
  const ran = run.stepsRun ?? steps.length;
  const progress =
    typeof run.stepsTotal === 'number'
      ? `${ran} of ${run.stepsTotal} step${run.stepsTotal === 1 ? '' : 's'}`
      : `${ran} step${ran === 1 ? '' : 's'} reported, total unknown`;
  return (
    <div className="pane p-4">
      <div className="flex items-center gap-2">
        <span className="t-eyebrow">Result</span>
        <span
          className="t-2xs flex items-center gap-1 rounded-[var(--radius-sm)] px-1.5 py-0.5"
          style={
            failed
              ? { color: 'var(--caution)', background: 'var(--caution-dim)' }
              : { color: 'var(--text-primary)', background: 'rgba(255,255,255,0.11)' }
          }
        >
          {run.status === 'running' ? (
            <Loader2 className="h-2.5 w-2.5 animate-spin" />
          ) : failed ? (
            <XIcon className="h-2.5 w-2.5" />
          ) : (
            <Check className="h-2.5 w-2.5" />
          )}
          {run.status}
        </span>
        {steps.length > 0 && (
          <span className="t-sm text-[var(--text-faint)]">
            {progress}
            {typeof run.durationSec === 'number' ? ` · ${run.durationSec.toFixed(2)}s` : ''}
          </span>
        )}
        <span className="t-mono ml-auto text-[var(--text-faint)]">
          {runWhen(run) ? `${runWhen(run)} · ` : ''}
          {run.runId}
        </span>
      </div>

      {/* The reason, and what to do about it. `remediation` is a whole sentence
          written for the person reading it — withholding it while showing the
          word "failed" is the difference between a product and a status code. */}
      {failure && (
        <div className="notice-warn t-sm mt-2.5 px-3 py-2">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 opacity-80" />
          <div className="min-w-0">
            <p>{cleanOutput(failure.error)}</p>
            {failure.remediation && (
              <p className="mt-1 text-[var(--text-secondary)]">{cleanOutput(failure.remediation)}</p>
            )}
            {failure.errorClass && (
              <p className="t-2xs mt-1 font-mono text-[var(--text-faint)]">{failure.errorClass}</p>
            )}
          </div>
        </div>
      )}

      {steps.length > 0 && (
        <ol className="mt-2.5 space-y-1.5">
          {steps.map((st, i) => (
            <li key={st.index ?? i} className="flex items-baseline gap-2">
              <span className="t-mono shrink-0 text-[var(--text-faint)]">
                {(st.index ?? i) + 1}
              </span>
              <span className="t-sm min-w-0 flex-1 text-[var(--text-secondary)]">
                {scrubPaths(st.label || st.capability || 'step')}
                {/* Not repeated when it is already the headline above. */}
                {st.error && st.error !== failure?.error && (
                  <span className="t-2xs block" style={{ color: 'var(--caution)' }}>
                    {cleanOutput(st.error)}
                  </span>
                )}
              </span>
              {typeof st.durationSec === 'number' && (
                <span className="t-2xs shrink-0 font-mono text-[var(--text-faint)]">
                  {st.durationSec.toFixed(2)}s
                </span>
              )}
              {/* `ok` is declared non-optional and IS on every live step row,
                  but the same non-optional declaration is what let
                  `gate.confidence` crash the workspace: a wire field the type
                  system cannot police. An absent `ok` is falsy, so this marked
                  a step that succeeded FAILED. Only an explicit false is a
                  failure; an absent one is unreported. */}
              {ok(st) === false ? (
                <XIcon className="h-3 w-3 shrink-0" style={{ color: 'var(--caution)' }} />
              ) : ok(st) === true ? (
                <Check className="h-3 w-3 shrink-0 text-[var(--text-muted)]" />
              ) : (
                <HelpCircle
                  className="h-3 w-3 shrink-0 text-[var(--text-faint)]"
                  aria-label="this step did not report an outcome"
                />
              )}
            </li>
          ))}
        </ol>
      )}

      {/* The file, by name. The full host path was printed three times on this
          screen; the reader cannot act on `C:\\Users\\…` and it is not theirs. */}
      {run.datasetPath && (
        <p className="t-2xs mt-3 flex items-center gap-1.5 border-t border-[var(--line-faint)] pt-2.5 font-mono text-[var(--text-faint)]">
          <Repeat className="h-3 w-3" />
          ran on {scrubPaths(run.datasetPath)}
          {typeof run.datasetRowCount === 'number'
            ? ` · ${run.datasetRowCount.toLocaleString()} rows`
            : ''}
          {run.datasetSha256 ? ` · ${run.datasetSha256.slice(0, 12)}` : ''}
        </p>
      )}
    </div>
  );
};
