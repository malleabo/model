"""One yardstick for every model: predictions are (action, target, confidence)."""


def tally(gold, pred, cut):
    """Returns (right, wrong, passed). A prediction of "other", or one under the cutoff, is passed on."""
    right = wrong = 0
    for (action, target), (a, t, p) in zip(gold, pred):
        if p < cut or 'other' in (a, t): continue
        if (a, t) == (action, target): right += 1
        else: wrong += 1
    return right, wrong, len(gold) - right - wrong


def pick_cut(gold, pred, allowed=.02):
    """The cutoff that gets most requests right on the dev set with at most `allowed` of them wrong."""
    cuts = [c / 200 for c in range(20, 200)]
    fits = [c for c in cuts if tally(gold, pred, c)[1] <= allowed * len(gold)]
    return max(fits, key=lambda c: (tally(gold, pred, c)[0], c)) if fits else .995


def report(name, gold, pred, cut):
    right, wrong, passed = tally(gold, pred, cut)
    can = sum(a != 'other' for a, _ in gold)
    exact = sum((a, t) == g for g, (a, t, _) in zip(gold, pred))
    print(f'{name:34} best guess {exact / len(gold):4.0%} | handled {right}/{can} ({right / can:.0%}), wrong {wrong}, passed {passed} of {len(gold)} at {cut:.2f}')
    return right / can, wrong
