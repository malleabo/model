/* The test requests, and a decision model to ask, shared by bench.js and final.js. */
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { readAnswers } from '../malleabo/packages/ai/dist/server.js';
import { defineCatalog } from '../malleabo/packages/core/dist/index.js';

const NEURONS = { 'clef-flash': 3455, clef: 21818, 'clef-2': 21818 };
mkdirSync('out/bench', { recursive: true });

/* ---------- tests ---------- */
export function app(path, tests) {
  const widgets = {}, rows = []; let about = '';
  for (const line of (readFileSync(path, 'utf8') + '\n' + (tests ? readFileSync(tests, 'utf8') : '')).split('\n')) {
    const kind = line.slice(0, 2), rest = line.slice(2).trim();
    if (kind === '# ') about = rest;
    else if (kind === 'W ') { const [name, ...a] = rest.split(': '); widgets[name] ??= { about: a.join(': '), sizes: ['s', 'm', 'l'], props: {}, defaults: {} }; }
    else if (kind === 'P ') { const [key, v] = rest.split(': '), [w, p] = key.split('.'), span = v.match(/^(\d+)\.\.(\d+)$/), list = v.split(',').map(x => x.trim()); widgets[w].props[p] = span ? { min: +span[1], max: +span[2] } : list.every(x => /^\d+$/.test(x)) ? list.map(Number) : list; }
    else if (kind === 'R ') { const [action, names, props, text] = rest.split('|'); rows.push({ action, names: names.split(','), props: Object.fromEntries(props.split(';').filter(Boolean).map(x => x.split('='))), text }); }
  }
  const catalog = defineCatalog({ version: 1, widgets });
  // Every widget is on the screen once, so "remove the fees table" has something to remove.
  const nodes = Object.entries(widgets).map(([type, d], i) => ({ id: 'w' + i, type, size: 'm', props: Object.fromEntries(Object.entries(d.props).map(([p, s]) => [p, Array.isArray(s) ? s[0] : s.min])) }));
  return { about, catalog, tree: { density: 'comfortable', nodes }, rows };
}
export const METRIC = { revenue: 'revenue', orderscount: 'orders', aov: 'aov', conversion: 'conversion', visits: 'visits', refunds: 'refunds' };
export function shop(part, shipped) {
  const a = app('data/shop/catalog.txt'), { Overview: _, ...widgets } = a.catalog.widgets; a.catalog = shipped ?? defineCatalog({ version: 1, widgets });
  const kpis = Object.values(METRIC).map(m => ({ id: 'kpi-' + m, type: 'Kpi', size: 'm', props: { metric: m, days: 30 } })), charts = ['revenue', 'visits', 'refunds', 'orders'].map(m => ({ id: 'chart-' + m, type: 'TrendChart', size: 'm', props: { metric: m, days: 30, style: 'line' } }));
  a.tree.nodes = [...kpis, ...charts, { id: 'orders', type: 'OrdersTable', size: 'm', props: { status: 'all', limit: 5 } }, { id: 'ship', type: 'OrdersTable', size: 'm', props: { status: 'unfulfilled', limit: 5 } }, { id: 'top', type: 'TopProducts', size: 'm', props: { by: 'revenue', limit: 5 } }, { id: 'stock', type: 'LowStock', size: 'm', props: { threshold: 12 } }];
  a.rows = readFileSync(`data/shop/${part}.txt`, 'utf8').trim().split('\n').map(l => l.split('|')).map(([action, t, text]) => ({ action: { bars: 'change', line: 'change' }[action] ?? action, text, props: action === 'bars' ? { style: 'bar' } : action === 'line' ? { style: 'line' } : {}, loose: true,
    names: t === 'other' ? ['-'] : t === 'none' ? [['compact', 'roomy', 'undo', 'clear'].includes(action) ? '-' : 'it'] : t === 'overview' ? ['Kpi', 'TrendChart'] : t === 'products' ? ['TopProducts'] : t === 'stock' ? ['LowStock'] : t === 'orders' || t === 'ship' ? ['OrdersTable'] : ['Kpi', 'TrendChart'],
    want: t in METRIC ? { metric: METRIC[t] } : t === 'ship' ? { status: 'unfulfilled' } : t === 'orders' ? { status: 'all' } : {} }));
  return a;
}

/* ---------- the model ---------- */
const day = () => new Date().toISOString().slice(0, 10);
export const used = () => existsSync('out/neurons.json') ? JSON.parse(readFileSync('out/neurons.json'))[day()] ?? 0 : 0;
export const times = [], tokens = [];
/** Asks a Clef model, with answers cached in out/bench. Stops at `limit` neurons for the day. */
export const asker = (model, limit) => async (state, qs) => {
  const body = JSON.stringify({ model, state, questions: qs }), path = `out/bench/${model}-${createHash('sha1').update(body).digest('hex')}.json`;
  if (!existsSync(path)) {
    if (used() + 80 > limit) throw Error(`stopped at ${used().toFixed()} neurons, before the free allowance runs out`);
    for (let attempt = 0; ; attempt++) {
      const t = performance.now(), r = await fetch(`https://api.cloudflare.com/client/v4/accounts/${process.env.CLOUDFLARE_ACCOUNT_ID}/ai/run/@cf/cloudflare/${model}`, { method: 'POST', headers: { authorization: `Bearer ${process.env.CLOUDFLARE_API_TOKEN}`, 'content-type': 'application/json' }, body });
      if (!r.ok) { const why = await r.text(); if (attempt < 3 && (r.status === 429 || r.status >= 500)) { await new Promise(d => setTimeout(d, 1000 * 2 ** attempt)); continue; } throw Error(r.status + ' ' + why.slice(0, 300)); }
      const reply = await r.json(); writeFileSync(path, JSON.stringify({ ...reply, ms: performance.now() - t }));
      writeFileSync('out/neurons.json', JSON.stringify({ [day()]: used() + reply.result.usage.input_tokens / 1e6 * NEURONS[model] })); break;
    }
  }
  const reply = JSON.parse(readFileSync(path)); times.push(reply.ms); tokens.push(reply.result.usage.input_tokens); return readAnswers(reply, qs);
};
