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

/**
 * THE THREE AXES, AND WHY THERE IS NO LADDER.
 *
 * Labrynn holds FIVE overlapping trust vocabularies, built by different seats:
 *
 *   `runs.status`        complete | partial | failed
 *   `stopped_reason`     25 doors (`finished`, `max_steps`, `ungrounded`,
 *                        `uncertified`, `unanswerable`, `budget_partial`, ...)
 *   `GateResult`         safe · certifiable · vacuous · claims_checked ·
 *                        blocking_count · confidence
 *   conclusion part kind measured | unverified | not_attempted
 *   `ClaimVerdict`       grounded | ungrounded | withdrawn | unresolved
 *
 * They are NOT one ordered ladder, and the MEASURED REFUTATION of the ladder is
 * in `ledgers/BUILD_LADDER.md` -- a deterministic pair, reproduced on two
 * unrelated registers, in which a HIGHER rung on one axis sits beside a LOWER
 * rung on another on the same run:
 *
 *   a run that stopped at `finished` having traced NO figure
 *     -> runs.status `complete`  (highest)   gate.certifiable `false` (lowest)
 *   a run cut off at `max_steps_partial` whose answer traced every figure
 *     -> runs.status `partial`   (lower)     gate.certifiable `true`  (highest)
 *
 * A total order over the five would have to rank those two against each other,
 * and no ranking is sound, because they answer DIFFERENT QUESTIONS:
 *
 *   AXIS 1  DELIVERY     did the run reach an answer under its own power?
 *                        `runs.status`, `stopped_reason`, `run_health.assess`'s
 *                        `run_health`, and the `not_attempted` conclusion kind.
 *   AXIS 2  TRACEABILITY is every figure in the answer one this workspace
 *                        measured? `certifiable`, `ClaimVerdict`, `safe`,
 *                        `claims_checked`, and the `measured`/`unverified`
 *                        conclusion kinds. MEASURED: this axis carries ZERO
 *                        information about correctness pooled over ledger
 *                        states, P(correct | certified) = 0.500 on a
 *                        deterministic n=216 arm -- so ranking it ABOVE axis 1
 *                        would promote a coin flip over a fact.
 *   AXIS 3  RELEVANCE    does the answer address the question that was asked?
 *                        `objective.check` ALONE, and it reaches only
 *                        `/api/runs/inspect`. Nothing on this surface carries
 *                        it, which is why `trustLine` never claims it and why
 *                        every title it writes says so in words.
 *
 * WHAT REPLACES THE LADDER IS A PRECEDENCE OF DISCLOSURE, not of trust: when
 * one line of screen is available, which axis speaks? Axis 1 first, because a
 * verdict cannot certify an answer that was never composed; then axis 2, which
 * is the only axis this surface is given. Axis 3's silence is stated rather
 * than implied by an empty row.
 */
export type TrustAxis = 'delivery' | 'traceability';

export interface TrustLine {
  /** Which question this line answers. The whole point of the type. */
  axis: TrustAxis;
  /** `check` only where every figure traced; `alert` everywhere else. */
  icon: 'check' | 'alert';
  /** `caution` only where a claim was examined and did NOT hold. An absence of
   *  evidence is not a warning about the answer, and colouring it like one is
   *  how a reader learns to ignore the colour. */
  tone: 'muted' | 'caution';
  words: string;
  title: string;
}

/** What axis 2 cannot establish, said wherever a line claims axis 2. */
const SCOPE =
  'This check asks only whether the figures in the answer trace to something ' +
  'this workspace measured. It does not test whether the answer addresses ' +
  'your question, or whether the right rows were measured.';

/**
 * The ONE line a turn gets, and which axis it speaks on.
 *
 * `conclusion` is the part kind the server computed from what the RUN recorded
 * (`converse.conclusion`); the model is never asked to rate itself. That field
 * COLLAPSES axis 1 and axis 2 into one three-valued enum -- `not_attempted` is
 * delivery, `measured`/`unverified` are traceability -- so this reader
 * un-collapses it, which is the only place the two are separated for a human.
 *
 * FOUR RENDER BRANCHES BECAME ONE FUNCTION, and that closed two defects
 * measured at `d767ce9` (BUILD_LADDER):
 *
 *   1. "not verified" was the wording for TWO different facts -- a gate that
 *      examined claims of which some did not hold, and no gate at all. That is
 *      axis-2-NEGATIVE and axis-2-ABSENT wearing one phrase, which is the same
 *      collapse that made the tick meaningless, one row up.
 *   2. The state the server computes for the DOMINANT population -- a gate that
 *      ran and raised zero checkable claims; 94.8% of runs resolve no evidence
 *      ref at all -- rendered NO LINE, because the only branch that would have
 *      carried it was gated on `!gate` and a gate was present. The panel's own
 *      comment says an empty row is indistinguishable from a verified one.
 *
 * Returns null only where there is no fact to state. Inventing a line there
 * would be the badge-on-every-unjudged-step defect this file already carries a
 * comment about.
 */
export function trustLine(
  gate: GateResult | null | undefined,
  conclusion?: string | null
): TrustLine | null {
  // AXIS 1 FIRST. Nothing was composed, so there is no answer for axis 2 to
  // have an opinion about, and a `certifiable` verdict beside this would be
  // certifying a silence.
  if (conclusion === 'not_attempted') {
    return {
      axis: 'delivery',
      icon: 'alert',
      tone: 'muted',
      words: 'not attempted',
      title:
        'This turn produced no answer, so nothing was checked. The reply ' +
        'above says what stopped it.',
    };
  }
  if (gate && gate.certifiable) {
    return {
      axis: 'traceability',
      icon: 'check',
      tone: 'muted',
      words: `figures traced — ${gateWording(gate)}`,
      title:
        'Every figure in this answer was traced to something this workspace ' +
        `measured. ${SCOPE}` +
        (gate.summary ? `\n\n${gate.summary}` : ''),
    };
  }
  if (gate && (gate.claims_checked ?? 0) > 0) {
    // Claims were raised and EXAMINED, and the examination is what did not come
    // back clean. The only state on this surface that earns a caution tone.
    return {
      axis: 'traceability',
      icon: 'alert',
      tone: 'caution',
      words: `figures not traced — ${gateWording(gate)}`,
      title: gate.summary ? `${gate.summary}\n\n${SCOPE}` : SCOPE,
    };
  }
  if (gate) {
    // A gate RAN and found nothing a measurement could settle either way: the
    // dominant population, and the state that rendered nothing at all. Distinct
    // words from the branch above on purpose -- there the check ran and came
    // back against the answer, here it ran and had nothing to bite on.
    return {
      axis: 'traceability',
      icon: 'alert',
      tone: 'muted',
      words: 'nothing here could be checked',
      title:
        'This answer was compared against what this workspace has measured ' +
        'and contains no figure a measurement could settle either way. That ' +
        'is not the same as checking it and finding it sound.',
    };
  }
  if (conclusion === 'unverified') {
    // No gate at all -- nothing has ever been measured here, so there was
    // nothing to check against. Distinct again, and the distinction is
    // actionable: this is the one state the reader can fix by attaching data.
    return {
      axis: 'traceability',
      icon: 'alert',
      tone: 'muted',
      words: 'not checked — nothing measured here yet',
      title:
        'Nothing has been measured in this workspace yet, so there was ' +
        'nothing to check this answer against. Treat it as unverified rather ' +
        'than as a finding.',
    };
  }
  // `measured` with no gate, or no conclusion recorded at all -- every row
  // persisted before the conclusion part existed. Neither is a fact.
  return null;
}
