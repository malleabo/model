/* Scores requests to the website's demo, the way the website works.

     node demo.mjs dev --small --errors   practice, with the small model first and Clef after it, as on the website
     node demo.mjs dev --errors           with Clef alone
     node demo.mjs test2 --small          the hidden exam: look at the score once, never at the lines
     node demo.mjs brief                  what the people writing requests may know

   Clef needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID. A line is screen|action|widget|value|request. */
import { readFileSync } from 'node:fs';
import { openPage, propose, resolve } from '../malleabo/packages/core/dist/index.js';
import { catalogs } from '../website/public/shop.js';
import { asker, used } from './tests.js';

/* Set on 26 December 2026, before the exam was run. */
const BAR = { right: .80, wrong: .06 };
const KEY = { Kpi: 'metric', TrendChart: 'metric', OrdersTable: 'status', TopProducts: 'by' }, SETTINGS = ['theme', 'period'];
/** The three screens they start from. The visitor's own page starts out empty. */
const home = openPage(catalogs[1], 'home'), empty = resolve(home, []).tree, tile = (id, type, size, props) => ({ op: 'insert', id, type, size, ...(props && { props }) });
const full = openPage(catalogs.before, 'overview');
export const SCREENS = {
  empty: { catalog: home, tree: empty },
  few: { catalog: home, tree: propose(home, [], [tile('rev', 'Kpi', 's', { metric: 'revenue' }), tile('best', 'TopProducts', 'm'), tile('chart', 'TrendChart', 'm', { metric: 'visits' }), tile('voices', 'Reviews', 'm'), tile('goal', 'Goal', 's')], empty) },
  full: { catalog: full, tree: resolve(full, []).tree },
};
const [part = 'dev', ...flags] = process.argv.slice(2);
if (part === 'brief') {
  for (const [name, { tree }] of Object.entries(SCREENS)) console.log(`Screen "${name}": ${tree.nodes.filter(n => !n.side).map(n => `${n.type}${n.props[KEY[n.type]] ? ` (${n.props[KEY[n.type]]})` : ''}`).join(', ') || 'nothing on it yet'}. Theme ${tree.settings.theme}, period ${tree.settings.period}.`);
  console.log('\nWidgets:'); for (const [t, d] of Object.entries(home.widgets)) if (!d.sides) console.log(`- ${t} ("${d.name ?? t}"): ${d.about}${Object.entries(d.props).filter(([, s]) => Array.isArray(s)).map(([p, s]) => `\n    ${p}: ${s.map(v => `${v}${d.meanings?.[p]?.[v] ? ` = ${d.meanings[p][v]}` : ''}`).join('; ')}`).join('')}`);
  console.log('\nSettings of the page:'); for (const [n, s] of Object.entries(home.settings)) console.log(`- ${n}: ${s.values.join(', ')}`);
  process.exit();
}
const { interpret, smallModel, trySmall } = await import(process.env.AI ?? '../malleabo/packages/ai/dist/index.js');
const decide = asker('clef-flash', Number(process.env.NEURONS ?? 9300)), file = readFileSync('../website/public/small.bin'), small = flags.includes('--small') && smallModel(file.buffer.slice(file.byteOffset, file.byteOffset + file.length));
/** The old set has no screens: it was written for the full one. */
const rows = part === 'seen' ? readFileSync('data/demo/test.txt', 'utf8').trim().split('\n').map(l => ['full', ...l.split('|')]) : readFileSync(`data/demo/${part}.txt`, 'utf8').trim().split('\n').map(l => l.split('|'));

/** right, wrong, asked or declined. Goes by what the screen looks like afterwards, so what was there already counts. */
export function judge(out, { catalog, tree }, action, widget, value) {
  const none = out.kind === 'do' || out.kind === 'same' ? 'wrong' : out.kind === 'ask' ? 'asked' : 'declined', ok = yes => yes ? 'right' : none;
  if (action === 'none') return out.kind === 'do' || out.kind === 'same' ? 'wrong' : 'right';
  if (action === 'undo') return ok(out.undo);
  if (out.kind !== 'do' && out.kind !== 'same' || out.undo) return none;
  const ops = out.ops ?? [], after = ops.length ? propose(catalog, [], ops, tree) : tree, on = t => t.nodes.filter(n => !n.side), was = on(tree), now = on(after), side = after.nodes.length - now.length === tree.nodes.length - was.length;
  if (out.go || !side && action !== 'clear' || ops.some(o => ['pin', 'unpin', 'dock'].includes(o.op))) return 'wrong';
  if (action === 'clear') return ok(!now.length);
  if (SETTINGS.includes(action)) return ok(String(after.settings[action]) === value && ops.every(o => o.op === 'setting' && o.name === action));
  if (action === 'compact' || action === 'roomy') return ok(ops.every(o => o.op === 'density') && (ops.length ? (after.density === 'compact') === (action === 'compact') : /compact/.test(out.label) === (action === 'compact')));
  const types = widget.split('/'), fits = n => types.includes(n.type) && (value === '-' || !KEY[n.type] || String(n.props[KEY[n.type]] ?? catalog.widgets[n.type].defaults[KEY[n.type]]) === value), rank = n => 'sml'.indexOf(n.size);
  const touched = new Set(ops.flatMap(o => 'id' in o ? [o.id] : [])), stray = [...touched].some(id => { const n = now.find(x => x.id === id) ?? was.find(x => x.id === id); return n && !types.includes(n.type); });
  if (stray || !ops.length && action !== 'show' && !['first', 'last', 'bigger', 'smaller'].includes(action)) return 'wrong';
  const node = now.find(n => fits(n) && (!touched.size || touched.has(n.id))) ?? (!touched.size ? now.find(fits) : undefined), old = was.find(n => n.id === node?.id);
  if (action === 'remove') return ok(now.length < was.length && now.length === was.length - ops.length);
  if (!node || now.length < was.length) return 'wrong';
  // Naming what is there already is only right if that is what the answer says.
  if (!ops.length) return ok(out.label.includes((catalog.widgets[node.type].name ?? node.type.replace(/(?<=[a-z0-9])(?=[A-Z])/g, ' ').toLowerCase())));
  if (action === 'show') return ok(true);
  if (action === 'first') return ok(now[0] === node); if (action === 'last') return ok(now.at(-1) === node);
  if (action === 'bigger') return ok(old ? rank(node) > rank(old) : node.size === 'l'); return ok(old ? rank(node) < rank(old) : node.size === 's');
}
const got = { right: 0, wrong: 0, asked: 0, declined: 0 }, by = {}, lines = []; let calls = 0, next = 0, alone = 0;
await Promise.all(Array.from({ length: 6 }, async () => { while (next < rows.length) {
  const i = next++, [screen, action, widget, value, text] = rows[i], a = SCREENS[screen], request = { text, ...a, about: 'Dashboard of an online shop', place: 'start' }, first = small && await trySmall(request, small);
  const out = first || await interpret(request, (...x) => { calls++; return decide(...x); }), v = judge(out, a, action, widget, value);
  if (first) alone++; got[v]++; for (const k of [screen, action]) (by[k] ??= [0, 0])[v === 'right' ? 0 : 1]++;
  if (v !== 'right') lines[i] = `${(first ? v + '*' : v).padEnd(9)} ${screen.padEnd(6)}${text}\n                want ${action} ${widget} ${value} | got ${out.kind} ${out.label ?? out.reason ?? out.options.map(o => `${o.label} ${o.p.toFixed(2)}`).join(' / ')}`;
} }));
if (flags.includes('--errors')) { if (part === 'test2') throw Error('not for the exam'); console.log(lines.filter(Boolean).join('\n')); }
console.log(`${part}${small ? ', as on the site' : ', Clef alone'}: right ${got.right}/${rows.length} (${(got.right / rows.length * 100).toFixed()}%) | wrong ${got.wrong} | asked ${got.asked} | declined ${got.declined} | ${(calls / rows.length).toFixed(2)} calls each${small ? ` | ${alone} by the small model` : ''} | ${used().toFixed()} neurons today`);
if (!flags.includes('--brief')) console.log(Object.entries(by).map(([k, [r, w]]) => `${k} ${r}/${r + w}`).join(', '));
if (part === 'test2') console.log(got.right >= BAR.right * rows.length && got.wrong <= BAR.wrong * rows.length ? 'PASS' : 'FAIL');
