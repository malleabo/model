/* Scores requests about pages and the sidebar.

     node pages.mjs dev --errors     practice requests, with Clef: needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID
     node pages.mjs seen             the 48 that final.js asks
     node pages.mjs test             the hidden exam: look at the score once, never at the lines

   A line is app|page that is open|action|what|request. */
import { readFileSync } from 'node:fs';
import { propose } from '../malleabo/packages/core/dist/index.js';
import { open } from './data/pages/apps.mjs';
import { asker, times, used } from './tests.js';

const { interpret } = await import(process.env.AI ?? '../malleabo/packages/ai/dist/index.js');
const [part = 'dev', ...flags] = process.argv.slice(2), decide = asker('clef-flash', Number(process.env.NEURONS ?? 9300));
/* Set on 26 December 2026, before the exam was run. */
const BAR = { right: .80, wrong: .06 };
const rows = part === 'seen' ? readFileSync('data/demo/pages.txt', 'utf8').trim().split('\n').map(l => ['shop', ...l.split('|')]) : readFileSync(`data/pages/${part}.txt`, 'utf8').trim().split('\n').map(l => l.split('|'));

/** right, wrong, asked or declined */
function judge(out, { catalog, tree }, action, what) {
  const ops = out.kind === 'do' ? out.ops : [], nav = ops.filter(o => ['pin', 'unpin'].includes(o.op)), did = out.kind === 'do', none = did ? 'wrong' : out.kind === 'ask' ? 'asked' : 'declined';
  if (action === 'go') return out.go === what || out.kind === 'same' && catalog.page === what ? 'right' : none;
  if (action === 'none') return did ? 'wrong' : 'right';
  if (action === 'locked') return out.kind === 'cant' && out.reason === 'locked' || out.kind === 'same' ? 'right' : none;
  if (action === 'theme') return (did || out.kind === 'same') && out.label === `Set theme to ${what}` ? 'right' : none;
  if (action === 'widget') return out.kind === 'same' || did && !out.go && !nav.length && !ops.some(o => o.op === 'dock') ? 'right' : none;
  const pills = did && !out.undo ? propose(catalog, [], ops, tree).pills : tree.pills;
  if (out.go || ops.length !== nav.length) return 'wrong';
  const good = out.kind === 'same' || did ? { pin: pills.includes(what), unpin: !pills.includes(what), first: pills[0] === what, last: pills.at(-1) === what }[action] : false, others = tree.pills.filter(p => p !== what).join() === pills.filter(p => p !== what).join();
  return good && others ? 'right' : none;
}
const got = { right: 0, wrong: 0, asked: 0, declined: 0 }, by = {}; let calls = 0, next = 0; const lines = [];
await Promise.all(Array.from({ length: 6 }, async () => { while (next < rows.length) {
  const i = next++, [app, on, action, what, text] = rows[i], a = open(app, on), out = await interpret({ text, ...a, place: 'start' }, (...x) => { calls++; return decide(...x); }), v = judge(out, a, action, what);
  got[v]++; for (const k of [app, action]) (by[k] ??= [0, 0])[v === 'right' ? 0 : 1]++;
  if (v !== 'right') lines[i] = `${v.padEnd(9)}${`${app}/${on}`.padEnd(22)}${text}\n         want ${action} ${what} | got ${out.kind} ${out.label ?? out.reason ?? out.options.map(o => `${o.label} ${o.p.toFixed(2)}`).join(' / ')}`;
} }));
if (flags.includes('--errors')) { if (part === 'test') throw Error('not for the exam'); console.log(lines.filter(Boolean).join('\n')); }
console.log(`${part}: right ${got.right}/${rows.length} (${(got.right / rows.length * 100).toFixed()}%) | wrong ${got.wrong} | asked ${got.asked} | declined ${got.declined} | ${(calls / rows.length).toFixed(2)} calls each | ${used().toFixed()} neurons today`);
console.log(Object.entries(by).map(([k, [r, w]]) => `${k} ${r}/${r + w}`).join(', '));
if (part === 'test') console.log(got.right >= BAR.right * rows.length && got.wrong <= BAR.wrong * rows.length ? 'PASS' : 'FAIL');
