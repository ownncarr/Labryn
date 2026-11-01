/**
 * Run with:  node lib/sse.check.ts     (Node >= 22 strips the types itself)
 *
 * The bug this guards: `onerror` closed the stream and called nothing, so one
 * dropped connection locked the workspace at "analyzing" forever. The three
 * things that must stay true are that a drop RETRIES, that exhausting the
 * retries reports `onLost` (which is what unlocks the composer), and that a run
 * finishing normally does NOT look like a drop and reconnect.
 *
 * Takes about ten seconds: the backoff is real time, deliberately.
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

const opened: FakeEventSource[] = [];

class FakeEventSource {
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  url: string;
  constructor(url: string) {
    this.url = url;
    opened.push(this);
  }
  close() {
    this.closed = true;
  }
  emit(event: string, data: Record<string, unknown> = {}) {
    this.onmessage?.({ data: JSON.stringify({ event, data }) });
  }
}
(globalThis as unknown as { EventSource: unknown }).EventSource = FakeEventSource;

const { connectWorkflowSSE } = await import('./api.ts');
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

// --- 1. a drop retries, and exhausting the retries reports it -------------
{
  const seen: string[] = [];
  const dispose = connectWorkflowSSE('p1', {
    onLive: () => seen.push('live'),
    onReconnecting: (a, m) => seen.push(`retry ${a}/${m}`),
    onLost: () => seen.push('lost'),
  });
  opened[0].onopen!();
  assert.deepEqual(seen, ['live']);

  // Fail every attempt. 600 + 1200 + 2400 + 4800 ms of backoff.
  for (let i = 0; i < 5; i += 1) {
    opened[opened.length - 1].onerror!();
    await wait(i < 4 ? 600 * 2 ** i + 250 : 50);
  }
  assert.deepEqual(seen, ['live', 'retry 1/4', 'retry 2/4', 'retry 3/4', 'retry 4/4', 'lost']);
  assert.equal(opened.length, 5, 'should have opened one socket per attempt');
  dispose();
}

// --- 2. a finished run is not a dropped connection ------------------------
{
  const before = opened.length;
  const seen: string[] = [];
  connectWorkflowSSE('p2', {
    onComplete: () => seen.push('complete'),
    onReconnecting: () => seen.push('retry'),
    onLost: () => seen.push('lost'),
  });
  opened[before].emit('workflow_completed');
  // The server closes the socket right after; that must stay silent.
  opened[before].onerror!();
  await wait(1200);
  assert.deepEqual(seen, ['complete'], 'a completed run must not reconnect');
  assert.equal(opened.length, before + 1);
}

// --- 3. steps are redacted on the way in, backlog replay included ---------
{
  const before = opened.length;
  const got: Record<string, unknown>[] = [];
  connectWorkflowSSE('p3', { onStep: (s) => got.push(s) });
  opened[before].emit('step_created', {
    step: { id: 's', title: 't', description: 'd', codeSnippet: 'import pandas as pd' },
  });
  assert.equal(got.length, 1);
  assert.ok(!('codeSnippet' in got[0]), 'code reached a component');
}

// --- 4. EVERY event is redacted, including ones with no handler today ------
//
// The bug this guards is the whole point of the cycle: `cleanDeep` was on the
// fetch boundary and this handler cleaned exactly ONE of its events, so a live
// run put `<<<LABRYNN_RESULT>>>` and a traceback into the Brief while a reload
// of the same workspace was clean. A test that exercised `step_created` — the
// one event that WAS cleaned — is how it survived.
//
// So this is parametrised over every event name the backend emits, and the
// payload is filthy in every position a payload can have a string: a top-level
// value, a nested object, an array element, and a deep `raw_snippet`.

/** The strings that must never reach a callback, whatever carries them. */
const DIRTY = [
  'Exit Code: SUCCESS',
  '<<<LABRYNN_RESULT>>>{"feature": "support_tickets", "r": -0.3378}',
  'Traceback (most recent call last):',
  '  File "C:' + String.fromCharCode(92) + 'Users' + String.fromCharCode(92) + 'Admin' +
    String.fromCharCode(92) + 'AppData' + String.fromCharCode(92) + 'Local' +
    String.fromCharCode(92) + 'Temp' + String.fromCharCode(92) + 'tmp9k2x.py", line 12, in <module>',
  '    df = pd.read_csv(path)',
  'FileNotFoundError: [Errno 2] No such file',
].join('\n');

const BANNED = [
  '<<<LABRYNN_RESULT>>>',
  'Traceback (most recent call last)',
  'read_csv(',
  'AppData',
  'tmp9k2x.py',
];

/** A payload shaped like the ones the harness really sends. */
const filthy = () => ({
  top: DIRTY,
  nested: { raw_snippet: DIRTY, is_verified: true },
  list: [{ evidence_traces: [{ raw_snippet: DIRTY }] }],
});

/** Every event name emitted by `app/api/workflows.py` — the five the client
 *  dispatches today AND the ones it does not. A future handler for any of
 *  these inherits the cleaning because cleaning happens BEFORE dispatch. */
const EVENTS = [
  'step_created',
  'finding_added',
  'action_options_ready',
  'synthesis_ready',
  'research_state_updated',
  'error_budget_updated',
  'context_updated',
  'gate_results_updated',
  'plan_ready',
  'plan_divergence',
  'tasks_updated',
  'chat_progress',
  // Training progress. Added because the backend guard
  // `test_stream_contract.py::test_the_browser_check_exercises_every_declared_event`
  // requires this array to cover every declared event — the array's own comment
  // claims to be "every event name emitted by app/api/workflows.py" and was
  // tied to nothing, so it had already drifted once.
  'training_progress',
  // The context panel: where the model's window went on the last call.
  'context_usage_updated',
  // Which finishing turn the run is in. Added the day its PRODUCER landed:
  // `api.ts` began dispatching it with the mark's state machine, and this
  // guard caught that the sweep had not been told -- which is the guard
  // working. A phase name is harness vocabulary by construction, so the
  // redaction sweep is exactly where it belongs.
  'run_phase',
  'connected',
  'error',
  'an_event_nobody_has_added_yet',
  // Last: it sets `done` and closes the socket, so nothing fires after it.
  'workflow_completed',
];

{
  const before = opened.length;
  const seen: unknown[] = [];
  const record = (...v: unknown[]) => seen.push(...v);
  connectWorkflowSSE('p4', {
    onStep: record,
    onFinding: record,
    onActionOptions: record,
    onSynthesis: record,
    onResearchState: record,
    onTrainingProgress: record,
    onError: record,
  });
  const sock = opened[before];
  for (const name of EVENTS) {
    // Every shape the dispatcher reads, all filthy at once, so no event can
    // pass by being read out of a key this table forgot.
    const dirty = filthy();
    sock.emit(name, {
      step: { id: 's', title: DIRTY, description: DIRTY, stdout: DIRTY },
      finding: dirty,
      synthesis: dirty,
      researchProgramState: dirty,
      actionOptions: [dirty],
      models: [dirty],
      trainingProgress: { phase: 'candidate_started', candidate: DIRTY, note: DIRTY },
      message: DIRTY,
      ...dirty,
    });
  }
  const delivered = JSON.stringify(seen);
  for (const bad of BANNED) {
    assert.ok(!delivered.includes(bad), `\`${bad}\` reached a callback`);
  }
  assert.ok(seen.length >= 6, 'the parametrised sweep dispatched nothing at all');
}

{
  const before = opened.length;
  const seen: unknown[] = [];
  const dispose = connectWorkflowSSE('training-progress', {
    onTrainingProgress: (progress) => seen.push(progress),
  });
  const sock = opened[before];
  sock.emit('training_progress', { trainingProgress: { candidate: 'Baseline' } });
  assert.equal(seen.length, 0, 'a progress frame without a phase was accepted');
  sock.emit('training_progress', {
    trainingProgress: {
      phase: 'candidate_started', candidate: 'Baseline', candidateIndex: 1,
      candidateCount: 4, folds: 5,
    },
  });
  assert.deepEqual(seen, [{
    phase: 'candidate_started', candidate: 'Baseline', candidateIndex: 1,
    candidateCount: 4, folds: 5, iteration: undefined,
    iterationTotal: undefined, status: undefined,
  }]);
  dispose();
}

// --- 5. the table above must not fall behind the dispatcher ---------------
//
// "A new event is covered by default" is only true while cleaning stays ahead
// of dispatch. This reads the source and fails if an event is dispatched that
// the sweep above never fires, so the next event cannot be added untested.
{
  const src = await import('node:fs').then((fs) =>
    fs.readFileSync(path.join(frontend, 'lib/api.ts'), 'utf8')
  );
  const handler = src.slice(src.indexOf('source.onmessage'), src.indexOf('source.onerror'));
  const dispatched = [...handler.matchAll(/eventType === '([a-z_]+)'/g)].map((m) => m[1]);
  assert.ok(dispatched.length >= 5, 'could not read the dispatch table out of api.ts');
  for (const e of dispatched) {
    assert.ok(EVENTS.includes(e), `api.ts dispatches '${e}' and the redaction sweep never fires it`);
  }
  // And the clean must happen before anything is read out of the frame.
  const cleanAt = handler.indexOf('cleanDeep(JSON.parse(');
  assert.ok(cleanAt !== -1, 'the SSE frame is no longer cleaned at the parse boundary');
  assert.ok(cleanAt < handler.indexOf('eventType ==='), 'the frame is dispatched before it is cleaned');
}

// --- 6. a FLAPPING connection must reach `lost`, not retry forever ---------
//
// The bug: `onopen` did `attempt = 0` unconditionally, so a connection that
// opened and then dropped — proxy idle timeout, uvicorn reload, laptop wake —
// re-armed the ladder every single time. `attempt >= SSE_MAX_ATTEMPTS` was
// therefore UNREACHABLE: `streamStatus` never became 'lost', the composer
// stayed locked forever, and every reconnect replayed the whole backlog and
// re-fired `synthesis_ready` again. Test 1 missed it because it calls `onopen`
// exactly once, before the failure loop — so this one opens EVERY socket.
{
  const before = opened.length;
  const seen: string[] = [];
  const dispose = connectWorkflowSSE('p5', {
    onLive: () => seen.push('live'),
    onReconnecting: (a, m) => seen.push(`retry ${a}/${m}`),
    onLost: () => seen.push('lost'),
  });
  for (let i = 0; i < 5; i += 1) {
    const sock = opened[opened.length - 1];
    sock.onopen!(); // it CONNECTS every time, and dies immediately after
    sock.onerror!();
    await wait(i < 4 ? 600 * 2 ** i + 250 : 50);
  }
  assert.ok(seen.includes('lost'), 'a flapping connection never reported lost');
  assert.deepEqual(
    seen.filter((s) => s.startsWith('retry')),
    ['retry 1/4', 'retry 2/4', 'retry 3/4', 'retry 4/4'],
    'the backoff ladder was re-armed by a reconnect'
  );
  assert.ok(opened.length - before <= 5, 'kept opening sockets after giving up');
  dispose();
}

// --- 7. a malformed frame delivers NOTHING --------------------------------
//
// `data.step === undefined` does not throw, so the catch never saw it:
// `cleanStep({})` returned `{title:'',description:''}` with `id: undefined`,
// and the store's `steps.filter(x => x.id !== step.id)` then DELETED every
// existing step carrying an undefined id and appended a phantom blank row that
// renders as live work. One bad frame destroyed real rows and invented a fake
// one.
{
  const before = opened.length;
  const got: Record<string, unknown>[] = [];
  const findings: unknown[] = [];
  const synths: unknown[] = [];
  connectWorkflowSSE('p6', {
    onStep: (s) => got.push(s),
    onFinding: (f) => findings.push(f),
    onSynthesis: (x) => synths.push(x),
  });
  const sock = opened[before];
  sock.emit('step_created', {}); // no step at all
  sock.emit('step_created', { step: { title: 'no id here' } });
  sock.emit('finding_added', { finding: { summary: 'no id' } });
  sock.emit('synthesis_ready', { synthesis: null });
  assert.deepEqual(got, [], 'a step with no id reached the store');
  assert.deepEqual(findings, [], 'a finding with no id reached the store');
  assert.deepEqual(synths, [], 'a null synthesis reached the store');
  // ...and a well-formed frame after it still lands.
  sock.emit('step_created', { step: { id: 's9', title: 't', description: 'd' } });
  assert.equal(got.length, 1);
  assert.equal(got[0].id, 's9');
}

// --- 5. the completion payload is READ, not discarded ---------------------
{
  // The handler used to close the socket and call `onComplete()` with nothing,
  // so a run that ended `failed` was indistinguishable from one that answered:
  // the workspace went `ready` and said nothing either way.
  const before = opened.length;
  let outcome: Record<string, unknown> | null = null;
  connectWorkflowSSE('p5', { onComplete: (o) => { outcome = o as Record<string, unknown>; } });
  opened[before].emit('workflow_completed', {
    runStatus: 'failed',
    stoppedReason: 'ungrounded',
    stoppedExplanation: 'the run measured nothing it could stand behind',
    finalStepsCount: 12,
    findingsCount: 0,
  });
  assert.ok(outcome, 'the completion payload never reached the caller');
  assert.equal(outcome!.runStatus, 'failed');
  assert.equal(outcome!.stoppedReason, 'ungrounded');
  assert.equal(outcome!.stepCount, 12);
  assert.match(String(outcome!.stoppedExplanation), /stand behind/);
}

// --- 6. a completion with nothing to say does not invent anything ---------
{
  // NON-VACUITY for 5: absent fields must arrive as null, not as the string
  // "undefined" — which is what reaches a user when a payload is interpolated
  // without checking.
  const before = opened.length;
  let outcome: Record<string, unknown> | null = null;
  connectWorkflowSSE('p6', { onComplete: (o) => { outcome = o as Record<string, unknown>; } });
  opened[before].emit('workflow_completed');
  assert.ok(outcome, 'a bare completion must still call back');
  assert.equal(outcome!.runStatus, null);
  assert.equal(outcome!.stoppedExplanation, null);
  assert.equal(outcome!.stepCount, null);
}

// --- 7. the context panel is fed, and a bad frame cannot blank it ---------
{
  // The backend has emitted `context_usage_updated` on every step since the
  // panel was written; the client's handler chain never mentioned the event, so
  // every frame was dropped silently.
  const before = opened.length;
  const seen: unknown[] = [];
  connectWorkflowSSE('p7', { onContextUsage: (u) => seen.push(u) });
  const sock = opened[before];
  sock.emit('context_usage_updated', { contextUsage: { window: 1000, usedTokens: 400 } });
  assert.equal(seen.length, 1, 'a context reading never reached the panel');
  // A frame carrying no object must not replace a real reading with nothing.
  sock.emit('context_usage_updated', {});
  sock.emit('context_usage_updated', { contextUsage: null });
  assert.equal(seen.length, 1, 'an empty frame blanked the panel');
}

console.log('sse: ok');
process.exit(0);
