'use client';

/**
 * THE RUN'S DELIVERABLE, IN THE CONVERSATION.
 *
 * A run writes no row into the transcript — its answer lands in `runs.state`
 * and on the SSE — so the conversation used to end at the plan card and the
 * answer appeared nowhere a reader would look. This card is the run, read
 * from `GET /api/workflows/{id}/state` through `lib/run.ts`, rendered where
 * the question was asked.
 *
 * It was a separate Report tab first. The user rejected the tab, and the
 * reason is stronger than taste: the product's own stopping milestone fails
 * when "the user needs another prompt to get the actual deliverable", and a
 * deliverable behind a tab is a sibling of that defect. So the card carries
 * the whole report, in the order a research answer owes it:
 *
 *   1. the answer                           — never behind a click
 *   2. evidence                             — steps that ran, the gate's count
 *   3. caveat                               — why it stopped, what the gate
 *                                             refused, what remains open
 *   4. next action                          — the harness's own, or its silence
 *   then WHAT WAS ESTABLISHED and WHAT REMAINS OPEN from `partial` (visible:
 *   an open item is a caveat, and a caveat the reader has to expand does not
 *   count), and behind disclosures only the long detail: the measured tail of
 *   the answer, the step list, the narrative as the harness wrote it.
 *
 * Every line is a field the harness filed. Status words come from
 * `outcomeWords` (a reader's phrase, never the code); the reason is always the
 * harness's own `stoppedExplanation`; an item's `source` is shown in words
 * with the engine name on the tooltip. A section with nothing in it says so.
 */

import React from 'react';
import Link from 'next/link';
import { AlertTriangle, ArrowRight, ShieldAlert, ShieldCheck } from 'lucide-react';

import { Markdown } from '@/components/workspace/Markdown';
import { answerSlots, outcomeWords, sourceWords, type ReportItem, type RunState } from '@/lib/run';
import { trustLine } from '@/lib/verdict';

const TONE_CLASS = {
  measured: 'tag tag-measured',
  projected: 'tag tag-projected',
  withheld: 'tag tag-withheld',
  plain: 'tag',
} as const;

/** The answer's lead and its measured tail. A partial run's answer is a
 *  headline followed by every observation the harness recorded (`WHAT WAS
 *  MEASURED … [step 1] …`), thousands of characters of tool output. The lead
 *  is read; the tail is opened when a figure is doubted. */
function splitAnswer(answer: string): { lead: string; tail: string | null } {
  const at = answer.indexOf('\n\n');
  if (answer.length < 900 || at < 0) return { lead: answer, tail: null };
  return { lead: answer.slice(0, at), tail: answer.slice(at + 2) };
}

/** One slot: a label in the gutter, the fact beside it. */
const Slot: React.FC<{ label: string; tone?: 'caution'; children: React.ReactNode }> = ({
  label,
  tone,
  children,
}) => (
  <div className="grid grid-cols-[8ch_minmax(0,1fr)] gap-2">
    <span className="t-2xs pt-1 font-mono uppercase tracking-wide text-[var(--text-faint)]">
      {label}
    </span>
    <div
      className="t-sm min-w-0"
      style={{ color: tone === 'caution' ? 'var(--caution)' : 'var(--text-secondary)' }}
    >
      {children}
    </div>
  </div>
);

const Item: React.FC<{ item: ReportItem }> = ({ item }) => (
  <li className="raised rounded-[var(--radius)] px-3 py-2">
    <p className="t-sm text-[var(--text-primary)]">{item.text}</p>
    <p className="t-2xs mt-1 font-mono text-[var(--text-faint)]" title={item.source}>
      recorded by {sourceWords(item.source)}
      {item.refs.length
        ? ` · ${item.refs.length} graph node${item.refs.length === 1 ? '' : 's'}`
        : ''}
    </p>
  </li>
);

const Section: React.FC<{ title: string; count: number; empty: string; children?: React.ReactNode }> = ({
  title,
  count,
  empty,
  children,
}) => (
  <section>
    <div className="mb-1 flex items-baseline gap-2">
      <h3 className="t-eyebrow">{title}</h3>
      <span className="t-2xs font-mono text-[var(--text-faint)]">{count}</span>
    </div>
    {count === 0 ? <p className="t-sm text-[var(--text-muted)]">{empty}</p> : children}
  </section>
);

const Disclosure: React.FC<{ summary: string; children: React.ReactNode }> = ({ summary, children }) => (
  <details className="inset-well rounded-[var(--radius)] px-3 py-2">
    <summary className="t-sm cursor-pointer list-none text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]">
      {summary}
    </summary>
    <div className="mt-2">{children}</div>
  </details>
);

export const RunCard: React.FC<{ state: RunState }> = ({ state: s }) => {
  const words = outcomeWords(s.runStatus);
  const line = trustLine(s.gate, null);
  const slots = answerSlots(s, line?.words ?? null);
  const answer = s.answer ? splitAnswer(s.answer) : null;
  const p = s.partial;
  const stopReason = p?.stop.reason || s.stoppedReason;
  const failedSteps = s.steps.filter((st) => !st.ok).length;

  return (
    <div className="pane space-y-3 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="t-eyebrow">The run</span>
        <span
          className={TONE_CLASS[words.tone]}
          title={stopReason ? `stop reason: ${stopReason}` : words.sentence}
        >
          {words.label}
        </span>
        {s.steps.length > 0 && (
          <span className="t-2xs font-mono text-[var(--text-faint)]">
            {s.steps.length} step{s.steps.length === 1 ? '' : 's'}
            {failedSteps ? ` · ${failedSteps} failed` : ''}
          </span>
        )}
        {p?.runId && (
          <span className="t-2xs ml-auto font-mono text-[var(--text-faint)]">{p.runId}</span>
        )}
      </div>

      {/* 1. THE ANSWER. Never behind a click. */}
      {answer ? (
        <Markdown text={answer.lead} className="t-md text-[var(--text-primary)]" />
      ) : (
        <p className="t-md text-[var(--text-muted)]">
          No answer was composed. {words.sentence}
        </p>
      )}
      {line && (
        <p
          className="t-2xs flex items-center gap-1"
          style={{ color: line.tone === 'caution' ? 'var(--caution)' : 'var(--text-muted)' }}
          title={line.title}
        >
          {line.icon === 'check' ? <ShieldCheck className="h-3 w-3" /> : <ShieldAlert className="h-3 w-3" />}
          {line.words}
        </p>
      )}

      {/* 2–4. EVIDENCE, CAVEAT, NEXT. */}
      <div className="space-y-2 border-t border-[var(--line-faint)] pt-2">
        <Slot label="evidence">{slots.evidence}</Slot>
        {slots.caveat ? (
          <Slot label="caveat" tone="caution">
            {slots.caveat}
          </Slot>
        ) : (
          <Slot label="caveat">None recorded.</Slot>
        )}
        <Slot label="next">
          {slots.next}
          {p && !p.nextAction && p.routesNotTaken.length > 0 && (
            <ul className="mt-1 space-y-1">
              {p.routesNotTaken.map((r, i) => (
                <li key={i} className="row-quiet t-sm text-[var(--text-secondary)]">
                  {r}
                </li>
              ))}
            </ul>
          )}
        </Slot>
      </div>

      {/* The report's two ledgers, visible. An open item is a caveat. */}
      {p ? (
        <div className="space-y-3 border-t border-[var(--line-faint)] pt-2">
          <Section
            title="What was established"
            count={p.established.length}
            empty="Nothing under this heading was recorded for this run."
          >
            <ul className="space-y-1">
              {p.established.map((it, i) => (
                <Item key={i} item={it} />
              ))}
            </ul>
          </Section>
          <Section
            title="What remains open"
            count={p.open.length}
            empty="No producer recorded anything as unfinished."
          >
            <ul className="space-y-1">
              {p.open.map((it, i) => (
                <Item key={i} item={it} />
              ))}
            </ul>
          </Section>
        </div>
      ) : (
        <p className="t-2xs flex items-start gap-1 text-[var(--text-faint)]">
          <AlertTriangle className="mt-1 h-3 w-3 shrink-0" />
          <span>
            This run predates the written report: what was established and what remains
            open were not filed for it. The next run files both.
          </span>
        </p>
      )}

      {/* Long detail only, behind disclosures. */}
      <div className="space-y-2 border-t border-[var(--line-faint)] pt-2">
        {answer?.tail && (
          <Disclosure
            summary={`What was measured, as the harness recorded it — ${answer.tail.length.toLocaleString()} characters`}
          >
            <pre className="t-2xs max-h-[60vh] overflow-y-auto overflow-x-hidden whitespace-pre-wrap [overflow-wrap:anywhere] font-mono text-[var(--text-faint)]">
              {answer.tail}
            </pre>
          </Disclosure>
        )}
        {s.steps.length > 0 && (
          <Disclosure summary={`The ${s.steps.length} step${s.steps.length === 1 ? '' : 's'} that ran`}>
            <ol className="space-y-px">
              {s.steps.map((st) => (
                <li key={st.index} className="row-quiet flex items-baseline gap-2" title={st.thought}>
                  <span className="t-2xs w-[3ch] shrink-0 text-right font-mono text-[var(--text-faint)]">
                    {st.index + 1}
                  </span>
                  <span className="t-sm shrink-0 font-mono text-[var(--text-secondary)]">{st.tool}</span>
                  <span className="t-sm min-w-0 flex-1 truncate text-[var(--text-muted)]">{st.thought}</span>
                  {!st.ok && <span className="tag tag-withheld shrink-0">{st.errorClass || 'failed'}</span>}
                  <span className="t-2xs w-[6ch] shrink-0 text-right font-mono text-[var(--text-faint)]">
                    {typeof st.durationSec === 'number'
                      ? `${st.durationSec < 1 ? st.durationSec.toFixed(2) : st.durationSec.toFixed(0)}s`
                      : ''}
                  </span>
                </li>
              ))}
            </ol>
          </Disclosure>
        )}
        {p?.narrative && (
          <Disclosure summary="The report as the harness wrote it">
            <pre className="t-xs whitespace-pre-wrap [overflow-wrap:anywhere] font-mono text-[var(--text-faint)]">{p.narrative}</pre>
          </Disclosure>
        )}
        <Link href="/inspect" className="t-2xs inline-flex items-center gap-1 text-[var(--text-faint)] hover:text-[var(--text-secondary)]">
          Open the run inspector <ArrowRight className="h-3 w-3" />
        </Link>
      </div>
    </div>
  );
};

export default RunCard;
