"""Validates data files and parses them for training. See data/FORMAT.md."""
import re, sys

ACTIONS = {'add', 'remove', 'bigger', 'smaller', 'first', 'last', 'change', 'other'}
SHOP_ACTIONS = {'add', 'remove', 'bigger', 'smaller', 'first', 'last', 'bars', 'line', 'compact', 'roomy', 'undo', 'clear', 'other'}
SHOP_TARGETS = {'overview', 'revenue', 'orderscount', 'aov', 'conversion', 'visits', 'refunds', 'products', 'orders', 'ship', 'stock', 'none', 'other'}


def props(widget, text, widgets):
    out = {}
    for pair in filter(None, text.split(';')):
        key, eq, value = pair.partition('=')
        spec = widgets[widget]['props'].get(key)
        if not eq or spec is None: raise ValueError(f'{widget} has no prop "{key}"')
        if isinstance(spec, tuple):
            if not value.isdigit() or not spec[0] <= int(value) <= spec[1]: raise ValueError(f'{key}={value} is outside {spec[0]}..{spec[1]}')
        elif value not in spec: raise ValueError(f'{key}={value} is not one of {spec}')
        out[key] = value
    return out


def catalog(path):
    app, widgets, nouns, requests = None, {}, [], []
    for n, line in enumerate(open(path, encoding='utf8'), 1):
        line = line.strip()
        if not line: continue
        try:
            kind, _, rest = line.partition(' ')
            if kind == '#': app = rest
            elif kind == 'W':
                name, about = rest.split(': ', 1)
                if not re.fullmatch(r'[A-Z][A-Za-z0-9]+', name): raise ValueError('widget names are CamelCase')
                widgets[name] = {'about': about, 'props': {}}
            elif kind == 'P':
                key, values = rest.split(': ', 1); name, prop = key.split('.')
                span = re.fullmatch(r'(\d+)\.\.(\d+)', values)
                widgets[name]['props'][prop] = (int(span[1]), int(span[2])) if span else [v.strip() for v in values.split(',')]
            elif kind == 'N':
                name, given, text = rest.split('|')
                if name not in widgets: raise ValueError(f'no widget {name}')
                nouns.append((name, props(name, given, widgets), text))
            elif kind == 'R':
                action, names, given, text = rest.split('|')
                if action not in ACTIONS: raise ValueError(f'unknown action {action}')
                names = names.split(',')
                if (action == 'other') != (names == ['-']): raise ValueError('"-" goes with "other" and nothing else')
                if names[0] not in widgets and names not in (['it'], ['?'], ['-']): raise ValueError(f'no widget {names[0]}')
                if any(x not in widgets for x in names[1:]): raise ValueError('unknown second widget')
                if names == ['it'] and given:  # "make it a bar chart": some widget must have the prop
                    if not any(all(k in w['props'] for k in re.findall(r'(\w+)=', given)) for w in widgets.values()): raise ValueError('no widget has these props')
                    values = dict(p.split('=') for p in given.split(';'))
                else: values = props(names[0], given, widgets) if names[0] in widgets else {}
                requests.append((action, names, values, text))
            else: raise ValueError('lines start with #, W, P, N or R')
        except Exception as e: raise SystemExit(f'{path}:{n}: {e}\n  {line}')
    if not app or not widgets: raise SystemExit(f'{path}: needs a "# app" line and widgets')
    return {'app': app, 'widgets': widgets, 'nouns': nouns, 'requests': requests}


def shop(path):
    rows = []
    for n, line in enumerate(open(path, encoding='utf8'), 1):
        line = line.strip()
        if not line: continue
        parts = line.split('|')
        if len(parts) != 3 or parts[0] not in SHOP_ACTIONS or parts[1] not in SHOP_TARGETS or (parts[0] == 'other') != (parts[1] == 'other') or (parts[0] in ('compact', 'roomy', 'undo', 'clear') and parts[1] != 'none'):
            raise SystemExit(f'{path}:{n}: expected action|target|text\n  {line}')
        rows.append((parts[2], parts[0], parts[1]))
    return rows



def shop_train():
    """Training lines, minus any that also turn up in a dev or test file."""
    plain = lambda t: re.sub(r'[^a-z0-9 ]', '', t.lower()).strip()
    held = {plain(r[0]) for f in ('dev', 'test', 'original60') for r in shop(f'data/shop/{f}.txt')}
    return [r for f in ('train_a', 'train_b') for r in shop(f'data/shop/{f}.txt') if plain(r[0]) not in held]


if __name__ == '__main__':
    for path in sys.argv[1:]:
        if '/shop/' in path or path.startswith('shop'):
            rows = shop(path); print(path, len(rows), 'rows,', len({r[0].lower() for r in rows}), 'unique')
        else:
            c = catalog(path); print(path, len(c['widgets']), 'widgets,', len(c['nouns']), 'nouns,', len(c['requests']), 'requests')
