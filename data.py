"""Turns the text files into training examples that pair a request with a catalog."""
import glob, json, random, re
import check
from templates import N as LAYOUT, O as OTHER, P as TEMPLATES, T as SHOP_NOUNS, fix, ref

ACTIONS = ['add', 'remove', 'bigger', 'smaller', 'first', 'last', 'change', 'compact', 'roomy', 'undo', 'clear', 'other']
LAYOUTS = {'compact', 'roomy', 'undo', 'clear'}
METRIC = {'revenue': 'revenue', 'orderscount': 'orders', 'aov': 'aov', 'conversion': 'conversion', 'visits': 'visits', 'refunds': 'refunds'}
LISTS = {'overview': 'Overview', 'products': 'TopProducts', 'orders': 'OrdersTable', 'ship': 'OrdersTable', 'stock': 'LowStock'}
# Too vague to act on, least of all by clearing the page.
VAGUE = 'tidy;tidy up;tidy this up;clean;clean up;clean this up a bit;fix it;fix this;make it nice;make it better;improve this;sort it out;organise it;do something with this;change it;change something;help'.split(';')
# Requests aimed at an assistant's own controls would read as "undo" or "clear" here.
SKIP = {'cancel', 'reset_settings', 'repeat', 'no', 'yes', 'maybe', 'change_speed', 'order_status', 'order'}


def words(name): return re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', name).lower().replace('_', ' ')


class Catalog:
    """A catalog as the model sees it: one line of text per widget, prop value and number range.

    `say` is the manifest: phrases users might use for a widget, or for a widget with certain values.
    Each becomes another line that counts for the widget or value it belongs to."""
    def __init__(self, app, widgets, say=()):
        self.app, self.names = app, list(widgets); self.texts, self.widget, self.props = [], [], []
        for name, w in widgets.items():
            self.widget.append(len(self.texts)); self.texts.append(f"{words(name)}: {w['about']}")
            mine = {}
            for prop, spec in w['props'].items():
                at = len(self.texts)
                if isinstance(spec, tuple): self.texts.append(f"{words(prop)} number: {w['about']}"); mine[prop] = ('range', at, spec)
                else:
                    self.texts += [f"{words(prop)} {words(v)}: {w['about']}" for v in spec]
                    # Numbers such as 7, 30, 90 say how, not what, so they don't help pick the widget.
                    mine[prop] = ('number' if all(v.isdigit() for v in spec) else 'text', at, spec)
            self.props.append(mine)
        self.own, self.alias = len(self.texts), []
        for name, props, phrase in say:
            mine = self.props[self.names.index(name)]; owners = [mine[p][1] + mine[p][2].index(v) for p, v in props.items() if mine[p][0] != 'range'] or [self.widget[self.names.index(name)]]
            self.alias += [(o, len(self.texts)) for o in owners]; self.texts.append(phrase)


def shop_example(text, action, target):
    """Maps the shop's action and target to widgets and props. Returns None if it can't be expressed."""
    if action == 'other': return text, 'other', '-', {}, set()
    if action in LAYOUTS: return text, action, '-', {}, set()
    props, unsure = {}, set()
    if action in ('bars', 'line'):
        props['style'] = 'bar' if action == 'bars' else 'line'; action = 'change'
        if target in LISTS or target in ('aov', 'conversion'): return None  # not charts
    if target == 'none': return text, action, 'it', props, unsure
    if target in LISTS:
        if target == 'ship': props['status'] = 'unfulfilled'
        if target == 'products' and re.search(r'\bunits?\b|quantity|popular|most (bought|sold|ordered)', text, re.I): props['by'] = 'units'
        return text, action, [LISTS[target]], props, unsure | {'limit', 'threshold'}
    metric = METRIC[target]; props['metric'] = metric
    if 'style' in props: return text, action, ['TrendChart'], props, unsure
    daily = re.search(r'chart|graph|plot|trend|per day|by day|daily|every day|over time', text, re.I)
    if re.search(r'\bbars?\b', text, re.I) and daily: props['style'] = 'bar'
    days = 7 if re.search(r'\b(week|7)\b', text, re.I) else 90 if re.search(r'\b(quarter|90)\b', text, re.I) else 30 if re.search(r'\b(month|30)\b', text, re.I) else None
    if days: props['days'] = str(days)
    if metric in ('aov', 'conversion'): return text, action, ['Kpi'], props, unsure
    return text, action, ['TrendChart'] if daily else ['Kpi', 'TrendChart'], props, unsure


def shop_target(action, widget, props):
    """The reverse of shop_example, to score a model that thinks in widgets against the shop's labels."""
    if action == 'other': return 'other', 'other'
    if action in LAYOUTS: return action, 'none'
    if action == 'change': action = {'bar': 'bars', 'line': 'line'}.get(props.get('style'), 'other')
    if widget == 'it': return action, 'none'
    if widget == '?': return action, 'other'
    if widget == 'OrdersTable': return action, 'ship' if props.get('status') == 'unfulfilled' else 'orders'
    if widget in ('Kpi', 'TrendChart'): return action, {v: k for k, v in METRIC.items()}.get(props.get('metric'), 'other')
    return action, {v: k for k, v in LISTS.items()}[widget]


def load(pattern, manifests=None):
    """`manifests` maps a file name to the file whose N lines to use. By default an app uses its own."""
    out = []
    for path in sorted(glob.glob(pattern)):
        c = check.catalog(path); cat = Catalog(c['app'], c['widgets'], check.catalog(manifests(path))['nouns'] if manifests else c['nouns'])
        rows = [(t, a, {'it': 'it', '?': '?', '-': '-'}.get(n[0], n), p, set()) for a, n, p, t in c['requests']]
        out.append((cat, rows, c['nouns']))
    return out


def clinc(split, seed=5):
    d = json.load(open('data/public/clinc150.json')); rows = [t for t, i in d[split] + d.get('oos_' + split, []) if i not in SKIP]
    random.Random(seed).shuffle(rows); return rows


class Sampler:
    """Draws training examples: (catalog index, text, action, widgets, props, props we can't judge)."""
    def __init__(self, seed=0, app=None):
        """`app` is a customer's file, written like a catalog. Without it, the shop is the main app."""
        random.seed(seed); self.made = load('data/catalogs/*.txt'); raw = check.shop_train(); self.app = app
        if app:
            [(cat, rows, nouns)] = load(app); random.Random(1).shuffle(rows)
            self.dev, self.main_rows = rows[:90], rows[90:]; self.made.append((cat, self.main_rows, nouns)); self.catalogs = [m[0] for m in self.made]
        else:
            shop = check.catalog('data/shop/catalog.txt'); self.catalogs = [m[0] for m in self.made] + [Catalog(shop['app'], shop['widgets'], shop['nouns'])]
            self.main_rows = [e for e in (shop_example(*r) for r in raw) if e]
        self.main = len(self.catalogs) - 1
        self.layout = [(t, a) for t, a, _ in raw if a in LAYOUTS] + [(t, a) for a, ts in LAYOUT.items() for t in ts.split(';')]
        self.other = [t for t, a, _ in raw if a == 'other'] + list(OTHER) + VAGUE * 3; self.human = clinc('train')[:6000]
        self.templates = {a: p.split(';') for a, p in TEMPLATES.items()}

    def noun(self, i):
        """A noun phrase in a sentence template. `it` stands in now and then."""
        action = random.choice(['add', 'add', 'add', 'remove', 'remove', 'bigger', 'smaller', 'first', 'last', 'change'])
        if i == self.main and not self.app:
            target = random.choice(list(SHOP_NOUNS)); phrase = random.choice(SHOP_NOUNS[target])
            if action == 'change': action = random.choice(['bars', 'line'])
        else:
            widget, props, phrase = random.choice(self.made[i][2]); target = None
            if action == 'change': action = 'add'
        pointing = action != 'add' and random.random() < .15
        if pointing: phrase = random.choice(ref)
        text = random.choice(self.templates[action]).replace('{t}', ('' if pointing else random.choice(['', '', 'the ', 'my '])) + phrase).replace('#', '30')
        if i == self.main and not self.app: return shop_example(text, action, 'none' if pointing else target)
        # The template may mention a time span the label doesn't, so only judge the props we know.
        return text, action, 'it' if pointing else [widget], {} if pointing else props, set() if pointing else {'*'}

    def draw(self, i):
        r = random.random()
        if r < .10: t, a = random.choice(self.layout); e = (t, a, '-', {}, set())
        elif r < .16: e = (random.choice(self.human), 'other', '-', {}, set())
        elif r < .22: e = (random.choice(self.other), 'other', '-', {}, set())
        elif r < .42 and (i == self.main or self.made[i][2]):
            e = self.noun(i)
            while not e: e = self.noun(i)
        else: e = random.choice(self.main_rows if i == self.main else self.made[i][1])
        text = e[0]
        if e[1] == 'add' and random.random() < .12: text += random.choice([' too', ' as well', ' also', ' too please', ' as well pls'])
        return (fix(text) if random.random() < .5 else text,) + e[1:]
