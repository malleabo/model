"""Packs a trained model into one file for the browser, with 8-bit weights.

  uv run export.py out/small.pt ../website/public/reader.bin ../website/test/reader.json

Layout: header length (uint32), JSON header, then each tensor. A matrix is one float32 scale per row
followed by int8 values. The shop's catalog lines are encoded ahead of time and stored as well.
The last argument gets sample requests with the answers this code gives, to check the browser against.
"""
import json, struct, sys
import numpy as np, torch, torch.nn.functional as F
import check, scoring
from data import ACTIONS, LAYOUTS, Catalog
from net import MAX, Net, understand
from tiny import split
from train import shop_pred


def pack(state, header):
    blob, tensors = b'', {}
    for name, w in state.items():
        w = w.float().numpy(); blob += b'\0' * (-len(blob) % 4); tensors[name] = [list(w.shape), len(blob)]
        if w.ndim == 2:
            s = np.maximum(np.abs(w).max(1) / 127, 1e-12).astype(np.float32); blob += s.tobytes() + np.round(w / s[:, None]).astype(np.int8).tobytes()
        else: blob += w.astype(np.float32).tobytes()
    head = json.dumps(header | {'tensors': tensors}, separators=(',', ':'), ensure_ascii=False).encode(); head += b' ' * (-(len(head) + 4) % 4)
    return struct.pack('<I', len(head)) + head + blob


def rounded(state):
    """The weights as the browser sees them, so what we score is what we ship."""
    state = {k: v.clone().cpu() for k, v in state.items() if not k.endswith('_ids')}; place, kind = (f'bert.embeddings.{k}_embeddings.weight' for k in ('position', 'token_type'))
    state[place] += state[kind][0]; state[kind] *= 0  # the browser gets one table instead of two
    for name, w in state.items():
        if w.ndim == 2: s = (w.abs().amax(1, keepdim=True) / 127).clamp(min=1e-12); state[name] = (w / s).round() * s
    return state


def build(state, vocab, settings, cat, cut, path):
    """Writes the browser file for one app and returns the network that matches it."""
    state = rounded(state); net = Net(vocab, None, **settings, pretrained=False); net.load_state_dict(state, strict=False); net.eval(); tok = net.tokenizer()
    state['bert.embeddings.position_embeddings.weight'] = state['bert.embeddings.position_embeddings.weight'][:MAX]; del state['bert.embeddings.token_type_embeddings.weight']
    with torch.no_grad(): state['lines'] = F.normalize(net.entry(net.encode(tok, cat.texts)), dim=-1).flatten()  # one row, so kept as floats
    scale = {k: state.pop(k).tolist() for k in ('scale', 'mix', 'none')}
    data = pack(state, scale | {'vocab': vocab, 'layers': settings['layers'], 'heads': 12, 'max': MAX, 'cut': cut, 'actions': ACTIONS, 'layouts': sorted(LAYOUTS), 'catalog': {'names': cat.names, 'texts': cat.texts, 'widget': cat.widget, 'props': cat.props, 'alias': cat.alias}})
    with open(path, 'wb') as f: f.write(data)
    print(f'{path}: {len(data) / 1e6:.1f} MB'); return net, tok


if __name__ == '__main__':
    saved = torch.load(sys.argv[1], weights_only=False); shop = check.catalog('data/shop/catalog.txt'); cat = Catalog(shop['app'], shop['widgets'], shop['nouns'])
    class Shop: catalogs, main = [cat], 0
    dev = split('dev'); net, tok = build(saved['state'], saved['vocab'], saved['settings'], cat, 0, sys.argv[2]); cut = scoring.pick_cut(dev[1], shop_pred(net, tok, Shop, dev[0]))
    build(saved['state'], saved['vocab'], saved['settings'], cat, cut, sys.argv[2])  # again, now that the cutoff is known
    for name in ('dev', 'test', 'original60'): t = split(name); scoring.report(f'8-bit, shop {name}', t[1], shop_pred(net, tok, Shop, t[0]), cut)
    texts = dev[0][::4] + split('original60')[0][::4] + ["What's our Café doing — 90 days?", 'top 5 products', 'low stock under 20', 'zxqj ##', '7', 'chart visits ' * 30]
    with open(sys.argv[3], 'w') as f: json.dump([[t, {k: r[k] for k in ('action', 'widget', 'props')}, round(r['p'], 4)] for t, r in zip(texts, understand(net, tok, cat, texts))], f, indent=0)
