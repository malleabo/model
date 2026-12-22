"""Validates app files and parses them for training. See FORMAT.md."""
import re, sys

ACTIONS = {'add', 'remove', 'bigger', 'smaller', 'first', 'last', 'change', 'other'}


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
            elif kind == 'T':
                name, title = rest.split(': ', 1); widgets[name]['title'] = title
            elif kind == 'M':
                where, text = rest.split(': ', 1); where, value = where.split('=', 1); name, prop = where.split('.')
                if value not in widgets[name]['props'][prop]: raise ValueError(f'{prop} has no value {value}')
                widgets[name].setdefault('meanings', {}).setdefault(prop, {})[value] = text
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
            else: raise ValueError('lines start with #, W, T, P, M, N or R')
        except Exception as e: raise SystemExit(f'{path}:{n}: {e}\n  {line}')
    if not app or not widgets: raise SystemExit(f'{path}: needs a "# app" line and widgets')
    return {'app': app, 'widgets': widgets, 'nouns': nouns, 'requests': requests}


if __name__ == '__main__':
    for path in sys.argv[1:]:
        c = catalog(path); print(path, len(c['widgets']), 'widgets,', len(c['nouns']), 'phrases,', len(c['requests']), 'requests')
