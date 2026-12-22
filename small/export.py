"""Packs a trained model into one file for the browser, with 8-bit weights.

  python small/export.py out/small/shop.pt out/small/shop.bin [cutoff]

Layout: header length (uint32), JSON header, then each tensor. A matrix is one float32 scale per row
followed by int8 values.
"""
import json, struct, sys
import numpy as np, torch
from data import INTENTS
from net import MAX, Net


def pack(state, header):
    blob, tensors = b'', {}
    for name, w in state.items():
        w = w.float().numpy(); blob += b'\0' * (-len(blob) % 4); tensors[name] = [list(w.shape), len(blob)]
        if w.ndim == 2:
            s = np.maximum(np.abs(w).max(1) / 127, 1e-12).astype(np.float32); blob += s.tobytes() + np.round(w / s[:, None]).astype(np.int8).tobytes()
        else: blob += w.astype(np.float32).tobytes()
    head = json.dumps(header | {'tensors': tensors}, separators=(',', ':'), ensure_ascii=False).encode(); head += b' ' * (-(len(head) + 4) % 4)
    return struct.pack('<I', len(head)) + head + blob


def export(saved, path, cut):
    state = {k: v.clone().cpu() for k, v in saved['state'].items() if not k.endswith('_ids')}; place, kind = (f'bert.embeddings.{k}_embeddings.weight' for k in ('position', 'token_type'))
    state[place] = (state[place] + state.pop(kind)[0])[:MAX]  # one table instead of two
    header = {k: state.pop(k).tolist() for k in ('scale', 'mix', 'none')} | {'vocab': saved['vocab'], 'layers': saved['settings']['layers'], 'heads': 12, 'max': MAX, 'cut': cut, 'intents': INTENTS}
    data = pack(state, header); open(path, 'wb').write(data); print(f'{path}: {len(data) / 1e6:.1f} MB, cutoff {cut}')


if __name__ == '__main__': export(torch.load(sys.argv[1], weights_only=False), sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else .5)
