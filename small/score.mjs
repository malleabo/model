/* Scores a packed model the way it is used: through the real @malleabo/ai package, on the real screens.

     node small/score.mjs out/small/shop.bin shop dev      picks the cutoff for the demo shop
     node small/score.mjs out/small/shop.bin shop test 0.6 the final exam: look once
     node small/score.mjs out/small/general.bin apps dev   nine apps it never trained on
     node small/score.mjs out/small/general.bin apps test 0.6

   Add --clef to put the same requests to Clef as well, and see what a visitor gets from both together.

   "Handled" means it did what was asked without needing the hosted model. */
import { readFileSync, readdirSync } from 'node:fs';
import { interpret, smallModel } from '../../malleabo/packages/ai/dist/index.js';
import { openPage, propose, resolve } from '../../malleabo/packages/core/dist/index.js';
import { catalogs } from '../../website/public/shop.js';
import { app, asker } from '../tests.js';

const [file, set, part, fixed, ...flags] = process.argv.slice(2), f = readFileSync(file), model = smallModel(f.buffer.slice(f.byteOffset, f.byteOffset + f.length)), times = [];

const kept = new Map(), decide = (state, questions) => { const key = JSON.stringify([state, questions]); if (!kept.has(key)) kept.set(key, model.decide(state, questions)); return kept.get(key); };
/** What it would do, and how sure it is. Null if it hands over whatever the cutoff. */
async function hear(request) {
  let asked = 0; const t = performance.now();
  try {
    const out = await interpret(request, (...a) => { asked++; return decide(...a); }, { act: .02, ask: .02 }); times.push(performance.now() - t);
    // "same" doesn't say how sure it is, so ask again until it no longer dares.
    let p = out.p ?? 0; if (out.kind === 'same') for (p = .02; p < 1; p += .02) if ((await interpret(request, decide, { act: p, ask: p })).kind !== 'same') break;
    return out.kind === 'do' && !out.unsure || out.kind === 'same' ? { out, p: asked ? p : 1, free: !asked } : null;
  } catch (e) { if (e.constructor.name !== 'Beyond') throw e; return null; }
}
const words = s => s.replace(/(?<=[a-z0-9])(?=[A-Z])/g, ' ').replace(/[_-]/g, ' ').toLowerCase();
/** What changed, as `action:Widget=value`. */
function changes({ kind, label, ops = [], undo, go }, { catalog, tree }) {
  if (undo) return [{ a: 'undo' }];
  if (go !== undefined) return [{ a: 'page' }];
  if (kind === 'same') return label.split('. ').map(l => {
    const [, head] = /^(Show|Change|Make bigger:|Make smaller:|Move to the top:|Move to the bottom:|Set|Make everything more compact|Give everything)/.exec(l) ?? []; if (!head) return { a: 'page' };
    if (head === 'Set') return { a: l.includes('theme') ? 'theme' : 'period', v: l.split(' to ')[1] }; if (/everything/.test(head)) return { a: /compact/.test(head) ? 'compact' : 'roomy' };
    const rest = l.slice(head.length).trim(), type = Object.keys(catalog.widgets).filter(t => rest.startsWith(catalog.widgets[t].name ?? words(t))).sort((x, y) => (catalog.widgets[y].name ?? words(y)).length - (catalog.widgets[x].name ?? words(x)).length)[0], said = rest.split(', ').slice(1);
    return { a: { Show: 'show', Change: 'show', 'Make bigger:': 'bigger', 'Make smaller:': 'smaller', 'Move to the top:': 'first', 'Move to the bottom:': 'last' }[head], t: type, props: Object.fromEntries(Object.entries(catalog.widgets[type].props).flatMap(([p, s]) => Array.isArray(s) ? s.filter(v => said.includes(words(String(v)))).map(v => [p, v]) : [])) };
  });
  if (ops.some(op => ['pin', 'unpin', 'dock'].includes(op.op))) return [{ a: 'page' }];
  const after = propose(catalog, [], ops, tree), out = new Map(), size = n => 'sml'.indexOf(n.size), page = t => t.nodes.filter(n => !n.side);
  if (!page(after).length && page(tree).length > 1) return [{ a: 'clear' }];
  for (const op of ops) {
    if (op.op === 'setting') { out.set(op.name, { a: op.name, v: String(op.value) }); continue; }
    if (op.op === 'density') { out.set('density', { a: op.value === 'compact' ? 'compact' : 'roomy' }); continue; }
    const was = tree.nodes.find(n => n.id === op.id), now = after.nodes.find(n => n.id === op.id); if (!was && !now) continue; // came and went
    const a = op.op === 'remove' ? 'remove' : op.op === 'move' ? op.after === 'start' ? 'first' : 'last' : op.op === 'resize' ? size(now ?? was) > size(was ?? now) ? 'bigger' : 'smaller' : op.op === 'insert' && op.after === 'start' && flags.includes('--top') ? 'first' : 'show';
    if (a === 'show' && out.has('show' + op.id)) continue; out.set(a + op.id, { a, t: (now ?? was).type, id: op.id, props: (now ?? was).props });
  }
  return [...out.values()];
}

const rows = [], add = async (name, text, request, right, can) => { const h = await hear(request), did = h ? changes(h.out, request) : null; let clef; if (flags.includes('--clef')) { const o = await interpret(request, asker('clef-flash', 30000)); clef = { ...o, right: ['do', 'same'].includes(o.kind) && !!right(changes(o, request), o), acted: ['do', 'same'].includes(o.kind) }; } rows.push({ name, clef, text, can, p: h?.p ?? 0, free: h?.free, right: !!did && right(did, h.out), got: h ? h.out.label : 'hands over' }); };
if (set === 'apps') {
  const files = part === 'dev' ? [...readdirSync('data/heldout').filter(n => n.startsWith('dev_')), 'test_blood.txt', 'test_freelance.txt', 'test_newsroom.txt'] : ['test_marina.txt', 'test_auction.txt', 'test_wind.txt'];
  for (const n of files) {
    const a = app('data/heldout/' + n);
    for (const row of a.rows) {
      const it = row.names[0] === 'it', last = it ? [a.tree.nodes.find(x => Object.keys(row.props).every(p => p in x.props)).id] : [], act = { add: 'show', change: 'show' }[row.action] ?? row.action, can = row.action !== 'other' && row.names[0] !== '?';
      await add(n, row.text, { text: row.text, catalog: a.catalog, tree: a.tree, last, about: a.about }, did => can && did.length === 1 && did[0].a === act && (it ? did[0].id === last[0] || !did[0].id && did[0].t === a.tree.nodes.find(x => x.id === last[0]).type : row.names.includes(did[0].t)), can);
    }
  }
} else {
  // A visitor's own page with one of everything on it, so there is something to remove or move.
  const catalog = openPage(catalogs[1], 'home'), key = { Kpi: 'metric', TrendChart: 'metric', OrdersTable: 'status', TopProducts: 'by' }, types = Object.keys(catalog.widgets).filter(t => !catalog.widgets[t].sides);
  const full = [{ id: 'a', base: 1, why: 'x', page: 'home', ops: ['revenue', 'visits'].map(m => ({ op: 'insert', id: 'n' + m, type: 'Kpi', props: { metric: m } })).concat(types.filter(t => t !== 'Kpi').map((t, i) => ({ op: 'insert', id: 'w' + i, type: t, ...(!i && { size: 'm' }) }))) }];
  for (const line of readFileSync(new URL(`./data/shop/${part}.txt`, import.meta.url), 'utf8').trim().split('\n')) {
    const at = line.indexOf('|'), text = line.slice(at + 1), wants = line.slice(0, at).split(' + ').map(w => { const [a, ...r] = w.trim().split(':'), [t, v] = r.join(':').split('='); return { a, t, v }; }), can = !['missing', 'none'].includes(wants[0].a);
    // Something has to be there to be removed, and must be missing to be added.
    const needs = wants.flatMap(w => ['remove', 'bigger', 'smaller', 'first', 'last'].includes(w.a) && w.t !== 'it' ? w.t.split('/').map(t => [t, w.v]) : []), extra = needs.filter(([t, v]) => v && key[t] && !(t === 'Kpi' && ['revenue', 'visits'].includes(v))).map(([t, v], i) => ({ op: 'insert', id: 'x' + i, type: t, props: { [key[t]]: v } }));
    const deltas = extra.length ? [...full, { id: 'b', base: 1, why: 'x', page: 'home', ops: extra }] : full, { tree } = resolve(catalog, deltas), last = wants.some(w => w.t === 'it') ? ['nvisits'] : [];
    const fits = (w, d) => w.a === d.a && (w.a === 'theme' || w.a === 'period' ? w.t === d.v : !w.t || (w.t === 'it' ? !d.id || last.includes(d.id) : w.t.split('/').includes(d.t) && (!w.v || !key[d.t] || String(d.props?.[key[d.t]] ?? 'all') === w.v)));
    await add('shop', text, { text, catalog, tree, last, place: 'start', about: 'Dashboard of an online shop' }, did => can && did.length === wants.length && wants.every(w => did.some(d => fits(w, d))), can);
  }
}
const tally = c => { const acted = rows.filter(r => r.p >= c), right = acted.filter(r => r.right).length; return [right, acted.length - right]; }, can = rows.filter(r => r.can).length, cuts = Array.from({ length: 98 }, (_, i) => (i + 2) / 100);
const best = share => cuts.map(c => [c, ...tally(c)]).filter(([, , w]) => w <= share * rows.length).sort((a, b) => b[1] - a[1] || b[0] - a[0])[0];
const say = (label, c, [right, wrong]) => console.log(`${label.padEnd(22)} at ${c}: handled ${right} of ${can} (${Math.round(right / can * 100)}%), wrong ${wrong} of ${rows.length}, handed over ${rows.length - right - wrong}`);
console.log(`${rows.length} requests, ${can} doable. Exact rules alone: ${rows.filter(r => r.free && r.right).length} right, ${rows.filter(r => r.free && !r.right).length} wrong`);
if (fixed && !fixed.startsWith('--')) say(part, +fixed, tally(+fixed)); else for (const s of [.01, .02, .03, .04]) { const b = best(s); if (b) say(`at most ${s * 100}% wrong`, b[0], [b[1], b[2]]); }
times.sort((a, b) => a - b); console.log(`${times[times.length >> 1].toFixed(1)} ms median, ${times[Math.floor(times.length * .95)].toFixed(1)} ms at the 95th percentile`);
if (process.argv.includes('--errors')) for (const r of rows.sort((a, b) => b.p - a.p)) if (r.p && !r.right) console.log(r.p.toFixed(2), r.text.slice(0, 70).padEnd(70), '->', r.got);

if (flags.includes('--clef')) {
  const cut = +fixed, both = r => r.p >= cut ? { right: r.right, acted: true } : r.clef, count = f => { const a = rows.map(f); return `right ${a.filter(x => x.right).length} of ${can}, wrong ${a.filter(x => x.acted && !x.right).length} of ${rows.length}`; };
  console.log(`Clef alone:             ${count(r => r.clef)}\nSmall model, then Clef: ${count(both)}, with ${rows.filter(r => r.p < cut).length} of ${rows.length} requests sent to Clef`);
  const mine = rows.filter(r => r.p >= cut && !r.right); console.log(`Of the ${mine.length} the small model got wrong, Clef got ${mine.filter(r => r.clef.right).length} right`);
}
