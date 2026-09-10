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

import Sparkline, { type SparkPoint } from '@/components/workspace/Sparkline';
import { pipelineFailure, pipelineResults, stepFacts, type StepFact } from '@/lib/api';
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
 *
 * ON THE PANELS WITH NOTHING IN THEM
 *
 * The reference design for this screen carries an approval record, a version
 * history with a change note per version, a per-run score plotted across every
 * run, a preflight schema check against the columns the pipeline was approved
 * against, and a manifest of the files the last run wrote. The wire carries
 * NONE of those today — `SavedPipeline` is an id, a version, a name, steps and
 * a created-at; `PipelineRun` is a status, a dataset, step counts, a duration
 * and timestamps.
 *
 * So each of those panels is built in the reference's shape and says, inside
 * itself, that the fact is not recorded. That is the deliberate choice: a
 * missing panel hides a gap, and an invented figure on a provenance panel —
 * a score nobody measured, a run hash nobody wrote — is the single worst thing
 * this product could put on a screen. Every number below comes off the wire.
 */
/** When a run happened, in the reader's own timezone.
 *
 * `startedAt` and `finishedAt` are on every run row and this page rendered
 * neither, under a comment asserting the row carried no timestamp — so nine
 * runs of one pipeline were nine identical lines and you could not find the one
 * you had just made. */
function whenLabel(iso: string | undefined | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const sameDay = d.toDateString() === new Date().toDateString();
  const time = d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  return sameDay
    ? `today ${time}`
    : `${d.toLocaleDateString(undefined, { day: '2-digit', month: 'short' })} ${time}`;
}

/** The same, for a run row — whichever of its two timestamps it carries. */
function runWhen(run: PipelineRun): string {
  return whenLabel(run.startedAt || run.finishedAt);
}

/** A date on its own, for a saved-at. `createdAt` arrives as
 *  "2026-09-10 03:08:56" rather than ISO-8601, so an unparseable value is
 *  echoed rather than rendered as "Invalid Date". */
function shortDate(value: string | undefined | null): string {
  if (!value) return '';
  const d = new Date(value.replace(' ', 'T'));
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString(undefined, { day: '2-digit', month: 'short' });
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

/** The reference gives every step a short title and a sentence beneath it. A
 *  saved step carries ONE prose field, `label`, so the title is its first
 *  sentence and the sentence is the remainder — the same words, typeset. When
 *  the label is a single sentence there is no remainder and the step is a title
 *  alone; nothing is written to fill the gap.
 *
 *  The `\s+` after the full stop is load-bearing: without it
 *  "Profile data/sales.csv to verify…" splits at "sales." */
function splitLabel(label: string): [string, string] {
  const m = /^(.+?[.!?])\s+(\S[\s\S]*)$/.exec(label);
  return m ? [m[1], m[2]] : [label, ''];
}


/** One preflight line: what was checked, and whether it is satisfied.
 *  `handled: true` is the reference's `!` — a condition that is not a failure
 *  and will be dealt with and recorded, as against a tick's plain yes. */
type Preflight = { satisfied: boolean; text: string };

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

  const runRows = history?.rows ?? [];
  const chosen = sources?.rows.find((s) => s.path === datasetPath) || null;

  /* Every run's duration, oldest first — the ONE figure a run row actually
     measures. The reference plots a score here; no run of any pipeline records
     one, so the score is stated as unrecorded above and this plots what was
     genuinely measured, labelled as itself. `Sparkline` renders nothing at all
     when this array is empty. */
  const durationPoints: SparkPoint[] = runRows
    .filter((r) => typeof r.durationSec === 'number' && (r.startedAt || r.finishedAt))
    .map((r) => ({ at: (r.startedAt || r.finishedAt)!, value: r.durationSec! }))
    .reverse();

  /* What is checked before the run, from what the wire carries. Three lines,
     and the third is the honest one: the pipeline was saved without the schema
     it was approved against, so there is nothing to check the file against. */
  const preflight: Preflight[] = selected
    ? [
        chosen
          ? typeof chosen.rowCount === 'number' && typeof chosen.columnCount === 'number'
            ? {
                satisfied: true,
                text: `${chosen.name} has ${chosen.rowCount.toLocaleString()} rows and ${chosen.columnCount} columns.`,
              }
            : {
                satisfied: false,
                text: `${chosen.name} has not been profiled, so its rows and columns are not known before it runs.`,
              }
          : { satisfied: false, text: 'No file is chosen yet, so nothing has been checked.' },
        {
          satisfied: selected.steps.some((s) => s.bindings?.length),
          text: `${selected.steps.filter((s) => s.bindings?.length).length} of ${
            selected.steps.length
          } steps are bound to the file you choose${
            selected.steps.some((s) => s.bindings?.length)
              ? '.'
              : ' — the rest run on whatever they were saved with.'
          }`,
        },
        {
          satisfied: false,
          text: 'The columns and types this pipeline was approved against were not recorded when it was saved, so no schema check runs and no cast is recorded.',
        },
      ]
    : [];

  return (
    <div className="app-ground flex h-full w-full flex-col overflow-y-auto lg:overflow-hidden">
      {/* Three columns, as the reference: the shelf, the pipeline, its runs.
          Each scrolls INTERNALLY so the rails are as tall as the page rather
          than stopping short with empty ground beneath them. */}
      <div className="page-shell flex flex-col lg:min-h-0 lg:flex-1">
        <div className="grid grid-cols-1 gap-4 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,18rem)_minmax(0,1fr)_minmax(0,20rem)]">
          {/* ============================================== the shelf */}
          <section className="pane flex min-h-[16rem] flex-col lg:h-full lg:min-h-0">
            <header className="pane-header flex shrink-0 items-center justify-between">
              <span className="t-eyebrow">Saved pipelines</span>
              {listing && !listing.error && (
                <span className="t-mono text-[var(--text-faint)]">{listing.rows.length}</span>
              )}
            </header>
            <div className="min-h-0 flex-1 overflow-y-auto p-1">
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
                <div className="flex flex-col gap-1">
                  {listing.rows.map((p) => (
                    <button
                      key={p.pipelineId}
                      onClick={() => {
                        setSelectedId(p.pipelineId);
                        setDataProjectId(p.projectId);
                      }}
                      data-active={p.pipelineId === selectedId}
                      className={`row-quiet text-left ${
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
                      <div className="t-mono flex items-baseline gap-1 text-[var(--text-faint)]">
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
                      <div className="t-sm mt-1 line-clamp-2 text-[var(--text-secondary)]">
                        {p.name || p.pipelineId}
                      </div>
                      {/* The reference's last-run line. How many times a
                          pipeline has run is a per-pipeline request, and 27
                          rows would be 27 of them, so the mono line carries
                          the fact the list response does hold: when it was
                          saved. The run count for the SELECTED pipeline is in
                          the right rail's header, where it is free. */}
                      <div className="t-mono mt-1 text-[var(--text-faint)]">
                        saved {shortDate(p.createdAt) || 'date not recorded'}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
            {/* Pinned, as the reference pins it. Disabled and saying why: there
                is no import endpoint in this build, and a button that silently
                does nothing is worse than one that admits it. */}
            <footer className="shrink-0 border-t border-[var(--line-faint)] p-2">
              <button
                disabled
                title="This build of the harness has no pipeline import endpoint."
                className="t-sm w-full cursor-not-allowed rounded-[var(--radius)] border border-[var(--line)] bg-[var(--surface-2)] px-3 py-1 text-[var(--text-faint)]"
              >
                Import a pipeline
              </button>
            </footer>
          </section>

          {/* ============================================== the pipeline */}
          <section className="min-w-0 lg:h-full lg:overflow-y-auto lg:pr-1">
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
              <div className="space-y-6">
                {/* ------------------------------------------ the header */}
                <header className="border-b border-[var(--line-faint)] pb-4">
                  <div className="flex flex-wrap items-baseline gap-x-3 gap-y-2">
                    <h1 className="t-xl min-w-0 text-[var(--text-primary)]">
                      {selected.name || selected.pipelineId}
                    </h1>
                    <span className="tag">v{selected.version}</span>
                    {/* The reference reads "approved 6 Sep by you". Nothing on
                        the wire records who approved a pipeline or when, so the
                        slot says that rather than borrowing `createdAt` and
                        calling it an approval. */}
                    <span
                      className="tag tag-withheld"
                      title="No approval record exists on the wire — not who approved this, and not when."
                    >
                      approval not recorded
                    </span>
                    <span className="tag">
                      {selected.steps.length} step{selected.steps.length === 1 ? '' : 's'}
                    </span>
                  </div>
                  <p className="t-md mt-2 max-w-[72ch] text-[var(--text-secondary)]">
                    The steps of an investigation you already approved, on data you choose now.{' '}
                    <strong className="font-semibold text-[var(--text-primary)]">
                      No conversation, no model in the loop
                    </strong>{' '}
                    — the same operations in the same order, so two runs differ only where the
                    data differs.
                  </p>
                  <p className="t-mono mt-2 text-[var(--text-faint)]">
                    {selected.pipelineId} · {selected.projectName || selected.projectId}
                  </p>
                </header>

                {/* ------------------------------------------ what will run */}
                <section>
                  <div className="section-head">
                    <span className="label">What will run</span>
                    <span className="qualifier">in this order, nothing else</span>
                  </div>
                  <ol className="mt-3 space-y-4">
                    {selected.steps.map((st, i) => {
                      const [title, rest] = splitLabel(st.label || st.capability || 'step');
                      return (
                        <li
                          key={i}
                          className="grid grid-cols-[2.25rem_minmax(0,1fr)] gap-x-2 border-t border-[var(--line-faint)] pt-4 first:border-t-0 first:pt-0"
                        >
                          <span className="t-mono text-[var(--text-faint)]">
                            {String(i + 1).padStart(2, '0')}
                          </span>
                          <div className="min-w-0">
                            <div className="t-md font-semibold text-[var(--text-primary)]">
                              {scrubPaths(title)}
                            </div>
                            {rest && (
                              <p className="t-sm mt-1 text-[var(--text-secondary)]">
                                {scrubPaths(rest)}
                              </p>
                            )}
                            {/* Chips, not a code block. `.tag` is already the
                                product's vocabulary for machine state, and it
                                is mono for that reason — so the facts about a
                                step read as facts without a `<code>` element
                                or an `.inset-well` framing them as source. */}
                            {(() => {
                              const facts = stepFacts(st);
                              if (facts.length === 0) return null;
                              return (
                                <div className="mt-2 flex flex-wrap gap-1">
                                  {st.capability && (
                                    <span className="tag">
                                      <span className="text-[var(--text-faint)]">runs</span>{' '}
                                      {st.capability}
                                    </span>
                                  )}
                                  {facts.map((f: StepFact, j: number) => (
                                    <span
                                      key={j}
                                      className={f.withheld ? 'tag tag-withheld' : 'tag'}
                                    >
                                      <span className="text-[var(--text-faint)]">{f.label}</span>{' '}
                                      {f.value}
                                    </span>
                                  ))}
                                </div>
                              );
                            })()}
                          </div>
                        </li>
                      );
                    })}
                  </ol>
                </section>

                {/* ------------------------------------------ run it */}
                <div className="pane grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,20rem)]">
                  <div className="space-y-3 p-3">
                    <div className="t-eyebrow">Run these steps on</div>

                    {/* An empty picker is not the same fact as an unreadable
                        one, and picking a dataset is the whole screen. */}
                    {projects.length === 0 && projectsError && (
                      <p className="t-sm" style={{ color: 'var(--caution)' }}>
                        {projectsError}
                      </p>
                    )}
                    <label className="block">
                      <span className="t-mono mb-1 block text-[var(--text-faint)]">workspace</span>
                      <select
                        value={dataProjectId}
                        onChange={(e) => setDataProjectId(e.target.value)}
                        className="inset-well t-mono w-full px-2 py-1 text-[var(--text-secondary)] outline-none"
                      >
                        {projects.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name || p.id}
                          </option>
                        ))}
                      </select>
                    </label>

                    {sources === null ? (
                      <div className="t-sm text-[var(--text-faint)]">Reading…</div>
                    ) : sources.error ? (
                      <div className="t-sm" style={{ color: 'var(--caution)' }}>
                        {sources.error}
                      </div>
                    ) : sources.rows.length === 0 ? (
                      <div className="t-sm text-[var(--text-muted)]">
                        This workspace has no files to run on.
                      </div>
                    ) : (
                      <select
                        value={datasetPath}
                        onChange={(e) => setDatasetPath(e.target.value)}
                        aria-label="Dataset"
                        className="inset-well t-mono w-full px-2 py-2 text-[var(--text-secondary)] outline-none"
                      >
                        {sources.rows.map((src) => (
                          <option key={src.path} value={src.path}>
                            {src.name}
                            {src.rowCount ? ` — ${src.rowCount.toLocaleString()} rows` : ''} —{' '}
                            {formatBytes(src.sizeBytes)}
                          </option>
                        ))}
                      </select>
                    )}

                    <div className="flex flex-wrap items-center gap-3">
                      {/* --projected: the action not yet taken, and the running
                          state once it is. */}
                      <button
                        onClick={() => void start()}
                        disabled={!datasetPath || starting}
                        className="btn-primary t-sm flex items-center gap-1 rounded-[var(--radius)] px-3 py-2"
                        style={
                          !datasetPath || starting
                            ? { background: 'var(--surface-4)', color: 'var(--text-faint)' }
                            : { background: 'var(--projected)', color: 'var(--bg-base)' }
                        }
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
                      <div className="notice-warn t-sm px-2 py-2">
                        <AlertTriangle className="mt-1 h-3.5 w-3.5 shrink-0 opacity-80" />
                        <span>{runError}</span>
                      </div>
                    )}
                  </div>

                  {/* The preflight column. A tick is satisfied; `!` is a
                      condition that is not a failure — it will be handled, and
                      what happened is recorded. */}
                  <div className="space-y-2 border-t border-[var(--line-faint)] p-3 lg:border-t-0 lg:border-l">
                    <div className="t-eyebrow">Checked against this file first</div>
                    <ul className="space-y-2">
                      {preflight.map((line, i) => (
                        <li key={i} className="flex gap-2">
                          {line.satisfied ? (
                            <Check
                              className="mt-1 h-3 w-3 shrink-0"
                              style={{ color: 'var(--measured)' }}
                              aria-label="satisfied"
                            />
                          ) : (
                            <span
                              className="t-mono shrink-0 text-center"
                              style={{ color: 'var(--projected)', width: '0.75rem' }}
                              aria-label="handled and recorded"
                            >
                              !
                            </span>
                          )}
                          <span className="t-sm text-[var(--text-secondary)]">{line.text}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>

                {run && <RunReport run={run} />}

                {/* ------------------------------------------ version history */}
                <section>
                  <div className="section-head">
                    <span className="label">Version history</span>
                    <span className="qualifier">a new version is cut whenever a step changes</span>
                  </div>
                  {/* One row, because the list endpoint returns the LATEST
                      version of each pipeline and no earlier version, and no
                      change note, is stored anywhere. The shape is the
                      reference's; the missing halves say so. */}
                  <div className="mt-2 grid grid-cols-[3rem_5rem_minmax(0,1fr)] items-baseline gap-x-3 border-t border-[var(--line-faint)] py-2">
                    <span className="t-mono" style={{ color: 'var(--projected)' }}>
                      v{selected.version}
                    </span>
                    <span className="t-mono text-[var(--text-faint)]">
                      {shortDate(selected.createdAt) || '—'}
                    </span>
                    <span className="t-sm text-[var(--text-muted)]">
                      What changed is not recorded. Only the current version is kept, so earlier
                      versions of these steps cannot be shown or compared.
                    </span>
                  </div>
                </section>
              </div>
            )}
          </section>

          {/* ============================================== previous runs */}
          <section className="pane flex min-h-[16rem] flex-col lg:h-full lg:min-h-0">
            <header className="pane-header flex shrink-0 items-center justify-between">
              <span className="t-eyebrow">Previous runs</span>
              {history && !history.error && (
                <span className="t-mono text-[var(--text-faint)]">{runRows.length}</span>
              )}
            </header>

            <div className="min-h-0 flex-1 overflow-y-auto">
              {/* --------------------------------- the figure, and the chart */}
              <div className="border-b border-[var(--line-faint)] p-3">
                <div className="t-sm text-[var(--text-muted)]">
                  Best score kept, across every run
                  {selected ? ` of v${selected.version}` : ''}
                </div>
                {/* The reference's headline number. A run row carries no score
                    — not a metric name, not a value — so there is no best to
                    keep and none is displayed. The chart below plots the figure
                    a run DOES measure. */}
                <p className="t-sm mt-1" style={{ color: 'var(--caution)' }}>
                  No run records a score, so there is no best score to keep.
                </p>

                <div className="mt-3">
                  <div className="t-mono text-[var(--text-faint)]">
                    duration of every run — seconds, oldest first
                  </div>
                  {history === null ? (
                    <div className="t-sm mt-1 text-[var(--text-faint)]">Reading…</div>
                  ) : durationPoints.length === 0 ? (
                    <div className="t-sm mt-1 text-[var(--text-muted)]">
                      Nothing measured yet.
                    </div>
                  ) : (
                    <>
                      <div className="mt-1 flex items-baseline gap-2">
                        <span className="t-lg" style={{ color: 'var(--measured)' }}>
                          {durationPoints[durationPoints.length - 1].value.toFixed(2)}s
                        </span>
                        <span className="t-mono text-[var(--text-faint)]">
                          most recent of {durationPoints.length}
                        </span>
                      </div>
                      <Sparkline
                        points={durationPoints}
                        label="seconds the run took"
                        className="mt-2"
                      />
                      <div className="mt-1 flex justify-between border-t border-[var(--line-faint)] pt-1">
                        <span className="t-mono text-[var(--text-faint)]">
                          {whenLabel(durationPoints[0].at)}
                        </span>
                        <span className="t-mono text-[var(--text-faint)]">
                          {whenLabel(durationPoints[durationPoints.length - 1].at)}
                        </span>
                      </div>
                    </>
                  )}
                </div>
              </div>

              {/* --------------------------------- the runs */}
              <div className="p-1">
                {history === null ? (
                  <div className="t-sm p-2 text-[var(--text-faint)]">Reading…</div>
                ) : history.error ? (
                  <p className="t-sm p-2" style={{ color: 'var(--caution)' }}>
                    {history.error}
                  </p>
                ) : runRows.length === 0 ? (
                  <p className="t-sm p-2 text-[var(--text-muted)]">
                    This pipeline has not been run yet.
                  </p>
                ) : (
                  <div className="flex flex-col gap-1">
                    {/* WHEN comes first, because that is what the reader is
                        scanning for: "the one I just ran". Then the file, how
                        far it got, how long it took, and its id. */}
                    {runRows.map((r) => {
                      const why = pipelineFailure(r);
                      const when = runWhen(r);
                      return (
                        <div key={r.runId} className="row-quiet">
                          <div className="flex items-baseline gap-2">
                            <span className="t-mono shrink-0 text-[var(--text-secondary)]">
                              {when || '—'}
                            </span>
                            <span className="t-mono min-w-0 flex-1 truncate text-[var(--text-muted)]">
                              {r.datasetPath ? scrubPaths(r.datasetPath) : '—'}
                            </span>
                            <span
                              className="t-mono shrink-0"
                              style={{
                                color:
                                  r.status === 'complete'
                                    ? 'var(--text-muted)'
                                    : 'var(--caution)',
                              }}
                            >
                              {r.status}
                            </span>
                          </div>
                          {/* The DENOMINATOR is how many steps the pipeline
                              has, and `results[]` only holds the ones that
                              reported — live run `plrun-5ceb009d7a` died at
                              step 1 of 3 and carries one result, so this
                              read "1/1": a complete run. An unknown total
                              is a question mark, never the numerator. */}
                          <div className="t-mono mt-1 flex flex-wrap gap-x-2 text-[var(--text-faint)]">
                            <span>
                              {typeof r.datasetRowCount === 'number'
                                ? `${r.datasetRowCount.toLocaleString()} rows`
                                : 'rows not recorded'}
                            </span>
                            <span>
                              {r.stepsRun ?? pipelineResults(r).length}/{r.stepsTotal ?? '?'} steps
                            </span>
                            <span>
                              {typeof r.durationSec === 'number' ? `${r.durationSec.toFixed(2)}s` : ''}
                            </span>
                            {/* The run's own id, which IS a per-invocation
                                hash the backend wrote. The reference also
                                shows one; this is the real one, and the
                                dataset's digest beside it is what makes two
                                runs "on the same file" distinguishable. */}
                            <span>{r.runId.replace(/^plrun-/, '')}</span>
                            {r.datasetSha256 && <span>{r.datasetSha256.slice(0, 12)}</span>}
                          </div>
                          {why && (
                            // `cleanOutput`, not `scrubPaths`. scrubPaths only
                            // reduces a host path to a filename — it leaves the
                            // stack frame and the SOURCE LINE the frame echoes,
                            // which is how this page came to print
                            // `model = LogisticRegression(...).fit(X, y)`.
                            <div className="t-2xs mt-1 truncate" style={{ color: 'var(--caution)' }}>
                              {cleanOutput(why.error)}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* --------------------------------- files the last run wrote */}
              <div className="border-t border-[var(--line-faint)] p-3">
                <div className="section-head">
                  <span className="label">Files the last run wrote</span>
                </div>
                {/* A run row has no manifest: no name, no row count, no size
                    for anything it produced. The sandbox step output has an
                    `artifacts` list, but it is empty on every live run and
                    carries neither rows nor bytes, so nothing here is listed
                    from it. */}
                <p className="t-sm mt-1 text-[var(--text-muted)]">
                  {runRows.length === 0
                    ? 'Nothing has run yet.'
                    : 'Not recorded. A run reports its status, steps and duration, but not the files it wrote.'}
                </p>
              </div>

              {selected && (
                <p className="t-sm border-t border-[var(--line-faint)] p-3 text-[var(--text-faint)]">
                  Saved in {selected.projectName || selected.projectId}
                  {shortDate(selected.createdAt) ? ` on ${shortDate(selected.createdAt)}` : ''}.
                  The investigation it came from is not replayed when this pipeline runs.
                </p>
              )}
            </div>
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
    <div className="pane p-3">
      <div className="flex items-center gap-2">
        <span className="t-eyebrow">Result</span>
        <span
          className={`tag ${
            run.status === 'running' ? 'tag-projected' : failed ? 'tag-withheld' : 'tag-measured'
          }`}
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
        <div className="notice-warn t-sm mt-2 px-2 py-2">
          <AlertTriangle className="mt-1 h-3.5 w-3.5 shrink-0 opacity-80" />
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
        <ol className="mt-2 space-y-1">
          {steps.map((st, i) => (
            <li key={st.index ?? i} className="flex items-baseline gap-2">
              <span className="t-mono shrink-0 text-[var(--text-faint)]">
                {String((st.index ?? i) + 1).padStart(2, '0')}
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
                <span className="t-mono shrink-0 text-[var(--text-faint)]">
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
                <Check className="h-3 w-3 shrink-0" style={{ color: 'var(--measured)' }} />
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
        <p className="t-mono mt-2 flex items-center gap-1 border-t border-[var(--line-faint)] pt-2 text-[var(--text-faint)]">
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
