/* Scores requests that ask for several things at once.

     node several.mjs dev small      practice requests, with the small model: free
     node several.mjs dev clef       the same with Clef, which needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID
     node several.mjs test clef      the hidden exam: look at the score once, never at the lines */
import { existsSync, readFileSync } from 'node:fs';

import { propose } from '../malleabo/packages/core/dist/index.js';
import { app, asker, used } from './tests.js';

const { interpret, LIMITS, smallModel } = await import(process.env.AI ?? '../malleabo/packages/ai/dist/index.js');

const [part = 'dev', kind = 'small', ...flags] = process.argv.slice(2), file = readFileSync('../malleabo/packages/small/model.bin');
const small = smallModel(file.buffer.slice(file.byteOffset, file.byteOffset + file.length)), decide = kind === 'small' ? small.decide : asker('clef-flash', Number(process.env.NEURONS ?? 9300)), limits = kind === 'small' ? { act: .5, ask: .3 } : LIMITS;
const apps = {}, find = n => apps[n] ??= app(['test', 'dev'].map(p => `data/heldout/${p}_${n}.txt`).find(p => existsSync(p)));

/** What changed on the screen, as `action:Widget`. */
function changes(out, { catalog, tree }) {
  if (out.kind !== 'do' || out.undo || out.go) return out.kind === 'do' ? ['other'] : [];
  const after = propose(catalog, [], out.ops, tree), size = n => 'sml'.indexOf(n.size), got = new Set();
  for (const op of out.ops) {
    const was = tree.nodes.find(n => n.id === op.id), now = after.nodes.find(n => n.id === op.id), type = (now ?? was)?.type; if (!type) { got.add(op.op); continue; }
    got.add(`${op.op === 'remove' ? 'remove' : op.op === 'move' ? op.after === 'start' ? 'first' : 'last' : op.op === 'resize' ? size(now ?? was) > size(was) ? 'bigger' : 'smaller' : 'add'}:${type}`);
  }
  return [...got];
}
const rows = readFileSync(`data/several/${part}.txt`, 'utf8').trim().split('\n').map(l => l.split('|')), count = { right: 0, partly: 0, wrong: 0, nothing: 0 }; let calls = 0;
for (const [n, list, text] of rows) {
  // What they ask to see isn't there yet. Everything else is.
  const want = list.split(' + '), full = find(n), a = { ...full, tree: { ...full.tree, nodes: full.tree.nodes.filter(x => !want.includes('add:' + x.type)) } }; let mine = 0, out;
  try { out = await interpret({ text, catalog: a.catalog, tree: a.tree, about: a.about }, (...x) => { mine++; return decide(...x); }, limits); } catch (e) { if (e.constructor.name !== 'Beyond') throw e; out = { kind: 'cant' }; }
  calls += mine;
  const got = changes(out, a), extra = got.filter(g => !want.includes(g)), after = out.ops ? propose(a.catalog, [], out.ops, a.tree).nodes : a.tree.nodes;
  // "departures at the top", when they are there already, changes nothing.
  const there = w => !out.unsure && (w === 'first:' + after[0]?.type || w === 'last:' + after.at(-1)?.type), missing = want.filter(w => !got.includes(w) && !there(w));
  const verdict = extra.length ? 'wrong' : !missing.length ? 'right' : got.length ? 'partly' : 'nothing'; count[verdict]++;
  if (flags.includes('--errors') && verdict !== 'right') console.log(`${verdict.padEnd(8)}${text}\n        want ${want.join(' + ')}\n        got  ${got.join(' + ') || out.kind}${out.unsure ? `   unsure: ${out.unsure.join(' | ')}` : ''}`);
}
console.log(`${part}, ${kind}: right ${count.right}/${rows.length} (${(count.right / rows.length * 100).toFixed()}%) | partly ${count.partly} | wrong ${count.wrong} | nothing ${count.nothing} | ${(calls / rows.length).toFixed(1)} calls each${kind === 'small' ? '' : ` | ${used().toFixed()} neurons used today`}`);
