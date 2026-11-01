'use client';

/**
 * What became of every figure a paper claimed.
 *
 * `reproduce.py` is a thousand lines of adjudication that reached the user as
 * PROSE IN A TRANSCRIPT — the one shape a reproduction must not have, because
 * prose is what the model writes about itself and the entire protocol exists
 * to take that judgement away from it. A previous run wrote "EXACT MATCH"
 * beside 330 and 324. This panel renders the harness's verdicts instead, and
 * the model contributed none of them.
 *
 * THE METHOD COMES BEFORE THE NUMBER, on every expanded row. That ordering is
 * the product: a figure that happens to match while the paper never stated how
 * it was produced has not been reproduced, it has been guessed at, and the
 * `underspecified` verdict says so in public. Putting the method underneath
 * the comparison would make it a footnote to a number, which is the reading
 * this whole engine refuses.
 *
 * SIX VERDICTS, NONE COLLAPSED. `not_attempted` ("nobody ran it") and
 * `not_reproduced` ("it ran and disagreed") impugn different parties, and
 * `infeasible` ("this machine cannot") impugns neither. A panel that rendered
 * all three as a grey dash would be the same defect as the transcript it
 * replaces.
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ChevronRight,
  FileText,
  Loader2,
  Minus,
  RefreshCw,
  ScrollText,
} from 'lucide-react';

import type { ReproAttempt, ReproClaim, ReproductionProtocol } from '@/lib/api';
import { fetchReproductionAPI } from '@/lib/api';
import { useLabryn } from '@/lib/store';

/**
 * How each verdict reads, in the tag vocabulary this app already has.
 *
 * `not_reproduced` is `tag-over` and deliberately NOT the danger colour: the
 * design system defines `--over` as "a real measurement that broke its
 * ceiling", which is exactly what a disagreement with a paper is. It is a
 * result, not a fault, and colouring it as an error would tell the reader the
 * run went wrong when what went wrong — if anything did — is upstream in a
 * published table.
 */
const VERDICT: Record<string, { tag: string; label: string; blurb: string }> = {
  figure_match: {
    tag: 'tag-measured',
    label: 'figure matches',
    blurb: 'the recorded value is within tolerance; method equivalence has not been verified',
  },
  figure_mismatch: {
    tag: 'tag-over',
    label: 'figure differs',
    blurb: 'the recorded value differs from the paper; this alone does not refute its method',
  },
  derivation_unverified: {
    tag: 'tag-withheld',
    label: 'derivation unverified',
    blurb: 'this individual figure was not shown to depend on the source data',
  },
  reproduced: {
    tag: 'tag-measured',
    label: 'figure matches',
    blurb: 'legacy verdict: numeric agreement, not proof of method equivalence',
  },
  not_reproduced: {
    tag: 'tag-over',
    label: 'figure differs',
    blurb: 'legacy verdict: numeric disagreement, not a refutation of the paper method',
  },
  underspecified: {
    tag: 'tag-withheld',
    label: 'underspecified',
    blurb: 'the paper does not state its method in enough detail to implement. A finding about the paper, not a failure of the run',
  },
  not_attempted: {
    tag: 'tag-dropped',
    label: 'not attempted',
    blurb: 'registered and never run. Nobody tried — which is not the same as it not reproducing',
  },
  infeasible: {
    tag: 'tag-projected',
    label: 'infeasible here',
    blurb: 'stated clearly enough and this machine cannot run it. Neither the paper nor the run is at fault',
  },
  artifact_confirmed: {
    tag: 'tag-projected',
    label: 'artifact confirmed',
    blurb: "confirmed against the authors' own published artifact, without re-running the training that produced it",
  },
};

/** A verdict this build does not know renders as itself rather than as a blank
 *  chip — the same rule the knowledge panel follows. */
function verdictOf(verdict: string) {
  return (
    VERDICT[verdict] ?? {
      tag: 'tag',
      label: verdict.replace(/_/g, ' '),
      blurb: '',
    }
  );
}

/** A figure, at the precision the claim itself was stated to.
 *
 * `toLocaleString` with a fixed fraction count would print 330 as "330.000"
 * beside a tolerance of 0, and 88.64 as "88.6" beside a tolerance of 0.005.
 * The claim's own decimals are the only honest precision to render at. */
function decimalsOf(value: number): number {
  const text = String(value);
  const dot = text.indexOf('.');
  return dot === -1 ? 0 : Math.min(text.length - dot - 1, 6);
}

function figure(value: number | null | undefined, like: number): string {
  if (value === null || value === undefined) return '—';
  return value.toFixed(Math.max(decimalsOf(like), decimalsOf(value)));
}

/** The gap, signed, or null when there is nothing to compare. */
function delta(claim: ReproClaim, attempt: ReproAttempt | undefined): number | null {
  if (!attempt || attempt.computed === null || attempt.computed === undefined) return null;
  return attempt.computed - claim.claimed;
}

const Row: React.FC<{
  claim: ReproClaim;
  attempt: ReproAttempt | undefined;
  improvement: string | undefined;
  open: boolean;
  onToggle: () => void;
}> = ({ claim, attempt, improvement, open, onToggle }) => {
  // A claim with no attempt is NOT `not_attempted` — that is a verdict the
  // harness issues. This is the row arriving before adjudication ran at all,
  // and saying so is the honest difference.
  const v = attempt ? verdictOf(attempt.verdict) : null;
  const d = delta(claim, attempt);
  const detailId = `repro-detail-${claim.id}`;

  return (
    <li className="border-b border-[var(--line-faint)] last:border-b-0">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        aria-controls={detailId}
        className="repro-row w-full px-3 py-2 text-left"
      >
        {/* THE NAME GETS THE WHOLE FIRST COLUMN. `source` used to sit in here
            beside it, and between them they crushed the quantity until "Adelie
            sample size" rendered as the single letter "A". A reference like
            "Table 1" is something you check once, on the row you are already
            reading — so it moved into the detail, where it costs the scan
            nothing. */}
        <span className="flex min-w-0 items-center gap-1.5">
          <ChevronRight
            className="h-3 w-3 shrink-0 text-[var(--text-faint)] transition-transform duration-[var(--dur-fast)] ease-[var(--ease)]"
            style={{ transform: open ? 'rotate(90deg)' : 'none' }}
            strokeWidth={1.5}
            aria-hidden
          />
          <span className="t-sm truncate text-[var(--text-primary)]">{claim.quantity}</span>
        </span>

        {/* THREE CELLS, NOT ONE. Claimed, computed and the gap each get their
            own grid column so they line up down the list — a comparison you
            cannot read vertically is not a comparison, and inside one flex cell
            the numbers sat at a different x on every row. */}
        <span className="tabular t-2xs justify-self-end font-mono text-[var(--text-muted)]">
          {figure(claim.claimed, claim.claimed)}
          {claim.unit === '%' ? '%' : ''}
        </span>
        <span
          className={`tabular t-2xs justify-self-end font-mono ${
            attempt && attempt.computed !== null
              ? 'text-[var(--text-primary)]'
              : 'text-[var(--text-faint)]'
          }`}
        >
          {figure(attempt?.computed, claim.claimed)}
          {claim.unit === '%' && attempt?.computed !== null && attempt?.computed !== undefined
            ? '%'
            : ''}
        </span>
        {/* The delta only where there IS one. A "+0.00" on every matching row
            is noise that makes the one row with a real gap harder to find. */}
        <span className="tabular t-2xs justify-self-end font-mono text-[var(--over)]">
          {d !== null && d !== 0 ? (
            <>
              {d > 0 ? '+' : '−'}
              {figure(Math.abs(d), claim.claimed)}
            </>
          ) : (
            ''
          )}
        </span>

        <span className="justify-self-start">
          {v ? (
            <span className={`tag ${v.tag}`}>{v.label}</span>
          ) : (
            <span className="tag">not adjudicated</span>
          )}
        </span>
      </button>

      {open && (
        <div id={detailId} className="animate-fade-in px-3 pb-3 pl-[1.85rem]">
          {/* THE METHOD FIRST. See the file header — this ordering is the
              product, not a layout preference. */}
          {claim.method.length > 0 ? (
            <>
              <p className="t-2xs pb-1 text-[var(--text-faint)]">
                The paper&rsquo;s own method, registered before anything ran
              </p>
              <ol className="flex flex-col gap-1">
                {claim.method.map((step, i) => (
                  <li key={i} className="t-xs text-[var(--text-secondary)]">
                    {claim.method.length > 1 && (
                      <span className="mr-1.5 font-mono text-[var(--text-faint)]">{i + 1}</span>
                    )}
                    {step}
                  </li>
                ))}
              </ol>
            </>
          ) : (
            <p className="t-xs text-[var(--caution)]">
              The paper does not state a method for this figure. That is why it cannot be
              reproduced — not because the run could not compute it.
            </p>
          )}

          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {/* Where in the paper. So a reader can check we read the claim
                correctly, which is a separate question from whether it
                reproduced — and the one a sceptical reader asks first. */}
            {claim.source && <span className="tag">{claim.source}</span>}
            <span className="tag">
              tolerance ±{figure(claim.tolerance, claim.tolerance)}
              {claim.unit && claim.unit !== '%' ? ` ${claim.unit}` : claim.unit}
            </span>
            {claim.registeredAtStep !== null && (
              <span className="tag">registered at step {claim.registeredAtStep}</span>
            )}
            {claim.parts.length > 0 && (
              <span className="tag">{claim.parts.length} parts must sum to this</span>
            )}
          </div>

          {/* THE HARNESS'S OWN SENTENCE WINS. `detail` is about THIS claim —
              "produced 324 against the claimed 330, off by 6, where 0 was
              registered as acceptable" — and the blurb is the generic gloss on
              the verdict. Rendering both put two near-identical lines under
              every expanded row, and the specific one is always the better
              read. The blurb is the fallback for a verdict that arrived with no
              detail, which is where a reader would otherwise get a bare word. */}
          {attempt?.detail ? (
            <p className="t-xs mt-2 text-[var(--text-muted)]">{attempt.detail}</p>
          ) : (
            v?.blurb && <p className="t-xs mt-2 text-[var(--text-muted)]">{v.blurb}</p>
          )}

          {/* An improvement is a statement about a PAIR, so it lives on the row
              that asserts it and quotes the harness verbatim. The engine
              distinguishes a gap that VANISHES from one that REVERSES; folding
              them together here would overstate the more serious of the two. */}
          {improvement && (
            <p
              className={`t-xs mt-2 ${
                improvement.startsWith('the improvement holds')
                  ? 'text-[var(--text-muted)]'
                  : 'text-[var(--over)]'
              }`}
            >
              {improvement}
            </p>
          )}
        </div>
      )}
    </li>
  );
};

export const ReproductionPanel: React.FC<{ tabs?: React.ReactNode }> = ({ tabs }) => {
  const { activeProject } = useLabryn();
  const [protocol, setProtocol] = useState<ReproductionProtocol | null>(null);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState<Record<string, boolean>>({});

  const load = useCallback(async () => {
    if (!activeProject?.id) {
      setProtocol(null);
      return;
    }
    setLoading(true);
    setProtocol(await fetchReproductionAPI(activeProject.id));
    setLoading(false);
  }, [activeProject?.id]);

  useEffect(() => {
    void load();
  }, [load]);

  const claims = protocol?.claims ?? [];
  const attempts = protocol?.attempts ?? {};

  /** The ledger line. Every verdict present is counted and named; a verdict
   *  with a zero is left out rather than printed, because this is a summary of
   *  what happened and not a schema of what could have. */
  const tally = useMemo(() => {
    const counts = new Map<string, number>();
    for (const claim of claims) {
      const verdict = attempts[claim.id]?.verdict ?? 'not adjudicated';
      counts.set(verdict, (counts.get(verdict) ?? 0) + 1);
    }
    return [...counts.entries()].map(([verdict, n]) => ({
      verdict,
      n,
      ...verdictOf(verdict),
    }));
  }, [claims, attempts]);

  const checks = protocol?.consistency ?? [];

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* THE PAPER NAMES THE PANEL. The word "Reproduction" was here and in the
          page heading directly above it, which spends the most prominent line
          in the panel saying what the reader just read. The document is the
          thing they cannot get anywhere else on this screen — and when there
          isn't one, saying so is more use than a label. */}
      <div className="pane-header flex shrink-0 items-center gap-2">
        {protocol && !protocol.error && protocol.documents.length > 0 ? (
          <span className="t-sm flex min-w-0 items-center gap-1.5 text-[var(--text-secondary)]">
            <FileText
              className="h-3.5 w-3.5 shrink-0 text-[var(--text-faint)]"
              strokeWidth={1.5}
              aria-hidden
            />
            <span className="truncate font-medium">{protocol.documents.join(' · ')}</span>
          </span>
        ) : (
          <span className="t-sm font-medium text-[var(--text-secondary)]">Claims</span>
        )}
        {loading && <Loader2 className="h-3 w-3 animate-spin text-[var(--text-faint)]" />}
        <button
          onClick={() => void load()}
          className="chip-quiet ml-auto shrink-0"
          title="Re-read the reproduction protocol"
        >
          <RefreshCw className="h-3 w-3" strokeWidth={1.5} />
        </button>
        {tabs}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {protocol?.error ? (
          <div className="empty-state">
            <span className="empty-state-glyph">
              <AlertTriangle className="h-5 w-5" strokeWidth={1.5} />
            </span>
            <span className="empty-state-title">Could not read the protocol</span>
            <p className="empty-state-body">{protocol.error}</p>
          </div>
        ) : !loading && claims.length === 0 ? (
          <div className="empty-state">
            <span className="empty-state-glyph">
              <ScrollText className="h-5 w-5" strokeWidth={1.5} />
            </span>
            <span className="empty-state-title">No claims registered yet</span>
            <p className="empty-state-body">
              Add a paper to this workspace and ask Labrynn to reproduce it. It states each
              figure the paper claims — with the paper&rsquo;s own method and the tolerance
              its precision allows — before running anything, and the harness decides every
              verdict afterwards.
            </p>
          </div>
        ) : (
          <>
            {tally.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 px-3 pb-2 pt-2.5">
                {tally.map((t) => (
                  <span key={t.verdict} className={`tag ${t.tag}`} title={t.blurb}>
                    <span className="tabular">{t.n}</span> {t.label}
                  </span>
                ))}
              </div>
            )}
            <p className="t-2xs px-3 pb-2 text-[var(--text-faint)]">
              The harness checks each recorded figure against a pre-registered tolerance.
              A match does not establish that the paper&rsquo;s method or split was reproduced.
            </p>

            {/* THE COLUMN HEADER, on the same grid class as the rows — which is
                what keeps the labels over the figures they name. Without it
                "330  324  −6" is three numbers and the reader has to guess
                which way round the comparison runs. */}
            <div
              className="repro-row repro-row--head t-2xs border-b border-[var(--line-faint)] px-3 pb-1.5 font-mono text-[var(--text-faint)]"
              aria-hidden
            >
              <span>claim</span>
              <span className="justify-self-end">paper</span>
              <span className="justify-self-end">here</span>
              <span className="justify-self-end">gap</span>
              <span className="justify-self-start">verdict</span>
            </div>

            <ul>
              {claims.map((claim) => (
                <Row
                  key={claim.id}
                  claim={claim}
                  attempt={attempts[claim.id]}
                  improvement={protocol?.improvements?.[claim.id]}
                  open={!!open[claim.id]}
                  onToggle={() =>
                    setOpen((prior) => ({ ...prior, [claim.id]: !prior[claim.id] }))
                  }
                />
              ))}
            </ul>

            {checks.length > 0 && (
              <>
                <p className="t-2xs px-3 pb-1 pt-3 text-[var(--text-faint)]">
                  Consistency — tests derived from the claims themselves, not authored by
                  the model.
                </p>
                <ul className="pb-2">
                  {checks.map((check) => (
                    <li
                      key={check.id}
                      className="flex items-start gap-2 border-b border-[var(--line-faint)] px-3 py-2 last:border-b-0"
                    >
                      {/* THREE-VALUED. `null` is "could not be checked", which
                          is not a pass, and rendering it as one would be the
                          exact failure the engine's own comment names. */}
                      <span
                        className={`tag shrink-0 ${
                          check.holds === true
                            ? 'tag-measured'
                            : check.holds === false
                              ? 'tag-over'
                              : 'tag-withheld'
                        }`}
                      >
                        {check.holds === true
                          ? 'holds'
                          : check.holds === false
                            ? 'fails'
                            : 'unchecked'}
                      </span>
                      <span className="min-w-0">
                        <p className="t-xs text-[var(--text-secondary)]">{check.question}</p>
                        {check.detail && (
                          <p className="t-2xs mt-0.5 text-[var(--text-faint)]">{check.detail}</p>
                        )}
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
};

export default ReproductionPanel;
