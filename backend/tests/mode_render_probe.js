// Renders TopBar for real (React SSR) with a stubbed store, to prove the mode
// selector is reachable at runtime and shows the mode the workspace is in.
//
// SSR of the live page cannot show this: `activeProject` is client state, so
// the server render has no workspace and the selector is correctly absent.
// Typechecking proves the code compiles, not that the branch is taken.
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

// next/navigation is not available under a bare SSR render.
const navPath = origResolve.call(module, 'next/navigation');
require.cache[navPath] = {
  id: navPath,
  filename: navPath,
  loaded: true,
  exports: { useRouter: () => ({ push() {}, replace() {} }), usePathname: () => '/analysis' },
};

const storePath = origResolve.call(module, path.join(ROOT, 'lib/store'));
let STATE = {};
require.cache[storePath] = {
  id: storePath,
  filename: storePath,
  loaded: true,
  exports: { useLabryn: () => STATE },
};

const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { TopBar } = require(path.join(ROOT, 'components/header/TopBar.tsx'));

const render = (project) => {
  STATE = {
    projects: project ? [project] : [],
    activeProjectId: project ? project.id : '',
    activeProject: project,
    selectProject() {},
    deleteProject: async () => {},
    renameProject: async () => {},
    setMode: async () => {},
    projectsError: null,
    projectsLoading: false,
  };
  return renderToStaticMarkup(React.createElement(TopBar));
};

const base = { id: 'p1', name: 'w', steps: [], findings: [], models: [] };
console.log(
  JSON.stringify({
    build: render({ ...base, mode: 'build' }),
    execute: render({ ...base, mode: 'execute' }),
    unset: render({ ...base }),
    none: render(null),
  })
);
