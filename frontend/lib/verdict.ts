/**
 * How a verdict is read, and how a gate is worded. ONE implementation.
 *
 * Two bugs, one cause: the same fact was decoded independently in two
 * components and they disagreed.
 *
 *   Brief.tsx      /^not supported/i          anchored
 *   ChatPanel.tsx  /not supported|inconclusive/i   unanchored
 *
 * So `Unverified: Not supported: 'customer_id' vs 'churned' (r = -0.017)` —
 * which the backend quarantined by its target-leakage screen, marked
 * `[NOT CERTIFIED]` and downgraded to confidence 0.10 — failed the anchored
 * test and rendered in the Brief with a bright checkmark reading "supported".
 *
 * The verdict lives in the title STRING because the backend puts it there;
 * that is reported as a backend defect. Until it is a field, exactly one
 * function reads that string, and it enumerates every prefix the backend
 * emits rather than the one that produced the report.
 */

import type { GateResult } from '@/types/labryn';

/** Every verdict word `investigation.py` puts at the head of a finding title. */
const NEGATIVE = /^(not[ _-]?supported|unsupported|inconclusive|refuted|rejected)\b/i;
/** Every qualifier `fact_checker_engine.py` PREFIXES onto one of those:
 *  `Unverified: …` and `Unverified Run: …`. */
const UNVERIFIED = /^unverified\b/i;

/** The qualifier and verdict segments of `[<qualifier>: ]*<verdict>: <body>`.
 *  Only the first three are read: the body is prose and may contain the words
 *  "not supported" about something else, which is precisely how the unanchored
 *  regex could differ from the anchored one. */
const head = (title?: string | null) =>
  (title ?? '').split(':').slice(0, 3).map((s) => s.trim());

/** Did the test the finding reports actually support its hypothesis? */
export function isNotSupported(title?: string | null): boolean {
  return head(title).some((s) => NEGATIVE.test(s));
}

/** Did the fact-checker refuse to certify this finding? A separate fact from
 *  the verdict — `Unverified: Supported: …` is a real title, and rendering it
 *  as a plain confirmation is the same lie in the other direction. */
export function isUnverified(title?: string | null): boolean {
  return head(title).some((s) => UNVERIFIED.test(s));
}

/**
 * What the gate MEASURED, in words that match it. ONE implementation, for
 * every gate — certifiable or not. Callers pick the icon and the colour off
 * `certifiable`; nobody else words the numbers.
 *
 * `claims_checked` is the number of claims EXAMINED. It was printed under the
 * word "verified": live row `msg-23a9cb02e518` examined 8 claims of which 4
 * came back `grounded` and 4 `unverifiable`, and rendered "8 claims verified".
 * Then the same number was printed under "could not be checked": live gate
 * `find-run-a6d0220c-agent` (GET /api/projects/proj-2fbe8166/gate-results) has
 * `claims_checked: 72, blocking_count: 6` and rendered "not verified — 72
 * claims could not be checked", when its own `verdicts[]` say 64 grounded,
 * 6 ungrounded and 2 unverifiable. Both directions are the same mistake: the
 * honest breakdown is in `verdicts[]`, so that is what is read here.
 *
 * Live `verdict` values, counted across every gate in `GET /api/projects`:
 * `grounded`, `ungrounded`, `unverifiable`, `contradicted`.
 *
 * `confidence` is the gate's own share-of-claims-grounded figure. It is
 * OPTIONAL on the wire — the /messages and /gate-results serializers omit the
 * key entirely (45 of 45 message gates, 7 of 14 finding gates, live) — and an
 * absent one is NOT 0.00. 0.00 means the gate looked and nothing reached
 * evidence; absent means the serializer never said. They are different facts,
 * so the missing case is named rather than defaulted.
 */
export function gateWording(gate: GateResult): string {
  const verdicts = gate.verdicts ?? [];
  const n = gate.claims_checked ?? verdicts.length;
  if (!n && !verdicts.length) return 'nothing here could be checked';

  const conf =
    typeof gate.confidence === 'number'
      ? ` · evidence confidence ${gate.confidence.toFixed(2)}`
      : ' · evidence confidence not reported';

  if (!verdicts.length) {
    // No per-claim breakdown on the wire: say what we know, which is how many
    // were looked at — never how many held.
    return `${n} claim${n === 1 ? '' : 's'} checked${conf}`;
  }
  const grounded = verdicts.filter((v) => v.verdict === 'grounded').length;
  if (grounded === verdicts.length) {
    return `${grounded} claim${grounded === 1 ? '' : 's'} grounded${conf}`;
  }
  // `blocks` is the gate's own field for "this one stopped the answer", and it
  // is what `blocking_count` counts. Everything left over was examined and
  // simply could not be judged.
  const blocked = verdicts.filter((v) => v.blocks).length;
  const open = verdicts.length - grounded - blocked;
  const parts = [`${grounded} of ${verdicts.length} claims grounded`];
  if (blocked) parts.push(`${blocked} unsupported`);
  if (open) parts.push(`${open} could not be checked`);
  return `${parts.join(', ')}${conf}`;
}
