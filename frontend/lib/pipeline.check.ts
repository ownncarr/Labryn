/**
 * Run with:  node lib/pipeline.check.ts    (Node >= 22 strips the types itself)
 *
 * The defect this exists to catch: reading a run's steps and its reason from
 * fields the backend has never sent. The payloads below are copied verbatim
 * from a live `GET /api/pipelines/{id}/runs`.
 */
import assert from 'node:assert/strict';
import type { PipelineRun } from './api.ts';
import module from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

// Same '@/'-alias hook as sse.check.ts: api.ts imports the redactor by alias.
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

// Value import must be dynamic: a static one resolves before the hook above is
// registered. The type import is erased, so it never resolves at all.
const { pipelineFailure, pipelineResults } = await import('./api.ts');

const failed = {
  runId: 'plrun-deb1db74d2',
  pipelineId: 'pl-9259c0d251',
  version: 1,
  projectId: 'proj-6898357c',
  datasetPath: 'C:\\Users\\Admin\\workspace\\proj-6898357c\\data\\churn_q2.csv',
  datasetSha256: '92b1b0b9c2d161cd',
  datasetRowCount: 3600,
  status: 'failed',
  failedAtStep: 0,
  stepsRun: 1,
  stepsTotal: 3,
  durationSec: 0.033,
  results: [
    {
      index: 0,
      capability: 'dataset_profile',
      label: 'Profile data/churn.csv to assess schema.',
      ok: false,
      error: 'dataset_profile requires dataset, which is not available',
      errorClass: 'capability_unavailable',
      remediation: 'Attach a dataset file to the run and pass its path.',
      durationSec: 0.001,
    },
  ],
} as PipelineRun;

// The whole bug in one assertion: a failed run must not read as a bare word.
const why = pipelineFailure(failed);
assert.ok(why, 'a failed run reported no reason');
assert.match(why.error, /requires dataset/);
assert.equal(why.remediation, 'Attach a dataset file to the run and pass its path.');
assert.equal(pipelineResults(failed).length, 1);

// A run that succeeded has nothing to explain.
const ok = {
  runId: 'plrun-1', pipelineId: 'pl-1', status: 'complete', stepsRun: 2, stepsTotal: 2,
  results: [
    { index: 0, capability: 'dataset_profile', ok: true },
    { index: 1, capability: 'model_train', ok: true },
  ],
} as PipelineRun;
assert.equal(pipelineFailure(ok), null);
assert.equal(pipelineResults(ok).length, 2);

// A build that sends the older `steps`/`error` shape still renders.
const legacy = {
  runId: 'plrun-2', pipelineId: 'pl-1', status: 'failed', error: 'the harness refused',
  steps: [{ index: 0, ok: false, label: 'step' }],
} as PipelineRun;
assert.equal(pipelineFailure(legacy)?.error, 'the harness refused');
assert.equal(pipelineResults(legacy).length, 1);

// A run with no results at all is not a crash and not a false success.
assert.equal(pipelineFailure({ runId: 'r', pipelineId: 'p', status: 'failed' }), null);
assert.deepEqual(pipelineResults({ runId: 'r', pipelineId: 'p', status: 'running' }), []);

console.log('pipeline.check.ts OK');

// ---------------------------------------------------------------------------
// stepFacts — what a step will do, WITHOUT showing a call
// ---------------------------------------------------------------------------
// `/pipelines` used to build `dataset_profile(file_path=${DATASET}) — binds
// DATASET` in the page and typeset it as `<code>` on every step of every
// pipeline. The payloads below are the real shapes: the first live pipeline
// has `args: {}` with `bindings: ["DATASET"]`, so the only fact about that
// step was the undeclared field.
const { stepFacts, argValue, humanKey } = await import('./api.ts');

const facts = (step: unknown) => stepFacts(step as never).map((f) => `${f.label} ${f.value}`);

// The shape that produced the leak: nothing but a binding.
assert.deepEqual(facts({ capability: 'dataset_profile', args: {}, bindings: ['DATASET'] }), [
  'runs on the file you pick',
]);

// A bound arg says what it MEANS, and does not also add a second line for the
// same fact.
assert.deepEqual(
  facts({ capability: 'dataset_profile', args: { file_path: '${DATASET}' }, bindings: ['DATASET'] }),
  ['file path the file you pick']
);

// Real args, no syntax anywhere.
assert.deepEqual(
  facts({ capability: 'investigation_rank_signals', args: { target: 'returned', max_signals: 8 } }),
  ['target returned', 'max signals 8']
);

// A nested arg is a count. `JSON.stringify` on this is how a transform op
// arrived on screen as source.
assert.deepEqual(
  facts({ capability: 'data_transform', args: { ops: [{ op: 'drop' }, { op: 'cast' }] } }),
  ['ops 2 operations']
);
assert.deepEqual(facts({ capability: 'data_transform', args: { ops: [{ op: 'drop' }] } }), [
  'ops 1 operation',
]);

// The backstop. `args` is free-form and comes from the harness.
{
  const withheld = stepFacts({
    capability: 'sandbox_execute_python',
    args: { code: 'df = read_csv(path)' },
  } as never);
  assert.equal(withheld[0].value, 'withheld', 'a statement-shaped arg was printed');
  assert.equal(withheld[0].withheld, true);
}

// Nothing derived may itself read as code — the property the old line failed.
{
  const { isStatement } = await import('./redact.ts');
  const shapes = [
    { capability: 'dataset_profile', args: {}, bindings: ['DATASET'] },
    { capability: 'model_train', args: { dataset_path: '${DATASET}', target: 'churned' } },
    { capability: 'data_transform', args: { ops: [{ op: 'drop', column: 'id' }] } },
    { capability: 'model_score', args: { artifact_path: 'models/run-1-champion.joblib' } },
  ];
  for (const s of shapes) {
    for (const f of stepFacts(s as never)) {
      assert.ok(
        !isStatement(`${f.label} ${f.value}`),
        `a derived fact reads as code: ${f.label} ${f.value}`
      );
    }
  }
}

// A host path in a free-form arg is still scrubbed to its basename.
assert.equal(argValue('C:/Users/Admin/Desktop/Onkar/Labryn/backend/workspace/p1/sales.csv'), 'sales.csv');
assert.equal(humanKey('max_ram_mb'), 'max ram mb');

console.log('pipeline.check.ts OK');

// ---------------------------------------------------------------------------
// splitFigures — where a reply's figures go
// ---------------------------------------------------------------------------
// Each rule here is a claim about honesty, not layout. The two that matter
// most: a marker for a figure that does not exist must put NOTHING on the
// page (not a gap, not the raw `[[figure 4]]`), and a figure nobody referenced
// must still be shown — otherwise a reply could quietly drop the measurement
// that disagrees with it by simply not mentioning it.
const { splitFigures } = await import('./api.ts');

const shape = (segs: ReturnType<typeof splitFigures>) =>
  segs.map((s) => (s.kind === 'text' ? s.text.trim() : `#${s.index}`));

// Placed where the reply puts it.
assert.deepEqual(shape(splitFigures('Before. [[figure 1]] After.', 1)), [
  'Before.',
  '#0',
  'After.',
]);

// One-based in the prose, zero-based in the array — the off-by-one that would
// silently show the wrong figure. Figure 1 goes unreferenced here, so it is
// appended: this assertion originally omitted it and the append rule caught
// the test, which is the right way round.
assert.deepEqual(shape(splitFigures('a [[figure 2]] b', 2)), ['a', '#1', 'b', '#0']);

// Out of range: the marker is consumed, nothing is drawn, and the raw text
// never reaches the reader.
{
  const segs = splitFigures('Look here [[figure 4]] and here.', 1);
  assert.ok(!segs.some((s) => s.kind === 'figure' && s.index === 3));
  const text = segs.filter((s) => s.kind === 'text').map((s) => (s as { text: string }).text).join('');
  assert.ok(!text.includes('[[figure'), 'a marker leaked into the prose');
  // Figure 1 was never referenced, so it is still shown.
  assert.deepEqual(shape(segs), ['Look here', 'and here.', '#0']);
}

// Referenced twice, drawn once — the same measurement twice reads as two.
{
  const segs = splitFigures('[[figure 1]] then again [[figure 1]]', 1);
  assert.equal(segs.filter((s) => s.kind === 'figure').length, 1);
}

// Nothing referenced: every figure still appears, in derivation order.
assert.deepEqual(shape(splitFigures('Just prose.', 2)), ['Just prose.', '#0', '#1']);

// No figures: exactly the prose, and no empty segments to render.
assert.deepEqual(shape(splitFigures('Only words.', 0)), ['Only words.']);
assert.deepEqual(splitFigures('', 0), []);

// Marker spellings the model might reasonably use.
for (const m of ['[[figure 1]]', '[[figure:1]]', '[[fig 1]]', '[[ figure : 1 ]]', '[[FIGURE 1]]']) {
  assert.deepEqual(shape(splitFigures(`x ${m} y`, 1)), ['x', '#0', 'y'], `marker ${m} not matched`);
}

// The regex is a module constant with /g/. Calling twice must not resume from
// the previous `lastIndex` — the classic stateful-regex bug.
{
  const once = shape(splitFigures('a [[figure 1]] b', 1));
  const twice = shape(splitFigures('a [[figure 1]] b', 1));
  assert.deepEqual(once, twice, 'splitFigures is not idempotent across calls');
}

console.log('splitFigures OK');
