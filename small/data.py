"""Turns the text files into training examples: a request, an app's options in the product's own words, and a screen."""
import glob, json, pathlib, random, re
import check
from templates import N as LAYOUT, O, P as TEMPLATES, T as NOUNS, fix, ref

HERE = pathlib.Path(__file__).parent; DATA = HERE / 'data'; OLD = HERE.parent / 'data'
INTENTS = ['show', 'remove', 'bigger', 'smaller', 'first', 'last', 'compact', 'roomy', 'undo', 'clear', 'other', 'beyond']
MOVES = ['remove', 'bigger', 'smaller', 'first', 'last']
SCREENS = ['compact', 'roomy', 'undo', 'clear']
VAGUE = 'tidy;tidy up;tidy this up;clean;clean up;clean this up a bit;fix it;fix this;make it nice;make it better;improve this;sort it out;organise it;do something with this;change it;change something;help'.split(';')
# Requests aimed at an assistant's own controls would read as "undo" or "clear" here.
SKIP = {'cancel', 'reset_settings', 'repeat', 'no', 'yes', 'maybe', 'change_speed', 'order_status', 'order'}
# Not for this model: settings, pages, and placing one thing by another. Seeing one, it should hand over.
BEYOND = """make it dark;dark mode;use a dark theme;switch to light mode;light theme please;change the colors;make it blue;different colors;can we have a darker look;my eyes hurt, too bright;brighter please;change the theme
last 90 days;only this week;show the last 7 days;past month instead;make it 90 days;use the last quarter for everything;change the period;just today;switch everything to this year
open the {p} page;go to {p};take me to the {p} page;back to {p};open {p};switch to the {p} tab;where is the {p} page;go back to the main page;home page;next page
add {p} to my sidebar;put {p} in the menu;take {p} out of the sidebar;remove {p} from the menu;hide the {p} tab;i don't need the {p} pill;move the sidebar to the right;menu on top;hide the sidebar;put {p} first in the menu;sort the menu by name;show the menu;add a page for {p}
put {t} next to {u};{t} beside {u};move {t} above {u};{t} below {u};swap {t} and {u};put {t} to the left of {u};switch {t} and {u} around;{t} should sit under {u};i want {t} right next to {u};place {t} before {u};drag {t} over {u};{t} and {u} side by side
hide {t} and show {u};show {t} and {u};remove {t} and {u};add {t}, {u};{t} and {u};put {t} first and hide {u};make {t} bigger and {u} smaller;get rid of {t} and also {u}""".split('\n')
BEYOND = [line.split(';') for line in BEYOND]
PAGES = 'overview;orders;reports;settings;team;finance;sales;schedule;customers;stock;home;billing;marketing;calendar;inventory;planning'.split(';')


def words(name): return re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', name).lower().replace('_', ' ').replace('-', ' ')
def numbers(text): return [int(n) for n in re.findall(r'\d+', text)]


class App:
    """An app's widgets, described as `questions()` in @malleabo/ai describes them."""
    def __init__(self, made):
        self.about, self.widgets, self.nouns = made['app'], made['widgets'], made['nouns']
        self.titles = {t: w.get('title') or words(t) for t, w in self.widgets.items()}
        self.subject = {t: next((p for p, s in w['props'].items() if isinstance(s, list) and not s[0].isdigit()), None) for t, w in self.widgets.items()}
        self.rows = [(text, {'add': 'show', 'change': 'show'}.get(a, a), {'it': 'it', '?': '?', '-': '-'}.get(n[0], n), p) for a, n, p, text in made['requests']]
        self.phrases = {}
        for t, given, text in self.nouns:
            if len(given) == 1 and self.subject[t] in given: self.phrases.setdefault((t, given[self.subject[t]]), []).append(text)

    def options(self, thin=0.):
        """Every widget, and every value of its subject: (type, value or None, text). `thin` is how often a value gets a meaning it doesn't have."""
        out = []
        for t, w in self.widgets.items():
            title = self.titles[t]; out.append((t, None, f"{title}: {w['about']}")); p = self.subject[t]
            for v in w['props'][p] if p else ():
                said = w.get('meanings', {}).get(p, {}).get(v) or (random.choice(self.phrases[t, v]) if thin and (t, v) in self.phrases and random.random() < thin else None)
                out.append((t, v, f'{title}, {words(v)}: {said}' if said else f"{title}, {words(p)} {words(v)}. {w['about']}"))
        return out

    def node(self, t, props):
        w = self.widgets[t]; shown = ', '.join(f'{words(p)} {words(str(v))}' for p, v in props.items())
        return f"{self.titles[t]}: {w['about']}" + (f' ({shown})' if shown else '')

    def first(self, t, **set_):
        return {p: set_.get(p, s[0] if isinstance(s, list) else str(s[0])) for p, s in self.widgets[t]['props'].items()}

    def screen(self):
        """A screen someone could have: some of the widgets, now and then two of a kind."""
        out = []
        for t, w in self.widgets.items():
            for k in range(random.choice([0, 1, 1, 1, 1, 2]) if self.subject[t] else random.choice([0, 1, 1, 1])):
                props = {p: random.choice(s) if isinstance(s, list) and random.random() < .5 else s[0] if isinstance(s, list) else str(random.randint(*s)) for p, s in w['props'].items()}
                if not any(n[0] == t and n[1].get(self.subject[t]) == props.get(self.subject[t]) for n in out): out.append((t, props))
        random.shuffle(out); return out

    def details(self):
        """The other props, each with its values: (type, prop, kind, values, texts)."""
        out = []
        for t, w in self.widgets.items():
            for p, s in w['props'].items():
                if p == self.subject[t]: continue
                if isinstance(s, tuple): out.append((t, p, s, None, [f'{words(p)}: how many']))
                else: out.append((t, p, None, s, [f"{words(p)}: {w.get('meanings', {}).get(p, {}).get(v) or words(v)}" for v in s]))
        return out


def load(pattern): return [App(check.catalog(str(f))) for f in sorted(pathlib.Path(DATA).glob(pattern))]
def held(pattern): return [App(check.catalog(f)) for f in sorted(glob.glob(str(OLD / 'heldout' / pattern)))]


def clinc(split, seed=5):
    d = json.load(open(OLD / 'public/clinc150.json')); rows = [t for t, i in d[split] + d.get('oos_' + split, []) if i not in SKIP]
    random.Random(seed).shuffle(rows); return rows


def shop():
    """The demo shop: its catalog, with the requests written for it, and those of the older shop that still make sense."""
    catalog = open(DATA / 'shop/catalog.txt').read(); parts = [f for f in ('train_a', 'train_b') if (DATA / f'shop/{f}.txt').exists()]
    import tempfile
    with tempfile.NamedTemporaryFile('w', suffix='.txt') as f:
        f.write(catalog + ''.join(open(DATA / f'shop/{p}.txt').read() + '\n' for p in parts)); f.flush(); app = App(check.catalog(f.name))
    metric = {'revenue': 'revenue', 'orderscount': 'orders', 'aov': 'aov', 'conversion': 'conversion', 'visits': 'visits', 'refunds': 'refunds'}
    plain = lambda s: re.sub(r'[^a-z0-9 ]', '', s.lower()).strip(); seen = {plain(r[0]) for r in app.rows}
    for f in ('train_a', 'train_b'):
        for line in open(OLD / f'shop/{f}.txt'):
            action, target, text = line.strip().split('|')
            if plain(text) in seen or action in ('bars', 'line', 'other') or target == 'overview': continue
            action = 'show' if action == 'add' else action
            if action in SCREENS: app.rows.append((text, action, '-', {})); continue
            if target == 'none': app.rows.append((text, action, 'it', {})); continue
            if target in metric:
                daily = re.search(r'chart|graph|plot|trend|per day|by day|daily|every day|over time', text, re.I); m = metric[target]
                app.rows.append((text, action, ['Kpi'] if m in ('aov', 'conversion') else ['TrendChart'] if daily else ['Kpi', 'TrendChart'], {'metric': m}))
            elif target == 'products': app.rows.append((text, action, ['TopProducts'], {'by': 'units'} if re.search(r'\bunits?\b|quantity|popular|most (bought|sold|ordered)', text, re.I) else {}))
            elif target in ('orders', 'ship'): app.rows.append((text, action, ['OrdersTable'], {'status': 'unfulfilled'} if target == 'ship' else {}))
            elif target == 'stock': app.rows.append((text, action, ['LowStock'], {}))
    return app


def shop_dev(app):
    """The single, simple requests of the shop's development set, to choose the best weights. `score.mjs` runs all of it."""
    rows = []
    for line in open(DATA / 'shop/dev.txt'):
        want, text = line.rstrip('\n').split('|', 1); action, _, what = want.partition(':'); what, _, value = what.partition('=')
        if ' + ' in want or action in ('theme', 'period', 'page', 'place'): continue
        if action in ('none', 'missing'): rows.append((text, 'other', '-', {}))
        elif action in SCREENS or what == 'it': rows.append((text, action, 'it' if what else '-', {}))
        elif action == 'show' or not value: rows.append((text, action, what.split('/'), {app.subject[what.split('/')[0]]: value} if value else {}))
    return rows


class Sampler:
    """Draws (text, intent, widgets, props, props nobody can judge) for one of the apps."""
    def __init__(self, apps, main=None):
        self.apps, self.main = apps, main
        old = [l.strip().split('|') for f in ('train_a', 'train_b') for l in open(OLD / f'shop/{f}.txt')]
        self.layout = [(t, a) for a, _, t in old if a in SCREENS] + [(t, a) for a, ts in LAYOUT.items() for t in ts.split(';')]
        known = re.compile(r'customer|countr|\bmap\b|review|rating|competitor|goal|target|hour|channel|theme|dark|color|background|week|month|day', re.I)
        self.other = [t for a, _, t in old if a == 'other' and not known.search(t)] + [t for t in O if not known.search(t)] + VAGUE * 2; self.human = clinc('train')[:6000]
        self.templates = {a: p.split(';') for a, p in TEMPLATES.items()}

    def phrase(self, app):
        """A noun phrase for one of its widgets: a written one, or its title."""
        if app.nouns and random.random() < .75: return random.choice(app.nouns)
        t = random.choice(list(app.widgets)); p = app.subject[t]; v = random.choice(app.widgets[t]['props'][p]) if p and random.random() < .3 else None
        return t, {p: v} if v else {}, f'{words(v)} {app.titles[t]}' if v else app.titles[t]

    def templated(self, app):
        action = random.choice(['add', 'add', 'add', 'remove', 'remove', 'bigger', 'smaller', 'first', 'last']); t, props, phrase = self.phrase(app); points = action != 'add' and random.random() < .15
        if points: phrase = random.choice(ref)
        text = random.choice(self.templates[action]).replace('{t}', ('' if points else random.choice(['', '', 'the ', 'my '])) + phrase).replace('#', '30')
        # The template may mention a time span that nobody labelled.
        return text, 'show' if action == 'add' else action, 'it' if points else [t], {} if points else props, not points

    def beyond(self, app):
        text = random.choice(random.choice(BEYOND)); article = lambda: random.choice(['', 'the ', 'my '])
        return text.replace('{p}', random.choice(PAGES)).replace('{t}', article() + self.phrase(app)[2]).replace('{u}', article() + self.phrase(app)[2]), 'beyond', '-', {}, False

    def draw(self, app):
        r = random.random()
        if r < .08: e = random.choice(self.layout) + ('-', {}, False)
        elif r < .13: e = (random.choice(self.human), 'other', '-', {}, False)
        elif r < .18: e = (random.choice(self.other), 'other', '-', {}, False)
        elif r < .24: e = self.beyond(app)
        elif r < .42: e = self.templated(app)
        else: e = random.choice(app.rows) + (False,)
        text = e[0]
        if e[1] == 'show' and random.random() < .1: text += random.choice([' too', ' as well', ' also', ' too please', ' as well pls'])
        return (fix(text) if random.random() < .5 else text,) + e[1:]
