// Renders ChatPanel + AgentActivity for real (React SSR) with a stub store,
// to prove the gate branches are reached at runtime, not just typechecked.
const Module = require('module');
const path = require('path');
const fs = require('fs');
const ts = require('typescript');

const ROOT = process.argv[2];
const origResolve = Module._resolveFilename;
Module._resolveFilename = function (req, ...rest) {
  if (req.startsWith('@/')) req = path.join(ROOT, req.slice(2));
  return origResolve.call(this, req, ...rest);
};
require.extensions['.tsx'] = require.extensions['.ts'] = function (mod, filename) {
  const src = fs.readFileSync(filename, 'utf8');
  const out = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
    fileName: filename,
  }).outputText;
  mod._compile(out, filename);
};

// Stub the store: these components read only useLabryn().
const storePath = origResolve.call(module, path.join(ROOT, 'lib/store'));
let STATE = {};
require.cache[storePath] = { id: storePath, filename: storePath, loaded: true, exports: { useLabryn: () => STATE } };

const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { ChatPanel } = require(path.join(ROOT, 'components/workspace/ChatPanel.tsx'));
const { AgentActivity } = require(path.join(ROOT, 'components/workspace/AgentActivity.tsx'));

const message = (gate) => ({
  id: 'm1', projectId: 'p1', role: 'agent', createdAt: '2026-01-01T00:00:00Z',
  content: 'SENTINEL_CLAIM_TEXT', stepId: null, gate,
});

const step = (gate) => ({
  id: 's1', timestamp: '10:00', type: 'FINDING',
  title: 'Price drives churn', description: 'SENTINEL_CLAIM_TEXT', gate,
});
// `safe` means "nothing blocked", which is ALSO true when nothing could be
// checked -- so the UI branches on `certifiable`, and a fixture that omits it
// renders every clean gate as "not verified". These carry the whole
// GateResult contract (types/labryn.ts), not the subset the probe once needed.
const BAD = {
  safe: false, certifiable: false, vacuous: false, confidence: 0.0,
  summary: 'blocked', claims_checked: 2, blocking_count: 1,
  verdicts: [{ kind: 'causal', text: 'drives', span: [0, 5], verdict: 'UNGROUNDED', reason: 'SENTINEL_REASON', supporting_ref: null, blocks: true }],
};
const GOOD = {
  safe: true, certifiable: true, vacuous: false, confidence: 1.0,
  summary: 'ok', claims_checked: 3, blocking_count: 0, verdicts: [],
};

const render = (gate) => {
  STATE = {
    activeProject: { status: 'ready', steps: [step(gate)], findings: [], nextActionOptions: [] },
    messages: [message(gate)], messagesLoading: false, thinking: null, activePlan: null,
    submitCustomPrompt() {}, executeNextAction() {}, runPlan() {}, dismissPlan() {},
  };
  return { chat: renderToStaticMarkup(React.createElement(ChatPanel)), activity: renderToStaticMarkup(React.createElement(AgentActivity)) };
};

const out = { blocked: render(BAD), clean: render(GOOD), none: render(undefined) };
console.log(JSON.stringify(out));
