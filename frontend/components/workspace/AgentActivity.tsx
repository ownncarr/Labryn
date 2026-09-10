'use client';

import React, { useEffect, useRef } from 'react';
import { Loader2, PlugZap, ShieldAlert, ShieldCheck } from 'lucide-react';

import { useLabryn } from '@/lib/store';
import { gateWording } from '@/lib/verdict';
import type { InvestigationStep } from '@/types/labryn';

/**
 * What Labrynn is doing, said the way it would say it.
 *
 * This panel used to print the machine's own state — HYPOTHESISING, EXECUTING,
 * CONCLUDING — beside a raw step title and a duration. That reads as a log
 * being tailed rather than a colleague working, and the reader has to translate
 * every line before it means anything. The underlying step is unchanged; only
 * the sentence is. Nothing here invents a fact: the subject of each sentence is
 * taken from the step's own title.
 */
function narrate(step: InvestigationStep): string {
  // Strip the machine prefixes AND the verdict word — the sentence below
  // supplies the verdict, so leaving it here reads 'Ruled that out — Not
  // supported: ...'.
  const subject = (step.title || '')
    .replace(/^(Unverified|Not supported|Supported|Hypothesis|Test|Sandbox execution)\s*:?\s*/i, '')
    .replace(/^(Unverified|Not supported|Supported)\s*:?\s*/i, '')
    .trim();
  const failed = /\(failed\)/i.test(step.title || '');

  switch (step.type) {
    case 'PROFILE':
      return 'Reading the dataset';
    case 'HYPOTHESIS':
      return subject ? `Forming a hypothesis about ${subject}` : 'Forming a hypothesis';
    case 'EXECUTION':
      // The subject is carried in the title ("Test: plan_tier vs churned") and
      // was being thrown away, so five different tests rendered as five
      // identical lines reading "Writing the analysis". A narrated verb with no
      // object is a log line pretending to be a sentence.
      if (failed) return 'That attempt failed — trying another way';
      return subject ? `Writing the analysis — ${subject}` : 'Writing the analysis';
    case 'OBSERVATION':
      return failed ? 'The run errored — reading the traceback' : 'Running it in the sandbox';
    case 'FINDING':
      // The harness already says whether a hypothesis survived; echo its verdict
      // rather than deciding one here.
      if (/^not supported/i.test(step.title || '')) return `Ruled that out — ${subject}`;
      if (/^unverified/i.test(step.title || '')) return `Found something, not yet verified — ${subject}`;
      return subject ? `Found: ${subject}` : 'Reached a conclusion';
    default:
      return step.title || 'Working';
  }
}

/** The one-line status in the header: what it is doing right now. */
function headline(step: InvestigationStep | undefined, running: boolean, count: number): string {
  if (running && step) return narrate(step);
  if (running) return 'Getting started';
  if (count > 0) return `${count} step${count === 1 ? '' : 's'} this session`;
  return '';
}

export const AgentActivity: React.FC<{ tabs?: React.ReactNode }> = ({ tabs }) => {
  const { activeProject, streamStatus = { state: 'idle' as const } } = useLabryn();
  const scrollRef = useRef<HTMLDivElement>(null);

  const steps = activeProject?.steps ?? [];
  const running = activeProject?.status === 'analyzing';
  const current = steps[steps.length - 1];
  // The spinner must never be the whole story. When the transport is in
  // trouble it says so here too, because this is the panel the eye is on.
  const troubled = streamStatus.state === 'reconnecting' || streamStatus.state === 'lost';

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [steps.length]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Brand + current activity */}
      <div className="pane-header flex shrink-0 items-center gap-3 px-4 py-3">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/logo.png" alt="Labrynn" className="h-8 w-auto shrink-0" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-[13px] font-semibold tracking-tight text-[var(--text-primary)]">Labrynn</span>
            {running && !troubled && (
              <Loader2 className="h-3 w-3 animate-spin text-[var(--text-secondary)]" />
            )}
            {troubled && <PlugZap className="h-3 w-3" style={{ color: 'var(--caution)' }} />}
          </div>
          {troubled ? (
            <div className="truncate text-[12px]" style={{ color: 'var(--caution)' }}>
              {streamStatus.state === 'reconnecting'
                ? `Lost the connection — retrying (${streamStatus.attempt}/${streamStatus.max})`
                : streamStatus.state === 'lost' && streamStatus.headline
                  ? 'That run is no longer on the server'
                  : 'Not receiving anything from this run'}
            </div>
          ) : (
            headline(current, running, steps.length) && (
              <div className="truncate text-[12px] text-[var(--text-secondary)]">
                {headline(current, running, steps.length)}
              </div>
            )
          )}
        </div>
        {tabs}
      </div>

      {/* Build log */}
      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
        {steps.length === 0 ? (
          // A blank panel used to mean three different things: nothing has run,
          // a run started and has not reported yet, and a run whose connection
          // died before its first step. Only the last one needs acting on.
          <p className="pt-6 text-center text-[12px] leading-relaxed text-[var(--text-muted)]">
            {streamStatus.state === 'lost'
              ? streamStatus.headline
                ? 'The harness was restarted, so this run did not finish and nothing more will arrive. Ask again to start over.'
                : 'Nothing arrived before the connection dropped. Ask again to start over.'
              : running
                ? 'Waiting for the first step…'
                : 'Nothing has run in this workspace yet.'}
          </p>
        ) : (
          <ol className="space-y-2.5">
            {steps.map((s, i) => (
              <li key={s.id} className="flex gap-3">
                <div className="flex flex-col items-center">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--text-faint)]" />
                  {i < steps.length - 1 && <span className="mt-1 w-px flex-1 bg-[var(--line)]" />}
                </div>
                <div className="min-w-0 flex-1 pb-1">
                  <div className="text-[12.5px] leading-snug text-[var(--text-primary)]">
                    {narrate(s)}
                  </div>

                  {/* Verification state, only when the gate actually ran on this
                      step. No gate data renders exactly as it did before. */}
                  {/* The step's own sentence. It carries the measured detail —
                      "Subprocess completed in 4.95s using 136.5 MB peak RAM" —
                      and was rendered nowhere in the product. */}
                  {s.description && (
                    <div className="mt-0.5 line-clamp-2 text-[11.5px] leading-snug text-[var(--text-muted)]">
                      {s.description}
                    </div>
                  )}

                  {/* The gate's own verdict, not a proxy for it. `safe` means
                      "nothing blocked", which is also true when nothing could
                      be checked; `certifiable` is the field that means checked
                      AND clean. Branching on `safe` put a verified tick on
                      answers the gate had marked certifiable: false. */}
                  {s.gate && (
                    <div
                      className="mt-1 flex items-center gap-1 text-[10.5px]"
                      style={{ color: s.gate.certifiable ? 'var(--text-muted)' : 'var(--caution)' }}
                    >
                      {s.gate.certifiable ? (
                        <ShieldCheck className="h-3 w-3" />
                      ) : (
                        <ShieldAlert className="h-3 w-3" />
                      )}
                      {/* `gateWording` words any gate, certifiable or not, off
                          its own `verdicts[]` — so an uncertified step now says
                          which claims held instead of the bare "not verified",
                          and a vacuous one still says nothing could be checked.
                          Only the blocked case is worded here, because
                          withholding is this panel's own decision. */}
                      {!s.gate.certifiable && s.gate.blocking_count > 0
                        ? `${s.gate.blocking_count} unsupported claim${s.gate.blocking_count === 1 ? '' : 's'} withheld`
                        : gateWording(s.gate)}
                    </div>
                  )}

                  {s.stdout && (
                    <details className="mt-1.5">
                      <summary className="cursor-pointer list-none text-[11px] text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]">
                        View output
                      </summary>
                      <pre className="inset-well mt-1.5 max-h-52 overflow-auto p-2.5 font-mono text-[10.5px] leading-relaxed text-[var(--text-secondary)]">
                        {s.stdout}
                      </pre>
                    </details>
                  )}

                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
};
