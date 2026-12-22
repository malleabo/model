"""A small transformer that matches a request with the options it could mean.

Requests and options go through the same encoder, one at a time, so the options of an app only need to be
read once. The request then picks an intent, an option for "which widget", one for "which one on the screen",
and values. Nothing about a particular app is in the weights.
"""
import torch, torch.nn as nn, torch.nn.functional as F
from transformers import AutoConfig, AutoModel, AutoTokenizer, BertConfig, BertModel, BertTokenizerFast
from data import INTENTS

MAX = 48


WORDS = 'BAAI/bge-small-en-v1.5'  # all candidates share BERT's word list


def small_vocab(texts, keep=9000):
    """The most common word pieces, every single character, and whatever our own text uses."""
    tok = AutoTokenizer.from_pretrained(WORDS); vocab = tok.get_vocab(); order = sorted(vocab, key=vocab.get)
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
    def __init__(self, vocab, ids=None, base=None, layers=3, rank=128, dim=128, late=True):
        super().__init__()
        full = AutoModel.from_pretrained(base).float() if base else None
        if full: layers = full.config.num_hidden_layers
        self.vocab, self.settings = vocab, dict(layers=layers, rank=rank, dim=dim, late=late)
        self.bert = BertModel(BertConfig(vocab_size=len(vocab), hidden_size=384, num_hidden_layers=layers, num_attention_heads=12, intermediate_size=1536, max_position_embeddings=512), add_pooling_layer=False)
        if full:
            self.bert.load_state_dict({k: v for k, v in full.state_dict().items() if 'word_embeddings' not in k and 'pooler' not in k}, strict=False); table = full.embeddings.word_embeddings.weight.data[ids]
        else: table = torch.randn(len(vocab), 384)
        self.bert.embeddings.word_embeddings = Embedding(table, rank)
        self.intent = nn.Linear(384, len(INTENTS)); self.points = nn.Linear(384, 1)  # "that one"
        self.ask_widget, self.ask_value, self.option = nn.Linear(384, dim), nn.Linear(384, dim), nn.Linear(384, dim)
        if late: self.word, self.mix = nn.Linear(384, dim), nn.Parameter(torch.tensor([1., 1.]))
        self.scale = nn.Parameter(torch.tensor([2.5, 2.5])); self.none = nn.Parameter(torch.tensor([4., 4., 4.]))  # missing, absent, unsaid

    def tokenizer(self):
        tok = BertTokenizerFast(vocab={t: i for i, t in enumerate(self.vocab)}, do_lower_case=True)
        assert tok('revenue')['input_ids'][1] == self.vocab.index('revenue')
        return tok

    def encode(self, tok, texts):
        """A vector for each text, one for each of its words, and which of those count."""
        x = tok(texts, padding=True, truncation=True, max_length=MAX, return_tensors='pt').to(self.none.device)
        h = self.bert(input_ids=x['input_ids'], attention_mask=x['attention_mask']).last_hidden_state; m = x['attention_mask'][..., None]
        inner = x['attention_mask'].clone(); inner[:, 0] = 0; inner.scatter_(1, x['attention_mask'].sum(1, keepdim=True) - 1, 0)  # not [CLS] and [SEP]
        return (h * m).sum(1) / m.sum(1), h, inner

    def scores(self, asks, options):
        """How well each request fits each option: once for picking widgets, once for picking values."""
        (q, qw, qm), (o, ow, om) = asks, options; e = F.normalize(self.option(o), dim=-1); out = [F.normalize(ask(q), dim=-1) @ e.T for ask in (self.ask_widget, self.ask_value)]
        if self.settings['late']:  # each word of the request with the word of the option that fits it best
            a, b = F.normalize(self.word(qw), dim=-1), F.normalize(self.word(ow), dim=-1)
            s = torch.einsum('qid,ojd->qoij', a, b).masked_fill(om[None, :, None] == 0, -1.).amax(-1); late = (s * qm[:, None]).sum(-1) / qm.sum(1).clamp(min=1)[:, None]
            out = [m + w * late for m, w in zip(out, self.mix)]
        return [m * s.exp() for m, s in zip(out, self.scale)]


def restore(path, device='cpu'):
    saved = torch.load(path, weights_only=False); net = Net(saved['vocab'], **saved['settings']); net.load_state_dict(saved['state']); return net.to(device), saved
