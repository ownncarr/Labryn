/**
 * The layout is the only real logic in `graph.ts`, and it is the one thing on
 * the canvas nobody can eyeball: a node drawn in the wrong column looks like a
 * design decision.
 *
 * Run by `backend/tests/test_frontend_checks_run.py`, which globs `lib/*.check.ts`.
 */

import assert from 'node:assert/strict';
import module from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

import type { GraphNode, GraphEdge } from './graph.ts';

// Same '@/'-alias hook as pipeline.check.ts and sse.check.ts: graph.ts imports
// BACKEND from api.ts by alias, and api.ts imports the redactor the same way.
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

// Dynamic, because a static value import resolves before the hook is
// registered. The type import above is erased and never resolves at all.
const { layout, extent, edgePath, claimLabel, NODE_W } = await import('./graph.ts');

const node = (id: string, needs: string[] = []): GraphNode => ({
  id,
  kind: 'source',
  title: id,
  capability: '',
  needs,
  credentials: [],
  ownInput: false,
  note: '',
  argNames: [],
  binding: null,
  datasetArg: null,
  pinnedInput: false,
  ownInputEffective: false,
});

const rankOf = (placed: ReturnType<typeof layout>, id: string) =>
  placed.find((p) => p.id === id)!.rank;

// ---------------------------------------------------------------------------
// A chain is a row of columns.
// ---------------------------------------------------------------------------
{
  const placed = layout([node('a'), node('b', ['a']), node('c', ['b'])]);
  assert.equal(placed.length, 3);
  assert.deepEqual([rankOf(placed, 'a'), rankOf(placed, 'b'), rankOf(placed, 'c')], [0, 1, 2]);
  // Columns are actually apart on screen, not just numbered apart.
  assert.ok(placed.find((p) => p.id === 'b')!.x >= placed.find((p) => p.id === 'a')!.x + NODE_W);
}

// ---------------------------------------------------------------------------
// LONGEST path, not shortest. This is the assertion the whole function exists
// for: `d` consumes both a raw source and a three-step chain, and ranking it by
// its shortest dependency would draw its arrow pointing backwards.
// ---------------------------------------------------------------------------
{
  const placed = layout([
    node('a'),
    node('b', ['a']),
    node('c', ['b']),
    node('raw'),
    node('d', ['raw', 'c']),
  ]);
  assert.equal(rankOf(placed, 'd'), 3, 'd ranked by its shortest input, not its longest');
  // Every edge points forwards. Stated as the property rather than as four
  // coordinates, so it keeps holding when the spacing changes.
  for (const p of placed) {
    for (const dep of p.needs) {
      assert.ok(rankOf(placed, dep) < p.rank, `${dep} -> ${p.id} points backwards`);
    }
  }
}

// ---------------------------------------------------------------------------
// The order nodes arrive in must not change where they end up.
// ---------------------------------------------------------------------------
{
  const nodes = [node('c', ['b']), node('a'), node('b', ['a'])];
  const placed = layout(nodes);
  assert.deepEqual([rankOf(placed, 'a'), rankOf(placed, 'b'), rankOf(placed, 'c')], [0, 1, 2]);
}

// ---------------------------------------------------------------------------
// A cycle must not hang the renderer.
//
// The server refuses to store one, so this can only arrive at a client holding
// a graph the server has since changed — a normal state. Drawn oddly is fine;
// an infinite loop in a render is not recoverable, and neither is a node that
// silently vanishes from the canvas.
// ---------------------------------------------------------------------------
{
  const placed = layout([node('x', ['y']), node('y', ['x'])]);
  assert.equal(placed.length, 2, 'a cyclic graph dropped a node');
  for (const p of placed) assert.ok(Number.isFinite(p.x) && Number.isFinite(p.y));
}

// ---------------------------------------------------------------------------
// A dependency on a node that is not in the graph is ignored, not fatal.
// `DELETE /nodes/{id}` refuses while anything still reads the node, so this is
// a stale-client state too.
// ---------------------------------------------------------------------------
{
  const placed = layout([node('a', ['gone'])]);
  assert.equal(placed.length, 1);
  assert.equal(rankOf(placed, 'a'), 0);
}

// ---------------------------------------------------------------------------
// An empty graph has a size, so the canvas does not divide by zero fitting it.
// ---------------------------------------------------------------------------
{
  const e = extent([]);
  assert.ok(e.w > 0 && e.h > 0);
}

// ---------------------------------------------------------------------------
// Every edge path is drawable — no NaN reaching the `d` attribute, which SVG
// swallows silently and renders as nothing.
// ---------------------------------------------------------------------------
{
  const placed = layout([node('a'), node('b', ['a'])]);
  const d = edgePath(placed[0], placed[1]);
  assert.ok(!d.includes('NaN'), d);
  assert.ok(d.startsWith('M '), d);
}

// ---------------------------------------------------------------------------
// An untested claim is worded as a QUESTION.
//
// Mirrors `Relationship.as_claim` on the server. A claim nobody has measured
// rendered as a statement is a measurement on screen that was never taken.
// ---------------------------------------------------------------------------
{
  const e: GraphEdge = {
    source: 'rates',
    target: 'spend',
    claim: 'drives',
    verdict: 'untested',
    note: '',
    evidence: null,
  };
  const label = claimLabel(e);
  assert.ok(label.includes('?'), `an untested claim is not asked as a question: ${label}`);
  assert.ok(label.includes('untested'), label);
  assert.ok(claimLabel({ ...e, verdict: 'supported' }).startsWith('supported'));
}

console.log('graph.check.ts: ok');
