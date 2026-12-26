# Malleabo model

Two things live here: a small model that answers requests in the browser, and the tests that it and the hosted decision model are scored on. `RESEARCH.md` tells how we got here. The approach before December 22 is tagged `embedded-model`.

## The small model

It reads a request and the options that `questions()` in `@malleabo/ai` writes, and says how likely each one is. When it isn't sure, or was never taught such a request, the hosted model gets it. Two files ship: `packages/small/model.bin` in the framework, for any app, and `public/small.bin` on the website, trained further on the demo shop.

```sh
uv sync
P=.venv/bin/python
# The general model: a small one, a large one, then the small one learns from the large one
$P small/train.py --base sentence-transformers/all-MiniLM-L6-v2 --steps 1500 --every 500 --lr 8e-5 --out out/small/new-minilm.pt
$P small/train.py --base BAAI/bge-small-en-v1.5 --steps 1500 --every 500 --lr 8e-5 --out out/small/new-bge12.pt
$P small/train.py --start out/small/new-bge12.pt --steps 2600 --every 650 --lr 6e-5 --seed 1 --out out/small/teacher.pt
$P small/train.py --start out/small/new-minilm.pt --teacher out/small/teacher.pt --steps 4000 --every 500 --lr 6e-5 --seed 3 --out out/small/general2.pt
$P small/export.py out/small/general2.pt out/small/general2.bin 0.82

# The shop's model. A teacher didn't help here.
$P small/train.py --start out/small/new-minilm.pt --main shop --shape 3 10 70 --steps 700 --every 100 --lr 5e-5 --seed 2 --out out/small/shop.pt
$P small/export.py out/small/shop.pt out/small/shop.bin
node small/score.mjs out/small/shop.bin shop dev          # suggests cutoffs
$P small/export.py out/small/shop.pt out/small/shop.bin 0.9
```

On a GTX 1060, the last two general steps took 25 and 33 minutes. The shop's took 18 on four CPU threads: set `CUDA_VISIBLE_DEVICES=` to leave the GPU alone. Training needs up to 4.5 GB of its memory, which can crash a game.

**When the shop's widgets change**, run `node small/shop.mjs`, add requests for the new ones to `small/data/shop/train_a.txt`, and repeat the shop's steps.

| File | What it does |
| --- | --- |
| `small/data/apps/` | 158 made-up apps with 9,394 requests. [Format](small/FORMAT.md). |
| `small/data/shop/` | The demo shop. `test.txt` is the final exam: look at the score once, never at the lines. |
| `small/data.py`, `net.py`, `train.py` | Training examples, the network, and the training itself. `--teacher` lets a small network learn from a larger one. |
| `small/export.py` | Packs the weights for the browser |
| `small/score.mjs` | Scores a packed model through the real `@malleabo/ai` package. `--clef` compares it with Clef. |

## Score the hosted model

```sh
export CLOUDFLARE_ACCOUNT_ID=... CLOUDFLARE_API_TOKEN=...
node bench.js dev clef-flash --errors   # tune on this
node final.js                           # the release test, with a bar set beforehand
```

Answers are cached in `out/bench`. **Don't train on them**: Cloudflare's rules forbid using the answers of its AI services for a model that competes with them.

## Credits

- The current browser models start from [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) (Apache 2.0). We fine-tune, quantize and repack the weights; the general model also learns from a [BGE-small](https://huggingface.co/BAAI/bge-small-en-v1.5) teacher.
- The older packed shop weights in Git history derive from BGE-small ([FlagEmbedding MIT notice](LICENSE-BGE)).
- `data/public/clinc150.json` is [CLINC150](https://github.com/clinc/oos-eval) from *An Evaluation Dataset for Intent Classification and Out-of-Scope Prediction* by Larson et al. ([CC BY 3.0](data/public/LICENSE-CLINC150)), used as examples of off-topic requests.
