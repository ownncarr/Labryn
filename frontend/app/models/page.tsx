'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { AlertTriangle, BrainCircuit, Loader2 } from 'lucide-react';

import type { Listing, SavedModel } from '@/lib/api';
import { useLabryn } from '@/lib/store';

/**
 * Every model experiment the harness has actually run.
 *
 * This page used to be `const models: any[] = []` with no fetch in the file, a
 * dead `models.map(() => null)`, and a primary button labelled "View Workspace
 * Code" — a fabricated empty state whose main action broke the one rule the
 * product has. It now reads `GET /api/models`, which is where the rows live.
 *
 * The columns are the honest ones: what the tournament MEASURED. Estimated RAM
 * and estimated runtime are not shown beside the measured pair, because putting
 * a guess in the same table as a measurement invites the reader to average them.
 */
/** A model with no score. Two branches used to return the same em dash; the
 *  distinction the row can actually make is "we tried and it was rejected"
 *  versus "there is no comparable number", which `scoreable` now names. */
function fmtScore(m: SavedModel): string {
  if (typeof m.metricScore === 'number') return m.metricScore.toFixed(4);
  if (m.rejectionReason) return 'not run';
  return '—';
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

  return (
    <div className="app-ground flex h-full w-full flex-col overflow-y-auto lg:overflow-hidden">
      {/* `max-w-5xl` (1024px) left ~340px dead on a 1365px window — on the one
          page that is a wide table, so the columns were squeezed while the
          ground beside them was empty. The table now scrolls under a STICKY
          header inside the page height, rather than the whole page scrolling
          and taking the column labels with it. */}
      <div className="mx-auto flex w-full max-w-[100rem] flex-col px-6 py-5 lg:min-h-0 lg:flex-1">
        <header className="mb-4 shrink-0">
          <h1 className="t-xl text-[var(--text-primary)]">Model experiments</h1>
          <p className="t-sm mt-1.5 max-w-[68ch] leading-relaxed text-[var(--text-secondary)]">
            Every candidate Labrynn has cross-validated, across all workspaces. RAM and
            runtime are readings from the machine that ran them, never estimates — but
            the harness does not always take one, and a run with no reading shows a
            dash rather than a number.
          </p>
          {metric && <p className="t-mono mt-2 text-[var(--text-faint)]">Score: {metric}</p>}
          {/* Said once, here, rather than left for the reader to infer from 50
              dashes in a column. The column STAYS -- collapsing it would hide
              the fact that nothing was measured, which is the opposite of the
              point -- but a table where one column is entirely absent readings
              should say so in words. */}
          {rows.length > 0 && rows.every((m) => !m.actualRamMb) && (
            <p className="t-sm mt-1.5 text-[var(--caution)]">
              No RAM reading was recorded for any of these runs, so that column is empty
              throughout. It is not a measurement of zero.
            </p>
          )}
        </header>

        {/* flex column with min-h-0 so the table region's `flex-1` has a
            height to fill; without it the sticky header has nothing to stick
            inside and the pane collapses to its content. */}
        <section className="pane flex min-h-0 flex-col overflow-hidden lg:flex-1">
          {listing === null ? (
            <div className="flex h-40 items-center justify-center">
              <Loader2 className="h-4 w-4 animate-spin text-[var(--text-faint)]" />
            </div>
          ) : listing.error ? (
            <div className="empty-state">
              <span className="empty-state-glyph">
                <AlertTriangle className="h-4.5 w-4.5" strokeWidth={1.5} />
              </span>
              <span className="empty-state-title">Could not read the experiments</span>
              <p className="empty-state-body">
                {listing.error} This is not an empty list — it is an unread one.
              </p>
            </div>
          ) : rows.length === 0 ? (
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
          ) : (
            <div className="overflow-auto lg:min-h-0 lg:flex-1">
              <table className="tabular w-full text-left">
                <thead className="sticky top-0 z-10">
                  <tr className="bg-[var(--surface-1)]">
                    {['Model', 'Algorithm', 'Score', 'Features', 'RAM', 'Time', 'Workspace'].map(
                      (h, i) => (
                        <th
                          key={h}
                          className={`t-2xs whitespace-nowrap px-3 py-2 font-semibold uppercase tracking-[0.07em] text-[var(--text-muted)] ${
                            i >= 2 && i <= 5 ? 'text-right' : ''
                          }`}
                        >
                          {h}
                        </th>
                      )
                    )}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((m, i) => (
                    <tr
                      key={`${m.projectId}-${m.id}-${i}`}
                      onClick={() => {
                        selectProject(m.projectId);
                        router.push('/analysis');
                      }}
                      className="cursor-pointer border-t border-[var(--line-faint)] transition-colors hover:bg-[rgba(255,255,255,0.022)]"
                    >
                      {/* This is the identifying column — "Random Forest (200
                          trees, capped depth)" versus another with different
                          settings — and it was the one truncated at 22ch to
                          "Random Forest (200 trees, cap…", while `Algorithm`
                          beside it rendered `RandomForestClassifier` in full,
                          which the name already tells you. The distinguishing
                          text now gets the room and wraps; the class is
                          narrowed and de-emphasised. */}
                      <td className="t-xs px-3 py-2 leading-snug text-[var(--text-primary)]">
                        {m.name}
                      </td>
                      <td className="t-mono max-w-[16ch] truncate px-3 py-2 text-[var(--text-faint)]"
                          title={m.algorithm}>
                        {m.algorithm}
                      </td>
                      <td className="t-mono w-[7rem] px-3 py-2 text-right text-[var(--text-secondary)]">
                        {fmtScore(m)}
                      </td>
                      <td className="t-mono w-[6rem] px-3 py-2 text-right text-[var(--text-muted)]">
                        {m.featuresUsed ?? '—'}
                      </td>
                      {/* 0 MB is the harness's NOT-MEASURED sentinel, not a
                          reading. Live `GET /api/models`: 45 of 50 rows report
                          `actualRamMb: 0`, one of them alongside
                          `actualTimeSec: 723` — a twelve-minute fit does not run
                          in zero megabytes. psutil never sends the key absent,
                          so a dash on 0 is the only way this column can tell
                          "we did not measure" from "we did". Time is left
                          alone: 0s there is a real sub-second run (every
                          DummyClassifier baseline scores and reports 0s). */}
                      <td
                        className="t-mono px-3 py-2 text-right text-[var(--text-muted)]"
                        title={m.actualRamMb === 0 ? 'no RAM reading was recorded for this run' : undefined}
                      >
                        {m.actualRamMb ? `${m.actualRamMb} MB` : '—'}
                      </td>
                      <td className="t-mono px-3 py-2 text-right text-[var(--text-muted)]">
                        {typeof m.actualTimeSec === 'number' ? `${m.actualTimeSec}s` : '—'}
                      </td>
                      <td className="t-xs whitespace-nowrap px-3 py-2 text-[var(--text-muted)]">
                        {m.projectName || m.projectId}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {rows.some((m) => m.rejectionReason) && (
          <div className="mt-3 space-y-1">
            <div className="t-eyebrow px-1">Rejected before training</div>
            {rows
              .filter((m) => m.rejectionReason)
              .map((m, i) => (
                <p key={i} className="t-sm px-1 text-[var(--text-muted)]">
                  <span className="text-[var(--text-secondary)]">{m.name}</span> —{' '}
                  {m.rejectionReason}
                </p>
              ))}
          </div>
        )}
      </div>
    </div>
  );
}
