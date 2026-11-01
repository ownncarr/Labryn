/**
 * Run with:  node lib/mood.check.ts    (Node >= 22 strips the types itself)
 *
 * The defect this exists to catch: the mascot showing a state the harness did
 * not report — busy while idle, done while the run stopped early, or a step
 * phase while the transport is down.
 */
import assert from 'node:assert/strict';
import module from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const frontend = path.dirname(import.meta.dirname);
module.registerHooks({
  resolve(spec: string, ctx: unknown, next: (s: string, c: unknown) => unknown) {
    if (spec.startsWith('@/')) {
      return { url: `${pathToFileURL(path.join(frontend, spec.slice(2))).href}.ts`, shortCircuit: true };
    }
    return next(spec, ctx);
  },
});
const { mood } = await import('./mood.ts');
type In = Parameters<typeof mood>[0];

const base: In = {
  running: false, stepType: null, stepTitle: null, stepCount: 0, plannedSteps: 0,
  turnInFlight: false, understood: false, streamState: 'idle', lastOutcome: null,
  pendingQuestion: false, sinceFrameSec: null, phase: null,
};

assert.equal(mood(base).emote, 'idle');
assert.equal(mood({ ...base, stepCount: 14 }).detail, '14 steps on record');

// The transport beats everything, including a run in flight.
assert.equal(mood({ ...base, running: true, stepType: 'EXECUTION', streamState: 'reconnecting' }).emote, 'trouble');
assert.equal(mood({ ...base, running: true, streamState: 'lost' }).emote, 'trouble');
// A question beats the run.
assert.equal(mood({ ...base, running: true, pendingQuestion: true }).emote, 'asking');

assert.equal(mood({ ...base, running: true }).caption, 'Starting the investigation');
assert.equal(mood({ ...base, running: true }).detail, 'Waiting for the harness to confirm the run');

// A connected run with no step yet is planning, with the clock.
const planning = mood({ ...base, running: true, streamState: 'live', sinceFrameSec: 12 });
assert.equal(planning.emote, 'thinking');
assert.match(planning.detail ?? '', /12s since the harness last spoke/);

// Step types map to distinct expressions; the tool is named on EXECUTION.
const exec = mood({ ...base, running: true, stepType: 'EXECUTION', stepTitle: 'transform_data', stepCount: 3, plannedSteps: 11, sinceFrameSec: 1 });
assert.equal(exec.emote, 'working');
assert.match(exec.detail ?? '', /ran transform_data · just now · step 4 of 11/);
assert.equal(mood({ ...base, running: true, stepType: 'PROFILE' }).emote, 'reading');
assert.equal(mood({ ...base, running: true, stepType: 'HYPOTHESIS' }).emote, 'thinking');
assert.equal(mood({ ...base, running: true, stepType: 'FINDING' }).emote, 'checking');

// A backend-named phase wins over the step type.
assert.equal(mood({ ...base, running: true, stepType: 'EXECUTION', phase: 'composing' }).emote, 'writing');
assert.equal(mood({ ...base, running: true, stepType: 'EXECUTION', phase: 'gate' }).emote, 'checking');
// An unknown phase falls back to the step, never to a blank.
assert.equal(mood({ ...base, running: true, stepType: 'EXECUTION', phase: 'something-new' }).emote, 'working');

// A chat turn: reading until the harness says what it read, then thinking.
assert.equal(mood({ ...base, turnInFlight: true }).emote, 'reading');
assert.equal(mood({ ...base, turnInFlight: true, understood: true }).emote, 'thinking');

// How the last run ended, and the two non-answers are never 'done'.
assert.equal(mood({ ...base, lastOutcome: 'complete' }).emote, 'done');
assert.equal(mood({ ...base, lastOutcome: 'partial' }).emote, 'stopped');
assert.equal(mood({ ...base, lastOutcome: 'failed' }).emote, 'stopped');
assert.equal(mood({ ...base, lastOutcome: 'partial' }).tone, 'caution');

// No field names in anything a reader sees.
for (const m of [mood(base), exec, planning, mood({ ...base, lastOutcome: 'partial' })]) {
  assert.doesNotMatch(m.caption + (m.detail ?? ''), /runStatus|stoppedReason|_partial/);
}

console.log('mood.check: ok');
