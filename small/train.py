"""Trains the model on many made-up apps, or adapts it to one.

  python small/train.py --base BAAI/bge-small-en-v1.5 --out out/small/general.pt
  python small/train.py --start out/small/general.pt --main shop --out out/small/shop.pt

With --teacher, a small network also learns from the answers of a larger one that we trained the same way.
"""
import argparse, math, os, random, time
import torch, torch.nn.functional as F
from data import INTENTS, MOVES, SCREENS, App, Sampler, held, load, numbers, shop, shop_dev
from net import Net, restore, small_vocab

DEVICE = 'cuda' if torch.cuda.is_available() else 'cpu'
SHOW, OTHER, NEVER = INTENTS.index('show'), INTENTS.index('other'), -1e4


def lay_out(app, screen, thin=0.):
    """An app's option texts in one list, and where everything is."""
    options, details = app.options(thin), app.details(); texts = [o[2] for o in options] + [app.node(*n) for n in screen]; at = len(texts); spots = []
    for t, p, span, values, lines in details: spots.append((t, p, span, values, at)); at += len(lines); texts += lines
    return options, screen, spots, texts


def gold(app, options, screen, intent, names, props):
    """Which options and which widgets on the screen are right. An empty screen list means nobody can say."""
    if not isinstance(names, list): return [], []
    want = lambda t: props.get(app.subject[t]) if app.subject[t] else None
    ok = [i for i, (t, v, _) in enumerate(options) if t in names and v == want(t)]
    there = [i for i, (t, _) in enumerate(screen) if t in names]; fits = [i for i in there if want(screen[i][0]) in (None, screen[i][1].get(app.subject[screen[i][0]]))]
    return ok, fits if fits or not there else None


def batch(sampler, others, each, main_each, mixed=0.):
    """`mixed` is how many requests come from another app. Nobody labelled those for this one, so only a teacher can say."""
    pool = [a for a in sampler.apps if a is not sampler.main]; apps = ([sampler.main] if sampler.main else []) + random.sample(pool, min(others, len(pool)))
    texts, rows, W, N, gw, gn, V, gv, vr = [], [], [], [], [], [], [], [], []
    for app in apps:
        options, screen, spots, lines = lay_out(app, app.screen(), .4); base = len(texts); texts += lines; n = len(options)
        for _ in range(main_each if app is sampler.main else each):
            if random.random() < mixed: text, intent, _, props, unsure = sampler.draw(random.choice(apps)); names = '-'
            else: text, intent, names, props, unsure = sampler.draw(app)
            gone = set(names) if isinstance(names, list) and random.random() < .15 else set()  # the same app without that widget
            ok, there = gold(app, options, screen, intent, names, props)
            if gone: ok, there, names = [], [], '?'
            r = len(rows); rows.append((text, intent, names))
            W.append([-1 if t in gone else base + i for i, (t, _, _) in enumerate(options)]); N.append([-1 if t in gone else base + n + i for i, (t, _) in enumerate(screen)])
            gw.append(ok); gn.append(there)
            for t, p, span, values, at in spots if isinstance(names, list) else ():
                if t not in names or unsure and p not in props: continue
                if span:
                    if any(span[0] <= x <= span[1] for x in numbers(text)): V.append([base + at]); gv.append(0 if p in props else -1); vr.append(r)
                elif p not in props or props[p] in values: V.append(list(range(base + at, base + at + len(values)))); gv.append(values.index(props[p]) if p in props else -1); vr.append(r)
    return texts, rows, W, N, gw, gn, V, gv, vr


def table(rows, device):
    wide = max(map(len, rows), default=1) or 1; return torch.tensor([r + [-1] * (wide - len(r)) for r in rows], device=device)
def choose(scores, places, *extra):
    """Log chances over each row's options, then over the extra ways out."""
    return torch.cat([scores.gather(1, places.clamp(min=0)).masked_fill(places < 0, NEVER), *extra], 1).log_softmax(-1)
def mark(lists, wide, device):
    m = [[0.] * wide for _ in lists]
    for row, l in zip(m, lists):
        for i in l: row[i] = 1.
    return torch.tensor(m, device=device)  # built here first: many small writes to the GPU are slow


def answers(net, tok, made):
    """Log chances for the intent, the widget, the one on the screen, and the values."""
    texts, rows, W, N, _, _, V, _, vr = made; same = list(dict.fromkeys(texts)); to = {t: i for i, t in enumerate(same)}; at = [to[t] for t in texts]  # many options repeat
    asks = net.encode(tok, [r[0] for r in rows]); by_widget, by_value = net.scores(asks, net.encode(tok, same)); d = by_widget.device; ones = torch.ones(len(rows), 1, device=d)
    place = lambda ls: table([[-1 if i < 0 else at[i] for i in l] for l in ls], d)
    pv = choose(by_value[torch.tensor(vr, device=d)], place(V), net.none[2] * torch.ones(len(V), 1, device=d)) if V else None
    return net.intent(asks[0]).log_softmax(-1), choose(by_widget, place(W), net.none[0] * ones), choose(by_widget, place(N), net.none[1] * ones, net.points(asks[0])), pv


def loss(net, tok, made, teacher=None):
    _, rows, _, _, gw, gn, _, gv, _ = made; mine = pi, pw, pn, pv = answers(net, tok, made); d = pi.device; nw, nn_ = pw.shape[1] - 1, pn.shape[1] - 2; want = torch.tensor([INTENTS.index(r[1]) for r in rows], device=d)
    # Off-topic may be refused either way: "not for a dashboard", or "this app doesn't have that".
    refuse = (pi[:, OTHER].exp() + pi[:, SHOW].exp() * pw[:, nw].exp()).clamp(1e-6, 1).log()
    total = -torch.where(want == OTHER, refuse, pi.gather(1, want[:, None])[:, 0]).mean()
    kinds = [r[2] for r in rows]; g = [ok if isinstance(k, list) else [nw] if k == '?' else [] for ok, k in zip(gw, kinds)]; m = mark(g, nw + 1, d); has = m.sum(1) > 0
    total = total - (torch.logsumexp(pw.masked_fill(m == 0, NEVER), 1) * has).sum() / has.sum()
    g = [([nn_ + 1] if k == 'it' else [] if k == '-' or there is None else there or [nn_]) for there, k in zip(gn, kinds)]; m = mark(g, nn_ + 2, d); has = m.sum(1) > 0
    total = total - .7 * (torch.logsumexp(pn.masked_fill(m == 0, NEVER), 1) * has).sum() / has.sum()
    if pv is not None:
        deep = pv.shape[1] - 1; want = torch.tensor([deep if x < 0 else x for x in gv], device=d); weight = torch.where(want == deep, .5, 1.); total = total + (F.nll_loss(pv, want, reduction='none') * weight).sum() / weight.sum()
    if teacher:
        with torch.no_grad(): theirs = answers(teacher, tok, made)
        for a, b, w in zip(mine, theirs, (1., 1., .7, .7)):
            if a is not None: total = total + 2 * w * (b.exp() * (b - a)).sum(1).mean()
    return total


@torch.no_grad()
def guess(net, tok, app, rows, screen):
    """What the product would do with each request: (intent, widget, value, chance)."""
    net.eval(); options, screen, _, texts = lay_out(app, screen); asks = net.encode(tok, [r[0] for r in rows]); W, _ = net.scores(asks, net.encode(tok, texts)); n = len(options); one = torch.ones(len(rows), 1, device=W.device)
    pi = net.intent(asks[0]).softmax(-1).cpu(); pw = torch.cat([W[:, :n], net.none[0] * one], 1).softmax(-1).cpu(); pn = torch.cat([W[:, n:n + len(screen)], net.none[1] * one, net.points(asks[0])], 1).softmax(-1).cpu(); out = []
    for i, r in enumerate(rows):
        ways = []; chance = lambda a: pi[i, INTENTS.index(a)].item()
        for t in app.widgets:
            mine = [(pw[i, j].item(), v) for j, (u, v, _) in enumerate(options) if u == t]; whole = sum(p for p, _ in mine); top, v = max(mine, key=lambda x: x[0]); sure = v is None or top / whole >= .5
            ways.append((chance('show') * whole * (1 if sure else .7), 'show', t, v if sure else None))
        for a in MOVES:
            ways += [(chance(a) * pn[i, j].item(), a, t, p.get(app.subject[t])) for j, (t, p) in enumerate(screen)] + [(chance(a) * pn[i, len(screen) + 1].item(), a, 'it', None)]
        ways += [(chance(a), a, '-', None) for a in SCREENS]; p, a, t, v = max(ways, key=lambda w: w[0])
        # Two kinds of widget with the same subject ("revenue") are one answer, not a tie.
        if a == 'show' and v: p = sum(w[0] for w in ways if w[1] == 'show' and w[3] == v)
        no = max(chance('other'), chance('beyond'), chance('show') * pw[i, n].item(), chance('remove') * pn[i, len(screen)].item())
        out.append(('other', '-', None, no) if no > p else (a, t, v, p))
    return out


def judged(net, tok, apps):
    """For each request: could it be done, did it act, was that right, how sure was it."""
    out = []
    for app in apps:
        screen = [(t, app.first(t)) for t in app.widgets]
        for (text, intent, names, props), (a, t, v, p) in zip(app.rows, guess(net, tok, app, app.rows, screen)):
            can = intent != 'other' and names != '?'; value = lambda t: props.get(app.subject[t]) if t in app.subject else None
            out.append((can, a != 'other', can and a == intent and (t == names if isinstance(names, str) else t in names and (a != 'show' or not value(t) or v == value(t))), p))
    return out


def tally(rows, cut): acted = [r for r in rows if r[1] and r[3] >= cut]; right = sum(r[2] for r in acted); return right, len(acted) - right
def at(rows, share):
    """The most it gets right with at most this share of all requests wrong, and the cutoff for that."""
    best = max(((tally(rows, c / 100), c / 100) for c in range(5, 100)), key=lambda x: (x[0][0] if x[0][1] <= share * len(rows) else -1, x[1])); return best
def report(name, rows):
    can = sum(r[0] for r in rows); first = sum(r[2] if r[0] else not r[1] for r in rows) / len(rows); some = [at(rows, s) for s in (.01, .02, .04)]
    print(f'  {name:12} best guess {first:4.0%} | handled ' + ', '.join(f'{r}/{can} ({r / can:.0%}, {w} wrong at {c:.2f})' for (r, w), c in some), flush=True); return first + sum(r / can for (r, _), _ in some)


def fit(net, tok, sampler, steps, lr, shape, every, check, teacher=None, keep=lambda state: None):
    new = [p for n, p in net.named_parameters() if not n.startswith('bert')]; opt = torch.optim.AdamW([{'params': net.bert.parameters(), 'lr': lr}, {'params': new, 'lr': lr * 5}], weight_decay=.01)
    plan = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1, (s + 1) / (steps * .08)) * .5 * (1 + math.cos(math.pi * min(1, s / steps)))); best, began = None, time.time()
    for step in range(1, steps + 1):
        net.train()
        l = loss(net, tok, batch(sampler, *shape, .3 if teacher else 0.), teacher); opt.zero_grad(); l.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(), 1.); opt.step(); plan.step()
        if step % every == 0 or step == steps:
            print(f'step {step} loss {l.item():.3f} {time.time() - began:.0f}s', flush=True); score = check()
            if best is None or score > best[0]: best = score, step, {k: v.cpu().clone() for k, v in net.state_dict().items()}; keep(best[2])  # so that stopping early loses little
    net.load_state_dict(best[2]); print(f'kept step {best[1]}, score {best[0]:.3f}', flush=True); return best[2]


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('--base', default='BAAI/bge-small-en-v1.5'); a.add_argument('--start'); a.add_argument('--teacher'); a.add_argument('--main'); a.add_argument('--steps', type=int, default=1500); a.add_argument('--lr', type=float, default=5e-5)
    a.add_argument('--shape', type=int, nargs=3, default=(6, 20, 60), help='other apps in a batch, requests from each, requests from the main app'); a.add_argument('--every', type=int, default=300); a.add_argument('--late', type=int, default=1); a.add_argument('--seed', type=int, default=0); a.add_argument('--out'); a = a.parse_args()
    random.seed(a.seed); torch.manual_seed(a.seed); apps = load('apps/*.txt'); main = shop() if a.main == 'shop' else None
    sampler = Sampler(apps + ([main] if main else []), main)
    if a.start: net, saved = restore(a.start); vocab = saved['vocab']
    else:
        everything = [t for x in apps + [shop()] for t in [r[0] for r in x.rows] + [n[2] for n in x.nouns] + [o[2] for o in x.options()] + [l for d in x.details() for l in d[4]]] + sampler.human + sampler.other
        vocab, ids = small_vocab(everything); net = Net(vocab, ids, a.base, late=bool(a.late))
    net.to(DEVICE); tok = net.tokenizer(); dev = held('dev_*.txt') + [x for n in ('blood', 'freelance', 'newsroom') for x in held(f'test_{n}.txt')]
    print(f'{len(sampler.apps)} apps, {sum(len(x.rows) for x in sampler.apps)} requests, {len(vocab)} word pieces, {sum(p.numel() for p in net.parameters()) / 1e6:.1f}M weights, {net.settings}', flush=True)
    teacher = restore(a.teacher, DEVICE)[0].eval() if a.teacher else None; assert not teacher or teacher.vocab == vocab
    if main: tried = App({'app': main.about, 'widgets': main.widgets, 'nouns': [], 'requests': []}); tried.rows = shop_dev(main)
    def check():
        score = report('new apps', judged(net, tok, dev)); return report('shop', judged(net, tok, [tried])) if main else score
    def keep(state):
        if a.out: os.makedirs(os.path.dirname(a.out), exist_ok=True); torch.save({'state': state, 'vocab': vocab, 'settings': net.settings}, a.out)
    fit(net, tok, sampler, a.steps, a.lr, a.shape, a.every, check, teacher, keep)
