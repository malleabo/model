"""Trains the base model: the demo shop plus 60 made-up apps. customer.py adapts it to one app.

  uv run train.py --out out/small.pt
"""
import argparse, math, os, random, time
import torch, torch.nn.functional as F
import scoring
from data import ACTIONS, Sampler, clinc, load, shop_target
from net import BASE, LAYOUT, OTHER, Net, numbers, small_vocab, understand
from tiny import split

DEVICE = 'cuda' if torch.cuda.is_available() else 'cpu'


@torch.no_grad()
def closeness(sampler, texts):
    """How close each request is to its nearest line in every catalog, by the pretrained model. Used to
    avoid teaching "this app doesn't have that" about something another catalog does have."""
    from transformers import AutoModel, AutoTokenizer
    tok, bert = AutoTokenizer.from_pretrained(BASE), AutoModel.from_pretrained(BASE).to(DEVICE).eval()
    def embed(ts):
        return torch.cat([F.normalize(bert(**tok(ts[i:i + 256], padding=True, truncation=True, max_length=48, return_tensors='pt').to(DEVICE)).last_hidden_state[:, 0], dim=-1) for i in range(0, len(ts), 256)])
    e = embed(texts); return torch.stack([(e @ embed(c.texts).T).max(1).values for c in sampler.catalogs], 1).cpu()


def batch(sampler, near, index, catalogs, each, main_each):
    picks = [sampler.main] + random.sample(range(sampler.main), catalogs); lines, start, alias = [], {}, []
    for i in picks:
        c = sampler.catalogs[i]; start[i] = at = len(lines); lines += c.texts[:c.own]; keep = random.choice([0, .3, .6, 1])  # apps come with thin and rich manifests
        for owner, line in c.alias:
            if random.random() < keep: alias.append((at + owner, len(lines))); lines.append(c.texts[line])
    rows = []
    for i in picks:
        for _ in range(main_each if i == sampler.main else each):
            text, action, names, props, unsure = sampler.draw(i); drop = set(); at = i
            named = isinstance(names, list)
            if named and random.random() < .22:
                if random.random() < .5: drop = set(names)  # the same app without that widget
                else:
                    to = random.choice(picks)
                    if to != i and text in index and near[index[text], to] < min(.72, near[index[text], i] - .06): at = to
                if drop or at != i: names, props = '?', {}
            elif action == 'other' and text in index and near[index[text], i] > .78: continue
            rows.append((at, text, action, names, props, unsure, drop))
    width = max(len(sampler.catalogs[i].names) for i in picks)
    deep = max(sum(len(p[2]) for p in w.values() if p[0] == 'text') for i in picks for w in sampler.catalogs[i].props) or 1
    line, value, gold = [], [], []; prop_rows, prop_lines, prop_gold = [], [], []
    for n, (i, text, action, names, props, unsure, drop) in enumerate(rows):
        c, s = sampler.catalogs[i], start[i]
        line.append([-1 if name in drop else s + w for name, w in zip(c.names, c.widget)] + [-1] * (width - len(c.names)))
        value.append([(v := [s + p[1] + k for p in w.values() if p[0] == 'text' for k in range(len(p[2]))]) + [-1] * (deep - len(v)) for w in c.props] + [[-1] * deep] * (width - len(c.names)))
        mark = [0.] * (width + 2)
        if names == 'it': mark[width] = 1.
        elif names == '?': mark[width + 1] = 1.
        elif isinstance(names, list):
            for name in names: mark[c.names.index(name)] = 1.
            for name in names:
                for prop, (kind, at, spec) in c.props[c.names.index(name)].items():
                    if prop in unsure or '*' in unsure and prop not in props: continue
                    if kind != 'range' and prop in props and props[prop] not in spec: continue  # a second-choice widget without that value
                    if kind == 'range':
                        if not any(spec[0] <= x <= spec[1] for x in numbers(text)): continue
                        prop_lines.append([s + at]); prop_gold.append(0 if prop in props else -1)
                    else: prop_lines.append([s + at + k for k in range(len(spec))]); prop_gold.append(spec.index(props[prop]) if prop in props else -1)
                    prop_rows.append(n)
        gold.append(mark)
    return rows, lines, alias, torch.tensor(line), torch.tensor(value), torch.tensor(gold), prop_rows, prop_lines, prop_gold


def loss(net, tok, made):
    rows, lines, alias, line, value, gold, prop_rows, prop_lines, prop_gold = made
    asks, entries = net.encode(tok, [r[1] for r in rows]), net.encode(tok, lines)
    W, V = net.scores(asks, entries, alias); d = asks.device
    pa = net.action(asks).log_softmax(-1); pw = net.widgets(asks, W, V, line.to(d), value.to(d)).log_softmax(-1); gold = gold.to(d)
    want = torch.tensor([ACTIONS.index(r[2]) for r in rows], device=d); other = want == OTHER
    layout = pa[:, LAYOUT].exp().sum(1); p_other = pa[:, OTHER].exp()
    # Off-topic requests may be refused either way: "not a dashboard request", or "this app doesn't have that".
    refuse = -(p_other + (1 - p_other - layout).clamp(min=0) * pw[:, -1].exp()).clamp(min=1e-6).log()
    act = -pa.gather(1, want[:, None])[:, 0]
    named = gold.sum(1) > 0; pick = -torch.logsumexp(pw.masked_fill(gold == 0, -1e4), 1)
    total = torch.where(other, refuse, act).mean() + (pick * named).sum() / named.sum()
    if prop_rows:
        deep = max(map(len, prop_lines)); idx = torch.tensor([p + [-1] * (deep - len(p)) for p in prop_lines], device=d)
        s = V[torch.tensor(prop_rows, device=d)].gather(1, idx.clamp(min=0)).masked_fill(idx < 0, -1e4); s = torch.cat([s, net.none.expand(len(s), 1)], 1)
        want = torch.tensor([deep if g < 0 else g for g in prop_gold], device=d); weight = torch.where(want == deep, .5, 1.)
        total = total + (F.cross_entropy(s, want, reduction='none') * weight).sum() / weight.sum()
    return total


def shop_pred(net, tok, sampler, texts):
    return [shop_target(r['action'], r['widget'], r['props']) + (r['p'],) for r in understand(net, tok, sampler.catalogs[sampler.main], texts)]


def judge(net, tok, apps):
    """Gold and predictions for (catalog, rows) pairs, with and without props."""
    gold, loose, strict = [], [], []
    for cat, rows in apps:
        for (text, action, names, props, _), r in zip(rows, understand(net, tok, cat, [x[0] for x in rows])):
            can = action != 'other' and names != '?'; g = (action, names if isinstance(names, str) else names[0]) if can else ('other', 'other'); gold.append(g)
            w = g[1] if can and (r['widget'] in names if isinstance(names, list) else r['widget'] == names) else r['widget']
            loose.append((r['action'], w, r['p'])); strict.append((r['action'], w if r['props'] == props else w + '!', r['p']))
    return gold, loose, strict


def unseen(net, tok, which, manifest):
    """Scores apps kept out of training, with their manifests or with the bare catalog."""
    where = (lambda p: p.replace('heldout', 'manifests')) if which == 'dev' else (lambda p: p.replace('heldout/test_', 'apps/'))
    names = ['dev_*'] if which == 'dev' else ['test_marina', 'test_auction', 'test_wind']
    return judge(net, tok, [(c, rows) for n in names for c, rows, _ in load(f'data/heldout/{n}.txt', where if manifest else None)])


def requests(sampler):
    """Every natural request, its place in the closeness table, and the table."""
    pool = list(dict.fromkeys([r[0] for m in sampler.made for r in m[1]] + [r[0] for r in sampler.main_rows] + sampler.other + sampler.human))
    return pool, {t: i for i, t in enumerate(pool)}, closeness(sampler, pool)


def fit(net, tok, sampler, near, index, steps, lr, shape, every, check):
    """Trains, and keeps the weights from the step that `check` scores highest. It returns (score, anything)."""
    new = [p for n, p in net.named_parameters() if not n.startswith('bert')]
    opt = torch.optim.AdamW([{'params': net.bert.parameters(), 'lr': lr}, {'params': new, 'lr': lr * 5}], weight_decay=.01)
    plan = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1, (s + 1) / (steps * .08)) * .5 * (1 + math.cos(math.pi * min(1, s / steps))))
    best, began = None, time.time()
    for step in range(1, steps + 1):
        net.train(); l = loss(net, tok, batch(sampler, near, index, *shape)); opt.zero_grad(); l.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(), 1.); opt.step(); plan.step()
        if step % every == 0 or step == steps:
            print(f'step {step} loss {l.item():.3f} {time.time() - began:.0f}s', flush=True); score, found = check()
            if best is None or score > best[0]: best = score, found, step, {k: v.cpu().clone() for k, v in net.state_dict().items()}
    net.load_state_dict(best[3]); print(f'kept step {best[2]}'); return best[1], best[3]


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('--layers', type=int, default=3); a.add_argument('--rank', type=int, default=128); a.add_argument('--steps', type=int, default=2500)
    a.add_argument('--lr', type=float, default=1.5e-4); a.add_argument('--shape', type=int, nargs=3, default=(9, 18, 60), help='other apps per batch, requests from each, requests from the main app'); a.add_argument('--every', type=int, default=500); a.add_argument('--general', action='store_true', help='pick the weights that do best on apps outside the training set'); a.add_argument('--start', help='continue from this file, to specialize it for the shop'); a.add_argument('--out'); a.add_argument('--seed', type=int, default=0); a = a.parse_args()
    torch.manual_seed(a.seed); sampler = Sampler(a.seed); pool, index, near = requests(sampler)
    if a.start: old = torch.load(a.start, weights_only=False); vocab = old['vocab']; net = Net(vocab, None, **old['settings'], pretrained=False); net.load_state_dict(old['state'])
    else: vocab, ids = small_vocab(pool + [t for c in sampler.catalogs for t in c.texts]); net = Net(vocab, ids, a.layers, a.rank)
    net.to(DEVICE); tok = net.tokenizer(); dev = split('dev')
    print(f'{len(sampler.catalogs)} catalogs, {len(pool)} requests, {len(vocab)} word pieces, {sum(p.numel() for p in net.parameters()) / 1e6:.1f}M weights', flush=True)
    if a.general:  # judge "this app doesn't have that" by how badly the catalog matches, not by the request's words
        with torch.no_grad(): net.special.weight[1] = 0; net.special.bias[1] = 4.
        net.special.weight.register_hook(lambda g: g * torch.tensor([[1.], [0.]], device=g.device))
    def score():
        p = shop_pred(net, tok, sampler, dev[0]); cut = scoring.pick_cut(dev[1], p); s, _ = scoring.report('  shop dev', dev[1], p, cut)
        found = [cut]
        for label, m in (('bare', False), ('with manifest', True)):
            gold, loose, _ = unseen(net, tok, 'dev', m); found.append(scoring.pick_cut(gold, loose, .04)); u, _ = scoring.report(f'  new apps dev, {label}', gold, loose, found[-1])
        return u if a.general else s, found
    (cut, bare, rich), state = fit(net, tok, sampler, near, index, a.steps, a.lr, a.shape, a.every, score)
    for name in ('test', 'original60'): t = split(name); scoring.report(f'shop {name}', t[1], shop_pred(net, tok, sampler, t[0]), cut)
    if a.general:
        for label, m, c in (('bare', False, bare), ('with manifest', True, rich)):
            gold, loose, strict = unseen(net, tok, 'test', m); scoring.report(f'new apps test, {label}', gold, loose, c); scoring.report('  and every prop exact', gold, strict, c)
    human = clinc('test')[:2000]; p = shop_pred(net, tok, sampler, human); print('human off-topic requests wrongly acted on:', sum(x[2] >= cut and 'other' not in x[:2] for x in p), 'of', len(human))
    if a.out:
        os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
        torch.save({'state': state, 'vocab': vocab, 'settings': net.settings, 'cut': cut, 'cut_bare': bare, 'cut_manifest': rich}, a.out)
