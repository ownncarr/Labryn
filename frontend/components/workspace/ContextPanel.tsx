'use client';

/**
 * Where the window went on the call the harness just assembled.
 *
 * WHY THE ROWS AND NOT THE TOTAL. `context_usage`'s own docstring makes the
 * argument and this component exists to honour it: "964.1k / 1.0M tokens (96%)"
 * says nothing useful on its own. A run that fills its window with TOOL
 * SPECIFICATIONS and a run that fills it with MEASURED OBSERVATIONS are in
 * completely different states and both report 96%. The per-category row is the
 * unit; the total is context for it.
 *
 * NOTHING IS RE-DERIVED HERE. The categories, their titles, their order and
 * their shares all arrive computed — `PromptPlan.parts()` produces them from
 * the blocks actually sent, and the engine is explicit that there is no table
 * anywhere listing "the categories a prompt contains". Recomputing a share from
 * tokens/window in this file would be a second copy of a rule that already has
 * an owner, and the copy that drifts. This renders what was measured.
 *
 * TWO CLOCKS, KEPT APART. `window` is per CALL and resets every turn, because
 * the agent rebuilds its prompt rather than appending to a transcript. `spend`
 * is per RUN and only ever rises. Showing them as one number would make a
 * fresh, small prompt look like a nearly-exhausted budget, or the reverse.
 *
 * AN ESTIMATE SAYS SO. `exact` is false when no real token counter was
 * available and `measured` is false when the provider reported no usage. Both
 * are rendered as words rather than dropped, because a number presented as a
 * measurement when it is a guess is the failure this whole product is built
 * against — and an unknown window is not a full one.
 */
import React from 'react';
import { AlertTriangle, Gauge } from 'lucide-react';

import type { ContextUsage } from '@/types/labryn';

/** Tokens as a person reads them. Exact below 10k, because the difference
 *  between 900 and 9,000 tokens matters and "0.9k" hides it. */
function tokens(n: number | null | undefined): string {
  if (n === null || n === undefined || !isFinite(n)) return '—';
  if (Math.abs(n) < 10_000) return n.toLocaleString();
  return `${(n / 1000).toFixed(n < 100_000 ? 1 : 0)}k`;
}

function percent(share: number | null | undefined): string {
  if (share === null || share === undefined || !isFinite(share)) return '—';
  const pct = share * 100;
  // Never round a real share down to "0%": a category that is present and
  // small is a different fact from one that is absent.
  return pct > 0 && pct < 0.5 ? '<1%' : `${Math.round(pct)}%`;
}

export function ContextPanel({ usage }: { usage?: ContextUsage }) {
  // ABSENT IS NOT ZERO. Before the first model call there is no reading, and
  // rendering a panel full of zeros would claim a measurement nobody took.
  if (!usage) return null;

  const { window: limit, categories, spend } = usage;
  const known = typeof limit === 'number' && limit > 0;

  return (
    <section className="t-sm flex flex-col gap-3" aria-label="Context window">
      <header className="flex items-baseline justify-between gap-2">
        <span className="flex items-center gap-1.5 font-medium">
          <Gauge className="h-3.5 w-3.5 text-[var(--text-faint)]" aria-hidden />
          Context window
        </span>
        <span className="tabular-nums text-[var(--text-muted)]">
          {known ? (
            <>
              {tokens(usage.usedTokens)} / {tokens(limit)} ({percent(usage.share)})
            </>
          ) : (
            <>{tokens(usage.usedTokens)} used</>
          )}
        </span>
      </header>

      {!known && (
        <p className="text-[var(--text-muted)]">
          This model&rsquo;s window size is not known here, so the figures below are
          sizes rather than shares.
        </p>
      )}

      {usage.overWindow && (
        <p className="flex items-start gap-1.5 font-medium" style={{ color: 'var(--caution)' }}>
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          The assembled prompt is larger than the window. The call will be cut or
          refused before it reaches the model.
        </p>
      )}

      <ul className="flex flex-col gap-1.5">
        {categories.map((c) => (
          <li key={c.label} className="flex flex-col gap-0.5">
            <div className="flex items-baseline justify-between gap-3">
              <span className="truncate">{c.title}</span>
              <span className="shrink-0 tabular-nums text-[var(--text-muted)]">
                {tokens(c.tokens)}
                {known && <> · {percent(c.share)}</>}
              </span>
            </div>
            {known && (
              <div
                className="h-1 w-full overflow-hidden rounded-full bg-[var(--line-faint)]"
                role="presentation"
              >
                <div
                  className="h-full rounded-full bg-[var(--text-faint)]"
                  style={{ width: `${Math.min(100, Math.max(0, c.share * 100))}%` }}
                />
              </div>
            )}
          </li>
        ))}
      </ul>

      <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-[var(--text-muted)]">
        <dt>Stable / volatile</dt>
        <dd className="text-right tabular-nums">
          {tokens(usage.stableTokens)} / {tokens(usage.volatileTokens)}
        </dd>
        <dt>Reserved for the answer</dt>
        <dd className="text-right tabular-nums">{tokens(usage.outputReserve)}</dd>
        <dt>Free</dt>
        <dd className="text-right tabular-nums">{tokens(usage.freeTokens)}</dd>
      </dl>

      <div className="flex flex-col gap-1 border-t border-[var(--line-faint)] pt-2">
        <div className="flex items-baseline justify-between gap-2">
          {/* The RUN clock, labelled as such. The window above resets every
              turn; this only rises, and conflating them misreads both. */}
          <span className="font-medium">Spent this run</span>
          <span className="tabular-nums text-[var(--text-muted)]">
            {tokens(spend.tokens)}
            {spend.ceiling ? <> / {tokens(spend.ceiling)}</> : null}
            {spend.share !== null && spend.share !== undefined
              ? ` (${percent(spend.share)})`
              : null}
          </span>
        </div>
        <div className="flex items-baseline justify-between gap-2 text-[var(--text-muted)]">
          <span>Calls</span>
          <span className="tabular-nums">
            {spend.calls}
            {spend.maxCalls ? <> / {spend.maxCalls}</> : null}
          </span>
        </div>
      </div>

      {(!usage.exact || !spend.measured) && (
        <p className="text-[var(--text-muted)]">
          {!usage.exact && 'Window figures are estimated — no token counter was available for this model. '}
          {!spend.measured && 'Spend is estimated — the provider reported no usage for these calls.'}
        </p>
      )}
    </section>
  );
}

export default ContextPanel;
