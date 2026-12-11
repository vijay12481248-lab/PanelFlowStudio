const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const dir = path.join(__dirname, '../../engine/chronoflow/static');
const html = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
const scripts = [html, ...fs.readdirSync(dir, { recursive: true }).filter((f) => f.endsWith('.js')).map((f) => fs.readFileSync(path.join(dir, f), 'utf8'))].join('\n');
const defined = (name) => new RegExp(`function\\s+${name}\\b|\\b(let|const|var)\\s+${name}\\b|window\\.${name}\\s*=`).test(scripts);

test('every function an inline handler calls exists', () => {
  const names = new Set();
  for (const m of html.matchAll(/\son[a-z]+="\s*([A-Za-z_$][\w$]*)\s*\(/g)) names.add(m[1]);
  const builtin = new Set(['if', 'alert', 'confirm', 'event', 'setTimeout', 'parseInt', 'encodeURIComponent']);
  assert.deepStrictEqual([...names].filter((n) => !builtin.has(n) && !defined(n)), []);
});

test('the image canvas code the studio calls from script exists', () => {
  assert.deepStrictEqual(['initCanvas', 'loadCanvasImage', 'redrawCanvas', 'currentImgFilename'].filter((n) => !defined(n)), []);
});
