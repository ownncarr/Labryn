'use client';

/**
 * Standing signals — the only part of Labrynn that runs unattended.
 *
 * `signals.py` is 1,140 lines with fourteen HTTP routes and, until now, no
 * screen anywhere in the product. The one signals call the client made was a
 * cross-workspace dependents check before a delete.
 *
 * THE THREE DISTINCTIONS THIS PANEL EXISTS TO HOLD, because collapsing any of
 * them is the defect class the whole feature is organised against:
 *
 *   stale   ── nobody asked for a fresh one
 *   failing ── we asked and could not get one
 *
 * Those are different facts and a user acts on them differently, so they never
 * share a colour or a word here.
 *
 *   computedAt     ── when the value being served was measured
 *   lastAttemptAt  ── when we last tried
 *
 * A signal that has not computed in three days must never read "updated 4
 * minutes ago". The backend keeps these on separate fields precisely so no
 * code path can merge them; this panel prints BOTH whenever they disagree.
 *
 *   state   ── the specific reason
 *   usable  ── whether to act on the value
 *
 * A signal can be serving a real number it computed last week while its
 * refresh has been failing since Tuesday. One row, two facts.
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Loader2,
  RadioTower,
  RefreshCw,
  Link2,
} from 'lucide-react';

import type { SignalEnvelope } from '@/lib/api';
import { fetchSignalsAPI, refreshSignalAPI } from '@/lib/api';

/**
 * How each state reads.
 *
 * `retracted` is `tag-dropped` — struck through — because the value was
 * WITHDRAWN and none is served. It is not an error and not a staleness; it is
 * a publisher saying "disregard this", which no other chip in the vocabulary
 * means.
 */
const STATE: Record<string, { tag: string; label: string; blurb: string }> = {
  current: {
    tag: 'tag-measured',
    label: 'current',
    blurb: 'computed inside its freshness horizon',
  },
  stale: {
    tag: 'tag-withheld',
    label: 'stale',
    blurb: 'nobody asked for a fresh one — not a failure, an age',
  },
  failing: {
    tag: 'tag-over',
    label: 'failing',
    blurb: 'we asked and could not get one. The value shown is the last that computed',
  },
  retracted: {
    tag: 'tag-dropped',
    label: 'retracted',
    blurb: 'withdrawn by its publisher. No value is served',
  },
  input_lost: {
    tag: 'tag-over',
    label: 'input lost',
    blurb: 'a signal this one depends on no longer exists',
  },
  input_retracted: {
    tag: 'tag-over',
    label: 'input retracted',
    blurb: 'a signal this one depends on was withdrawn',
  },
  input_stale: {
    tag: 'tag-withheld',
    label: 'input stale',
    blurb: 'a signal this one depends on has aged out',
  },
  never_computed: {
    tag: 'tag',
    label: 'never computed',
    blurb: 'declared, and has not produced a value yet',
  },
  not_a_number: {
    tag: 'tag-over',
    label: 'not a number',
    blurb: 'the pipeline produced something that is not a figure',
  },
};

const stateOf = (state: string) =>
  STATE[state] ?? { tag: 'tag', label: state.replace(/_/g, ' '), blurb: '' };

/** "4m" / "3h" / "7d". Null stays null — there is no age for a value that
 *  never computed, and rendering 0 there would be a measurement. */
function age(seconds: number | null): string | null {
  if (seconds === null || seconds === undefined) return null;
  if (seconds < 90) return `${Math.max(0, Math.round(seconds))}s`;
  if (seconds < 5400) return `${Math.round(seconds / 60)}m`;
  if (seconds < 172800) return `${Math.round(seconds / 3600)}h`;
  return `${Math.round(seconds / 86400)}d`;
}

/** Seconds between an ISO timestamp and now, or null if it will not parse. */
function secondsSince(iso: string | null): number | null {
  if (!iso) return null;
  const then = Date.parse(iso);
  if (Number.isNaN(then)) return null;
  return Math.max(0, (Date.now() - then) / 1000);
}

/** The cadence, in the words a person uses. */
function cadence(sec: number | null): string | null {
  if (!sec) return null;
  if (sec % 3600 === 0) return `every ${sec / 3600}h`;
  if (sec % 60 === 0) return `every ${sec / 60}m`;
  return `every ${sec}s`;
}

/** A figure as sent. Signals may carry a non-number, so this never assumes. */
function figure(value: SignalEnvelope['value']): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'number') {
    return Number.isInteger(value) ? String(value) : value.toFixed(4).replace(/0+$/, '');
  }
  return String(value);
}

const Row: React.FC<{
  signal: SignalEnvelope;
  busy: boolean;
  error: string | null;
  onRefresh: () => void;
}> = ({ signal, busy, error, onRefresh }) => {
  const s = stateOf(signal.state);
  const computed = age(signal.ageSec);
  const attempted = age(secondsSince(signal.refresh.lastAttemptAt));
  // BOTH, WHENEVER THEY DISAGREE. If the last attempt is materially newer than
  // the value being served, the row says so — that gap IS the story on a
  // failing signal, and showing only one of the two is how "updated 4 minutes
  // ago" comes to sit above a three-day-old number.
  const attemptDiffers =
    attempted !== null && computed !== null && attempted !== computed;

  return (
    <li className="border-b border-[var(--line-faint)] px-3 py-2.5 last:border-b-0">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span className={`tag shrink-0 ${s.tag}`} title={s.blurb}>
          {s.label}
        </span>
        <span className="t-sm min-w-0 flex-1 truncate font-mono text-[var(--text-primary)]">
          {signal.slug}
        </span>

        <span className="tabular t-base shrink-0 font-mono text-[var(--text-primary)]">
          {figure(signal.value)}
          {signal.unit ? (
            <span className="t-2xs ml-1 text-[var(--text-faint)]">{signal.unit}</span>
          ) : null}
        </span>

        <button
          type="button"
          onClick={onRefresh}
          disabled={busy}
          className="chip-quiet shrink-0 px-1.5 py-0.5"
          title="Refresh this signal now"
        >
          {busy ? (
            <Loader2 className="h-3 w-3 animate-spin" strokeWidth={1.5} />
          ) : (
            <RefreshCw className="h-3 w-3" strokeWidth={1.5} />
          )}
        </button>
      </div>

      <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 pl-0.5">
        {signal.name && signal.name !== signal.slug && (
          <span className="t-2xs text-[var(--text-muted)]">{signal.name}</span>
        )}
        {/* USABLE IS ITS OWN FACT. Shown only when false: a chip on every
            healthy row is noise, and the one row that must not be acted on is
            the one that has to be unmissable. */}
        {!signal.usable && (
          <span className="t-2xs text-[var(--caution)]">not fit to act on</span>
        )}
        {signal.version !== null && (
          <span className="t-2xs font-mono text-[var(--text-faint)]">v{signal.version}</span>
        )}
        {/* "NEVER COMPUTED" IS A CLAIM, and it was wrong on exactly one row.
            A retracted signal serves no value, so `ageSec` is null — and
            rendering that as "never computed" says nobody ever produced a
            figure, when in fact one was produced and then WITHDRAWN. The
            envelope carries `retraction.computedAt` precisely so the two can
            be told apart, and this is the screen that has to tell them apart. */}
        {computed ? (
          <span className="t-2xs font-mono text-[var(--text-faint)]">
            computed {computed} ago
          </span>
        ) : signal.retraction ? (
          <span className="t-2xs font-mono text-[var(--text-faint)]">
            {(() => {
              const had = age(secondsSince(signal.retraction.computedAt));
              return had ? `computed ${had} ago, then withdrawn` : 'withdrawn';
            })()}
          </span>
        ) : (
          <span className="t-2xs font-mono text-[var(--text-faint)]">never computed</span>
        )}
        {attemptDiffers && (
          <span className="t-2xs font-mono text-[var(--text-faint)]">
            last tried {attempted} ago
          </span>
        )}
        {signal.refresh.enabled && cadence(signal.refresh.intervalSec) && (
          <span className="t-2xs font-mono text-[var(--text-faint)]">
            {cadence(signal.refresh.intervalSec)}
          </span>
        )}
        {/* A DISABLED SIGNAL IS SAID OUT LOUD. The engine never auto-disables
            one — silently stopping is the same defect class as silently
            serving stale — so if this is off, a person turned it off. */}
        {!signal.refresh.enabled && (
          <span className="t-2xs text-[var(--caution)]">refresh off</span>
        )}
        {signal.refresh.consecutiveFailures > 0 && (
          <span className="t-2xs font-mono text-[var(--over)]">
            {signal.refresh.consecutiveFailures} failed in a row
          </span>
        )}
      </div>

      {signal.staleReason && (
        <p className="t-xs mt-1.5 text-[var(--text-muted)]">{signal.staleReason}</p>
      )}
      {/* The error is the OTHER half and never replaces the reason above: one
          says what is wrong with the value, the other what went wrong trying
          to replace it. */}
      {signal.refresh.lastError && (
        <p className="t-2xs mt-1 font-mono text-[var(--over)]">{signal.refresh.lastError}</p>
      )}

      {signal.inputs.length > 0 && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
          <Link2 className="h-3 w-3 text-[var(--text-faint)]" strokeWidth={1.5} aria-hidden />
          {signal.inputs.map((input) => (
            <span
              key={input.slug}
              className={`tag ${input.exists ? '' : 'tag-dropped'}`}
              title={input.note || undefined}
            >
              {input.slug}
              <span className="ml-1 text-[var(--text-faint)]">
                {input.exists ? input.state : 'gone'}
              </span>
            </span>
          ))}
        </div>
      )}

      {error && <p className="t-2xs mt-1.5 text-[var(--over)]">{error}</p>}
    </li>
  );
};

export const SignalsPanel: React.FC = () => {
  const [signals, setSignals] = useState<SignalEnvelope[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    try {
      setSignals(await fetchSignalsAPI());
      setLoadError(null);
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const refresh = useCallback(
    async (slug: string) => {
      setBusy(slug);
      setRowErrors((prior) => {
        const { [slug]: _gone, ...rest } = prior;
        return rest;
      });
      try {
        const updated = await refreshSignalAPI(slug);
        setSignals((prior) =>
          (prior ?? []).map((s) => (s.slug === slug ? updated : s))
        );
      } catch (e) {
        // A 409 is the refresh slot being held, not a fault — one refresh runs
        // at a time process-wide, refused rather than queued. It is reported
        // on the row that asked for it and nowhere else.
        setRowErrors((prior) => ({
          ...prior,
          [slug]: e instanceof Error ? e.message : String(e),
        }));
      } finally {
        setBusy(null);
      }
    },
    []
  );

  /** Problems first. A directory sorted by name buries the one signal that
   *  needs a person, which is the only reason to open this screen. */
  const ordered = useMemo(() => {
    const rank = (s: SignalEnvelope) => (s.usable ? 1 : 0);
    return [...(signals ?? [])].sort(
      (a, b) => rank(a) - rank(b) || a.slug.localeCompare(b.slug)
    );
  }, [signals]);

  const unusable = ordered.filter((s) => !s.usable).length;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="pane-header flex shrink-0 items-center gap-2">
        <span className="t-sm font-medium text-[var(--text-secondary)]">Signals</span>
        {signals === null && !loadError && (
          <Loader2 className="h-3 w-3 animate-spin text-[var(--text-faint)]" />
        )}
        {signals !== null && (
          // BOTH NUMBERS, including the zeroes. "5 standing" beside "0 need
          // attention" and beside "4 need attention" are different situations.
          <span className="t-2xs font-mono text-[var(--text-faint)]">
            {signals.length} standing · {unusable} need attention
          </span>
        )}
        <button onClick={() => void load()} className="chip-quiet ml-auto" title="Re-read">
          <RefreshCw className="h-3 w-3" strokeWidth={1.5} />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {loadError ? (
          <div className="empty-state">
            <span className="empty-state-glyph">
              <AlertTriangle className="h-5 w-5" strokeWidth={1.5} />
            </span>
            <span className="empty-state-title">Could not read the signals</span>
            <p className="empty-state-body">
              {loadError} This list is unread, not empty.
            </p>
          </div>
        ) : signals !== null && signals.length === 0 ? (
          <div className="empty-state">
            <span className="empty-state-glyph">
              <RadioTower className="h-5 w-5" strokeWidth={1.5} />
            </span>
            <span className="empty-state-title">No standing signals</span>
            <p className="empty-state-body">
              A signal is a saved pipeline put on a clock: it re-runs on its own and keeps
              one figure current. Declare one over a pipeline and it appears here, with
              what it last computed and whether that is still fit to act on.
            </p>
          </div>
        ) : (
          <ul>
            {ordered.map((s) => (
              <Row
                key={s.slug}
                signal={s}
                busy={busy === s.slug}
                error={rowErrors[s.slug] ?? null}
                onRefresh={() => void refresh(s.slug)}
              />
            ))}
          </ul>
        )}
      </div>
    </div>
  );
};

export default SignalsPanel;
