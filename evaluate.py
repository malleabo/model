"""Scores a general model on apps it never saw, with the bare catalog and with a manifest.

  uv run evaluate.py out/general.pt
"""
import sys
import torch
import scoring
from net import Net
from train import DEVICE, unseen


def cutoffs(net, tok):
    """Confidence cutoffs from the development apps: at most 4% of requests handled wrongly."""
    return {m: scoring.pick_cut(*unseen(net, tok, 'dev', m)[:2], .04) for m in (False, True)}


if __name__ == '__main__':
    saved = torch.load(sys.argv[1], weights_only=False); net = Net(saved['vocab'], None, **saved['settings'], pretrained=False); net.load_state_dict(saved['state']); net.to(DEVICE); tok = net.tokenizer(); cut = cutoffs(net, tok)
    for which in ('dev', 'test'):
        for m, label in ((False, 'bare catalog'), (True, 'with manifest')):
            gold, loose, strict = unseen(net, tok, which, m); scoring.report(f'new apps {which}, {label}', gold, loose, cut[m]); scoring.report('  and every prop exact', gold, strict, cut[m])
    if '--save' in sys.argv: torch.save(saved | {'cut_bare': cut[False], 'cut_manifest': cut[True]}, sys.argv[1])
