'use client';

/**
 * What Labrynn has read from the world — and what it is refusing to use.
 *
 * The knowledge base was reachable only by the agent. A user could not see a
 * single claim it had read off a page, could not see that two sources
 * disagreed, and — the part that matters — could not tell "nothing was found"
 * from "everything found is being withheld as unchecked or contradicted".
 * Those send a researcher somewhere completely different.
 *
 * So this panel renders BOTH halves and always states both counts, including
 * the zeroes. Showing only the usable claims would present a shorter list than
 * the one that exists and call it the knowledge base.
 *
 * Nothing here is a measurement, and the panel says so once, in the header
 * note, rather than decorating every row: these are things sources SAY. The
 * source count is carried on every claim for the same reason the backend
 * carries it into the model's context — a claim without it reads like a fact
 * Labrynn established, and it isn't.
 */

import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, BookOpen, Loader2, RefreshCw } from 'lucide-react';

import type { KnowledgeBase, KnowledgeClaim, WithheldClaim } from '@/lib/api';
import { fetchKnowledgeAPI } from '@/lib/api';
import { useLabryn } from '@/lib/store';

/** How strongly each verdict reads, in the tag vocabulary this app already
 *  has. Unknown verdicts fall through to the plain tag and render their own
 *  name — a build that gains a sixth verdict shows it rather than a blank
 *  chip, which is why the backend sends the vocabulary it derives. */
const TAG: Record<string, string> = {
  corroborated: 'tag-measured',
  uncorroborated: 'tag',
  unchecked: 'tag-withheld',
  contradicted: 'tag-over',
  stale: 'tag-dropped',
};

/** "checked today" / "checked 4d ago" / "never checked".
 *  `null` is a real value here and means NEVER — not zero, not today. */
function checkedLabel(c: KnowledgeClaim): string {
  if (c.ageDays === null) return 'never checked';
  if (c.ageDays <= 0) return 'checked today';
  return `checked ${c.ageDays}d ago`;
}

const Tag: React.FC<{ verdict: string }> = ({ verdict }) => (
  <span className={`tag ${TAG[verdict] ?? ''}`}>{verdict}</span>
);

const Claim: React.FC<{ claim: KnowledgeClaim }> = ({ claim }) => (
  <li className="border-b border-[var(--line-faint)] px-3 py-2 last:border-b-0">
    <p className="t-sm text-[var(--text-primary)]">{claim.text}</p>
    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
      <Tag verdict={claim.verdict} />
      <span className="tag">
        {claim.independentSources} {claim.independentSources === 1 ? 'source' : 'sources'}
      </span>
      <span className="t-2xs text-[var(--text-faint)]">{checkedLabel(claim)}</span>
      {claim.sourceDomains.length > 0 && (
        <span className="t-2xs truncate font-mono text-[var(--text-faint)]">
          {claim.sourceDomains.join(' · ')}
        </span>
      )}
    </div>
  </li>
);

/** A withheld claim, with the reason and BOTH sides of it in full.
 *
 * The quotes are not summarised and the opposing one is not folded away. A
 * contradiction that renders as a one-line badge is a contradiction nobody
 * reads, and counting sources is explicitly not how these get resolved. */
const Withheld: React.FC<{ claim: WithheldClaim }> = ({ claim }) => (
  <li className="border-b border-[var(--line-faint)] px-3 py-2 last:border-b-0">
    <p className="t-sm text-[var(--text-secondary)]">{claim.text}</p>
    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
      <Tag verdict={claim.verdict} />
      <span className="t-2xs text-[var(--text-muted)]">{claim.reason}</span>
    </div>
    {claim.quotes.length > 0 && (
      <ul className="mt-2 flex flex-col gap-1.5">
        {claim.quotes.map((q, i) => (
          <li
            key={`${q.url}-${i}`}
            className="border-l-2 border-[var(--line)] pl-2"
            style={{ opacity: q.staleAt ? 0.55 : 1 }}
          >
            <div className="flex items-center gap-1.5">
              <span className={`tag ${q.stance === 'against' ? 'tag-over' : ''}`}>{q.stance}</span>
              {/* The page no longer contains this quote. Said here rather than
                  dropping the row: a retracted rebuttal that vanished would
                  leave the claim condemned with nothing on screen explaining
                  why. */}
              {q.staleAt && <span className="tag tag-dropped">quote gone</span>}
              <span className="t-2xs truncate font-mono text-[var(--text-faint)]">{q.url}</span>
            </div>
            <p className="t-2xs mt-0.5 text-[var(--text-muted)]">“{q.quote}”</p>
          </li>
        ))}
      </ul>
    )}
  </li>
);

export const KnowledgePanel: React.FC<{ tabs?: React.ReactNode }> = ({ tabs }) => {
  const { activeProject } = useLabryn();
  const [kb, setKb] = useState<KnowledgeBase | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (!activeProject?.id) {
      setKb(null);
      return;
    }
    setLoading(true);
    setKb(await fetchKnowledgeAPI(activeProject.id));
    setLoading(false);
  }, [activeProject?.id]);

  useEffect(() => {
    void load();
  }, [load]);

  const usable = kb?.claims ?? [];
  const withheld = kb?.withheld ?? [];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="pane-header flex shrink-0 items-center gap-2">
        <span className="t-sm font-medium text-[var(--text-secondary)]">Knowledge</span>
        {loading && <Loader2 className="h-3 w-3 animate-spin text-[var(--text-faint)]" />}
        {kb && !kb.error && (
          // Both counts, always, including the zeroes. "3 usable" beside
          // "0 withheld" and beside "9 withheld" are different situations.
          <span className="t-2xs font-mono text-[var(--text-faint)]">
            {usable.length} usable · {withheld.length} withheld
          </span>
        )}
        <button
          onClick={() => void load()}
          className="chip-quiet ml-auto"
          title="Re-read the knowledge base"
        >
          <RefreshCw className="h-3 w-3" strokeWidth={1.5} />
        </button>
        {tabs}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {kb?.error ? (
          <div className="empty-state">
            <span className="empty-state-glyph">
              <AlertTriangle className="h-5 w-5" strokeWidth={1.5} />
            </span>
            <span className="empty-state-title">Could not read the knowledge base</span>
            <p className="empty-state-body">{kb.error}</p>
          </div>
        ) : !loading && usable.length === 0 && withheld.length === 0 ? (
          <div className="empty-state">
            <span className="empty-state-glyph">
              <BookOpen className="h-5 w-5" strokeWidth={1.5} />
            </span>
            <span className="empty-state-title">Nothing read from the web yet</span>
            <p className="empty-state-body">
              When Labrynn reads a page or a paper, the claims it takes from it land here
              with the sites that carry them. A claim is only used as context once a second
              independent source has been found for it.
            </p>
          </div>
        ) : (
          <>
            {usable.length > 0 && (
              <>
                <p className="t-2xs px-3 pb-1 pt-2 text-[var(--text-faint)]">
                  What sources say — not what Labrynn measured. The count is part of the
                  claim.
                </p>
                <ul>
                  {usable.map((c) => (
                    <Claim key={c.claimId} claim={c} />
                  ))}
                </ul>
              </>
            )}
            {withheld.length > 0 && (
              <>
                <p className="t-2xs px-3 pb-1 pt-3 text-[var(--caution)]">
                  Withheld from the agent&rsquo;s context, and why.
                </p>
                <ul>
                  {withheld.map((c) => (
                    <Withheld key={c.claimId} claim={c} />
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

export default KnowledgePanel;
