// Server-renders components/inspect/relevance.tsx FOR REAL, over the payload
// the Python producers built, so "a declaration never renders as a
// verification" is asserted against HTML rather than against the source file.
//
// Same module hook as gate_render_probe.js: transpile .tsx with the installed
// tsc and resolve `@/` against the frontend root.
const Module = require('module');
const path = require('path');
const fs = require('fs');
const ts = require('typescript');

const ROOT = process.argv[2];
const PAYLOAD = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));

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

const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { BindingRow, SlotCheckList } = require(path.join(ROOT, 'components/inspect/relevance.tsx'));

const out = {};
for (const [name, d] of Object.entries(PAYLOAD)) {
  out[name] = {
    checks: renderToStaticMarkup(
      React.createElement(SlotCheckList, { checks: d.checks, note: d.checkNote })
    ),
    bindings: renderToStaticMarkup(
      React.createElement(
        'ul',
        null,
        d.cites.map((b, i) => React.createElement(BindingRow, { key: i, b, absent: d.absent }))
      )
    ),
  };
}
console.log(JSON.stringify(out));
