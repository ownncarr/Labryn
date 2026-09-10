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
