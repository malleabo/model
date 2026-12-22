# Malleabo model

**The product now uses a hosted decision model, so nothing here ships.** This repo holds the tests that model is scored on, and the earlier approach: training a small model per app that runs in the browser. `RESEARCH.md` compares them.

## Score a decision model

```sh
export CLOUDFLARE_ACCOUNT_ID=... CLOUDFLARE_API_TOKEN=...
node bench.js dev clef-flash --errors   # tune on this
node bench.js test clef-flash           # three hidden apps: look once, at the end
node bench.js shop clef-flash
```

It stops before Workers AI's free daily allowance runs out. A full run uses about 3,000 of the 10,000 free neurons. `decide.py` is the first draft it replaced.

Trains a small model that turns a request ("what do i need to ship") into an action, a widget and its props. It runs in the customer's frontend as one weights file and `reader.js`, with no server.

## Train one for a customer

1. Copy `data/apps/marina.txt` and describe the app's widgets in it (`data/FORMAT.md` explains the lines).
2. Add phrases: about 60 `N` lines and 450 `R` lines, written the way that business talks.
3. Train, ideally with a separate file of test requests that nobody writing step 2 has seen:

```sh
uv run customer.py data/apps/marina.txt --test data/heldout/test_marina.txt
```

`out/marina/` then holds `model.bin` and `reader.js`:

```js
import { reader } from "./reader.js";
const model = reader(await (await fetch("./model.bin")).arrayBuffer());
model.understand("who still owes us for mooring");
// { action: "add", widget: "BerthFees", props: { status: "overdue" }, p: ... }
```

Act on an answer only when `p` is at least `model.cut`.

If users may have different widgets, pass the manifest from the server. Nothing is retrained:

```js
const mine = model.restrict({ BerthFees: true, BerthMap: { size: ["small", "medium"] } });
```

## Try one

```sh
node try.js                      # the demo shop
node try.js marina               # a customer in out/
node try.js marina phrases.txt   # one request per line
```

## Files

| File | What it does |
| --- | --- |
| `train.py` | Trains the base model on the demo shop and 60 made-up apps. `--general` keeps the weights that do best on new apps. |
| `customer.py` | Adapts the base to one app, compares it with the alternatives, and packs it |
| `evaluate.py` | Scores a base model on apps it never saw, with and without a manifest |
| `export.py` | Packs the shop's model |
| `tiny.py` | The older 72 KB kind of model, kept as a baseline |
| `net.py`, `data.py`, `scoring.py`, `check.py` | The network, the training examples, the yardstick, the data checker |

Rebuild from nothing (`out/` is not in git):

```sh
uv sync
uv run train.py --general --steps 1200 --every 300 --lr 8e-5 --out out/general.pt
uv run evaluate.py out/general.pt --save
uv run train.py --start out/general.pt --steps 600 --every 150 --lr 6e-5 --shape 4 12 110 --out out/shop.pt
uv run export.py out/shop.pt models/shop.bin test/reader.json
```

## Results

`RESEARCH.md` has the full story: every experiment, the margins of error and what to try next.

"Handled" means the right action on the right widget, with enough confidence to act. Cutoffs come from separate development data.

Three apps kept out of base training (marina, auction house, wind farm), 120 test requests, 93 of them doable:

| Model | Size | Handled | Wrong |
| --- | --- | --- | --- |
| General, bare catalog | 7 MB | 33 | 8 |
| General, with a manifest of ~60 phrases | 7 MB | 35 | 7 |
| General, with manifest, full-size encoder | 26 MB | 40 | 4 |
| Trained for the app | 7 MB | 50 | 1 |
| Trained for the app, full-size encoder | 26 MB | 52 | 0 |

The demo shop, 170 test requests, 146 of them doable: 128 handled and 3 wrong, against 50 and 11 for the original model.

All of this text, tests included, was written by AI. Collect real requests before quoting these numbers to a customer. The test set is small, so differences of a few requests mean little.

## Credits

- The encoder starts from [BGE-small](https://huggingface.co/BAAI/bge-small-en-v1.5) (MIT).
- `data/public/clinc150.json` is [CLINC150](https://github.com/clinc/oos-eval) by Larson et al. (CC BY 3.0), used as examples of off-topic requests.
