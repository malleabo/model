/* Writes the demo shop's catalog in the training format, from the website's own code. */
import { writeFileSync } from 'node:fs';
import { catalogs } from '../../website/public/shop.js';
const out = ['# Dashboard of an online shop'];
for (const [type, d] of Object.entries(catalogs[1].widgets)) {
  if (d.sides) continue;
  out.push(`W ${type}: ${d.about}`, `T ${type}: ${d.name}`);
  for (const [prop, spec] of Object.entries(d.props)) { out.push(`P ${type}.${prop}: ${spec.join(', ')}`); for (const [v, m] of Object.entries(d.meanings?.[prop] ?? {})) out.push(`M ${type}.${prop}=${v}: ${m}`); }
}
writeFileSync(new URL('./data/shop/catalog.txt', import.meta.url), out.join('\n') + '\n');
