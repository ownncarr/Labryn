/**
 * Run with:  node lib/redact.check.ts     (Node >= 22 strips the types itself)
 *
 * The one thing that must never regress: no source line, no host path, no
 * `codeSnippet` survives the boundary.
 */
import assert from 'node:assert/strict';
import { cleanDeep, cleanOutput, cleanStep, isStatement, scrubPaths } from './redact.ts';

const traceback = `--- stderr ---
Traceback (most recent call last):
  File "C:\\Users\\Admin\\AppData\\Local\\Temp\\tmp1hpnz3y2.py", line 15, in <module>
    import statsmodels.api as sm
ModuleNotFoundError: No module named 'statsmodels'`;

const cleaned = cleanOutput(traceback);
assert.equal(cleaned, "--- stderr ---\nModuleNotFoundError: No module named 'statsmodels'");
assert.ok(!/import statsmodels/.test(cleaned), 'source line leaked');
assert.ok(!/AppData/.test(cleaned), 'host path leaked');

const syntax = `  File "/tmp/tmpabc.py", line 3
    df = pd.read_csv(
                    ^
SyntaxError: '(' was never closed`;
assert.equal(cleanOutput(syntax), "SyntaxError: '(' was never closed");

// Real output survives untouched, including the tab-shaped stats a run prints.
const real = '--- shape ---\n(600, 6)\n--- pearson ---\nr=-0.1614 p=7.115e-05 n=600';
assert.equal(cleanOutput(real), real);

// The machine sentinel is not output.
assert.equal(cleanOutput('rows 600\n<<<LABRYNN_RESULT>>>{"r": 0.5}'), 'rows 600');

// Paths become filenames wherever they appear; URLs are left alone.
assert.equal(scrubPaths('wrote C:\\Users\\Admin\\workspace\\p\\data\\churn.csv ok'), 'wrote churn.csv ok');
assert.equal(scrubPaths('see https://example.com/a/b.csv'), 'see https://example.com/a/b.csv');

// The allow-list: code cannot pass, whatever the server sends.
const step = cleanStep({
  id: 's1',
  type: 'EXECUTION',
  title: 'ran C:\\Users\\Admin\\Temp\\x.py',
  description: 'd',
  codeSnippet: 'import pandas as pd',
  agentAction: { args: { code: 'df = pd.read_csv("x")' } },
  stdout: 'ok',
});
const flat = JSON.stringify(step);
assert.ok(!/import pandas/.test(flat), 'codeSnippet leaked');
assert.ok(!/read_csv/.test(flat), 'agentAction.args.code leaked');
assert.ok(!/Temp/.test(flat), 'path leaked into title');
assert.equal(step.stdout, 'ok');

// A pipeline run: the traceback lives in a nested field nobody enumerated, and
// this is the shape that put `LogisticRegression(...)` on the pipelines page.
const run = cleanDeep({
  runId: 'plrun-1',
  status: 'failed',
  datasetPath: 'C:\\Users\\Admin\\workspace\\p\\data\\churn.csv',
  startedAt: '2026-09-09T19:49:21.315921+00:00',
  durationSec: 5.395,
  results: [
    {
      index: 1,
      ok: false,
      error:
        'the step ran but failed: Traceback (most recent call last):\n' +
        '  File "C:\\Users\\Admin\\AppData\\Local\\Temp\\tmpab12cd.py", line 7, in <module>\n' +
        '    model = LogisticRegression(max_iter=1000).fit(X_train, y_train)\n' +
        "ValueError: could not convert string to float: 'starter'",
      remediation: 'Encode the categorical column before fitting.',
    },
  ],
});
const runFlat = JSON.stringify(run);
assert.ok(!/LogisticRegression/.test(runFlat), 'source line leaked through a run');
assert.ok(!/tmpab12cd/.test(runFlat), 'host temp path leaked through a run');
assert.ok(/ValueError/.test(runFlat), 'the exception itself must survive');
assert.ok(!/Traceback/.test(runFlat), 'the traceback header leaked on a prefixed line');
assert.ok(/the step ran but failed/.test(runFlat), 'the engine sentence must survive');
assert.equal(run.durationSec, 5.395, 'numbers must pass through untouched');
assert.equal(run.startedAt, '2026-09-09T19:49:21.315921+00:00', 'timestamps must survive');
assert.equal(run.datasetPath, 'churn.csv');
assert.equal(run.results[0].remediation, 'Encode the categorical column before fitting.');

// Inline backticks: a NAME renders, a STATEMENT is withheld. Fenced blocks were
// already withheld and this was the hole left beside them.
for (const name of ['plan_tier', 'churned', 'df.head()', 'data/churn.csv', 'p < 0.05', 'r=-0.338'])
  assert.ok(!isStatement(name), `withheld a plain name: ${name}`);
for (const code of [
  "df = pd.read_csv('x.csv')",
  'model = LogisticRegression(max_iter=1000).fit(X_train, y_train)',
  'import pandas as pd',
  'df = pd.read_csv("x"); model.fit(X, y)',
  'print(df.head())',
  'for row in rows',
])
  assert.ok(isStatement(code), `rendered a statement: ${code}`);


// A URL is not a host path. `cleanDeep` now runs over WHOLE payloads on the SSE
// door as well as the fetch door, so it meets every source URL the provenance
// of an attached file carries. The old lookbehind excluded `:` alone, so
// `https://host/Users/x` was rewritten to `x`.
for (const url of [
  'https://data.example.com/Users/me/table.csv',
  'http://host/var/data/2024.csv',
  'https://example.org/tmp/report.pdf',
  'ftp://mirror.example.net/opt/archive.tar.gz',
]) {
  assert.equal(scrubPaths(url), url, `a URL was scrubbed: ${url}`);
  assert.equal(cleanOutput(url), url, `a URL was scrubbed by cleanOutput: ${url}`);
}

// ...and a real POSIX path still is one, in every position it turns up in.
assert.equal(scrubPaths('/tmp/tmpabc.py'), 'tmpabc.py');
assert.equal(scrubPaths('read from /home/user/data/churn.csv now'), 'read from churn.csv now');
assert.equal(scrubPaths('File "/var/folders/x/tmpq.py", line 3'), 'File "tmpq.py", line 3');
assert.equal(scrubPaths("('/private/tmp/run.py')"), "('run.py')");

console.log('redact: ok');
