/**
 * THE THREE TRUST TIERS, RENDERED APART — Wave 4 items 2, 3 and 16.
 *
 *     grounded       the value is in the cited evidence   (a HARNESS finding)
 *     slotDeclared   the MODEL says this value answers this slot
 *     slotVerified   a stronger matcher confirms it       (nothing computes one)
 *
 * IN ITS OWN FILE, AND THAT IS THE REASON. These two components are the only
 * place in the product where a model's assertion sits beside a measurement, so
 * they are the thing worth server-rendering in a test rather than grepping for.
 * `tests/relevance_render_probe.js` renders exactly these, against the payload
 * a real run produced, and asserts a declaration never comes out looking like a
 * verification. A component that lives inside a `page.tsx` cannot be imported
 * by a probe, and a source-grep proving the same thing would be a test of the
 * file's spelling.
 *
 * NOTHING HERE COMPUTES A VERDICT. Every string is the server's own, and the
 * two limits — the covering floor and the absent tier — arrive as text from the
 * API because both are derived there from the engine and the data.
 */
import React from 'react';

import type { DeclaredBinding, ObjectiveSlotCheck } from '@/lib/api';

/** The three slot statuses on the product's fixed tag vocabulary.
 *
 *  `unchecked` is the NEUTRAL tag and deliberately not a pale green: it is
 *  first-class, it means "this was not examined", and a reader must not be able
 *  to mistake it for a pass. `violated` is caution, not failure — it is a
 *  finding about coverage and `note` says what limits it. */
export const SLOT_TAG: Record<string, string> = {
  satisfied: 'tag tag-measured',
  violated: 'tag tag-withheld',
  unchecked: 'tag',
};

/** One slot per row, with the engine's own reason under it.
 *
 *  A VIOLATED SLOT IS A FINDING AND NEVER A VERDICT. The coverage half asks
 *  whether the run ever touched the field the question fixed; it has a measured
 *  false negative on short field names, and `note` — which the server derives
 *  from the engine rather than copying — says so on the screen beside the rows.
 *  A diagnostic whose limits live only in a docstring is one that gets
 *  over-trusted. */
export function SlotCheckList({
  checks,
  note,
}: {
  checks: ObjectiveSlotCheck[];
  note: string;
}) {
  return (
    <>
      <ul className="t-xs flex flex-col gap-1">
        {checks.map((c, i) => (
          <li key={`${c.slot}-${i}`} className="text-[var(--text-secondary)]">
            <span className={SLOT_TAG[c.status] ?? 'tag'}>{c.status}</span>{' '}
            <span className="text-[var(--text-primary)]">{c.slot}</span>
            <div className="text-[var(--text-tertiary)]">{c.detail}</div>
          </li>
        ))}
      </ul>
      {checks.length > 0 && note && (
        <p className="t-xs text-[var(--text-tertiary)]">{note}</p>
      )}
    </>
  );
}

/** ONE CITE, WITH ITS THREE TIERS KEPT APART.
 *
 *  - `grounded` wears `.tag-measured` — "a run produced this" — because it IS a
 *    harness finding: the cited observation was re-read and carries the value.
 *  - `slotDeclared` wears `.tag-projected` — "not measured" — because it is the
 *    MODEL's assertion about its own work. It is not evidence and must never
 *    wear the colour of evidence.
 *  - `slotVerified` is null on every row today and renders as `not verified`,
 *    with the server's derived reason on hover. Omitting it would leave a
 *    reader two badges and no third question, which is the exact reading that
 *    let a real, traceable, gate-certified figure answer a different question.
 */
export function BindingRow({ b, absent }: { b: DeclaredBinding; absent?: string }) {
  return (
    <li className="flex flex-col gap-0.5 text-[var(--text-secondary)]">
      <div>
        <span className="text-[var(--text-primary)]">{b.slot || 'no slot named'}</span>
        {b.value ? ` = ${b.value}` : ''}
        {b.ref ? ` · ${b.ref}` : ''}
      </div>
      <div className="flex flex-wrap gap-1">
        <span
          className={b.grounded ? 'tag tag-measured' : 'tag tag-withheld'}
          title={
            b.grounded
              ? 'the harness re-read the cited observation and the value is in it'
              : 'the observation this cite names does not carry this value'
          }
        >
          {b.grounded ? 'grounded' : 'not grounded'}
        </span>
        <span
          className={b.slotDeclared ? 'tag tag-projected' : 'tag'}
          title="the MODEL says this value answers this slot — an assertion, not a measurement"
        >
          {b.slotDeclared ? 'answers slot: declared' : 'answers slot: not declared'}
        </span>
        <span
          className={b.slotVerified ? 'tag tag-measured' : 'tag tag-projected'}
          title={absent || 'a stronger matcher confirmed the declaration'}
        >
          {b.slotVerified ? 'answers slot: verified' : 'answers slot: not verified'}
        </span>
      </div>
      {/* A DIAGNOSTIC WITH A KNOWN FALSE NEGATIVE, worded as one. The covering
          rule needs words of a few characters, so a short field name reads as
          absent on a run that used it at every step. */}
      {b.slotInContract === false && (
        <div className="t-xs text-[var(--text-tertiary)]">
          no contract field matched this slot name — a coverage diagnostic, not a
          judgement on the value
        </div>
      )}
      {b.notes.map((n) => (
        <div key={n} className="t-xs text-[var(--text-tertiary)]">
          {n}
        </div>
      ))}
    </li>
  );
}
