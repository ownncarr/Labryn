'use client';

/**
 * The standing-signal directory.
 *
 * NOT SCOPED TO A WORKSPACE, and that is the design rather than a shortcut.
 * Staleness propagates ACROSS workspaces: on this install `business-analysis`
 * is unusable because the workspace that produced `semiconductor-lead-times`
 * was deleted, and `component-cost-outlook` is unusable because an input was
 * retracted somewhere else entirely. A per-workspace view would hide the one
 * relationship this feature exists to make visible.
 *
 * Read-and-refresh only. A signal is declared over a saved pipeline, which is
 * an act that belongs where the pipeline is; this screen is where you find out
 * whether what it maintains is still worth acting on.
 */

import React from 'react';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';

import { SignalsPanel } from '@/components/workspace/SignalsPanel';

export default function SignalsPage() {
  return (
    <div className="app-ground min-h-full">
      <div className="page-shell flex flex-col gap-3">
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <Link
              href="/"
              className="chip-quiet inline-flex items-center gap-1 px-2 py-1"
              title="Back"
            >
              <ArrowLeft className="h-3 w-3" strokeWidth={1.5} />
              <span className="t-sm">Home</span>
            </Link>
            <h1 className="t-xl mt-2 text-[var(--text-primary)]">Signals</h1>
            <p className="t-sm mt-1 max-w-[70ch] text-[var(--text-secondary)]">
              Figures Labrynn keeps current on its own. Each row says what it last computed,
              when that was, and whether it is still fit to act on — which is a separate
              question from whether the last refresh succeeded.
            </p>
          </div>
          <div className="max-w-[38ch] text-right">
            <div className="t-eyebrow">Two words that are not synonyms</div>
            <p className="t-sm mt-1 text-[var(--text-muted)]">
              <span className="text-[var(--caution)]">Stale</span> means nobody asked for a
              fresh one. <span className="text-[var(--over)]">Failing</span> means we asked
              and could not get one. A signal is never disabled for failing — silently
              stopping is the same defect as silently serving stale.
            </p>
          </div>
        </header>

        <section className="pane min-h-[28rem] flex-1">
          <SignalsPanel />
        </section>
      </div>
    </div>
  );
}
