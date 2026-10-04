'use client';

/**
 * THE REPORT — the latest run, as a document.
 *
 * `engines/partial_report.build` writes four sections on every door of every
 * run, with no model in the loop: WHAT WAS ESTABLISHED, WHAT REMAINS OPEN,
 * WHY IT STOPPED, NEXT ACTION. Measured before this existed: 2,388–7,104
 * characters per run, served on `GET /api/workflows/{id}/state` as `partial`,
 * and rendered by no screen. The answer itself reached the user only as the
 * first 120 characters of a finding title in the Brief rail.
 *
 * This is a centre-pane tab, not a rail panel, because the report is
 * document-scale — `kilnless-yard` carries fifteen open items of a sentence
 * each — and a 21rem column turns a document into a scroll.
 *
 * Every line here is a field the harness filed. The status words come from
 * `lib/run.ts::outcomeWords` (a reader's phrase for a status, never the code);
 * the reason is always the harness's own `stoppedExplanation`; an item's
 * `source` is shown in words with the engine name in the tooltip. A section
 * with nothing in it says so. A run that predates the report says that too,
 * and still shows what it does have.
 */

import React from 'react';
import Link from 'next/link';
import {
  AlertTriangle,
  ArrowRight,
  Loader2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  FileText,
} from 'lucide-react';

import { Markdown } from '@/components/workspace/Markdown';
import { useLabryn } from '@/lib/store';
import { outcomeWords, sourceWords, type ReportItem, type RunState } from '@/lib/run';
import { trustLine } from '@/lib/verdict';

const TONE_CLASS = {
  measured: 'tag tag-measured',
  projected: 'tag tag-projected',
  withheld: 'tag tag-withheld',
  plain: 'tag',
} as const;

/** The answer's lead and its measured tail. A partial run's answer is a
 *  headline sentence followed by every observation the harness recorded
 *  (`WHAT WAS MEASURED … [step 1] …`), thousands of characters of tool
 *  output. The lead is read; the tail is opened when a figure is doubted. */
function splitAnswer(answer: string): { lead: string; tail: string | null } {
  const at = answer.indexOf('\n\n');
  if (answer.length < 900 || at < 0) return { lead: answer, tail: null };
  return { lead: answer.slice(0, at), tail: answer.slice(at + 2) };
}

const Item: React.FC<{ item: ReportItem }> = ({ item }) => (
  <li className="raised rounded-[var(--radius)] px-3 py-2">
    <p className="t-md text-[var(--text-primary)]">{item.text}</p>
    <p className="t-2xs mt-1 font-mono text-[var(--text-faint)]" title={item.source}>
      recorded by {sourceWords(item.source)}
      {item.refs.length ? ` · ${item.refs.length} graph node${item.refs.length === 1 ? '' : 's'}` : ''}
    </p>
  </li>
);

const Section: React.FC<{
  title: string;
  count?: number;
  empty?: string;
  children?: React.ReactNode;
}> = ({ title, count, empty, children }) => (
  <section>
    <div className="mb-2 flex items-baseline gap-2">
      <h2 className="t-eyebrow">{title}</h2>
      {typeof count === 'number' && (
        <span className="t-2xs font-mono text-[var(--text-faint)]">{count}</span>
      )}
    </div>
    {count === 0 && empty ? <p className="t-sm text-[var(--text-muted)]">{empty}</p> : children}
  </section>
);

const Body: React.FC<{ s: RunState; running: boolean }> = ({ s, running }) => {
  const words = outcomeWords(s.runStatus, running);
  const p = s.partial;
  const answer = s.answer ? splitAnswer(s.answer) : null;
  const line = trustLine(s.gate, null);
  const stopExplanation = p?.stop.explanation || s.stoppedExplanation;
  const stopReason = p?.stop.reason || s.stoppedReason;

  return (
    <div className="mx-auto w-full max-w-[78ch] space-y-5 px-4 py-4">
      {/* The verdict on delivery, first. Axis 1 before axis 2: a figure check
          cannot certify an answer that was never composed. */}
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className={TONE_CLASS[words.tone]} title={stopReason ? `stop reason: ${stopReason}` : undefined}>
            {words.label}
          </span>
          {s.steps.length > 0 && (
            <span className="t-2xs font-mono text-[var(--text-faint)]">
              {s.steps.length} step{s.steps.length === 1 ? '' : 's'}
              {s.steps.some((st) => !st.ok)
                ? ` · ${s.steps.filter((st) => !st.ok).length} failed`
                : ''}
            </span>
          )}
          {p?.runId && (
            <span className="t-2xs ml-auto font-mono text-[var(--text-faint)]">{p.runId}</span>
          )}
        </div>
        <p className="t-sm text-[var(--text-muted)]">{words.sentence}</p>
        {s.objective && (
          <p className="t-base text-[var(--text-primary)]">{s.objective}</p>
        )}
      </header>

      <Section title="Answer">
        {answer ? (
          <div className="space-y-2">
            <Markdown text={answer.lead} className="t-md text-[var(--text-primary)]" />
            {line && (
              <p
                className="t-2xs flex items-center gap-1"
                style={{ color: line.tone === 'caution' ? 'var(--caution)' : 'var(--text-muted)' }}
                title={line.title}
              >
                {line.icon === 'check' ? (
                  <ShieldCheck className="h-3 w-3" />
                ) : (
                  <ShieldAlert className="h-3 w-3" />
                )}
                {line.words}
              </p>
            )}
            {typeof s.gateRefusals === 'number' && s.gateRefusals > 0 && (
              <p className="t-2xs" style={{ color: 'var(--caution)' }}>
                {s.gateRefusals} figure{s.gateRefusals === 1 ? '' : 's'} in the answer{' '}
                {s.gateRefusals === 1 ? 'was' : 'were'} refused by the gate and{' '}
                {s.gateRefusals === 1 ? 'is' : 'are'} not stood behind.
              </p>
            )}
            {answer.tail && (
              <details className="inset-well rounded-[var(--radius)] px-3 py-2">
                <summary className="t-sm cursor-pointer list-none text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]">
                  What was measured, as the harness recorded it — {answer.tail.length.toLocaleString()} characters
                </summary>
                <pre className="t-2xs mt-2 max-h-[60vh] overflow-auto whitespace-pre-wrap font-mono text-[var(--text-faint)]">
                  {answer.tail}
                </pre>
              </details>
            )}
          </div>
        ) : (
          <p className="t-sm text-[var(--text-muted)]">
            No answer was composed. The reason is under &ldquo;Why it stopped&rdquo;.
          </p>
        )}
      </Section>

      {p ? (
        <>
          <Section
            title="What was established"
            count={p.established.length}
            empty="Nothing under this heading was recorded for this run."
          >
            <ul className="space-y-2">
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
            <ul className="space-y-2">
              {p.open.map((it, i) => (
                <Item key={i} item={it} />
              ))}
            </ul>
          </Section>
        </>
      ) : (
        <div className="notice-warn t-sm px-3 py-2">
          <AlertTriangle className="mt-1 h-3.5 w-3.5 shrink-0 opacity-80" />
          <span>
            This run predates the written report. What was established and what remains
            open were not filed for it; the answer, how it ended and its steps are above
            and below. The next run files all four sections.
          </span>
        </div>
      )}

      <Section title="Why it stopped">
        {stopExplanation ? (
          <p className="t-md text-[var(--text-primary)]" title={stopReason ?? undefined}>
            {stopExplanation}
          </p>
        ) : (
          <p className="t-sm text-[var(--text-muted)]">
            {running ? 'It has not stopped yet.' : "This run's record carries no stop reason."}
          </p>
        )}
      </Section>

      <Section title="Next action">
        {p?.nextAction ? (
          <ul>
            <Item item={p.nextAction} />
          </ul>
        ) : p && p.routesNotTaken.length ? (
          <div className="space-y-2">
            <p className="t-sm text-[var(--text-muted)]">
              The harness could derive no next action from the filed plan. It enumerated{' '}
              {p.routesNotTaken.length} route{p.routesNotTaken.length === 1 ? '' : 's'} for a
              call it refused and the run did not take them. They are disclosed, not
              recommended.
            </p>
            <ul className="space-y-1">
              {p.routesNotTaken.map((r, i) => (
                <li key={i} className="row-quiet t-sm text-[var(--text-secondary)]">
                  {r}
                </li>
              ))}
            </ul>
          </div>
        ) : p ? (
          <p className="t-sm text-[var(--text-muted)]">
            The harness has no next action it can derive from this run&apos;s state. What the
            run needs is under &ldquo;Why it stopped&rdquo;.
          </p>
        ) : s.pipelineNote ? (
          <p className="t-sm text-[var(--text-muted)]">{s.pipelineNote}</p>
        ) : (
          <p className="t-sm text-[var(--text-muted)]">No next action was recorded.</p>
        )}
      </Section>

      {s.steps.length > 0 && (
        <Section title="Steps" count={s.steps.length}>
          <ol className="space-y-px">
            {s.steps.map((st) => (
              <li key={st.index} className="row-quiet flex items-baseline gap-2" title={st.thought}>
                <span className="t-2xs w-[3ch] shrink-0 text-right font-mono text-[var(--text-faint)]">
                  {st.index + 1}
                </span>
                <span className="t-sm shrink-0 font-mono text-[var(--text-secondary)]">{st.tool}</span>
                <span className="t-sm min-w-0 flex-1 truncate text-[var(--text-muted)]">{st.thought}</span>
                {!st.ok && (
                  <span className="tag tag-withheld shrink-0">{st.errorClass || 'failed'}</span>
                )}
                <span className="t-2xs w-[6ch] shrink-0 text-right font-mono text-[var(--text-faint)]">
                  {typeof st.durationSec === 'number' ? `${st.durationSec < 1 ? st.durationSec.toFixed(2) : st.durationSec.toFixed(0)}s` : ''}
                </span>
              </li>
            ))}
          </ol>
        </Section>
      )}

      <footer className="flex flex-wrap items-center gap-3 border-t border-[var(--line-faint)] pt-3">
        <Link href="/inspect" className="chip-quiet t-sm inline-flex items-center gap-1 px-3 py-1">
          Open the run inspector <ArrowRight className="h-3 w-3" />
        </Link>
        {p && (
          <span className="t-2xs font-mono text-[var(--text-faint)]">
            {p.links.length} evidence address{p.links.length === 1 ? '' : 'es'} in the structured report
          </span>
        )}
        {p?.narrative && (
          <details className="w-full">
            <summary className="t-sm cursor-pointer list-none text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]">
              Read the report as the harness wrote it
            </summary>
            <pre className="t-xs mt-2 whitespace-pre-wrap font-mono text-[var(--text-faint)]">{p.narrative}</pre>
          </details>
        )}
      </footer>
    </div>
  );
};

export const RunReport: React.FC = () => {
  const { activeProject, runState, runStateError, runStateLoading, reloadRunState } = useLabryn();
  const running = activeProject?.status === 'analyzing';

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="pane-header flex shrink-0 items-center gap-2">
        <FileText className="h-3.5 w-3.5 text-[var(--text-faint)]" strokeWidth={1.5} />
        <span className="t-sm font-medium text-[var(--text-secondary)]">Report</span>
        <span className="t-2xs text-[var(--text-faint)]">written by the harness, no model</span>
        {runStateLoading && <Loader2 className="h-3 w-3 animate-spin text-[var(--text-faint)]" />}
        <button
          onClick={reloadRunState}
          title="Re-read the run"
          className="btn-ghost ml-auto p-1 text-[var(--text-faint)]"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${runStateLoading ? 'animate-spin' : ''}`} />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {runStateError ? (
          <div className="empty-state">
            <span className="empty-state-glyph">
              <AlertTriangle className="h-4.5 w-4.5" strokeWidth={1.5} />
            </span>
            <span className="empty-state-title">Could not read the run</span>
            <p className="empty-state-body">{runStateError} This is unread, not empty.</p>
          </div>
        ) : !runState ? (
          <div className="empty-state">
            <Loader2 className="h-4 w-4 animate-spin text-[var(--text-faint)]" />
            <p className="empty-state-body">Reading the latest run.</p>
          </div>
        ) : runState.noRun ? (
          <div className="empty-state">
            <span className="empty-state-glyph">
              <FileText className="h-4.5 w-4.5" strokeWidth={1.5} />
            </span>
            <span className="empty-state-title">Nothing has run here yet</span>
            <p className="empty-state-body">
              When a run ends, the harness writes what it established, what remains open,
              why it stopped and what to do next — with no model in the loop. It appears
              here.
            </p>
          </div>
        ) : (
          <Body s={runState} running={running} />
        )}
      </div>
    </div>
  );
};

export default RunReport;
