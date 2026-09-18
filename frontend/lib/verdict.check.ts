/**
 * Run with:  node lib/verdict.check.ts    (Node >= 22 strips the types itself)
 *
 * The defect this exists to catch: `gate.confidence.toFixed(2)` on a field the
 * backend does not always send. `confidence` was declared non-optional, so
 * `tsc --noEmit` passed while `GET /api/projects/{id}/messages` returned gates
 * with no `confidence` key at all and the whole conversation panel unmounted
 * mid-render. A type-only check cannot catch this; only a payload can.
 *
 * Measured against the live harness on 2026-09-10: 238 gate rows across
 * /api/projects, /messages, /gate-results, /research-state and /synthesis —
 * 140 of them with NO `confidence` key. The rows below are copied verbatim.
 */
import assert from 'node:assert/strict';
import type { GateClaimVerdict, GateResult } from '../types/labryn.ts';
import { gateWording } from './verdict.ts';

const claim = (verdict: string, blocks: boolean): GateClaimVerdict => ({
  kind: 'entity',
  text: 'churned',
  span: [0, 7],
  verdict,
  reason: 'copied from the live row',
  supporting_ref: null,
  blocks,
  unresolved: false,
});
const many = (verdict: string, blocks: boolean, n: number) =>
  Array.from({ length: n }, () => claim(verdict, blocks));

// ---------------------------------------------------------------- the crash
// `msg-6a180bbae53f`, GET /api/projects/proj-6898357c/messages. Certifiable,
// so it reaches this function — and carries no `confidence` key. Six sibling
// messages in the same transcript have the same shape.
const noConfidence: GateResult = {
  safe: true,
  certifiable: true,
  vacuous: false,
  summary: '1 unverifiable claim(s)',
  claims_checked: 3,
  blocking_count: 0,
  finding_id: 'msg-6a180bbae53f',
  verdicts: [...many('grounded', false, 2), claim('unverifiable', false)],
};
const worded = gateWording(noConfidence);
assert.doesNotMatch(worded, /undefined|NaN/);
// ABSENT IS NOT ZERO. 0.00 is a real reading — the gate looked and nothing
// reached evidence — so it must never stand in for "the serializer never said".
assert.doesNotMatch(worded, /0\.00/);
assert.match(worded, /not reported/);
assert.equal(worded, '2 of 3 claims grounded, 1 could not be checked · evidence confidence not reported');

// A measured zero still prints as a measured zero.
assert.match(gateWording({ ...noConfidence, confidence: 0 }), /evidence confidence 0\.00$/);

// ------------------------------------------------- claims EXAMINED ≠ failed
// `find-run-a6d0220c-agent`, GET /api/projects/proj-2fbe8166/gate-results:
// 72 examined, of which 64 grounded, 6 ungrounded (all blocking), 2
// unverifiable. This rendered as "not verified — 72 claims could not be
// checked". Sixty-four of the seventy-two held.
const examined: GateResult = {
  safe: false,
  certifiable: false,
  vacuous: false,
  summary: '6 unsupported claim(s); 2 unverifiable claim(s)',
  claims_checked: 72,
  blocking_count: 6,
  finding_id: 'find-run-a6d0220c-agent',
  verdicts: [
    ...many('grounded', false, 64),
    ...many('ungrounded', true, 6),
    ...many('unverifiable', false, 2),
  ],
};
assert.equal(
  gateWording(examined),
  '64 of 72 claims grounded, 6 unsupported, 2 could not be checked · evidence confidence not reported'
);

// ------------------------------------------------------------- degradations
// No per-claim breakdown on the wire: report what was LOOKED AT, never what held.
assert.equal(
  gateWording({ ...noConfidence, confidence: 0.7, verdicts: [] }),
  '3 claims checked · evidence confidence 0.70'
);
// Nothing checkable in the text. Live: gates with claims_checked 0 and no verdicts.
assert.equal(
  gateWording({ ...noConfidence, vacuous: true, claims_checked: 0, verdicts: [] }),
  'nothing here could be checked'
);
// Everything held.
assert.equal(
  gateWording({ ...noConfidence, confidence: 1, claims_checked: 1, verdicts: [claim('grounded', false)] }),
  '1 claim grounded · evidence confidence 1.00'
);

console.log('verdict.check.ts OK');
