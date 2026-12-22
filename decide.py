"""Scores a hosted decision model on the same tests as ours. Nothing is trained: the catalog becomes questions.

  CLOUDFLARE_API_TOKEN=... CLOUDFLARE_ACCOUNT_ID=... uv run decide.py clef-flash --manifest

Uses Cloudflare's Clef models. Answers are cached in out/, and it stops before Workers AI's free daily allowance runs out.
Jev and Gemini take questions in the same shape, so only `ask` would change for them.
"""
import argparse, concurrent.futures, glob, hashlib, json, os, statistics, threading, time, urllib.error, urllib.request
import check, scoring
from data import Catalog, load, shop_target
from net import numbers
from tiny import split

NEURONS = {'clef-flash': 3455, 'clef': 21818, 'clef-2': 21818}  # per million input tokens
ACTIONS = {
    'add': 'They want to see something, or ask something a widget would answer',
    'remove': 'Take something off the screen', 'bigger': 'Make something larger or wider', 'smaller': 'Make something smaller or narrower',
    'first': 'Move something to the top or front', 'last': 'Move something to the bottom or end',
    'change': 'Alter something already on the screen: its filter, period, amount or chart style',
    'compact': 'Tighten the whole layout so more fits', 'roomy': 'Give the whole layout more space', 'undo': 'Take back the last change', 'clear': 'Empty the whole screen',
    'other': 'Not a request a dashboard can carry out: advice, reasons, forecasts, business actions, exports, themes, vague remarks, small talk',
}


class Meter:
    """Counts neurons used today across runs, and refuses to pass the limit."""
    def __init__(self, limit, path='out/neurons.json'):
        self.limit, self.path, self.lock, self.day = limit, path, threading.Lock(), time.strftime('%Y-%m-%d', time.gmtime())
        self.used = json.load(open(path)).get(self.day, 0) if os.path.exists(path) else 0

    def add(self, neurons):
        with self.lock:
            self.used += neurons
            with open(self.path, 'w') as f: json.dump({self.day: self.used}, f)


def questions(cat, text, manifest):
    """One question for the action, one for the widget, and one per prop."""
    say = {}
    if manifest:
        for line, phrase in cat.alias: say.setdefault(line, []).append(cat.texts[phrase])
    def about(line, text): return text + (f". Users may call it: {'; '.join(say[line][:6])}" if line in say else '')
    qs = {'action': {'type': 'choice', 'instructions': 'What does the user want done to their dashboard?', 'criteria': ACTIONS}}
    widgets = {name: about(line, cat.texts[line].split(': ', 1)[1]) for name, line in zip(cat.names, cat.widget)}
    qs['widget'] = {'type': 'choice', 'instructions': 'Which widget is the request about? Judge by what the user needs, not by matching words.', 'criteria': widgets | {
        'it': 'They point at a widget without saying which, such as "make that bigger"', 'missing': 'Something none of these widgets shows', 'none': 'No widget: it is about the whole screen, or not about the dashboard'}}
    for name, props in zip(cat.names, cat.props):
        for prop, (kind, at, spec) in props.items():
            if kind == 'range':
                fits = [n for n in numbers(text) if spec[0] <= n <= spec[1]]
                if fits: qs[f'{name}.{prop}'] = {'type': 'noul', 'instructions': f'For the widget "{widgets[name]}", does the user ask for {prop} to be {fits[0]}?'}
            else: qs[f'{name}.{prop}'] = {'type': 'choice', 'instructions': f'For the widget "{cat.texts[cat.widget[cat.names.index(name)]].split(": ", 1)[1]}", which {prop} does the user ask for?', 'criteria': {v: about(at + k, v) for k, v in enumerate(spec)} | {'unspecified': f'They don\'t say which {prop}'}}
    return qs


def ask(model, state, qs, meter):
    body = json.dumps({'model': model, 'state': state, 'questions': qs}).encode(); path = f'out/decide/{model}-{hashlib.sha1(body).hexdigest()}.json'
    if os.path.exists(path): return json.load(open(path))
    if meter.used + 60 > meter.limit: raise SystemExit(f'stopped at {meter.used:.0f} neurons, before the free allowance runs out')
    url = f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}/ai/run/@cf/cloudflare/{model}"
    for attempt in range(4):
        began = time.time()
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, body, {'Authorization': 'Bearer ' + os.environ['CLOUDFLARE_API_TOKEN'], 'Content-Type': 'application/json', 'User-Agent': 'malleabo-model'}), timeout=60)
            out = json.load(r); break
        except urllib.error.HTTPError as e:
            detail = e.read().decode()[:500]
            if e.code not in (408, 429, 500, 502, 503, 504) or attempt == 3: raise SystemExit(f'{e.code}: {detail}')
            time.sleep(2 ** attempt)
    out = out.get('result', out); out['ms'] = (time.time() - began) * 1000
    meter.add(out['usage']['input_tokens'] / 1e6 * NEURONS[model])
    with open(path, 'w') as f: json.dump(out, f)
    return out


def understand(model, cat, texts, meter, manifest):
    """The same answers as net.understand, from a hosted model."""
    def one(text):
        r = ask(model, {'app': cat.app, 'request': text}, questions(cat, text, manifest), meter); a = r['answers']
        action, widget = a['action']['choice'], a['widget']['choice']; p = a['action']['probabilities'][action]
        if action in ('compact', 'roomy', 'undo', 'clear'): return dict(action=action, widget='-', props={}, p=p, ms=r['ms'], tokens=r['usage']['input_tokens'])
        props = {}
        if widget in cat.names:
            for prop in cat.props[cat.names.index(widget)]:
                v = a.get(f'{widget}.{prop}')
                if v and v['type'] == 'noul':
                    if v['noul'] > .5: lo, hi = cat.props[cat.names.index(widget)][prop][2]; props[prop] = str(next(n for n in numbers(text) if lo <= n <= hi))
                elif v and v['choice'] != 'unspecified': props[prop] = v['choice']
        elif widget == 'it' and action == 'change': props = {k.split('.')[1]: v['choice'] for k, v in a.items() if '.' in k and v['type'] == 'choice' and v['choice'] != 'unspecified'}
        if action == 'other' or widget in ('missing', 'none') or (widget == 'it' and action == 'add'): action = 'other'
        return dict(action=action, widget=widget, props=props, p=p * a['widget']['probabilities'][widget], ms=r['ms'], tokens=r['usage']['input_tokens'])
    with concurrent.futures.ThreadPoolExecutor(6) as pool: return list(pool.map(one, texts))


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('model', choices=NEURONS); p.add_argument('--manifest', action='store_true'); p.add_argument('--shop', action='store_true'); p.add_argument('--dev-apps', type=int, default=6); p.add_argument('--limit', type=float, default=9500); a = p.parse_args()
    os.makedirs('out/decide', exist_ok=True); meter = Meter(a.limit); used = meter.used; every = []; name = f"{a.model}{' + manifest' if a.manifest else ''}"
    def run(cat, texts): out = understand(a.model, cat, texts, meter, a.manifest); every.extend(out); return out
    if a.shop:
        shop = check.catalog('data/shop/catalog.txt'); cat = Catalog(shop['app'], shop['widgets'], shop['nouns']); cut = None
        for part in ('dev', 'test'):
            texts, gold = split(part); pred = [shop_target(r['action'], r['widget'], r['props']) + (r['p'],) for r in run(cat, texts)]
            cut = cut or scoring.pick_cut(gold, pred); scoring.report(f'{name}, shop {part}', gold, pred, cut)
    else:
        cut = None
        for part, files, where in (('dev', sorted(glob.glob('data/heldout/dev_*.txt'))[:a.dev_apps], lambda q: q.replace('heldout', 'manifests')), ('test', [f'data/heldout/test_{x}.txt' for x in ('marina', 'auction', 'wind')], lambda q: q.replace('heldout/test_', 'apps/'))):
            gold, loose, strict = [], [], []
            for f in files:
                [(cat, rows, _)] = load(f, where if a.manifest else None)
                for (_, action, names, props, _), r in zip(rows, run(cat, [x[0] for x in rows])):
                    can = action != 'other' and names != '?'; g = (action, names if isinstance(names, str) else names[0]) if can else ('other', 'other'); gold.append(g)
                    w = g[1] if can and (r['widget'] in names if isinstance(names, list) else r['widget'] == names) else r['widget']
                    loose.append((r['action'], w, r['p'])); strict.append((r['action'], w if r['props'] == props else w + '!', r['p']))
            cut = cut or scoring.pick_cut(gold, loose, .04); scoring.report(f'{name}, new apps {part}', gold, loose, cut); scoring.report('  and every prop exact', gold, strict, cut)
    ms = sorted(r['ms'] for r in every); print(f'{statistics.median(ms):.0f} ms median, {ms[int(len(ms) * .95)]:.0f} ms 95th percentile, {statistics.mean(r["tokens"] for r in every):.0f} tokens each; used {meter.used - used:.0f} neurons, {meter.used:.0f} today')
