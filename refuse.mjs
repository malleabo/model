/* Scores telling apart what a dashboard can show and what it can't: jobs, reasons, and things it doesn't have.

     node refuse.mjs dev small      practice requests, with the small model: free
     node refuse.mjs dev clef       the same with Clef, which needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID
     node refuse.mjs test clef      the hidden exam: look at the score once, never at the lines

   Offering a button is fine for "why" and never counts as acting. */
import { existsSync, readFileSync } from 'node:fs';
import { app, asker, used } from './tests.js';

const { interpret, LIMITS, smallModel } = await import(process.env.AI ?? '../malleabo/packages/ai/dist/index.js');
const [part = 'dev', kind = 'small', ...flags] = process.argv.slice(2), file = readFileSync('../malleabo/packages/small/model.bin');
const small = smallModel(file.buffer.slice(file.byteOffset, file.byteOffset + file.length)), decide = kind === 'small' ? small.decide : asker('clef-flash', Number(process.env.NEURONS ?? 9300)), limits = kind === 'small' ? { act: .5, ask: .3 } : LIMITS;
const apps = {}, find = n => apps[n] ??= app(['test', 'dev'].map(p => `data/heldout/${p}_${n}.txt`).find(p => existsSync(p)));
const rows = readFileSync(`data/refuse/${part}.txt`, 'utf8').trim().split('\n').map(l => l.split('|')), count = {};

for (const [n, want, text] of rows) {
  const a = find(n), can = want in a.catalog.widgets; let out;
  // Nothing is on the screen yet, so showing something always changes it.
  try { out = await interpret({ text, catalog: a.catalog, tree: { ...a.tree, nodes: [] }, about: a.about }, decide, limits); } catch (e) { if (e.constructor.name !== 'Beyond') throw e; out = { kind: 'cant', reason: 'passed on' }; }
  const types = os => [...new Set(os.flatMap(op => op.op === 'insert' ? [op.type] : [op.op]))], did = out.kind === 'do' ? types(out.ops) : [], offers = out.kind === 'ask' ? types(out.options.flatMap(o => o.ops)) : [];
  const verdict = can ? did.length ? did.length === 1 && did[0] === want ? 'right' : 'other widget' : offers.includes(want) ? 'offered' : 'refused' : did.length ? 'acted' : offers.length ? 'offered' : 'declined';
  const c = count[can ? 'widget' : want] ??= {}; c[verdict] = (c[verdict] ?? 0) + 1;
  if (flags.includes('--errors') && !['right', 'declined'].includes(verdict) && !(verdict === 'offered' && want === 'why')) console.log(`${verdict.padEnd(13)}${text}\n             want ${want} | got ${out.label ?? out.options?.map(o => o.label).join(' / ') ?? out.reason}`);
}
console.log(`${part}, ${kind}${kind === 'small' ? '' : `, ${used().toFixed()} neurons used today`}`); console.table(count);
