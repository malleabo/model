"""Trains a model for one customer's app and packs it for their website.

  uv run customer.py data/apps/marina.txt --test data/heldout/test_marina.txt

The app file holds the widgets plus hand-written phrases (see data/FORMAT.md). 90 of its requests are
kept out of training to choose the confidence cutoff. The result is out/<app>/, holding model.bin and reader.js.
"""
import argparse, os, pathlib, shutil, time
import torch
import scoring, tiny
from data import Sampler, load
from export import build
from net import Net
from train import DEVICE, fit, judge, requests

if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('app'); a.add_argument('--test'); a.add_argument('--base', default='out/general.pt'); a.add_argument('--steps', type=int, default=500); a.add_argument('--lr', type=float, default=1e-4); a.add_argument('--shape', type=int, nargs=3, default=(4, 12, 110)); a.add_argument('--out', default='out'); a = a.parse_args()
    began = time.time(); torch.manual_seed(0); sampler = Sampler(0, a.app); name = pathlib.Path(a.app).stem; out = f'{a.out}/{name}'; os.makedirs(out, exist_ok=True)
    base = torch.load(a.base, weights_only=False); net = Net(base['vocab'], None, **base['settings'], pretrained=False); net.load_state_dict(base['state']); net.to(DEVICE); tok = net.tokenizer()
    cat = sampler.catalogs[sampler.main]; _, index, near = requests(sampler); test = load(a.test)[0] if a.test else None  # its catalog, without the manifest
    if test:
        for label, c, cut in (('general model, bare catalog', test[0], base['cut_bare']), ('general model, with manifest', cat, base['cut_manifest'])):
            g, l, s = judge(net, tok, [(c, test[1])]); scoring.report(f'{name}: {label}', g, l, cut); scoring.report('  and every prop exact', g, s, cut)
    def score():
        g, _, s = judge(net, tok, [(cat, sampler.dev)]); cut = scoring.pick_cut(g, s, .03); return scoring.report('  dev, every prop exact', g, s, cut)[0], cut
    cut, state = fit(net, tok, sampler, near, index, a.steps, a.lr, a.shape, 100, score)
    net, tok = build(state, base['vocab'], base['settings'], cat, cut, f'{out}/model.bin'); shutil.copy('../website/public/reader.js', out)
    if test:
        # The 72 KB kind of model, trained on the same phrases, for comparison.
        def rows(rs): return [(t, act, w if isinstance(w, str) else w[0]) if act != 'other' and w != '?' else (t, 'other', 'other') for t, act, w, *_ in rs]
        heads = tiny.fit(rows(sampler.main_rows), 1)
        d = rows(sampler.dev); cut2 = scoring.pick_cut([r[1:] for r in d], tiny.predict(heads, [r[0] for r in d]), .03)
        g, l, s = judge(net, tok, [(cat, test[1])]); t = rows(test[1]); scoring.report(f'{name}: tiny model', g, tiny.predict(heads, [r[0] for r in t]), cut2)
        scoring.report(f'{name}: custom-trained model', g, l, cut); scoring.report('  and every prop exact', g, s, cut)
    print(f'{time.time() - began:.0f} s')
