// Renders the node designer for real (React SSR) against a stubbed store and a
// stubbed `fetch`, so its rules are checked on the MARKUP rather than by
// grepping the source. Same shape as bench_render_probe.js.
//
// The graph payload below is the shape `app/api/graph.py::_envelope` serves,
// including the two fields the canvas must not confuse: `needs` (dataflow the
// runtime enforces) and `relationships` (a claim the user made, verdict
// `untested`, that nothing has measured).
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
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      jsx: ts.JsxEmit.ReactJSX,
      esModuleInterop: true,
    },
    fileName: filename,
  }).outputText;
  mod._compile(out, filename);
};

const React = require('react');

const linkPath = origResolve.call(module, 'next/link');
require.cache[linkPath] = {
  id: linkPath,
  filename: linkPath,
  loaded: true,
  exports: {
    __esModule: true,
    default: ({ href, children, ...rest }) =>
      React.createElement('a', { href, ...rest }, children),
  },
};

const storePath = origResolve.call(module, path.join(ROOT, 'lib/store'));
let STATE = {};
require.cache[storePath] = {
  id: storePath,
  filename: storePath,
  loaded: true,
  exports: { useLabryn: () => STATE },
};

const { renderToStaticMarkup } = require('react-dom/server');

// The canvas and the inspector are rendered DIRECTLY with a payload, because a
// static render never runs the page's effect and so never fetches. The page
// itself is rendered too, for its own empty and no-workspace states.
const GraphCanvas = require(path.join(ROOT, 'components/workspace/GraphCanvas.tsx')).default;
const NodeInspector = require(path.join(ROOT, 'components/workspace/NodeInspector.tsx')).default;
const DesignPage = require(path.join(ROOT, 'app/design/page.tsx')).default;

const node = (over) => ({
  id: 'spot',
  kind: 'source',
  title: 'Spot price',
  capability: 'dataset_profile',
  needs: [],
  credentials: [],
  ownInput: false,
  note: '',
  argNames: [],
  binding: 'DATASET',
  datasetArg: 'dataset_path',
  pinnedInput: false,
  ownInputEffective: false,
  ...over,
});

const DATA = {
  projectId: 'p1',
  revision: 'r1',
  graph: {
    name: 'Weekly refresh',
    objective: '',
    nodes: [
      node({}),
      node({ id: 'align', kind: 'shape', title: 'Align', capability: '', needs: ['spot'] }),
      node({
        id: 'pinned',
        kind: 'shape',
        title: 'Pinned',
        capability: 'data_transform',
        needs: ['align'],
        pinnedInput: true,
        credentials: ['alpha'],
      }),
    ],
    // A CLAIM, not dataflow. Must not be drawn as a solid arrow.
    relationships: [
      {
        source: 'spot',
        target: 'pinned',
        claim: 'drives',
        verdict: 'untested',
        note: '',
        evidence: null,
      },
    ],
    entryNodes: ['spot'],
    terminalNodes: ['pinned'],
  },
  problems: ["node 'align' has no capability yet"],
  ready: false,
  readOnly: [],
  describe: '',
  config: { settings: {}, unenforced: {}, enforced: [], modes: [], describe: '' },
  kinds: {
    source: [
      { capability: 'dataset_profile', runnable: true },
      {
        capability: 'acquire_fetch_source',
        runnable: false,
        reason: 'downloading inside a replay is not wired as a capability yet',
      },
    ],
    shape: [{ capability: 'data_transform', runnable: true }],
  },
};

const canvas = renderToStaticMarkup(
  React.createElement(GraphCanvas, {
    data: DATA,
    selected: 'spot',
    onSelect: () => {},
    connectingFrom: null,
    zoom: 1,
  }),
);

const inspector = renderToStaticMarkup(
  React.createElement(NodeInspector, {
    data: DATA,
    node: DATA.graph.nodes[0],
    busy: false,
    refusal: "a 'shape' node cannot be first: it has nothing to work on.",
    onSave: () => {},
    onDelete: () => {},
    onConnect: () => {},
    connecting: false,
  }),
);

// A node whose capability this build cannot run yet: the picker must carry the
// engine's own reason rather than offering it silently.
const notYet = renderToStaticMarkup(
  React.createElement(NodeInspector, {
    data: DATA,
    node: node({ capability: 'acquire_fetch_source' }),
    busy: false,
    refusal: null,
    onSave: () => {},
    onDelete: () => {},
    onConnect: () => {},
    connecting: false,
  }),
);

// A capability with no dataset argument at all: the own-input switch must not
// be offered, because it would record a value nothing reads.
const noDataset = renderToStaticMarkup(
  React.createElement(NodeInspector, {
    data: DATA,
    node: node({ datasetArg: null, binding: null }),
    busy: false,
    refusal: null,
    onSave: () => {},
    onDelete: () => {},
    onConnect: () => {},
    connecting: false,
  }),
);

const emptyCanvas = renderToStaticMarkup(
  React.createElement(GraphCanvas, {
    data: { ...DATA, graph: { ...DATA.graph, nodes: [], relationships: [] } },
    selected: null,
    onSelect: () => {},
    connectingFrom: null,
    zoom: 1,
  }),
);

STATE = { activeProject: null, activeProjectId: '', projects: [], projectsError: null };
const noWorkspace = renderToStaticMarkup(React.createElement(DesignPage));

console.log(
  JSON.stringify({ canvas, inspector, notYet, noDataset, emptyCanvas, noWorkspace }),
);
