"""The 72 KB shop model: hashed words and letter groups into two linear layers.
The features must match `features` in the website's shop.js.

  uv run tiny.py                 compare old and new training data
  uv run tiny.py --write PATH    also write model.js
"""
import base64, json, random, re, sys
import numpy as np
from scipy.sparse import csr_matrix
from sklearn.linear_model import LogisticRegression
import check, scoring
from templates import N, O, P, T, fix, ref

D = 2048


def features(s):
    w = re.sub(r'[^a-z0-9 ]+', ' ', s.lower().replace("'", '')).split(); w = ['#' if x.isdigit() else x for x in w]
    f = ['w:' + x for x in w] + ['b:' + a + ' ' + b for a, b in zip(['^'] + w, w + ['$'])]
    for x in w:
        t = '<' + x + '>'
        for n in (3, 4): f += ['c:' + t[i:i + n] for i in range(len(t) - n + 1)]
    out = set()
    for g in f:
        h = 2166136261
        for c in g: h = ((h ^ ord(c)) * 16777619) & 0xffffffff
        out.add((h ^ (h >> 15)) % D)
    return sorted(out)


def matrix(texts):
    rows, cols = [], []
    for i, s in enumerate(texts):
        f = features(s); rows += [i] * len(f); cols += f
    return csr_matrix((np.ones(len(cols), np.float32), (rows, cols)), (len(texts), D))


def templated():
    """The original training set: every noun phrase in a sample of sentence templates."""
    random.seed(3); rows = []
    def add(s, a, t): rows.append((fix(s.replace('#', str(random.randint(3, 60)))), a, t))
    for a, ps in P.items():
        ps = ps.split(';')
        for t, vs in T.items():
            for v in vs:
                for p in random.sample(ps, min(len(ps), 9 if a == 'add' else 5)): add(p.replace('{t}', random.choice(['', '', 'the ', 'my ']) + v), a, t)
        if a != 'add':
            for r in ref:
                for p in ps:
                    for _ in range(3): add(p.replace('{t}', r), a, 'none')
    for t, vs in T.items():
        for v in vs:
            for _ in range(4): add(v, 'add', t)
    for a, ps in N.items():
        for s in ps.split(';'):
            for _ in range(14): add(s, a, 'none')
    for s in O:
        for _ in range(14): add(s, 'other', 'other')
    return rows


def natural(copies=8):
    """Hand-written lines, each repeated with a little noise."""
    random.seed(4)
    return [(fix(s) if i else s, a, t) for s, a, t in check.shop_train() for i in range(copies)]


def fit(rows, C=3):
    x = matrix([r[0] for r in rows]); heads = []
    for k in (1, 2):
        m = LogisticRegression(alpha=1 / C, max_iter=600, class_weight='balanced').fit(x, [r[k] for r in rows])
        s = np.abs(m.coef_).max() / 127
        heads.append((list(m.classes_), float(s), np.round(m.coef_ / s).astype(np.int8), m.intercept_))
    return heads


def predict(heads, texts):
    x = matrix(texts); out = []
    for classes, s, w, b in heads:
        z = x @ (w.T * s) + b; z = np.exp(z - z.max(1, keepdims=True)); z /= z.sum(1, keepdims=True)
        out.append(([classes[i] for i in z.argmax(1)], z.max(1)))
    return [(a, t, float(min(p, q))) for a, p, t, q in zip(out[0][0], out[0][1], out[1][0], out[1][1])]


def split(name):
    rows = check.shop(f'data/shop/{name}.txt')
    return [r[0] for r in rows], [(r[1], r[2]) for r in rows]


if __name__ == '__main__':
    old = templated(); dev, test, first = split('dev'), split('test'), split('original60')
    best = None
    for name, rows, C in [('old data', old, 3)] + [(f'new data x{n} C={C}', old + natural(n), C) for n in (4, 12) for C in (1, 3)] + [('hand-written only', natural(8), 3)]:
        heads = fit(rows, C); p = predict(heads, dev[0]); cut = scoring.pick_cut(dev[1], p)
        got, _ = scoring.report(name + ' [dev]', dev[1], p, cut)
        if name == 'old data': base = heads, cut
        elif best is None or got > best[0]: best = got, name, heads, cut
    _, name, heads, cut = best
    for label, (h, c) in {'old data': base, name: (heads, cut)}.items():
        scoring.report(label + ' [TEST]', test[1], predict(h, test[0]), c)
        scoring.report(label + ' [original 60]', first[1], predict(h, first[0]), c)
    if '--write' in sys.argv:
        out = {'D': D, 'cut': cut, 'heads': [{'c': c, 's': s, 'b': [round(float(v), 4) for v in b], 'w': base64.b64encode(w.tobytes()).decode()} for c, s, w, b in heads]}
        with open(sys.argv[sys.argv.index('--write') + 1], 'w') as f: f.write('/* Tiny intent model: hashed words and letter groups into two linear layers. Trained by tiny.py in the model repo. */\nexport const MODEL=' + json.dumps(out) + ';\n')
