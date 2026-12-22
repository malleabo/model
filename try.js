/* Type requests at a trained model and see what it makes of them.

     node try.js                      the demo shop
     node try.js marina               a customer trained with customer.py
     node try.js marina phrases.txt   one request per line, for a whole list
*/
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { createInterface } from 'node:readline';
import { reader } from '../website/public/reader.js';

const [app = 'shop', list] = process.argv.slice(2), here = new URL('.', import.meta.url);
const path = new URL(app === 'shop' ? '../website/public/reader.bin' : `out/${app}/model.bin`, here);
if (!existsSync(path)) {
  const out = new URL('out/', here), trained = existsSync(out) ? readdirSync(out).filter(d => existsSync(new URL(`${d}/model.bin`, out))) : [];
  console.error(`No model for "${app}". Try: ${['shop', ...trained].join(', ')}`);
  process.exit(1);
}
const file = readFileSync(path), model = reader(file.buffer.slice(file.byteOffset, file.byteOffset + file.length));

function answer(text) {
  const start = performance.now(), { action, widget, props, p } = model.understand(text), ms = Math.round(performance.now() - start);
  const verdict = action === 'other' ? 'CAN\'T DO' : p >= model.cut ? 'DOES IT ' : 'NOT SURE';
  const what = action === 'other' ? '' : [action, widget === '-' ? '' : widget, ...Object.entries(props).map(([k, v]) => `${k}=${v}`)].filter(Boolean).join(' ');
  return `${verdict}  ${what}${action === 'other' ? '' : `  (${Math.round(p * 100)}% sure, `}${action === 'other' ? '(' : ''}${ms} ms)`;
}

if (list) for (const line of readFileSync(list, 'utf8').split('\n').filter(l => l.trim())) console.log(`${line}\n  ${answer(line)}`);
else {
  console.log(`${app}: acts when at least ${Math.round(model.cut * 100)}% sure. Widgets:`);
  model.catalog.names.forEach((_, i) => console.log('  ' + model.catalog.texts[model.catalog.widget[i]]));
  console.log('Type a request. Ctrl+C to stop.');
  const input = createInterface({ input: process.stdin, output: process.stdout, prompt: '> ' });
  input.on('line', line => { if (line.trim()) console.log('  ' + answer(line)); input.prompt(); }).prompt();
}
