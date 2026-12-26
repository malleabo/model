# Embedded request models: research so far

21–22 December 2026. How well can a small model, running in the customer's frontend, turn "what do i need to ship" into the right change on a dashboard?

## Summary

- **Training a model for each app works best.** On three apps it had never seen, a 7 MB model trained for the app handled 50 of 93 doable requests with 1 mistake. A general model handled 33 with 8 mistakes.
- **On the demo shop, which has the most training data, it handles 128 of 146 with 3 mistakes.** The original model managed 50 with 11.
- **Data matters more than size.** Better phrases took the 72 KB model from 50 to 105. A network 3.6 times larger added 2 of 93.
- **A manifest of about 60 phrases per app barely helped the general model** (33 to 35), within the noise.
- **Best so far: a small model in front of a hosted one** (experiment 9). On the demo shop it gets more right than the hosted one alone, with 61% fewer requests sent out.
- All text here, tests included, was written by AI. No real user has been measured.

## How it is measured

A model may act, or decline when its confidence is under a cutoff.

- **Handled:** it acted, with the right action on the right widget. Counted against requests the app can do.
- **Wrong:** it acted, and shouldn't have or did the wrong thing. This is what users would notice most.
- **Best guess:** how often its first choice is right, ignoring confidence.

Cutoffs are chosen on separate development data, to keep mistakes on it near 2% for the shop, 3% for a customer and 4% for the general model. Ranges below are 95% intervals.

Test sets:

| Set | Requests | Doable |
| --- | --- | --- |
| Shop test | 170 | 146 |
| Three new apps: marina, auction house, wind farm | 120 | 93 |
| The original shop test | 60 | 47 |
| Off-topic requests written by people (CLINC150) | 2,000 | 0 |

## Data

AI agents wrote the text, several at a time. Writers of training text could not see the tests, and test writers could not see the training text or templates.

| Data | Amount |
| --- | --- |
| Shop, hand-written style | 1,364 requests, after removing 41 that also appeared in a dev or test set |
| Shop, templated | about 10,000 requests from the original script |
| 60 made-up apps | 507 widgets, 2,533 requests, 1,508 noun phrases |
| Each of the three test customers | about 450 requests and 60 noun phrases; 90 of the requests only set the cutoff |

## Experiments

### 1. Is the original model too small?

We kept the original training data and swapped in pretrained sentence models, with the same simple classifier on top. Scored on the original 60:

| Encoder | Best guess right |
| --- | --- |
| Original, hashed words (72 KB) | 45 |
| MiniLM-L6 | 47 |
| BGE-small | 53 |

Allowed one mistake, they handled 32, 25 and 34 of 47. A stronger encoder alone was not the answer.

### 2. Better data, same tiny model

| Shop test | Handled | Range | Wrong |
| --- | --- | --- | --- |
| Original data | 50 of 146 (34%) | 27–42% | 11 |
| Plus hand-written phrases | 105 of 146 (72%) | 64–79% | 9 |

The largest single gain in the project.

### 3. A small transformer that reads the catalog

Three layers cut from BGE-small, 7.1 million weights, 7 MB at 8 bits. It matches a request against the text of each widget and prop value, so no app is hard-coded.

The first version did well on the shop (120 of 146, 4 wrong) and badly on new apps: 66 of 186 (35%), 5 wrong, over six apps. It had memorized its training apps, scoring 100% on them. Two causes:

- It judged "this app doesn't have that" from the request's words, not from how well the catalog matched. On the development apps it refused 60 of 165 valid requests.
- Cutting to three layers lost general language knowledge. It picked the right widget for 73% of those requests. Full BGE-small managed 78% with no training at all.

For the general model, refusing now depends only on how well the catalog matches.

### 4. General, manifest or custom?

Three new apps, 93 doable requests:

| Model | Size | Handled | Range | Wrong |
| --- | --- | --- | --- | --- |
| General, bare catalog | 7 MB | 33 (35%) | 27–46% | 8 |
| General, with manifest | 7 MB | 35 (38%) | 28–48% | 7 |
| General, with manifest, 12 layers | 26 MB | 40 (43%) | 33–53% | 4 |
| Tiny, trained for the app | about 72 KB | 22 (24%) | 16–33% | 0 |
| **Transformer, trained for the app** | 7 MB | **50 (54%)** | 44–64% | **1** |
| Transformer, trained for the app, 12 layers | 26 MB | 52 (56%) | 46–66% | 0 |

By app, the 7 MB custom model handled 15 of 31 (marina), 19 (auction) and 16 (wind). Training took about 160 seconds each on a GTX 1060.

Two things stand out:

- **Correction.** An earlier version of this report said the custom model's best guess was right on 85 of 120 requests. The script counted correct refusals as mistakes. The real figure is about 92%.
- **The cutoff was far too strict.** With 90 development requests, one or two mistakes move it a long way. At a cutoff of 0.5 instead of about 0.9, the custom models handle 80 of 93 with 4 wrong. That cutoff was found on the test itself, so read it as what is possible.

### 5. The shop model that shipped

The general model, trained further on the shop. Two problems turned up by typing at it, not in the test scores:

- "add sales too" removed a widget. "Too" had mostly been seen in phrases like "too big".
- "tidy" cleared the whole page.

More phrases fixed both, and each has a test in the website repo.

| Shop | Handled | Wrong |
| --- | --- | --- |
| Test | 128 of 146 (88%, range 81–92%) | 3 |
| Original 60 | 41 of 47 (87%) | 3 |
| People's off-topic requests | – | 39 of 2,000 (2%) |

It answers in roughly 10–55 ms in a desktop browser. Phones have not been measured. The JavaScript version gives the same answers as the training code on the sample checked by the website's tests.

### 6. One model for every role

Can the shop model respect what a user may have, without retraining? We gave it a smaller catalog and replayed the 340 development and test requests:

| Taken away | Requests for it | Refused or unsure | Acted anyway |
| --- | --- | --- | --- |
| Low stock | 20 | 20 | 0 |
| Top products | 20 | 20 | 0 |
| Overview | 20 | 20 | 0 |
| Revenue and average order figures | 45 | 45 | 0 |
| Orders waiting to ship | 18 | 17 | 1 |
| Everything but orders and stock | 145 | 145 | 0 |

The one it acted on, it misread as a different, allowed widget. In the first five cases 1 of 1,235 other requests was affected, and it became unsure. In the last, some order counts moved from a chart to the number tile, because charts were taken away.

The first version had a flaw: asked for a "revenue chart" with revenue off limits, it offered a chart of something else. The model now also works out what was asked for in full, and refuses if any part isn't allowed.

### 7. A hosted decision model instead

Decision models ("System One" models, such as TypeSafe's Jev, Google's Gemini Decision and Cloudflare's Clef) answer typed questions with probabilities and write no text. We turned each catalog into questions and gave the same hidden tests to Clef-flash, with no training. `decide.py` is the test.

| Three new apps, 93 doable requests | Handled | Wrong | Time |
| --- | --- | --- | --- |
| Our general model, with manifest | 35 (38%) | 7 | about 20 ms |
| Our model trained for the app | 50 (54%) | 1 | about 20 ms |
| Clef-flash | 66 (71%) | 11 | 296 ms median, 506 ms at the 95th percentile |
| Clef-flash, with manifest | 65 (70%) | 11 | 289 ms median |

It handles more than a model trained for the app, but makes more mistakes at the cutoff chosen for it. The manifest did not help. A request used about 1,400 tokens, or $0.05 per 1,000 requests. These were first-draft questions.

### 8. Redesigning the questions

The first draft copied our own model's labels. Its mistakes came from the questions, not from the model, so we rebuilt them around the user's actual screen. `bench.js` tests the real `@malleabo/ai` package, and counts "add" and "change" as one action, because both mean "make sure this is on the screen, like so".

| Change | Development apps, handled at about 4% wrong |
| --- | --- |
| Asks about widgets on the screen, so "that one" means something | 62 of 93 |
| Splits one question of 12 actions into two | 87 of 93 |
| Leaves out details it isn't sure of | 90 of 93 |
| Lists every value as its own option, on another half of the requests | 85 of 90 |
| Weighs "that isn't on the screen" against the other answers | 89 of 90 |

| Hidden tests, Clef-flash, no training | Handled | Wrong | Which version |
| --- | --- | --- | --- |
| Three new apps | 87 of 93 (94%) | 3 | Before values were listed as options |
| Demo shop | 96 of 146 (66%) | 12 | Before values were listed as options |

The shop did badly for a clear reason: its number widget was described as "one big number", so the model could not know that it shows conversion. On the question that did list values, it chose "conversion" with 89% certainty. That led to listing values as options, and to better descriptions. **The final version has not been scored on the hidden tests yet.** The free allowance for the day ran out.

A request takes about 240 ms and 1,700 tokens, or $0.07 per 1,000.

### 9. A small model again, in front of the hosted one

22 December 2026. The hosted model stays, but only for what a small one isn't sure of. Three changes made the small one better:

- **More apps.** 158 instead of 60, with 9,394 requests instead of 2,533.
- **A base that was built small.** The old one was a 12-layer model cut to 3 layers, which lost language knowledge.
- **It scores the product's own options**, comparing word by word as well as whole texts.

First guesses on nine development apps it never trained on, after 1,500 steps:

| Base | Size | First guess right | Handled at most 4% wrong |
| --- | --- | --- | --- |
| bge-micro, 3 layers, 60 apps, 900 steps | 7 MB | 66% | 30% |
| bge-micro, 3 layers | 7 MB | 76% | 47% |
| arctic-xs, 6 layers | about 13 MB | 76% | 54% |
| **MiniLM, 6 layers** | 13 MB | 80% | 64% |
| BGE-small, 12 layers | 24 MB | 84% | 72% |

**Learning from a larger model helped the general model, not the shop's.** BGE-small was trained 2,600 steps further as the teacher, then MiniLM learned from it for 4,000. The shop's model was trained the same way, from a teacher that knew the shop. Handled on development data through the real package, at most 2% wrong:

| | Before | With a teacher |
| --- | --- | --- |
| General model, new apps | 164 of 279 (59%) | 192 of 279 (69%) |
| Shop model, shop requests | 124 of 186 (67%) | 126 of 186 (68%) |

The new general model shipped. The shop's didn't: two more is within the noise, so its hidden test wasn't run and the site keeps the earlier one.

Hidden tests, each looked at once with a cutoff chosen on development data, through the real package:

| Test | Handled alone | Wrong |
| --- | --- | --- |
| Marina, auction house and wind farm, never trained on them | 65 of 93 (70%) | 2 of 120 |
| The same, before learning from a teacher | 54 of 93 (58%) | 2 of 120 |
| The same, old general model | 33 of 93 | 8 |
| The same, old models trained for each app | 50 of 93 | 1 |
| Demo shop, trained on it, every kind of request | 138 of 224 (62%) | 9 of 240 |

What a visitor of the demo shop gets, on the same 240 requests:

| | Right | Wrong | Requests sent to Clef |
| --- | --- | --- | --- |
| Clef-flash alone | 167 of 224 | 29 | 240 |
| Small model, then Clef-flash | 188 of 224 | 28 | 93 |

Of the 9 that the small model got wrong, Clef got 3 right. The shop's training and test requests were written by different agents of the same AI family, which flatters the small model. The three hidden apps have now been scored with each generation of models, but nothing was tuned on them.

A request takes about 45 ms on a desktop. With the processor slowed down 6 times it takes 0.3 to 1 second, after more than 14 seconds of getting ready in the background.

## 10. Several changes at once, and saying no (23 December)

The release test of 22 December failed 5 of 7 parts. The weakest were several changes in one message (45%) and requests that no screen can answer.

**Several changes: code cuts the message, the model hears one request at a time.** `clauses.ts` in the framework turns "wind and tides are too tiny, make em bigger" into "make wind bigger" and "make tides bigger". Fully right, with Clef-flash:

| Set | Before | After |
| --- | --- | --- |
| Practice, tuned on this | 42 of 90 | 82 of 90, 2 wrong |
| Hidden exam, first look | 42 of 90, 17 wrong | 78 of 90, 8 wrong |
| Hidden exam, the version that shipped | | 77 of 90, 9 wrong |

The bar, set beforehand, was 75% right and at most 7 wrong, so it failed on the wrong ones.

**Saying no: ask whether any widget answers the question.** Word rules for jobs and reasons came first. They cost too many real requests: 40 of 45 went down to 33. One yes/no question does better, but only asked by itself. Together with the other questions it kept 39 of 45 and declined 34, alone 43 and 40. **Clef's questions influence each other when they are asked together.** Others may gain from being asked apart too, at a higher price.

| Hidden exam, 45 real requests and 45 others | Before | First look | Shipped |
| --- | --- | --- | --- |
| Real ones right | 43 | 43 | 43 |
| Others wrongly acted on | 13 | 3 | 6 |

The release test (`final.js`) still fails, on wrong answers for the shop (9, at most 8), the demo (13, at most 7) and several changes, and on the pages (73%, needs 80%). No part is worse than on the 22nd. All requests were written by AI.

## 11. Pages and the sidebar (26 December)

The release test had pages at 35 of 48. Two of the misses were mistakes in the test: "make it light" on a page that is light already changes nothing, and counted as a miss. So the real start was 37.

**Ask about the menu apart, and don't say which page is open.** With 143 practice requests about pages:

| Asked | What to do | Which page |
| --- | --- | --- |
| With the open page mentioned | 133 of 143 | 102 of 110 |
| What and which in separate calls | 135 of 143 | 93 of 110 |
| Together, open page not mentioned | 133 of 143 | 102 of 110 |

The last one shipped. Its misses are nearly all "this page" or a page called by its name, and code handles both exactly, typos included. Asking it for every request made "how are people finding us" open the Marketing page, so it is only asked when a page, the menu or going somewhere comes up.

| Set, 100 requests each | Before | After |
| --- | --- | --- |
| Practice, tuned on this | 79 right, 1 wrong | 97 right, 0 wrong |
| Hidden exam: the shop, and two apps never tried with pages | 79 right, 5 wrong | 97 right, 2 wrong |

The bar, set beforehand, was 80% right and at most 6 wrong. In the release test pages now pass (46 of 48), and the other parts did not change. It still fails on wrong answers for the shop (9, at most 8), the demo (13, at most 7) and several changes (9, at most 7). `node pages.mjs dev` and `test` repeat this. With the small model first, as on the website (`--small`), the exam score is the same, 97 right and 2 wrong. That took a fix: the small model used to answer "where do i go to pack and send stuff" by showing the orders list, so it now passes on everything that may be about pages. All requests were written by AI.

## 12. The demo (26 December)

The release test had the demo at 94 of 119, 13 wrong. Six of those 13 were mistakes in the test: "wipe the whole page" did wipe it, and "past 30 days" on a page that shows 30 days needs no change. `demo.mjs` scores what the screen looks like afterwards, on three screens, one of them empty as on the website. `final.js` now scores the demo the same way for those cases.

What helped, all in code:

- **Undo and emptying the page are exact.** After a change to the map, "scratch that" and "i liked it before" used to delete the map. 38 of 38 phrases I made up now go right, from 22, and none of 4,170 other requests is taken for one.
- **A widget that answers the question settles it.** Clef spreads its odds over 17 actions, so "is saturday or sunday better for sales" came out as nothing. If the separate question says a widget helps (0.7 or more), and Clef isn't sure of something else, it is shown.
- **Votes for the same thing count together:** a number and a chart of refunds, or two readings that change the same thing.
- **A sidebar only goes if they mention it,** and enlarging something that isn't there no longer enlarges something else.

| 120 requests each, small model first as on the website | Before | After |
| --- | --- | --- |
| Practice, tuned on this | not scored | 120 right |
| Hidden exam | 111 right, 3 wrong | 115 right, 2 wrong |
| Hidden exam, Clef alone | 103 right, 4 wrong | 112 right, 3 wrong |

The bar, set beforehand, was 80% right and at most 6% wrong, so the old version would have passed as well. The gain with the small model in front is small enough to be luck. Undo is the weakest part of the exam: 3 of 5, before and after. The exam was run three times, with the same score, and its lines were never read.

The release test still fails on the old shop requests (9 wrong, at most 8) and on several changes at once (9, at most 7).

### Where that left us before experiment 9

| | Hosted decision model | Model trained for the app |
| --- | --- | --- |
| Training data | None | About 500 phrases |
| Works on a new app | At once | After training |
| Three new apps | 87 of 93, 3 wrong | 80 of 93, 4 wrong at its best cutoff |
| Time per request | About 240 ms | About 25 ms |
| What users type | Sent to the model's company | Stays on the device |

A trained model still makes sense for customers who can't send text out, or need it offline.

## Why to be careful with these numbers

- **No real users.** The same family of AI wrote training and test text, which probably flatters every trained model here.
- **New-app scores depend on who wrote the phrases.** With every prop exact, the custom models handled 49 of 93 test requests (53%), but only 99 of 250 (40%, 6 wrong) of the development requests, which came from the same writers as their training text. Those lean harder on trade slang. Real use could land at either end, or below.
- **Small tests.** Many of the ranges in experiment 4 overlap. The manifest result could be a small gain or none.
- **The shop test was scored for several versions.** Choices were made on development data, but repeated looks still make a result a little optimistic.
- **One run each.** We have not repeated training with other random seeds.
- **Props are not in the headline.** Requiring every prop to be exact, the three custom models handled 49 of 93 with 2 mistakes.
- **The manifest was only tested one way:** each phrase as an extra line to match. Other designs may do better.

## Mistakes worth remembering

- A library update silently ignored our word list, so every word became "unknown". Training still ran.
- An early manifest test scored exactly the same as no manifest, because the scoring code never used it. Identical numbers usually mean a bug.
- 25 of 170 development phrases and 5 of 170 test phrases also appeared in training by coincidence. They are now removed from training automatically.

## Open questions, in order

1. **Real requests.** Collect a few hundred from people, for the shop and one real app.
2. **How much data does a customer need?** Train one app on 450, 900 and 1,500 phrases and plot the result. This decides what the service costs to deliver.
3. **A better cutoff.** Use more development requests, or cross-validation, to close the gap between 71% and 54%.
4. **Repeat runs** with several seeds, to learn how much results vary.
5. **The manifest as an open standard** that also feeds custom training.
6. **Licensing.** Check Anthropic's terms on selling models trained on Claude-written text, or generate the data with an openly licensed model.

The README has the commands for experiment 9. For the earlier ones, check out the tag `embedded-model`. Training is random, so expect small differences.
