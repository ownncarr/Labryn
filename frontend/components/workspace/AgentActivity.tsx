'use client';

import React, { useEffect, useRef } from 'react';
import { PlugZap, ShieldAlert, ShieldCheck } from 'lucide-react';

import { BarChart, fromStepChart } from '@/components/workspace/BarChart';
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
      {/* State, then the tab strip. The mark itself lives in the top bar; a
          second copy of it here labelled "Labrynn" was telling the reader whose
          product they are in rather than what the run is doing. */}
      <div className="pane-header flex shrink-0 items-center gap-2">
        {troubled ? (
          <span className="flex min-w-0 items-center gap-2" style={{ color: 'var(--caution)' }}>
            <PlugZap className="h-3 w-3 shrink-0" />
            <span className="truncate t-mono">
              {streamStatus.state === 'reconnecting'
                ? `retrying ${streamStatus.attempt}/${streamStatus.max}`
                : 'not receiving'}
            </span>
          </span>
        ) : running ? (
          <span className="flex min-w-0 items-center gap-2">
            <span className="state-dot state-dot-projected" aria-hidden />
            <span className="t-mono truncate" style={{ color: 'var(--projected)' }}>
              running
            </span>
          </span>
        ) : (
          steps.length > 0 && (
            <span className="t-mono truncate text-[var(--text-faint)]">
              {steps.length} step{steps.length === 1 ? '' : 's'}
            </span>
          )
        )}
        {tabs}
      </div>

      {/* What it is doing right now, in its own words — one sentence under the
          strip rather than a machine state beside a logo. */}
      {(troubled || headline(current, running, steps.length)) && (
        <div className="shrink-0 border-b border-[var(--line-faint)] px-3 py-2">
          {troubled ? (
            <div className="t-sm" style={{ color: 'var(--caution)' }}>
              {streamStatus.state === 'reconnecting'
                ? `Lost the connection — retrying (${streamStatus.attempt}/${streamStatus.max})`
                : streamStatus.state === 'lost' && streamStatus.headline
                  ? 'That run is no longer on the server'
                  : 'Not receiving anything from this run'}
            </div>
          ) : (
            <div className="t-sm text-[var(--text-secondary)]">
              {headline(current, running, steps.length)}
            </div>
          )}
        </div>
      )}

      {/* Build log */}
      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
        {steps.length === 0 ? (
          // A blank panel used to mean three different things: nothing has run,
          // a run started and has not reported yet, and a run whose connection
          // died before its first step. Only the last one needs acting on.
          <p className="pt-5 text-center t-sm text-[var(--text-muted)]">
            {streamStatus.state === 'lost'
              ? streamStatus.headline
                ? 'The harness was restarted, so this run did not finish and nothing more will arrive. Ask again to start over.'
                : 'Nothing arrived before the connection dropped. Ask again to start over.'
              : running
                ? 'Waiting for the first step…'
                : 'Nothing has run in this workspace yet.'}
          </p>
        ) : (
          <ol className="space-y-4">
            {steps.map((s, i) => {
              // The dot is the step's state and nothing else: the step in
              // flight is `--projected` and is the ONLY one that animates,
              // a finished step is `--measured`, and a step whose run errored
              // is `--over` — a true measurement that did not survive.
              const inFlight = running && i === steps.length - 1;
              const failed = /\(failed\)/i.test(s.title || '');
              // Everything the harness measured about this step, in the order
              // a reader wants it: when, how long, how much. No field is
              // invented and an absent one is simply absent.
              const timing = [
                s.timestamp,
                typeof s.durationSec === 'number' ? `${s.durationSec.toFixed(2)}s` : null,
                typeof s.peakRamMb === 'number' ? `${s.peakRamMb.toFixed(1)} MB peak` : null,
              ].filter(Boolean);
              return (
              <li key={s.id} className="flex gap-2">
                <span
                  aria-hidden
                  className={`state-dot mt-1 ${
                    inFlight ? 'state-dot-projected' : failed ? '' : 'state-dot-measured'
                  }`}
                  style={failed && !inFlight ? { background: 'var(--over)' } : undefined}
                />
                <div className="min-w-0 flex-1">
                  <div className="t-sm text-[var(--text-primary)]">
                    {narrate(s)}
                  </div>

                  {timing.length > 0 && (
                    <div className="t-mono mt-1 text-[var(--text-faint)]">
                      {timing.join(' — ')}
                    </div>
                  )}

                  {/* Verification state, only when the gate actually ran on this
                      step. No gate data renders exactly as it did before. */}
                  {/* The step's own sentence. It carries the measured detail —
                      "Subprocess completed in 4.95s using 136.5 MB peak RAM" —
                      and was rendered nowhere in the product. */}
                  {s.description && (
                    <div className="mt-1 line-clamp-2 t-xs text-[var(--text-muted)]">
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
                      className="mt-1 flex items-center gap-1 t-2xs"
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

                  {/* What the step PRINTED, verbatim and in mono, right where
                      the step is — not behind a disclosure. This is the
                      evidence the sentence above rests on, and the whole reason
                      to trust the sentence is that you can read it without
                      being asked to expand anything. */}
                  {s.stdout && (
                    <pre
                      data-selectable
                      className="inset-well mt-2 max-h-40 overflow-auto p-2 font-mono t-2xs whitespace-pre-wrap text-[var(--text-secondary)]"
                    >
                      {s.stdout}
                    </pre>
                  )}

                  {/* The step's own chart, as the sandbox measured it. Absent
                      on every step that produced none, which is most. */}
                  <BarChart data={fromStepChart(s.chart)} className="mt-2" />
                </div>
              </li>
              );
            })}
          </ol>
        )}
      </div>
    </div>
  );
};
