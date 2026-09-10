// Renders the bench for real (React SSR) with a stubbed store, so its rules
// are checked on the markup rather than by grepping the source.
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

// next/link renders an anchor under a bare SSR render.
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
const BenchPage = require(path.join(ROOT, 'app/bench/page.tsx')).default;

const render = (project) => {
  STATE = {
    activeProject: project,
    activeProjectId: project ? project.id : '',
    projects: project ? [project] : [],
    projectsError: null,
  };
  return renderToStaticMarkup(React.createElement(BenchPage));
};

const base = { id: 'p1', name: 'bench test', steps: [], findings: [], models: [] };
console.log(
  JSON.stringify({
    execute: render({ ...base, mode: 'execute' }),
    build: render({ ...base, mode: 'build' }),
    none: render(null),
  })
);
