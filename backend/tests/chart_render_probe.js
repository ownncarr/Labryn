// Renders BarChart for real (React SSR) from data the BACKEND derived, so the
// chain is checked end to end: measured blocks -> artifacts._grouped_bar_chart
// -> BarChartData -> SVG.
//
// The reason this exists rather than a dict assertion: the renderer was
// complete and unreachable for weeks. A test that only checks the derived
// dict would have passed throughout that period.
const Module = require('module');
const path = require('path');
const fs = require('fs');
const ts = require('typescript');

const ROOT = process.argv[2];
const DATA = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));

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
const { renderToStaticMarkup } = require('react-dom/server');
const { BarChart } = require(path.join(ROOT, 'components/workspace/BarChart.tsx'));

const out = {};
for (const [name, data] of Object.entries(DATA)) {
  out[name] = renderToStaticMarkup(React.createElement(BarChart, { data }));
}
console.log(JSON.stringify(out));
