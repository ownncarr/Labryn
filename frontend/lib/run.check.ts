/**
 * Run with:  node lib/run.check.ts    (Node >= 22 strips the types itself)
 *
 * The defect this exists to catch: the run's deliverable rendered from fields
 * the harness never sent, or a status code reaching the screen as a word.
 * The `/state` body below is copied from the live `kilnless-yard` workspace
 * (`GET /api/workflows/kilnless-yard/state`, 2026-10-04); the `partial` block
 * is what `partial_report.build` produced for the same run, offline.
 */
import assert from 'node:assert/strict';
import module from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const frontend = path.dirname(import.meta.dirname);
module.registerHooks({
  resolve(spec: string, ctx: unknown, next: (s: string, c: unknown) => unknown) {
    if (spec.startsWith('@/')) {
      return {
        url: `${pathToFileURL(path.join(frontend, spec.slice(2))).href}.ts`,
        shortCircuit: true,
      };
    }
    return next(spec, ctx);
  },
});

const { runStateFrom, outcomeWords, sourceWords, answerSlots } = await import('./run.ts');

// ------------------------------------------------------- a run that predates
// the `partial` key: every historical row in the store looks like this.
const legacy = runStateFrom({
  steps: [
    { index: 0, thought: 'Search for any stored profile results', tool: 'search_files', observation: 'match_count: 0', ok: true, durationSec: 0.028, errorClass: null, args: { regex: 'profile_dataset', path: '' } },
    { index: 1, thought: 'Need basic descriptive statistics', tool: 'profile_dataset', observation: 'rowCount: 48', ok: true, durationSec: 0.024, errorClass: null, args: {} },
    { index: 3, thought: 'Compute aggregate statistics', tool: 'transform_data', observation: 'rowsOut: 1', ok: false, durationSec: 0.04, errorClass: 'ValueError', args: {} },
  ],
  answer: 'PARTIAL RESULT — 4 measuring step(s) and no conclusion: the run stopped at max_steps first.',
  stoppedReason: 'max_steps_partial',
  stoppedExplanation: 'The run stopped before the agent wrote its conclusion. Re-run with a higher max_steps.',
  runStatus: 'partial',
  gate: { safe: false, certifiable: false, vacuous: false, confidence: 0, summary: '11 unsupported claim(s)', claims_checked: 82, blocking_count: 11, verdicts: [] },
  gateRefusals: 1,
  pipelineNote: null,
  objective: 'Summarise readings.csv in two sentences.',
});
assert.equal(legacy.partial, null, 'no partial key must read as no report, not an empty one');
assert.equal(legacy.runStatus, 'partial');
assert.equal(legacy.steps.length, 3);
assert.equal(legacy.steps[2].ok, false);
assert.equal(legacy.gateRefusals, 1);

// A missing numeric field is null, never 0 — "no figure refused" and "not
// recorded" are different facts.
assert.equal(runStateFrom({}).gateRefusals, null);
assert.equal(runStateFrom({}).runStatus, null);
assert.equal(runStateFrom({}, true).noRun, true);

// ------------------------------------------------------- the words
assert.equal(outcomeWords('complete').label, 'answered');
assert.equal(outcomeWords('partial').tone, 'projected');
assert.equal(outcomeWords('failed').tone, 'withheld');
assert.equal(outcomeWords(null).label, 'outcome not recorded');
assert.equal(outcomeWords('complete', true).label, 'running');
for (const s of ['complete', 'partial', 'failed', 'interrupted', null, 'max_steps_partial']) {
  const w = outcomeWords(s);
  assert.doesNotMatch(w.label + w.sentence, /_|runStatus|stopped_reason/, `field name leaked for ${s}`);
}
assert.equal(sourceWords('antihallucination.ClaimVerdict via run_graph.record_result'), 'the figure check');
assert.equal(sourceWords('agent_loop._abandonment_reason via run_graph.obligations'), 'the plan ledger');
assert.equal(sourceWords('something.new'), 'the harness');

// ------------------------------------------------------- the four slots
const slots = answerSlots(legacy, 'figures not traced — 82 claims checked');
assert.equal(slots.answer, legacy.answer);
assert.match(slots.evidence, /^2 steps ran, 1 failed/);
assert.match(slots.evidence, /1 figure refused by the gate/);
assert.match(slots.caveat ?? '', /higher max_steps/, 'the caveat is the harness sentence');
assert.equal(slots.next, 'No next action was recorded.');

// A complete run with nothing filed under caveat says nothing there.
const clean = runStateFrom({ ...legacy, runStatus: 'complete', stoppedReason: 'finished', gateRefusals: 0, partial: null });
assert.equal(answerSlots(clean, null).caveat, null);

// With the report present, the slots read it.
const withReport = runStateFrom({
  ...legacy,
  partial: {
    projectId: 'kilnless-yard', runId: 'run-690494af',
    established: [],
    open: [
      { text: 'Planned step 2 (screen_leakage) was never executed.', source: 'agent_loop._abandonment_reason via run_graph.obligations', refs: [] },
      { text: '1,1,10 appears in no recorded observation for this run', source: 'antihallucination.ClaimVerdict via run_graph.record_result', refs: [] },
    ],
    stop: { reason: 'max_steps_partial', explanation: 'The step ceiling was reached.', source: 'agent_loop.classify_stop' },
    nextAction: { text: 'A planned step selected screen_leakage and nothing in this run called it. Re-run and take that step.', source: 'run_graph.obligations', refs: [] },
    routesNotTaken: [], links: ['output:run-690494af'], narrative: 'PARTIAL REPORT …',
  },
});
assert.equal(withReport.partial?.open.length, 2);
const s2 = answerSlots(withReport, null);
assert.match(s2.next, /Re-run and take that step/);
assert.match(s2.caveat ?? '', /2 items left open/);

// No next action, routes enumerated: disclosed as a count, never reprinted.
const routes = runStateFrom({ ...legacy, partial: { ...withReport.partial, nextAction: null, routesNotTaken: ['a', 'b'] } });
assert.match(answerSlots(routes, null).next, /2 routes/);
// No next action, no routes: the harness's own silence, stated.
const silent = runStateFrom({ ...legacy, partial: { ...withReport.partial, nextAction: null, routesNotTaken: [] } });
assert.match(answerSlots(silent, null).next, /no next action/);

// THE HARNESS'S WRITE-UP MUST NOT LAND IN SLOT ONE. On a `partial` run the
// loop's `answer` field holds `_finish_partial`'s document-scale record --
// 38 of 134 stored runs, median 4,257 characters against the agent's 102 --
// and a card that reads that field blind renders a measurement dump where a
// sentence goes. `answerIsTheAgentS` is the one bit that tells them apart.
const harnessWrote = runStateFrom({
  answer: 'PARTIAL RESULT - WHAT WAS MEASURED ' + 'x'.repeat(4000),
  runStatus: 'partial',
  partial: {
    established: [], open: [], stopped: null, nextAction: null,
    routesNotTaken: [], links: [], narrative: 'REPORT ON THIS RUN',
    answer: '', answerIsTheAgentS: false, answerBlockedClaims: 2,
  },
});
assert.equal(answerSlots(harnessWrote, null).answer, null,
  'the harness write-up reached slot one; the card shows a record where a sentence goes');

const agentWrote = runStateFrom({
  answer: 'ignored — the report carries the agent words',
  runStatus: 'complete',
  partial: {
    established: [], open: [], stopped: null, nextAction: null,
    routesNotTaken: [], links: [], narrative: 'REPORT ON THIS RUN',
    answer: 'The highest mean is in the third group.',
    answerIsTheAgentS: true, answerBlockedClaims: 0,
  },
});
assert.equal(answerSlots(agentWrote, null).answer,
  'The highest mean is in the third group.',
  'the agent own answer was dropped, which is the opposite failure');

console.log('run.check: ok');
