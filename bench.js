/* Scores decision models on the hidden requests, through the real @malleabo/ai package.

     node bench.js dev clef-flash           tune the questions on this one
     node bench.js test clef-flash          three hidden apps; uses the cutoff from dev
     node bench.js shop clef-flash          the demo shop
     node bench.js test embedded            the models trained per app, scored the same way
     node bench.js dev clef-flash --errors  list the mistakes

   Needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID. Answers are cached in out/bench, and it stops
   before Workers AI's free daily allowance runs out. "add" and "change" count as the same action,
   because both mean "make sure this is on the screen, like so". */
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { describeState, questions, readAnswers, readings } from '../malleabo/packages/ai/dist/index.js';
import { defineCatalog } from '../malleabo/packages/core/dist/index.js';
import { reader } from './reader.js';

const [set = 'dev', model = 'clef-flash', ...flags] = process.argv.slice(2), NEURONS = { 'clef-flash': 3455, clef: 21818, 'clef-2': 21818 }, FREE = 9930;
mkdirSync('out/bench', { recursive: true });

/* ---------- tests ---------- */
function app(path, tests) {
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
const METRIC = { revenue: 'revenue', orderscount: 'orders', aov: 'aov', conversion: 'conversion', visits: 'visits', refunds: 'refunds' };
function shop(part) {
  const a = app('data/shop/catalog.txt'), { Overview: _, ...widgets } = a.catalog.widgets; a.catalog = defineCatalog({ version: 1, widgets });
  const kpis = Object.values(METRIC).map(m => ({ id: 'kpi-' + m, type: 'Kpi', size: 'm', props: { metric: m, days: 30 } })), charts = ['revenue', 'visits', 'refunds', 'orders'].map(m => ({ id: 'chart-' + m, type: 'TrendChart', size: 'm', props: { metric: m, days: 30, style: 'line' } }));
  a.tree.nodes = [...kpis, ...charts, { id: 'orders', type: 'OrdersTable', size: 'm', props: { status: 'all', limit: 5 } }, { id: 'ship', type: 'OrdersTable', size: 'm', props: { status: 'unfulfilled', limit: 5 } }, { id: 'top', type: 'TopProducts', size: 'm', props: { by: 'revenue', limit: 5 } }, { id: 'stock', type: 'LowStock', size: 'm', props: { threshold: 12 } }];
  a.rows = readFileSync(`data/shop/${part}.txt`, 'utf8').trim().split('\n').map(l => l.split('|')).map(([action, t, text]) => ({ action: { bars: 'change', line: 'change' }[action] ?? action, text, props: action === 'bars' ? { style: 'bar' } : action === 'line' ? { style: 'line' } : {}, loose: true,
    names: t === 'other' ? ['-'] : t === 'none' ? [['compact', 'roomy', 'undo', 'clear'].includes(action) ? '-' : 'it'] : t === 'overview' ? ['Kpi', 'TrendChart'] : t === 'products' ? ['TopProducts'] : t === 'stock' ? ['LowStock'] : t === 'orders' || t === 'ship' ? ['OrdersTable'] : ['Kpi', 'TrendChart'],
    want: t in METRIC ? { metric: METRIC[t] } : t === 'ship' ? { status: 'unfulfilled' } : t === 'orders' ? { status: 'all' } : {} }));
  return a;
}

/* ---------- models ---------- */
const day = new Date().toISOString().slice(0, 10), used = () => existsSync('out/neurons.json') ? JSON.parse(readFileSync('out/neurons.json')) [day] ?? 0 : 0, times = [], tokens = [];
async function ask(state, qs) {
  const body = JSON.stringify({ model, state, questions: qs }), path = `out/bench/${model}-${createHash('sha1').update(body).digest('hex')}.json`;
  if (!existsSync(path)) {
    if (used() + 80 > FREE) throw Error(`stopped at ${used().toFixed()} neurons, before the free allowance runs out`);
    for (let attempt = 0; ; attempt++) {
      const t = performance.now(), r = await fetch(`https://api.cloudflare.com/client/v4/accounts/${process.env.CLOUDFLARE_ACCOUNT_ID}/ai/run/@cf/cloudflare/${model}`, { method: 'POST', headers: { authorization: `Bearer ${process.env.CLOUDFLARE_API_TOKEN}`, 'content-type': 'application/json' }, body });
      if (!r.ok) { const why = await r.text(); if (attempt < 3 && (r.status === 429 || r.status >= 500)) { await new Promise(d => setTimeout(d, 1000 * 2 ** attempt)); continue; } throw Error(r.status + ' ' + why.slice(0, 300)); }
      const reply = await r.json(); writeFileSync(path, JSON.stringify({ ...reply, ms: performance.now() - t }));
      writeFileSync('out/neurons.json', JSON.stringify({ [day]: used() + reply.result.usage.input_tokens / 1e6 * NEURONS[model] })); break;
    }
  }
  const reply = JSON.parse(readFileSync(path)); times.push(reply.ms); tokens.push(reply.result.usage.input_tokens); return readAnswers(reply, qs);
}
const HEAD = [['Show', 'add'], ['Change', 'add'], ['Remove everything', 'clear'], ['Remove', 'remove'], ['Make bigger', 'bigger'], ['Make smaller', 'smaller'], ['Move to the top', 'first'], ['Move to the bottom', 'last'], ['Make everything more compact', 'compact'], ['Give everything', 'roomy'], ['Undo', 'undo']];
async function hosted(a, row, last) {
  const request = { text: row.text, catalog: a.catalog, tree: a.tree, last, about: a.about };
  const qs = questions(request); if (flags.includes('--cached')) delete qs.several; // answers saved before that question existed
  const answers = await ask(describeState(request), qs), { options: [top], missing, offTopic } = readings(request, answers);
  if (!top || Math.max(missing, offTopic) > top.p) return { action: 'other', p: Math.max(missing, offTopic), answers };
  return { action: HEAD.find(([l]) => top.label.startsWith(l))[1], type: top.type, target: top.target, props: top.props ?? {}, p: top.p, answers };
}
const models = new Map();
function embedded(a, row, last, name) {
  if (!models.has(name)) { const f = readFileSync(name === 'shop' ? 'models/shop.bin' : `out/${name}/model.bin`); models.set(name, reader(f.buffer.slice(f.byteOffset, f.byteOffset + f.length))); }
  const t = performance.now(), r = models.get(name).understand(row.text); times.push(performance.now() - t); tokens.push(0);
  return { action: r.action === 'change' ? 'add' : r.action, type: r.widget === 'it' ? undefined : r.widget, target: r.widget === 'it' ? last[0] : undefined, props: r.props, p: r.p };
}

/* ---------- scoring ---------- */
async function score(name, a) {
  if (flags.includes('--every2')) a.rows = a.rows.filter((_, i) => i % 2 === 0);
  const run = async row => {
    const pointed = row.names[0] === 'it', last = pointed ? [a.tree.nodes.find(n => Object.keys(row.props).every(p => p in n.props)).id] : [];
    const got = model === 'embedded' ? embedded(a, row, last, name) : await hosted(a, row, last), can = row.action !== 'other' && row.names[0] !== '?', action = row.action === 'change' ? 'add' : row.action;
    const node = a.tree.nodes.find(n => n.id === got.target), type = got.type ?? node?.type, has = node ? { ...node.props, ...got.props } : got.props ?? {};
    const right = can && got.action === action && (row.names[0] === '-' || (pointed ? got.target === last[0] || !got.target && got.type === a.tree.nodes.find(n => n.id === last[0]).type : row.names.includes(type) && Object.entries(row.want ?? {}).every(([k, v]) => String(has[k] ?? (v === 'all' ? v : '')) === v)));
    const exact = right && (row.loose || Object.keys({ ...row.props, ...got.props }).every(k => String(got.props?.[k]) === String(row.props[k])));
    return { row, got, can, right, exact, refused: got.action === 'other' };
  };
  const out = []; let next = 0; await Promise.all(Array.from({ length: 6 }, async () => { while (next < a.rows.length) { const i = next++; out[i] = await run(a.rows[i]); } })); return out;
}
const tally = (rows, cut, key = 'right') => { const acted = rows.filter(r => !r.refused && r.got.p >= cut), ok = acted.filter(r => r[key]).length; return { ok, wrong: acted.length - ok }; };
const pick = (rows, share) => { let best = [-1, .99]; for (let c = .02; c < 1; c += .01) { const { ok, wrong } = tally(rows, c); if (wrong <= share * rows.length && ok >= best[0]) best = [ok, +c.toFixed(2)]; } return best[1]; };
function report(name, rows, cut) {
  const can = rows.filter(r => r.can).length, { ok, wrong } = tally(rows, cut), exact = tally(rows, cut, 'exact'), first = rows.filter(r => r.can ? r.right : r.refused).length;
  console.log(`${name.padEnd(26)} best guess ${(first / rows.length * 100).toFixed()}% | handled ${ok}/${can} (${(ok / can * 100).toFixed()}%), wrong ${wrong} at ${cut} | every prop exact ${exact.ok}, wrong ${exact.wrong}`);
}
const dev = () => readdirSync('data/heldout').filter(f => f.startsWith('dev_')).sort().slice(0, flags.includes('--half') ? 3 : 6);
const DEVCUT = flags.find(f => f.startsWith('--cut='))?.slice(6);
const scoreDev = async () => { const all = []; for (const f of dev()) all.push(...await score('', app('data/heldout/' + f))); return all; };
let rows = [], cut;
if (set === 'dev') { rows = await scoreDev(); for (const share of [.02, .04]) report(`${model} dev, ${share * 100}% wrong`, rows, pick(rows, share)); }
if (set === 'test') {
  if (model === 'embedded') { for (const n of ['marina', 'auction', 'wind']) { const r = await score(n, app(`data/heldout/test_${n}.txt`)); report(n, r, models.get(n).cut); rows.push(...r.map(x => ({ ...x, raw: x.got.p, got: { ...x.got, p: x.got.p >= models.get(n).cut ? 1 : 0 } }))); } report('embedded, three new apps', rows, .5); }
  else { const d = await scoreDev(); for (const n of ['marina', 'auction', 'wind']) rows.push(...await score(n, app(`data/heldout/test_${n}.txt`))); for (const share of [.02, .04]) report(`${model} test, dev cut ${share * 100}%`, rows, pick(d, share)); }
}
if (set === 'shop' && DEVCUT) { rows = await score('shop', shop('test')); report(`${model} shop`, rows, +DEVCUT); }
else if (set === 'shop') { const d = model === 'embedded' ? await score('shop', shop('dev')) : await scoreDev(); rows = await score('shop', shop('test')); for (const share of [.02, .04]) report(`${model} shop, dev cut ${share * 100}%`, rows, pick(d, share)); }
if (flags.includes('--errors')) for (const { row, got, can, right, refused } of rows) if (can ? !right : !refused) console.log(`${row.text.slice(0, 64).padEnd(64)} | want ${row.action} ${row.names} ${JSON.stringify(row.want ?? row.props)} | got ${got.action} ${got.type ?? got.target ?? ''} ${JSON.stringify(got.props ?? {})} ${got.p.toFixed(2)}${got.answers ? ' | ' + ['intent', 'widget', 'target'].map(q => got.answers[q]).filter(Boolean).map(q => Object.entries(q.probabilities).sort((x, y) => y[1] - x[1]).slice(0, 2).map(([k, v]) => k + ' ' + v.toFixed(2)).join(', ')).join(' / ') : ''}`);
if (flags.includes('--curve')) for (const c of [0, .2, .3, .4, .5, .6, .7, .8, .9]) { const raw = rows.map(r => ({ ...r, got: { ...r.got, p: r.raw ?? r.got.p } })), { ok, wrong } = tally(raw, c); console.log(`  cut ${c}: handled ${ok}, wrong ${wrong}`); }
times.sort((x, y) => x - y); console.log(`${times[times.length >> 1].toFixed()} ms median, ${times[Math.floor(times.length * .95)].toFixed()} ms 95th; ${(tokens.reduce((x, y) => x + y, 0) / tokens.length).toFixed()} tokens each; ${used().toFixed()} neurons used today`);
