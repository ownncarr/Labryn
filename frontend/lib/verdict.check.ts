/**
 * Run with:  node lib/verdict.check.ts     (Node >= 22 strips the types itself)
 *
 * Two things must not regress:
 *   1. Every title prefix the backend emits reads the same way in every
 *      component — a `[NOT CERTIFIED]` finding must never render "supported".
 *   2. The gate's wording matches what the gate measured: `claims_checked` is
 *      claims EXAMINED and was printed under the word "verified".
 */
import assert from 'node:assert/strict';
import { gateWording, isNotSupported, isUnverified } from './verdict.ts';

// Every prefix `investigation.py` and `fact_checker_engine.py` can produce,
// crossed. Live titles from `proj-e65a318f` are marked LIVE.
const cases: [string, boolean, boolean][] = [
  // title, isNotSupported, isUnverified
  ["Supported: 'churned' differs by 'plan_tier' (F = 374.079)", false, false], // LIVE
  ["Supported: 'support_tickets' vs 'churned' (r = -0.338)", false, false], // LIVE
  ["Not supported: 'seats' vs 'churned' (r = 0.047)", true, false], // LIVE
  ["Unverified: Not supported: 'customer_id' vs 'churned' (r = -0.017)", true, true], // LIVE
  ['Unverified Run: Not supported: x vs y', true, true],
  ['Unverified: Supported: x vs y', false, true],
  ['Unverified Run: Supported: x vs y', false, true],
  ['Inconclusive: the sample was too small', true, false],
  ['Unverified: Inconclusive: the sample was too small', true, true],
  // The BODY must not decide the verdict. This is the exact difference between
  // the two regexes that disagreed: unanchored, this one read "not supported".
  ["Supported: 'x' vs 'y' — the null was not supported by the data", false, false],
  ["Supported: 'not_supported_flag' vs 'churned' (r = 0.5)", false, false],
  ['', false, false],
  [undefined as unknown as string, false, false],
];

for (const [title, neg, unv] of cases) {
  assert.equal(isNotSupported(title), neg, `isNotSupported(${JSON.stringify(title)})`);
  assert.equal(isUnverified(title), unv, `isUnverified(${JSON.stringify(title)})`);
}

// The single case that produced the report: the anchored test said "supported".
assert.ok(
  isNotSupported("Unverified: Not supported: 'customer_id' vs 'churned' (r = -0.017)"),
  'the [NOT CERTIFIED] finding still reads as supported'
);

const gate = (over: Record<string, unknown>) =>
  ({
    safe: true,
    certifiable: true,
    vacuous: false,
    confidence: 0.5,
    summary: '',
    claims_checked: 0,
    blocking_count: 0,
    verdicts: [],
    ...over,
  }) as Parameters<typeof gateWording>[0];

const v = (verdict: string) => ({
  kind: 'x',
  text: 'x',
  span: [0, 1],
  verdict,
  reason: '',
  supporting_ref: null,
  blocks: false,
});

// LIVE row `msg-23a9cb02e518`: 8 examined, 4 grounded, 4 unverifiable. It
// rendered "8 claims verified · confidence 0.50".
const live = gate({
  claims_checked: 8,
  confidence: 0.5,
  verdicts: [...Array(4).fill(v('grounded')), ...Array(4).fill(v('unverifiable'))],
});
assert.equal(gateWording(live), '4 of 8 claims grounded · evidence confidence 0.50');
assert.ok(!/verified/.test(gateWording(live)), 'still says "verified"');

// LIVE row `msg-62df91db6a3d`: 3 examined, 1 grounded, 2 unverifiable.
assert.equal(
  gateWording(gate({ claims_checked: 3, confidence: 0.33, verdicts: [v('grounded'), v('unverifiable'), v('unverifiable')] })),
  '1 of 3 claims grounded · evidence confidence 0.33'
);

// All grounded reads plainly — the honest case must not become noisier.
assert.equal(
  gateWording(gate({ claims_checked: 7, confidence: 1, verdicts: Array(7).fill(v('grounded')) })),
  '7 claims grounded · evidence confidence 1.00'
);
assert.equal(
  gateWording(gate({ claims_checked: 1, confidence: 1, verdicts: [v('grounded')] })),
  '1 claim grounded · evidence confidence 1.00'
);

// `ungrounded` and `contradicted` are live verdict values too, and neither is
// "grounded". They must not be counted as held.
assert.equal(
  gateWording(gate({ claims_checked: 3, confidence: 0.33, verdicts: [v('grounded'), v('ungrounded'), v('contradicted')] })),
  '1 of 3 claims grounded · evidence confidence 0.33'
);

// No per-claim breakdown on the wire: say what was LOOKED AT, never what held.
const bare = gateWording(gate({ claims_checked: 4, confidence: 0.25, verdicts: [] }));
assert.equal(bare, '4 claims checked · evidence confidence 0.25');
assert.ok(!/grounded|verified/.test(bare), 'claimed a result it does not have');

// The confidence is never printed bare: the finding prints its own beside it.
for (const s of [gateWording(live), bare]) assert.ok(s.includes('evidence confidence'), s);

console.log('verdict: ok');
