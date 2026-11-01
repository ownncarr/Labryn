'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { AlertTriangle, BrainCircuit, Loader2 } from 'lucide-react';

import type { Listing, SavedModel } from '@/lib/api';
import { useLabryn } from '@/lib/store';

/**
 * The experiment ledger: every model experiment the harness has actually run.
 *
 * This page used to be `const models: any[] = []` with no fetch in the file, a
 * dead `models.map(() => null)`, and a primary button labelled "View Workspace
 * Code" — a fabricated empty state whose main action broke the one rule the
 * product has. It reads `GET /api/models`, which is where the rows live, and
 * the fetch below is unchanged.
 *
 * The reference design for this page is a ledger with a dataset header, a
 * candidate table, a refusals section and a provenance rail. Roughly half of
 * what the reference shows is not carried by this endpoint: there is no run
 * hash, no dataset content hash, no column list, no wall clock, no machine, no
 * per-candidate cap as a NUMBER. Every one of those is built here in the shape
 * the reference gives it, with an em dash and a stated reason inside it. The
 * structure is the design; the em dash is the product. Neither is negotiable,
 * and a plausible-looking default in place of either is the failure mode this
 * whole application exists to avoid.
 */

/** A model with no score. Two branches used to return the same em dash; the
 *  distinction the row can actually make is "we tried and it was rejected"
 *  versus "there is no number here at all".
 *
 *  This function's comment used to promise that `scoreable` would name the
 *  second case. It does not, and that was the same mistake the type above it
 *  made — a comment asserting a meaning nobody re-read. `scoreable` is set in
 *  `ModelEngine` (backend/app/engines/model_engine.py:605-613) and recomputed
 *  in `get_saved_model` (backend/app/api/pipelines.py:262) as
 *  `bool(artifactPath) and that path still exists`: it means A FITTED ARTIFACT
 *  WAS KEPT, so this row can score a new file. Every other candidate was
 *  cross-validated and discarded, which is what they are for. Live data agrees
 *  and rules out the old reading: 21 rows are `scoreable: false` WITH a real
 *  score. So it says nothing about whether a score exists, and it is rendered
 *  where it belongs — beside the outcome — rather than inside this function. */
function fmtScore(m: SavedModel): string {
  if (typeof m.metricScore === 'number') return m.metricScore.toFixed(4);
  if (m.rejectionReason) return 'not run';
  return '—';
}

/** 0 MB is the harness's NOT-MEASURED sentinel, not a reading. Live
 *  `GET /api/models` (50 rows): 45 report `actualRamMb: 0`, one of them
 *  alongside `actualTimeSec: 723` — a twelve-minute fit does not run in zero
 *  megabytes. psutil never sends the key absent, so treating 0 as absent is
 *  the only way this figure can tell "we did not measure" from "we did".
 *
 *  Time is NOT given the same treatment: 0s there is a real sub-second run
 *  (every DummyClassifier baseline scores and reports 0s). */
const ramOf = (m: SavedModel): number | null => (m.actualRamMb ? m.actualRamMb : null);

type Outcome = 'kept' | 'reference' | 'refused' | 'over cap';

/** The reference's four outcome badges, each derived from a field the backend
 *  actually sends — `status`, `metricScore`, `rejectionReason`, `algorithm` —
 *  and nothing else. `TIMEOUT` with a score is a run that FINISHED and
 *  overran; `TIMEOUT` with no score was refused before it started. */
function outcomeOf(m: SavedModel): Outcome {
  if (m.status === 'TIMEOUT' || m.rejectionReason) {
    return typeof m.metricScore === 'number' ? 'over cap' : 'refused';
  }
  if (m.algorithm === 'DummyClassifier') return 'reference';
  return 'kept';
}

const OUTCOME_TAG: Record<Outcome, string> = {
  kept: 'tag tag-measured',
  reference: 'tag',
  refused: 'tag tag-projected',
  'over cap': 'tag tag-over',
};

const pct = (n: number, max: number) =>
  `${max > 0 ? Math.max(0, Math.min(100, (n / max) * 100)) : 0}%`;

/** One row of the provenance rail. `value` is null wherever nothing measured
 *  it, and the note says WHY it is missing — "not recorded" and "the API sends
 *  this and the client drops it" are different pieces of backend work. */
function RailRow({ label, value, note }: { label: string; value: string | null; note?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1">
      <span className="t-2xs text-[var(--text-muted)]">{label}</span>
      <span className="min-w-0 text-right">
        <span
          className={`t-mono ${value ? 'text-[var(--measured)]' : 'text-[var(--text-faint)]'}`}
        >
          {value ?? '—'}
        </span>
        {note && <span className="t-mono block text-[var(--text-faint)]">{note}</span>}
      </span>
    </div>
  );
}

export default function ModelsPage() {
  const router = useRouter();
  const { selectProject } = useLabryn();
  const [listing, setListing] = useState<Listing<SavedModel> | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const { fetchAllModelsAPI } = await import('@/lib/api');
      const result = await fetchAllModelsAPI();
      if (!cancelled) setListing(result);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const rows = listing?.rows ?? [];
  // The metric is a property of the tournament, not of one row, and it is long.
  // Stating it once above the table keeps every score attached to its meaning
  // without repeating forty characters per line.
  const metric = rows.find((m) => m.metricName)?.metricName;

  const refused = rows.filter((m) => outcomeOf(m) === 'refused' || outcomeOf(m) === 'over cap');
  const ran = rows.filter((m) => !refused.includes(m));
  const scored = rows.filter((m) => typeof m.metricScore === 'number').length;
  const workspaces = new Set(rows.map((m) => m.projectId)).size;
  const noRam = rows.filter((m) => ramOf(m) === null).length;

  // Both scales are magnitudes across THIS ledger, not fractions of a ceiling:
  // no per-candidate cap is sent as a number, so no cap tick is drawn on any
  // bar. The bar is honest about relative size and silent about the limit.
  const maxScore = Math.max(0, ...rows.map((m) => m.metricScore ?? 0));
  const maxTime = Math.max(1, ...rows.map((m) => m.actualTimeSec ?? 0));
  const featureSpread = [...new Set(rows.map((m) => m.featuresUsed).filter(Boolean))].sort(
    (a, b) => (a as number) - (b as number)
  );

  /** One reproducibility fact, read across the whole ledger.
   *
   *  All five of these (`seed`, `splitter`, `sklearnVersion`, `targetColumn`,
   *  `scoreable`) are per-RUN, and they arrive all-or-nothing: 30 of the 50
   *  live rows carry every one, 20 carry none. So a single figure is only
   *  stated when every row that recorded one AGREES, `mixed` is said as the
   *  real answer it is rather than by picking the first, and the coverage is
   *  always shown — because "42 on 30 of 50 runs" and "42" are different
   *  claims and only the first one is true. */
  const fact = (pick: (m: SavedModel) => string | number | null | undefined) => {
    const present = rows
      .map(pick)
      .filter((v) => v !== null && v !== undefined)
      .map(String);
    const distinct = [...new Set(present)];
    return {
      value: distinct.length === 1 ? distinct[0] : null,
      mixed: distinct.length > 1,
      count: present.length,
      distinct,
    };
  };
  const seed = fact((m) => m.seed);
  const splitter = fact((m) => m.splitter);
  const sklearn = fact((m) => m.sklearnVersion);
  const target = fact((m) => m.targetColumn);

  const coverage = (c: number) =>
    c === 0
      ? 'no run in this ledger recorded it'
      : c === rows.length
        ? `recorded by all ${rows.length} runs`
        : `recorded by ${c} of ${rows.length} runs — the rest predate the field`;

  type Fact = ReturnType<typeof fact>;

  /** The reference's header chips (`5-fold StratifiedKFold`, `seed 20260910`).
   *  Neutral `.tag`, not `.tag-measured`: a seed is a setting the run was given,
   *  not a figure it produced. */
  const factTag = (label: string, f: Fact) => (
    <span key={label} className="tag" title={`${label}: ${coverage(f.count)}`}>
      {label}{' '}
      <span className={f.value ? 'text-[var(--text-secondary)]' : 'text-[var(--text-faint)]'}>
        {f.value ?? (f.mixed ? 'mixed' : '—')}
      </span>
      {f.count > 0 && f.count < rows.length && (
        <span className="text-[var(--text-faint)]">
          {f.count}/{rows.length}
        </span>
      )}
    </span>
  );

  /** The compute cell: a magnitude bar plus the mono pair beneath it. The pair
   *  is the reference's "measured 41.2s, 214 MB" — and it is only ever printed
   *  in those words where BOTH numbers exist. A refused candidate's figures are
   *  its pilot fit (its own refusal sentence says so), so its bar is hatched
   *  and its caption says pilot, never measured. */
  const computeCell = (m: SavedModel, kind: Outcome) => {
    const t = m.actualTimeSec;
    const ram = ramOf(m);
    if (typeof t !== 'number') {
      return <span className="t-mono text-[var(--text-faint)]">—</span>;
    }
    const projected = kind === 'refused';
    return (
      <div className="w-[13rem] max-w-full">
        <div
          className={`bar ${projected ? 'bar-projected' : ''} ${kind === 'over cap' ? 'bar-over' : ''}`}
          style={{ ['--fill' as string]: pct(t, maxTime) }}
        >
          <span className="fill" />
        </div>
        <div className="t-mono mt-1 text-[var(--text-faint)]">
          {projected ? 'pilot fit measured' : 'measured'}{' '}
          <span className={projected ? 'text-[var(--projected)]' : 'text-[var(--measured)]'}>
            {t}s
          </span>
          {', '}
          {ram === null ? (
            <span title="no RAM reading was recorded for this run">no RAM reading</span>
          ) : (
            <span className={projected ? 'text-[var(--projected)]' : 'text-[var(--measured)]'}>
              {ram} MB
            </span>
          )}
        </div>
      </div>
    );
  };

  const candidateRow = (m: SavedModel, i: number, kind: Outcome) => (
    <tr
      key={`${m.projectId}-${m.id}-${i}`}
      onClick={() => {
        selectProject(m.projectId);
        router.push('/analysis');
      }}
      className="cursor-pointer border-t border-[var(--line-faint)] align-top transition-colors hover:bg-[rgba(255,255,255,0.022)]"
    >
      {/* This is the identifying column — "Random Forest (200 trees, capped
          leaves)" versus another with different settings — and it was once
          truncated at 22ch while `Algorithm` beside it rendered
          `RandomForestClassifier` in full, which the name already tells you.
          The reference stacks them: name in sans, estimator class in mono
          beneath, one column. */}
      <td className="px-3 py-2.5" data-label="Candidate">
        <div className="t-sm text-[var(--text-primary)]">{m.name}</div>
        <div className="t-mono text-[var(--text-faint)]">{m.algorithm}</div>
      </td>
      <td className="px-3 py-2.5" data-label="Score">
        <div className="flex items-center justify-end gap-2">
          {/* No bar at all where there is no score. An empty track beside the
              words "not run" is a bar claiming a magnitude of zero, and zero
              is not what "we never fitted it" means. The over-cap row keeps
              its bar and turns red: the score is real and is held out. */}
          {typeof m.metricScore === 'number' ? (
            <div
              className={`bar w-[4.5rem] shrink-0 ${kind === 'over cap' ? 'bar-over' : ''}`}
              style={{ ['--fill' as string]: pct(m.metricScore, maxScore) }}
              title={
                m.metricScore <= 0 ? 'at or below the class prior — no skill to show' : undefined
              }
            >
              <span className="fill" />
            </div>
          ) : (
            <div className="w-[4.5rem] shrink-0" />
          )}
          <span
            className={`t-mono w-[4.5rem] text-right ${
              typeof m.metricScore === 'number'
                ? 'text-[var(--text-primary)]'
                : 'text-[var(--projected)]'
            }`}
          >
            {fmtScore(m)}
          </span>
        </div>
      </td>
      <td className="t-mono px-3 py-2.5 text-right text-[var(--text-muted)]" data-label="Features">
        {m.featuresUsed ?? '—'}
      </td>
      <td className="px-3 py-2.5" data-label="Compute">{computeCell(m, kind)}</td>
      <td className="px-3 py-2.5" data-label="Outcome">
        <span className={OUTCOME_TAG[kind]}>{kind}</span>
        {/* `scoreable: true` means the fitted artifact was KEPT and still
            exists on disk, so this row can score a new file — a run produced
            a thing, which is what `.tag-measured` is for. Shown only where it
            is true: `false` is the ordinary case (cross-validated and
            discarded, 21 rows) and does not need a badge, and ABSENT means
            this run never recorded the field, which must not be rendered as a
            denial. */}
        {m.scoreable === true && (
          <span
            className="tag tag-measured mt-1"
            title="the fitted artifact was kept, so this model can score a new file"
          >
            artifact kept
          </span>
        )}
      </td>
      <td className="t-xs px-3 py-2.5 text-[var(--text-muted)]" data-label="Workspace">
        {m.projectName || m.projectId}
      </td>
    </tr>
  );

  /** The reference's column is "Compute against its cap", and it keeps that
   *  name. No `capSec` field exists anywhere in the response, so no `.cap`
   *  tick is drawn on any bar — and rather than quietly renaming the column to
   *  something the data can support, the missing ceiling is stated INSIDE the
   *  column, where a reader looking for the tick will look for it. */
  /** The reference's "Export ledger as CSV", built rather than mocked: a Blob
   *  of the rows already on screen, so it needs no endpoint and touches no
   *  fetch.
   *
   *  The em-dash discipline survives the export. An unmeasured RAM reading
   *  leaves the CELL EMPTY — writing 0 there would put the sentinel back into
   *  a file someone opens in a spreadsheet, where none of this page's wording
   *  is around to explain it, and a column of 45 zeroes averages to something.
   *  Same for a score that does not exist and for the three reproducibility
   *  fields the older runs never recorded. */
  const exportCsv = () => {
    const head = [
      'name',
      'algorithm',
      'metric',
      'score',
      'features',
      'measured_time_sec',
      'measured_ram_mb',
      'outcome',
      'artifact_kept',
      'seed',
      'splitter',
      'sklearn_version',
      'target_column',
      'workspace',
      'reason',
    ];
    const cell = (v: unknown) => {
      const s = v === null || v === undefined ? '' : String(v);
      return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const body = rows.map((m) =>
      [
        m.name,
        m.algorithm,
        m.metricName,
        typeof m.metricScore === 'number' ? m.metricScore : null,
        m.featuresUsed,
        typeof m.actualTimeSec === 'number' ? m.actualTimeSec : null,
        ramOf(m),
        outcomeOf(m),
        m.scoreable === true ? 'yes' : m.scoreable === false ? 'no' : null,
        m.seed,
        m.splitter,
        m.sklearnVersion,
        m.targetColumn,
        m.projectName || m.projectId,
        m.rejectionReason,
      ]
        .map(cell)
        .join(',')
    );
    const blob = new Blob([[head.join(','), ...body].join('\n')], {
      type: 'text/csv;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'labrynn-experiment-ledger.csv';
    a.click();
    URL.revokeObjectURL(url);
  };

  const headCells: { label: string; note?: string; right?: boolean }[] = [
    { label: 'Candidate' },
    { label: 'Score', right: true },
    { label: 'Features', right: true },
    { label: 'Compute against its cap', note: 'no cap recorded — no ceiling drawn' },
    { label: 'Outcome' },
    { label: 'Workspace' },
  ];

  return (
    <div className="app-ground flex h-full w-full flex-col overflow-y-auto">
      <div className="page-shell flex flex-col gap-3">
        {/* ---------------------------------------------------------------
            HEADER — the title, and the scoring rule stated once, in mono,
            on the right of it exactly as the reference does.
            --------------------------------------------------------------- */}
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="t-xl text-[var(--text-primary)]">Model experiments</h1>
            <p className="t-sm mt-1 max-w-[68ch] text-[var(--text-secondary)]">
              Every candidate Labrynn has cross-validated, across all workspaces. RAM and
              runtime are readings from the machine that ran them, never estimates — but
              the harness does not always take one, and a run with no reading shows a
              dash rather than a number.
            </p>
          </div>
          <div className="max-w-[34ch] text-right">
            <div className="t-eyebrow">Scoring rule</div>
            {metric ? (
              <p className="t-mono mt-1 text-[var(--measured)]">{metric}</p>
            ) : (
              <p className="t-mono mt-1 text-[var(--text-faint)]">—</p>
            )}
            {/* The reference carries `5-fold StratifiedKFold` and
                `seed 20260910` here. Both are real now that `SavedModel`
                declares them — with their coverage attached, because 20 of
                these 50 runs recorded neither. */}
            <div className="mt-2 flex flex-wrap justify-end gap-1.5">
              {factTag('splitter', splitter)}
              {factTag('seed', seed)}
            </div>
          </div>
        </header>

        {listing === null ? (
          <section className="pane flex h-40 items-center justify-center">
            <Loader2 className="h-4 w-4 animate-spin text-[var(--text-faint)]" />
          </section>
        ) : listing.error ? (
          <section className="pane">
            <div className="empty-state">
              <span className="empty-state-glyph">
                <AlertTriangle className="h-4.5 w-4.5" strokeWidth={1.5} />
              </span>
              <span className="empty-state-title">Could not read the experiments</span>
              <p className="empty-state-body">
                {listing.error} This is not an empty list — it is an unread one.
              </p>
            </div>
          </section>
        ) : rows.length === 0 ? (
          <section className="pane">
            <div className="empty-state">
              <span className="empty-state-glyph">
                <BrainCircuit className="h-4.5 w-4.5" strokeWidth={1.5} />
              </span>
              <span className="empty-state-title">No models trained yet</span>
              <p className="empty-state-body">
                Attach a dataset and ask for a baseline. Every candidate is scored against a
                dummy that predicts the class prior, so you find out what the signal is
                actually worth before anyone calls it a model.
              </p>
            </div>
          </section>
        ) : (
          <div className="grid min-w-0 grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1fr)_17rem]">
            <div className="flex min-w-0 flex-col gap-3">
              {/* -------------------------------------------------------
                  THREE-PANEL LEDGER HEADER.

                  The reference's first panel is the FILE: rows × columns,
                  size, profiled time. This endpoint returns candidates
                  from every workspace at once and names no file at all, so
                  the panel keeps its shape — counts, then a magnitude bar
                  — and states the ledger's own magnitudes, which are real,
                  while saying plainly that the dataset identity is not
                  here.
                  ------------------------------------------------------- */}
              <section className="pane grid grid-cols-1 divide-y divide-[var(--line-faint)] md:grid-cols-3 md:divide-x md:divide-y-0">
                <div className="p-3">
                  <div className="t-sm text-[var(--text-primary)]">This ledger</div>
                  <p className="t-mono mt-1 text-[var(--text-faint)]">
                    <span className="text-[var(--measured)]">{rows.length}</span> candidates ×{' '}
                    <span className="text-[var(--measured)]">{workspaces}</span> workspaces —{' '}
                    <span className="text-[var(--measured)]">{scored}</span> scored
                  </p>
                  <div
                    className="bar mt-2"
                    style={{ ['--fill' as string]: pct(scored, rows.length) }}
                  >
                    <span className="fill" />
                  </div>
                  <p className="t-mono mt-1.5 text-[var(--text-faint)]">
                    {scored} scored, {rows.length - scored} with no score
                  </p>
                  <p className="t-2xs mt-2 text-[var(--text-muted)]">
                    No file is named: this endpoint returns candidates from every workspace,
                    and carries no dataset name, row count, byte size or profiling time for
                    any of them.
                  </p>
                </div>

                <div className="p-3">
                  <div className="t-sm text-[var(--text-primary)]">
                    Columns offered to the harness
                  </div>
                  {/* This said "Not carried. No column name, type or exclusion
                      reaches this endpoint" — true when it was written and FALSE
                      now: `_MODEL_FIELDS` carries featureOrder,
                      numericFeatures, categoricalFeatures, classEncoding and
                      outputShape. A panel asserting the absence of something
                      the response contains is worse than an empty panel,
                      because a researcher believes it and stops looking.

                      Still hedged per row, because only a row with a persisted
                      artefact carries them: 45 of 50 live rows record no RAM
                      figure and the same shape applies here. Absent means "this
                      run did not record it", never "there were none". */}
                  <p className="t-2xs mt-1 text-[var(--text-muted)]">
                    Carried, per row, for every model whose fit was kept: the columns it was
                    given <span className="font-mono">in order</span>, split into numeric and
                    categorical, and for a classifier the labels it predicts. A row that kept
                    no artefact records none of it — that is unrecorded, not empty.
                  </p>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {featureSpread.map((f) => (
                      <span key={f} className="tag">
                        {f} features
                        <span className="text-[var(--text-faint)]">
                          ×{rows.filter((m) => m.featuresUsed === f).length}
                        </span>
                      </span>
                    ))}
                  </div>
                  {/* ONE column is named by this endpoint: the target. It is
                      the only real chip in the reference's chip panel, so it
                      is typed as what it is rather than dressed up as the
                      column list that is still missing. */}
                  <div className="mt-2.5 flex flex-wrap items-baseline gap-1.5">
                    <span className="t-mono text-[var(--text-faint)]">predicting</span>
                    {target.distinct.length > 0 ? (
                      target.distinct.map((t) => (
                        <span key={t} className="tag tag-measured">
                          {t}
                          <span className="opacity-60">
                            ×{rows.filter((m) => m.targetColumn === t).length}
                          </span>
                        </span>
                      ))
                    ) : (
                      <span className="t-mono text-[var(--text-faint)]">—</span>
                    )}
                    {target.count < rows.length && (
                      <span
                        className="t-mono text-[var(--text-faint)]"
                        title={coverage(target.count)}
                      >
                        {rows.length - target.count} runs did not record one
                      </span>
                    )}
                  </div>
                  <p className="t-mono mt-2 text-[var(--text-faint)]">
                    dropped columns — not reported
                  </p>
                </div>

                <div className="p-3">
                  <div className="t-sm text-[var(--text-primary)]">Missing values</div>
                  <div className="mt-2 flex items-baseline justify-between gap-3">
                    <span className="t-2xs text-[var(--text-muted)]">per column</span>
                    <span className="t-mono text-[var(--text-faint)]">—</span>
                  </div>
                  <div className="mt-1 flex items-baseline justify-between gap-3">
                    <span className="t-2xs text-[var(--text-muted)]">imputation</span>
                    <span className="t-mono text-[var(--text-faint)]">—</span>
                  </div>
                  <p className="t-2xs mt-2 text-[var(--text-muted)]">
                    Nothing about missingness is sent with a saved model. These two figures are
                    empty because they were never measured here, not because they are zero.
                  </p>
                </div>
              </section>

              {/* -------------------------------------------------------
                  THE CANDIDATES THAT RAN.
                  ------------------------------------------------------- */}
              <section className="pane min-w-0">
                <div className="pane-header flex items-center justify-between gap-3">
                  <div className="section-head">
                    <span className="label t-sm">Candidates that ran</span>
                    <span className="qualifier">
                      {ran.length} of {rows.length} — every figure below is a reading
                    </span>
                  </div>
                  {noRam > 0 && (
                    <span className="t-mono text-[var(--caution)]">
                      no RAM reading on {noRam} of {rows.length}
                    </span>
                  )}
                </div>
                <div className="min-w-0 overflow-x-hidden">
                  <table className="responsive-model-table tabular w-full table-fixed text-left">
                    <thead>
                      <tr>
                        {headCells.map((h) => (
                          <th
                            key={h.label}
                            className={`px-3 pb-1.5 pt-2 align-bottom ${
                              h.right ? 'text-right' : ''
                            }`}
                          >
                            <span className="t-eyebrow block font-semibold">{h.label}</span>
                            {h.note && (
                              <span className="t-mono block font-normal normal-case text-[var(--text-faint)]">
                                {h.note}
                              </span>
                            )}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>{ran.map((m, i) => candidateRow(m, i, outcomeOf(m)))}</tbody>
                  </table>
                </div>
              </section>

              {/* -------------------------------------------------------
                  REFUSED BEFORE TRAINING.

                  The reference's per-row prose "citing the pilot
                  measurement" needs no reconstruction: `rejectionReason`
                  IS that sentence, and it already names the pilot rows,
                  the measured pilot seconds, the projection, the cap and
                  the total budget. It is printed verbatim — nothing here
                  parses a number back out of it to drive a bar, because a
                  regex over prose is how a display starts asserting more
                  than the field said.
                  ------------------------------------------------------- */}
              {refused.length > 0 && (
                <section className="pane min-w-0">
                  <div className="pane-header">
                    <div className="section-head">
                      <span className="label t-sm">Refused before training</span>
                      <span className="qualifier">
                        {refused.length} candidates — no score was invented for any of them
                      </span>
                    </div>
                  </div>
                  <div className="min-w-0 overflow-x-hidden">
                    <table className="responsive-model-table tabular w-full table-fixed text-left">
                      <tbody>
                        {refused.map((m, i) => (
                          <React.Fragment key={`ref-${m.projectId}-${m.id}-${i}`}>
                            {candidateRow(m, i, outcomeOf(m))}
                            <tr>
                              <td colSpan={headCells.length} className="px-3 pb-2.5" data-label="Why refused">
                                <p className="t-xs max-w-[110ch] text-[var(--text-muted)]">
                                  {m.rejectionReason ??
                                    'No reason was recorded for this refusal — the row carries a status and no sentence.'}
                                </p>
                              </td>
                            </tr>
                          </React.Fragment>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
            </div>

            {/* ---------------------------------------------------------
                THE PROVENANCE RAIL.

                Present in full, in the reference's order, and almost
                entirely em dashes — because almost none of it is
                recorded. A ledger that displays a fabricated run hash is
                worse than one that displays none.
                --------------------------------------------------------- */}
            <aside className="flex min-w-0 flex-col gap-3">
              <section className="pane">
                <div className="pane-header">
                  <span className="t-eyebrow">What produced these numbers</span>
                </div>
                <div className="divide-y divide-[var(--line-faint)] px-3 py-1.5">
                  <RailRow label="Candidates" value={String(rows.length)} />
                  <RailRow label="Workspaces" value={String(workspaces)} />
                  <RailRow label="Scored" value={String(scored)} />
                  <RailRow label="Run" value={null} note="no run hash is recorded" />
                  <RailRow label="Data" value={null} note="no file or content hash" />
                  <RailRow label="Rows scored" value={null} note="not recorded" />
                  <RailRow label="Folds" value={null} note="named in the rule, not sent" />
                  {/* Real, and each one carries how many runs it came from:
                      20 of these 50 rows recorded none of the three, and
                      "this run did not record it" is a different fact from
                      "the harness does not know it". */}
                  <RailRow
                    label="Seed"
                    value={seed.value ?? (seed.mixed ? 'mixed' : null)}
                    note={coverage(seed.count)}
                  />
                  <RailRow
                    label="Splitter"
                    value={splitter.value ?? (splitter.mixed ? 'mixed' : null)}
                    note={coverage(splitter.count)}
                  />
                  <RailRow
                    label="scikit-learn"
                    value={sklearn.value ?? (sklearn.mixed ? 'mixed' : null)}
                    note={coverage(sklearn.count)}
                  />
                  <RailRow label="numpy" value={null} note="not recorded" />
                  <RailRow label="Machine" value={null} note="not recorded" />
                  <RailRow label="Wall clock" value={null} note="not recorded" />
                </div>
                <p className="t-2xs border-t border-[var(--line-faint)] px-3 py-2 text-[var(--text-muted)]">
                  The dashes are figures nothing measures yet, not figures of zero. None of
                  this row set is guessed, defaulted or carried over from another run.
                </p>
              </section>

              <section className="pane">
                <div className="pane-header">
                  <span className="t-eyebrow">Activity</span>
                </div>
                <div className="p-3">
                  <div className="flex items-start gap-2">
                    <span className="state-dot mt-1.5" />
                    <p className="t-2xs text-[var(--text-muted)]">
                      No timeline is available. A saved model carries no timestamp, so these
                      experiments cannot be put in the order they happened — not even relative
                      to each other.
                    </p>
                  </div>
                </div>
              </section>
            </aside>
          </div>
        )}

        {/* -----------------------------------------------------------------
            THE FOOTER BAR. The reference reads "5 of 8 candidates ran. 600s
            budget, 60s cap per candidate, 61s unspent." The counts are real.
            The three budget figures are not fields — they exist only inside
            each refusal's own sentence, so the bar says so in their place
            rather than dropping the clause and leaving the reader to assume
            the ledger was complete.

            Pinned, as the reference pins it: the count of what ran should not
            scroll away from the table it is counting.
            ----------------------------------------------------------------- */}
        {rows.length > 0 && (
          <footer className="pane sticky bottom-0 z-20 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-3 py-2">
            <p className="t-xs text-[var(--text-muted)]">
              <span className="t-mono text-[var(--text-primary)]">
                {ran.length} of {rows.length}
              </span>{' '}
              candidates ran.{' '}
              <span className="t-mono text-[var(--text-primary)]">{refused.length}</span> were
              refused before training or overran their cap.{' '}
              <span className="t-mono text-[var(--text-faint)]">
                budget, cap and unspent time are not recorded as figures
              </span>
            </p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={exportCsv}
                className="raised t-xs rounded-[var(--radius)] px-3 py-1.5 text-[var(--text-secondary)]"
              >
                Export ledger as CSV
              </button>
            </div>
          </footer>
        )}
      </div>
    </div>
  );
}
