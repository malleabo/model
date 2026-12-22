"""A small transformer that matches a request against the text of a catalog.

Requests and catalog lines go through the same encoder. The request picks an action, a widget
(or "it", or "this app doesn't have that"), and a value for each of the widget's props (or none).
Nothing about a particular app is in the weights, so a new widget only needs its line of text.
"""
import re
import torch, torch.nn as nn, torch.nn.functional as F
from transformers import AutoTokenizer, BertConfig, BertModel, BertTokenizerFast
from data import ACTIONS, LAYOUTS

BASE = 'BAAI/bge-small-en-v1.5'
OTHER, LAYOUT = ACTIONS.index('other'), [ACTIONS.index(a) for a in sorted(LAYOUTS)]
MAX = 32


def small_vocab(texts, keep=9000):
    """The most common word pieces, every single character, and whatever our own text uses."""
    tok = AutoTokenizer.from_pretrained(BASE); vocab = tok.get_vocab(); order = sorted(vocab, key=vocab.get)
    used = {i for ids in tok(texts)['input_ids'] for i in ids}
    ids = [i for i, t in enumerate(order) if t in ('[PAD]', '[UNK]', '[CLS]', '[SEP]', '[MASK]') or (not t.startswith('[unused') and (i < keep or i in used or len(t.removeprefix('##')) == 1 and t.removeprefix('##').isascii()))]
    return [order[i] for i in ids], ids


class Embedding(nn.Module):
    """A word table stored as two thin matrices, which is most of the download saved."""
    def __init__(self, table, rank):
        super().__init__()
        u, s, v = torch.linalg.svd(table, full_matrices=False)
        self.words = nn.Parameter(u[:, :rank] * s[:rank].sqrt()); self.up = nn.Parameter(s[:rank].sqrt()[:, None] * v[:rank])

    def forward(self, ids): return self.words[ids] @ self.up


class Net(nn.Module):
    def __init__(self, vocab, ids, layers=3, rank=128, dim=128, pretrained=True):
        super().__init__()
        self.vocab, self.settings = vocab, dict(layers=layers, rank=rank, dim=dim)
        full = BertModel.from_pretrained(BASE, add_pooling_layer=False) if pretrained else None
        c = BertConfig(vocab_size=len(vocab), hidden_size=384, num_hidden_layers=layers, num_attention_heads=12, intermediate_size=1536, max_position_embeddings=512, attn_implementation='eager')
        self.bert = BertModel(c, add_pooling_layer=False)
        if layers > 6: self.bert.gradient_checkpointing_enable()  # deep ones don't fit a small GPU otherwise
        if full:
            state = {k: v for k, v in full.state_dict().items() if 'word_embeddings' not in k}
            self.bert.load_state_dict(state, strict=False); table = full.embeddings.word_embeddings.weight.data[ids]
        else: table = torch.randn(len(vocab), 384)
        self.bert.embeddings.word_embeddings = Embedding(table, rank) if rank else nn.Embedding.from_pretrained(table, freeze=False)
        self.action = nn.Linear(384, len(ACTIONS)); self.special = nn.Linear(384, 2)  # it, unknown
        self.ask_widget, self.ask_value, self.entry = nn.Linear(384, dim), nn.Linear(384, dim), nn.Linear(384, dim)
        self.scale = nn.Parameter(torch.tensor([2.5, 2.5])); self.mix = nn.Parameter(torch.tensor(.5)); self.none = nn.Parameter(torch.tensor(4.))

    def tokenizer(self):
        tok = BertTokenizerFast(vocab={t: i for i, t in enumerate(self.vocab)}, do_lower_case=True)
        assert tok('revenue')['input_ids'][1] == self.vocab.index('revenue')
        return tok

    def encode(self, tok, texts):
        x = tok(texts, padding=True, truncation=True, max_length=MAX, return_tensors='pt').to(self.none.device)
        h = self.bert(input_ids=x['input_ids'], attention_mask=x['attention_mask']).last_hidden_state; m = x['attention_mask'][..., None]
        return (h * m).sum(1) / m.sum(1)

    def scores(self, asks, entries, alias=()):
        """Request-by-line match scores, once for picking widgets and once for picking values.
        `alias` lists (line, phrase) pairs: a line scores as well as its best phrase."""
        e = F.normalize(self.entry(entries), dim=-1); out = []
        for q, s in ((self.ask_widget, self.scale[0]), (self.ask_value, self.scale[1])):
            m = F.normalize(q(asks), dim=-1) @ e.T * s.exp()
            if len(alias): to, by = torch.tensor(alias, device=m.device).T; m = m.scatter_reduce(1, to.expand(len(m), -1), m[:, by], 'amax')
            out.append(m)
        return out

    def widgets(self, asks, by_widget, by_value, lines, value_lines):
        """Logits over a catalog's widgets, then "it" and "unknown". -1 pads both index tables."""
        w = by_widget.gather(1, lines.clamp(min=0)).masked_fill(lines < 0, -1e4)
        v = by_value.gather(1, value_lines.clamp(min=0).flatten(1)).view(value_lines.shape).masked_fill(value_lines < 0, -1e4).max(-1).values
        has = value_lines[..., 0] >= 0
        return torch.cat([w + torch.where(has, v * self.mix, self.none * self.mix), self.special(asks)], 1)


def numbers(text): return [int(n) for n in re.findall(r'\d+', text)]


@torch.no_grad()
def understand(net, tok, catalog, texts, batch=256):
    """What each request means for this catalog: dicts with action, widget, props and confidence."""
    net.eval(); entries = net.encode(tok, catalog.texts); out = []
    for at in range(0, len(texts), batch):
        part = texts[at:at + batch]; asks = net.encode(tok, part); W, V = net.scores(asks, entries, catalog.alias)
        PA = net.action(asks).softmax(-1).cpu(); S = net.special(asks).cpu(); W, V = W.cpu(), V.cpu(); none, mix = net.none.item(), net.mix.item()
        for n, text in enumerate(part):
            pa, picks, logits = PA[n], [], []
            for line, props in zip(catalog.widget, catalog.props):
                best = [V[n, at_:at_ + len(spec)].max().item() for kind, at_, spec in props.values() if kind == 'text']
                logits.append(W[n, line].item() + mix * (max(best) if best else none))
                chosen = {}
                for prop, (kind, at_, spec) in props.items():
                    if kind == 'range':
                        fits = [x for x in numbers(text) if spec[0] <= x <= spec[1]]
                        if fits and V[n, at_].item() > none: chosen[prop] = (str(fits[0]), 1.)
                    else:
                        p = torch.cat([V[n, at_:at_ + len(spec)], torch.tensor([none])]).softmax(-1); k = int(p.argmax())
                        chosen[prop] = (spec[k] if k < len(spec) else None, p[k].item(), kind)
                picks.append(chosen)
            pw = torch.tensor(logits + S[n].tolist()).softmax(-1); it, unknown = pw[-2].item(), pw[-1].item()
            layout = sum(pa[i].item() for i in LAYOUT); act = max((i for i in range(len(ACTIONS)) if i != OTHER), key=lambda i: pa[i].item())
            refuse = pa[OTHER].item() + (1 - pa[OTHER].item() - layout) * unknown
            if act in LAYOUT:
                out.append(dict(action=ACTIONS[act] if pa[act] > refuse else 'other', widget='-', props={}, p=pa[act].item())); continue
            k = int(pw[:-1].argmax())
            if k == len(catalog.names): widget, props, p = 'it', {}, it
            else:
                widget, chosen = catalog.names[k], picks[k]; props = {q: c[0] for q, c in chosen.items() if c[0] is not None}
                # Two widgets that show the same thing ("revenue") are one answer, not a tie.
                key = lambda c: next(((q, v[0]) for q, v in c.items() if len(v) == 3 and v[2] == 'text' and v[0]), None)
                mine = key(chosen); p = sum(pw[j].item() for j in range(len(picks)) if j == k or mine and key(picks[j]) == mine)
                for v in chosen.values():
                    if len(v) == 3 and v[2] == 'text': p *= v[1]
            if widget == 'it' and act == ACTIONS.index('change'):  # "make it a bar chart": any widget's value will do
                for chosen in picks:
                    for q, v in chosen.items():
                        if v[0] is not None and q not in props: props[q] = v[0]
            done = pa[act].item() * (1 - unknown)
            out.append(dict(action='other' if refuse >= done or widget == 'it' and act == 0 else ACTIONS[act], widget=widget, props=props, p=pa[act].item() * p))
    return out
