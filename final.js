/* The last check before a release: runs what ships, end to end, and compares it with a bar set beforehand.

     node final.js         needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID, and uses about 8,500 neurons
     node final.js --dry   checks the scoring itself, with made-up perfect answers

   It calls `interpret` with the shipped limits and the website's own shop catalog, applies the result, and
   looks at what changed on the screen. */
import { readFileSync } from 'node:fs';
import { interpret } from '../malleabo/packages/ai/dist/index.js';
import { openPage, propose, resolve } from '../malleabo/packages/core/dist/index.js';
import { catalogs } from '../website/public/shop.js';
import { catalog as oldShop } from './data/shop/catalog.js';
import { app, asker, shop, times, tokens, used } from './tests.js';

const dry = process.argv.includes('--dry'), decide = asker('clef-flash', Number(process.env.NEURONS ?? 9300)), APPS = ['marina', 'auction', 'wind'], words = s => s.replace(/(?<=[a-z0-9])(?=[A-Z])/g, ' ').toLowerCase();
/* Set on 22 December 2026, before any of these numbers were known. The one for several changes is from the 23rd, for a new set of requests. */
const BAR = { apps: { right: .90, wrong: 5 }, shop: { right: .80, wrong: 8 }, several: { right: .75, wrong: 7 }, demo: { right: .80, wrong: 7 }, followups: { right: .85, wrong: 2 }, pages: { right: .80, wrong: 3 }, layout: { right: .80, wrong: 5 } };

/** What an outcome did, as a list of { action, type, props }. */
function changes(out, { catalog, tree }) {
  if (out.kind === 'same') { // nothing to apply, so go by the words
    const set = Object.entries(catalog.settings ?? {}).flatMap(([name, { values }]) => values.filter(v => out.label.split('. ').includes(`Set ${name} to ${v}`)).map(value => ({ action: 'set', type: name, props: { value } })));
    if (set.length) return set;
    const head = [['Show ', 'add'], ['Change ', 'add'], ['Make bigger: ', 'bigger'], ['Make smaller: ', 'smaller'], ['Move to the top: ', 'first'], ['Move to the bottom: ', 'last']].find(([h]) => out.label.startsWith(h));
    if (!head) return [{ action: out.label === 'Make everything more compact' ? 'compact' : 'roomy' }];
    const rest = out.label.slice(head[0].length), type = Object.keys(catalog.widgets).filter(t => rest.startsWith(catalog.widgets[t].name ?? words(t))).sort((a, b) => b.length - a.length)[0], said = rest.split(', ').slice(1);
    return [{ action: head[1], type, props: Object.fromEntries(Object.entries(catalog.widgets[type].props).flatMap(([p, s]) => Array.isArray(s) ? s.filter(v => said.includes(words(String(v)))).map(v => [p, v]) : [])) }];
  }
  if (out.kind !== 'do') return [];
  if (out.undo) return [{ action: 'undo' }];
  if (out.go) return [{ action: 'go', type: out.go }];
  if (out.ops.some(op => ['pin', 'unpin', 'dock'].includes(op.op))) return out.ops.map(op => ({ action: op.op, type: op.page ?? op.side }));
  if (out.ops.every(op => op.op === 'setting')) return out.ops.map(op => ({ action: 'set', type: op.name, props: { value: op.value } }));
  const after = propose(catalog, [], out.ops, tree), done = new Map(), size = n => 'sml'.indexOf(n.size);
  if (!after.nodes.some(n => !n.side)) return [{ action: 'clear' }];
  for (const op of out.ops) {
    if (op.op === 'setting') { done.set('page' + op.name, { action: 'set', type: op.name, props: { value: op.value } }); continue; }
    if (op.op === 'density') { done.set('screen', { action: op.value === 'compact' ? 'compact' : 'roomy' }); continue; }
    const was = tree.nodes.find(n => n.id === op.id), now = after.nodes.find(n => n.id === op.id), node = now ?? was;
    const action = op.op === 'remove' ? 'remove' : op.op === 'move' ? op.after === 'start' ? 'first' : 'last' : op.op === 'resize' ? size(now) > size(was) ? 'bigger' : 'smaller' : 'add';
    done.set(action + op.id, { action, type: node.type, id: op.id, props: node.props });
  }
  return [...done.values()];
}

/** right, wrong, asked (offered guesses) or declined */
function judge(row, out, a, last) {
  const can = row.action !== 'other' && row.names[0] !== '?', did = changes(out, a);
  if (!did.length) return can ? out.kind === 'ask' ? 'asked' : 'declined' : 'right';
  if (!can || did.length > 1) return 'wrong';
  const [d] = did, action = row.action === 'change' ? 'add' : row.action;
  if (d.action !== action) return 'wrong';
  if (row.names[0] === '-') return 'right';
  if (row.names[0] === 'it') return d.id === last[0] || !d.id && d.type === a.tree.nodes.find(n => n.id === last[0]).type ? 'right' : 'wrong';
  return row.names.includes(d.type) && Object.entries(row.want ?? {}).every(([k, v]) => v === 'all' ? (d.props[k] ?? 'all') === 'all' : String(d.props[k]) === v) ? 'right' : 'wrong';
}

/** Answers that are right by construction, to test the scoring. */
const perfect = (row, a, last) => async (state, qs) => {
  if (!qs.intent) return {}; // the main answers say it all
  const pick = { intent: 'other' }, act = row.action === 'change' ? 'add' : row.action, node = a.tree.nodes.find(n => n.id === last[0]) ?? a.tree.nodes.find(n => row.names.includes(n.type) && Object.entries(row.want ?? {}).every(([k, v]) => String(n.props[k]) === v));
  if (['compact', 'roomy', 'undo', 'clear'].includes(act)) Object.assign(pick, { intent: 'screen', screen: act });
  else if (row.names[0] === '?') pick.intent = 'show';
  else if (act === 'add') { const type = node.type, value = Object.values(row.want ?? {}).find(v => `${type}: ${v}` in qs.widget.criteria) ?? Object.values(row.props).find(v => `${type}: ${v}` in qs.widget.criteria); Object.assign(pick, { intent: 'show', widget: value ? `${type}: ${value}` : type, target: node.id }); for (const [k, v] of Object.entries(row.props)) pick[`${type}.${k}`] = v; }
  else if (act !== 'other') Object.assign(pick, { intent: act, target: node.id });
  return Object.fromEntries(Object.entries(qs).map(([k, q]) => { if (q.type === 'noul') return [k, { type: 'noul', noul: .05 }]; const c = pick[k] in q.criteria ? pick[k] : ['(unsaid)', '(absent)', 'missing'].find(o => o in q.criteria) ?? Object.keys(q.criteria)[0]; return [k, { type: 'choice', choice: c, probabilities: { [c]: .95 } }]; }));
};

/** The name a widget goes by in labels, without its values. */
const changesName = (tree, id) => site.catalog.widgets[tree.nodes.find(n => n.id === id).type].name;

async function pool(items, f) { const out = []; let next = 0; await Promise.all(Array.from({ length: 6 }, async () => { while (next < items.length) { const i = next++; out[i] = await f(items[i]); } })); return out; }
const singles = (a, name) => pool(a.rows, async row => {
  const last = row.names[0] === 'it' ? [a.tree.nodes.find(n => Object.keys(row.props).every(p => p in n.props)).id] : [];
  const out = await interpret({ text: row.text, catalog: a.catalog, tree: a.tree, last, about: a.about }, dry ? perfect(row, a, last) : decide);
  return { name, text: row.text, can: row.action !== 'other' && row.names[0] !== '?', want: `${row.action} ${row.names}`, got: out.label ?? out.kind, verdict: judge(row, out, a, last) };
});
function report(name, rows, bar) {
  const can = rows.filter(r => r.can), n = v => rows.filter(r => r.verdict === v).length, right = can.filter(r => r.verdict === 'right').length, wrong = n('wrong'), pass = right >= bar.right * can.length && wrong <= bar.wrong;
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name.padEnd(34)} right ${right}/${can.length} (${(right / can.length * 100).toFixed()}%, needs ${bar.right * 100}%) | wrong ${wrong} (at most ${bar.wrong}) | offered guesses ${n('asked')} | declined ${n('declined')}`);
  for (const r of rows) if (r.verdict !== 'right') console.log(`        ${r.verdict.padEnd(8)} ${r.text.slice(0, 70).padEnd(70)} | want ${r.want} | got ${r.got}`);
  return pass;
}

const apps = Object.fromEntries(APPS.map(n => [n, app(`data/heldout/test_${n}.txt`)])), passed = [];
passed.push(report('three hidden apps', (await Promise.all(APPS.map(n => singles(apps[n], n)))).flat(), BAR.apps));
passed.push(report('shop, requests never used here', await singles(shop('dev', oldShop), 'shop'), BAR.shop));
const lines = readFileSync('data/several/test.txt', 'utf8').trim().split('\n').map(l => l.split('|'));
passed.push(report('several changes at once', await pool(lines, async ([name, list, text]) => {
  // What they ask to see isn't on the screen yet.
  const full = apps[name] ??= app(`data/heldout/test_${name}.txt`), want = list.split(' + ').sort(), a = { ...full, tree: { ...full.tree, nodes: full.tree.nodes.filter(n => !want.includes('add:' + n.type)) } }, out = dry ? null : await interpret({ text, catalog: a.catalog, tree: a.tree, about: a.about }, decide);
  const got = dry ? want : [...new Set(changes(out, a).map(c => `${c.action}:${c.type}`))].sort(), extra = got.filter(g => !want.includes(g));
  return { name, text, can: true, want: want.join(' + '), got: got.join(' + ') || out.kind, verdict: extra.length ? 'wrong' : got.length === want.length ? 'right' : got.length ? 'partly' : out.kind === 'ask' ? 'asked' : 'declined' };
}), BAR.several));
/* The website's dashboard as it is now, with requests written by someone who hadn't seen how it works. */
const shopPage = page => { const catalog = openPage(catalogs.before, page); return { catalog, tree: resolve(catalog, []).tree }; };
const site = { ...shopPage('overview'), about: 'Dashboard of an online shop' };
passed.push(report('the new demo', await pool(readFileSync('data/demo/test.txt', 'utf8').trim().split('\n').map(l => l.split('|')), async ([action, widget, value, text]) => {
  const types = widget.split('/'), want = { show: 'add', none: 'other' }[action] ?? action, can = action !== 'none', key = { Kpi: 'metric', TrendChart: 'metric', OrdersTable: 'status', TopProducts: 'by' };
  const out = dry ? null : await interpret({ text, ...site, place: 'start' }, decide), did = dry ? [] : changes(out, site), on = types.some(t => site.tree.nodes.some(n => n.type === t));
  let verdict;
  if (dry) verdict = 'right';
  else if (!did.length) verdict = can ? out.kind === 'ask' ? 'asked' : 'declined' : 'right';
  else if (!can || did.length > 1) verdict = 'wrong';
  else if (action === 'theme' || action === 'period') verdict = did[0].action === 'set' && did[0].type === action && did[0].props.value === value ? 'right' : 'wrong';
  else verdict = (did[0].action === want || !on && did[0].action === 'add') && (widget === '-' || types.includes(did[0].type)) && (value === '-' || (did[0].props[key[did[0].type]] ?? (did[0].type === 'OrdersTable' ? 'all' : undefined)) === value) ? 'right' : 'wrong';
  return { name: 'demo', text, can, want: `${action} ${widget} ${value}`, got: out?.label ?? out?.kind, verdict };
}), BAR.demo));
/* A second request, right after something was added. These were used to fix a mistake, so they only guard against it coming back. */
passed.push(report('follow-up requests', await pool(readFileSync('data/demo/followups.txt', 'utf8').trim().split('\n').slice(1).map(l => l.split('|')), async ([type, text, want]) => {
  const tree = propose(site.catalog, [], [{ op: 'insert', id: 'new', type, after: 'start' }]), out = dry ? null : await interpret({ text, ...site, tree, last: ['new'], place: 'start' }, decide);
  const verdict = dry ? 'right' : want === 'none' ? out.kind === 'do' ? 'wrong' : 'right' : out.kind === 'do' ? out.ops.every(op => op.id === want) ? 'right' : 'wrong' : out.kind === 'same' ? out.label.endsWith(changesName(tree, want)) ? 'right' : 'wrong' : out.kind === 'ask' ? 'asked' : 'declined';
  return { name: 'follow-up', text, can: true, want, got: out?.label ?? out?.kind, verdict };
}), BAR.followups));
/* Pages and the sidebar, with requests written by someone who hadn't seen how it works. */
passed.push(report('pages and the sidebar', await pool(readFileSync('data/demo/pages.txt', 'utf8').trim().split('\n').map(l => l.split('|')), async ([on, action, what, text]) => {
  const here = shopPage(on), out = dry ? null : await interpret({ text, ...here, about: site.about, place: 'start' }, decide), did = dry || out.kind === 'same' ? [] : changes(out, here), [d] = did;
  const right = action === 'locked' ? out?.kind === 'cant' && out.reason === 'locked' : did.length === 1 && (action === 'theme' ? d.type === 'theme' && d.props.value === what : action === 'widget' ? !['go', 'pin', 'unpin', 'dock'].includes(d.action) : d.action === action && d.type === what) || ['widget', 'locked'].includes(action) && out?.kind === 'same' || action === 'theme' && out?.kind === 'same' && out.label === `Set theme to ${what}`;
  return { name: 'pages', text, can: true, want: `${action} ${what} on ${on}`, got: out?.label ?? out?.reason ?? out?.kind, verdict: dry || right ? 'right' : did.length ? 'wrong' : out.kind === 'ask' ? 'asked' : 'declined' };
}), BAR.pages));
/* Where tiles go, how wide they are, and the order of the pages, with requests written by someone who hadn't seen how it works. */
const tile = (id, type, props) => ({ op: 'insert', id, type, ...(props && { props }) }), WIDTH = { s: 3, m: 6, l: 12 };
const tiled = [{ id: 'a', base: 1, why: 'x', page: 'home', ops: [...['overview', 'orders', 'stock', 'marketing'].map(page => ({ op: 'pin', page })), tile('rev', 'Kpi', { metric: 'revenue' }), tile('best', 'TopProducts'), tile('chart', 'TrendChart', { metric: 'orders' }), tile('map', 'WorldMap'), tile('low', 'LowStock'), tile('list', 'OrdersTable')] }];
const cells = ns => { const g = []; return Object.fromEntries(ns.map(n => { for (let r = 0; ; r++) { g[r] ??= Array(12).fill(0); for (let c = 0; c + WIDTH[n.size] <= 12; c++) if (!g[r].slice(c, c + WIDTH[n.size]).some(Boolean)) { g[r].fill(1, c, c + WIDTH[n.size]); return [n.id, [r, c]]; } } })); };
passed.push(report('places, sizes and the order of pages', await pool(readFileSync('data/demo/layout.txt', 'utf8').trim().split('\n').map(l => l.split('|')), async ([action, a, detail, text]) => {
  const catalog = openPage(catalogs[1], 'home'), wants = { quarter: 's', half: 'm', full: 'l' }[detail], down = detail === 'down' || detail === 'quarter';
  // Something to make smaller has to be larger first.
  const deltas = action === 'size' && down ? [...tiled, { id: 'b', base: 1, why: 'x', page: 'home', ops: [{ op: 'resize', id: a, size: 'l' }] }] : tiled, { tree } = resolve(catalog, deltas);
  if (dry) return { name: 'layout', text, can: true, want: '', got: '', verdict: 'right' };
  const out = await interpret({ text, catalog, tree, last: [], about: site.about, place: 'start' }, decide), after = out.kind === 'do' && out.ops.length ? propose(catalog, deltas, out.ops) : tree;
  const nodes = t => t.nodes.filter(n => !n.side), was = nodes(tree), now = nodes(after), at = cells(now), size = t => t.nodes.find(n => n.id === a)?.size, new_ = { '+reviews': 'Reviews', '+goal': 'Goal', '+refunds': 'Kpi' }[a];
  const x = at[new_ ? now.find(n => n.type === new_ && !was.some(w => w.id === n.id))?.id : a], y = at[detail], ids = list => list.map(n => n.id);
  const right = action === 'pills' ? after.pills.join(' ') === detail : action === 'size' ? wants ? size(after) === wants : 'sml'.indexOf(size(after)) - 'sml'.indexOf(size(tree)) === (down ? -1 : 1)
    : action === 'swap' ? ids(now).indexOf(a) === ids(was).indexOf(detail) && ids(now).indexOf(detail) === ids(was).indexOf(a) : !!x && !!y && { beside: x[0] === y[0], above: x[0] < y[0], below: x[0] > y[0], left: x[0] === y[0] && x[1] < y[1] }[action];
  return { name: 'layout', text, can: true, want: `${action} ${a} ${detail}`, got: out.label ?? out.kind, verdict: right && (out.kind === 'do' || out.kind === 'same') ? 'right' : out.kind === 'do' ? 'wrong' : out.kind === 'ask' ? 'asked' : 'declined' };
}), BAR.layout));
const old = await singles(shop('test', oldShop), 'shop'); report('for information: shop, seen before', old, BAR.shop);
if (times.length) { times.sort((x, y) => x - y); console.log(`${times[times.length >> 1].toFixed()} ms median a call, ${times[Math.floor(times.length * .95)].toFixed()} ms 95th; ${(tokens.reduce((x, y) => x + y, 0) / tokens.length).toFixed()} tokens; ${used().toFixed()} neurons used today`); }
console.log(passed.every(Boolean) ? 'RESULT: good enough to release' : 'RESULT: not good enough to release');
