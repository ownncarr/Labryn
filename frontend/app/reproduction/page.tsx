'use client';

/**
 * The reproduction ledger — what became of every figure a paper claimed.
 *
 * A FULL PAGE AND NOT A RAIL PANEL. This went into the workspace's right rail
 * first and the rail is 25rem: the tab strip overflowed, and a claim called
 * "Adelie sample size" rendered as the letter "A". A reproduction is
 * document-scale — one row per figure, each carrying the paper's own method —
 * and it is also the artifact a researcher hands to somebody else. Both of
 * those want width.
 *
 * Read-only, and that is the design. Every verdict on this page was decided by
 * the harness during the run, against a tolerance registered before anything
 * ran. There is deliberately no control here that could change one: a page
 * where a verdict can be edited is a page where the verdicts mean nothing.
 */

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { AlertTriangle, ArrowLeft, Loader2, ScrollText } from 'lucide-react';

import { useLabryn } from '@/lib/store';
import { ReproductionPanel } from '@/components/workspace/ReproductionPanel';

export default function ReproductionPage() {
  const { activeProject, projects, projectsLoading, projectsError } = useLabryn();
  // Hydration guard: the open workspace is restored from localStorage, so the
  // server render has no project and the first client render does. Rendering
  // "no workspace open" during that gap would flash a wrong answer.
  const [ready, setReady] = useState(false);
  useEffect(() => setReady(true), []);

  return (
    <div className="app-ground min-h-full">
      <div className="page-shell flex flex-col gap-3">
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <Link
                href="/analysis"
                className="chip-quiet inline-flex items-center gap-1 px-2 py-1"
                title="Back to the investigation"
              >
                <ArrowLeft className="h-3 w-3" strokeWidth={1.5} />
                <span className="t-sm">Workspace</span>
              </Link>
              {activeProject && (
                <span className="t-sm truncate text-[var(--text-muted)]">
                  {activeProject.name}
                </span>
              )}
            </div>
            <h1 className="t-xl mt-2 text-[var(--text-primary)]">Reproduction</h1>
            <p className="t-sm mt-1 max-w-[70ch] text-[var(--text-secondary)]">
              Each figure the paper states, the paper&rsquo;s own method for producing it,
              and what happened when that method was run here. The tolerance was registered
              before the run, and the harness issued every verdict — a number that matches
              while the method was never stated is reported as{' '}
              <span className="text-[var(--caution)]">underspecified</span>, not as
              reproduced.
            </p>
          </div>
          <div className="max-w-[36ch] text-right">
            <div className="t-eyebrow">What a verdict is not</div>
            <p className="t-sm mt-1 text-[var(--text-muted)]">
              Not the model&rsquo;s reading of its own work. An earlier run wrote
              &ldquo;EXACT MATCH&rdquo; beside 330 and 324; nothing on this page can be
              written that way.
            </p>
          </div>
        </header>

        <section className="pane min-h-[28rem] flex-1">
          {!ready || projectsLoading ? (
            <div className="empty-state">
              <Loader2
                className="h-5 w-5 animate-spin text-[var(--text-faint)]"
                strokeWidth={1.5}
              />
              <p className="empty-state-body">Opening the workspace.</p>
            </div>
          ) : projectsError ? (
            <div className="empty-state">
              <span className="empty-state-glyph">
                <AlertTriangle className="h-5 w-5" strokeWidth={1.5} />
              </span>
              <span className="empty-state-title">Could not reach the harness</span>
              <p className="empty-state-body">
                {projectsError} This is unread, not empty — it retries whenever this tab
                regains focus.
              </p>
            </div>
          ) : !activeProject ? (
            <div className="empty-state">
              <span className="empty-state-glyph">
                <ScrollText className="h-5 w-5" strokeWidth={1.5} />
              </span>
              <span className="empty-state-title">No workspace open</span>
              <p className="empty-state-body">
                A reproduction belongs to one workspace — the one holding the paper. Pick
                it from the switcher in the top bar.
              </p>
              {projects.length === 0 && (
                <Link href="/" className="chip-quiet mt-2 inline-flex px-3 py-1">
                  <span className="t-sm">Start a question</span>
                </Link>
              )}
            </div>
          ) : (
            <ReproductionPanel />
          )}
        </section>
      </div>
    </div>
  );
}
