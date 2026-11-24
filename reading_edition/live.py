"""Declared Lean expressions, strictly typed controls, and pinned offline answers.

The declaration file is trusted edition input. HTTP values are data only: never Lean source.
This module does not inspect or alter the reader's installed playground copies.
"""
import hashlib
import copy
import json
import math
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .config import EditionError, sha


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def number(value, control):
    if type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)):
        raise ValueError('expected a finite number')
    x, lo, hi, step = (Decimal(str(v)) for v in (value, control['min'], control['max'], control['step']))
    if step <= 0 or not lo <= x <= hi or (x - lo) % step:
        raise ValueError('number outside its range or step')
    typ = control['lean_type']
    if typ == 'Nat' and (x < 0 or x != int(x)):
        raise ValueError('expected a natural number')
    if typ not in ('Nat', 'Int', 'Float', 'ℚ'):
        raise ValueError('unsupported Lean numeric type')
    if typ == 'ℚ':
        num, den = x.as_integer_ratio()
        return f'(({num} : ℚ) / {den})'
    literal = format(x, 'f')
    return f'({literal} : {typ})'


def literals(declaration, values):
    controls = declaration['controls']
    if not isinstance(values, dict) or set(values) != set(controls):
        raise ValueError('expected exactly the declared controls')
    out = {}
    # Independent numeric fields first; permutation count may refer to one.
    for key, c in controls.items():
        v = values[key]
        kind = c['type']
        if kind == 'number':
            out[key] = number(v, c)
        elif kind == 'numbers':
            if not isinstance(v, list) or len(v) != c['count']:
                raise ValueError('wrong number of values')
            out[key] = '([' + ', '.join(number(x, c) for x in v) + '] : List ' + c['lean_type'] + ')'
        elif kind in ('permutation', 'subset', 'labels'):
            n = c['count']
            if isinstance(n, str):
                if n not in controls or controls[n]['type'] != 'number' or controls[n]['lean_type'] != 'Nat':
                    raise ValueError('invalid permutation count control')
                number(values[n], controls[n])
                n = int(values[n])
            if kind != 'permutation' and (type(n) is not int or not 1 <= n <= 64):
                raise ValueError('invalid label count')
            if not isinstance(v, list) or any(type(x) is not int for x in v):
                raise ValueError('expected integer labels')
            if len(set(v)) != len(v) or any(not 1 <= x <= n for x in v):
                raise ValueError('labels must be distinct and in range')
            if kind == 'permutation':
                lo = hi = n
            else:
                lo, hi = c.get('min_size', 0), c.get('max_size', n)
                if type(lo) is not int or type(hi) is not int or not 0 <= lo <= hi <= n:
                    raise ValueError('invalid label size bounds')
            if not lo <= len(v) <= hi:
                raise ValueError('label collection outside its size bounds')
            if kind == 'subset':
                v = sorted(v)
            out[key] = '([' + ', '.join(str(x) for x in v) + '] : List Nat)'
        elif kind == 'choice':
            options = {x['id']: x['literal'] for x in c['options']}
            if type(v) is not str or v not in options:
                raise ValueError('unknown choice')
            out[key] = '(' + options[v] + ')'
        else:
            raise ValueError('unknown control type')
    return out


def defaults(declaration):
    return {k: copy.deepcopy(c['default']) for k, c in declaration['controls'].items()}


def command(declaration, values):
    fields = literals(declaration, values)
    expression = declaration['expression']
    if set(re.findall(r'\{(\w+)\}', expression)) != set(fields):
        raise ValueError('expression placeholders differ from controls')
    expression = re.sub(r'\{(\w+)\}', lambda m: fields[m[1]], expression)
    return '#eval IO.println ((' + expression + ').compress)\n'


def recipe_hash(declaration, source_sha256, helper_sha256):
    return digest({'source_sha256': source_sha256, 'helper_sha256': helper_sha256,
                   'expression': declaration['expression'], 'controls': declaration['controls']})


def preset_hash(declaration, values, source_sha256, helper_sha256):
    """A preset's pinned answer: the pilot's recipe at these values, so a changed recipe or value makes it stale."""
    return digest({'recipe_sha256': recipe_hash(declaration, source_sha256, helper_sha256), 'values': values})


def build_presets(name, decl, source_sha256, helper_sha256):
    """`presets`: named starting values for a pilot's controls, so one pilot can offer a choice of examples. One preset
    is the declared defaults and shows the pilot's own default; each other one carries its own pinned output."""
    presets = decl['presets']
    if not isinstance(presets, list) or len(presets) < 2:
        raise EditionError('a live pilot needs at least two presets: ' + name)
    start, out, seen = defaults(decl), [], set()
    for preset in presets:
        label, values = preset.get('label'), preset.get('values')
        if not isinstance(label, str) or not label or label in seen:
            raise EditionError('invalid or repeated live preset label: ' + name)
        seen.add(label)
        try:
            command(decl, values)
        except ValueError as e:
            raise EditionError(f'invalid live preset values: {name}: {e}') from None
        if values == start:
            if 'precomputed' in preset:
                raise EditionError('the preset at the defaults uses the pilot default: ' + name)
            out.append({'label': label, 'values': values})
            continue
        answer = preset.get('precomputed')
        if not answer or answer.get('recipe_sha256') != preset_hash(decl, values, source_sha256, helper_sha256):
            raise EditionError('missing or stale live preset: ' + name)
        if answer.get('source_sha256') != source_sha256 or answer.get('output', {}).get('kind') not in ('html', 'table', 'text'):
            raise EditionError('invalid live preset: ' + name)
        out.append({'label': label, 'values': values, 'precomputed': answer})
    if sum('precomputed' not in x for x in out) != 1:
        raise EditionError('exactly one live preset must be the defaults: ' + name)
    if len({digest(x['values']) for x in out}) != len(out):
        raise EditionError('two live presets have the same values: ' + name)
    return out


def read_live(ed):
    path = ed.get('live', 'file')
    if not path:
        return None
    file = ed.path(path)
    doc = json.loads(file.read_text())
    if doc.get('schema') != 1 or not doc.get('pilots'):
        raise EditionError('invalid live declaration file')
    source = ed.rpath(doc['source'])
    helper = (file.parent / doc['helper']).resolve()
    if sha(source) != doc['source_sha256'] or sha(helper) != doc['helper_sha256']:
        raise EditionError('live original or helper does not match its pin')
    for name, decl in doc['pilots'].items():
        if not re.fullmatch(r'[A-Za-z0-9_-]+', name):
            raise EditionError('invalid live pilot name')
        command(decl, defaults(decl))
    return doc


def build_live(ed, known):
    doc = read_live(ed)
    if not doc:
        return None
    # A scoped edition shows only its own items' outputs (the other edition's are its).
    attachments = {k: v for k, v in doc['attachments'].items() if not ed.out_of_scope(k)}
    result = {'pilots': {}, 'attachments': attachments, 'source_sha256': doc['source_sha256'],
              # `live.evaluate: false`: the page shows each pilot's pinned Lean output and no playground, and the server
              # starts no Lean
              'static': ed.get('live', 'evaluate') is False}
    for iid, names in attachments.items():
        if iid not in known or not names or any(n not in doc['pilots'] for n in names):
            raise EditionError('live attachment has an unknown item or pilot')
    shown = {n for names in attachments.values() for n in names}
    notices = dict(ed.get('live', 'notices', default={}) or {})
    for name, decl in doc['pilots'].items():
        answer = decl.get('precomputed')
        if not answer or answer.get('recipe_sha256') != recipe_hash(decl, doc['source_sha256'], doc['helper_sha256']):
            raise EditionError('missing or stale live default: ' + name)
        if answer.get('source_sha256') != doc['source_sha256'] or answer.get('output', {}).get('kind') not in ('html', 'table', 'text'):
            raise EditionError('invalid live default: ' + name)
        entry = {k: decl[k] for k in ('title', 'notice', 'controls', 'precomputed')}
        # `live.notices`: a corrected notice, keyed by pilot, naming the record's text so a changed record stops the build.
        fix = notices.pop(name, None)
        if fix:
            if fix.get('was') != decl['notice'] or not fix.get('now'):
                raise EditionError('live notice correction does not match its record: ' + name)
            entry['notice'] = fix['now']
        entry['default_command'] = command(decl, defaults(decl))
        if 'presets' in decl:
            entry['presets'] = build_presets(name, decl, doc['source_sha256'], doc['helper_sha256'])
        # Every pilot is checked, but the page carries only those its items show.
        if name in shown:
            result['pilots'][name] = entry
    if notices:
        raise EditionError('live notice correction names an unknown pilot: ' + sorted(notices)[0])
    return result


def section_at(text, line):
    """A section containing an exercise anchor, including its exact original comment and code."""
    lines = text.splitlines(keepends=True)
    heads = [i for i, s in enumerate(lines) if re.match(r'^/\-!\s*##\s', s)]
    before = [i for i in heads if i < line]
    if not before:
        return None
    start = before[-1]
    end = next((i for i in heads if i > start), len(lines))
    # The file's namespace closure is context, not part of the final section.
    while end > start and (not lines[end - 1].strip() or re.match(r'^end(?:\s|$)', lines[end - 1])):
        end -= 1
    return (sum(map(len, lines[:start])), sum(map(len, lines[:end])), start + 1)


def build_sections(ed, data):
    lr = data.get('learning') or {}
    sits = {i: str(s['n']) for s in data['sittings'] for i in s['items']}
    found = {}
    cache = {}
    linkdoc = None
    if ed.get('links', 'file'):
        linkdoc = json.loads(ed.path(ed.get('links', 'file')).read_text())
        if linkdoc.get('schema') != 1:
            raise EditionError('invalid links schema')
    def add(iid, pg, line):
        if not pg:
            return
        source = pg['source']
        if source not in cache:
            src = ed.rpath(source)
            cache[source] = (src.read_text(), sha(src))
        text, hashed = cache[source]
        span = section_at(text, line)
        if span is None:
            return
        start, end, first = span
        key = f'{source}:{first}'
        entries = found.setdefault(iid, [])
        if any(x['key'] == key for x in entries):
            return
        links = []
        if linkdoc and source in linkdoc['files']:
            info = linkdoc['files'][source]
            if info['sha256'] != hashed:
                raise EditionError('links source pin changed: ' + source)
            for occ in info['occurrences']:
                if start <= occ['start'] < occ['end'] <= end and occ.get('item') and not ed.out_of_scope(occ['item']):
                    if occ['item'] not in sits or text[occ['start']:occ['end']] != occ['text']:
                        raise EditionError('invalid link occurrence')
                    links.append({'start': occ['start'] - start, 'end': occ['end'] - start,
                                  'item': occ['item'], 'constant': occ['constant']})
        entries.append({'key': key, 'source': source, 'source_sha256': hashed, 'line': first,
                        'text': text[start:end], 'links': links, 'playground': pg})
    for iid, item in lr.get('items', {}).items():
        pg = lr.get('sittings', {}).get(sits.get(iid), {}).get('playground')
        for t in item.get('try', []):
            add(iid, t.get('playground') or pg, t['line'])
    dg = data.get('diagrams')
    if isinstance(dg, dict):
        for diagram in dg.get('items', []):
            if diagram.get('play_line'):
                for iid in diagram['items']:
                    if iid in sits:
                        add(iid, dg.get('playground'), diagram['play_line'])
    doc = read_live(ed)
    if doc:
        source_lines = ed.rpath(doc['source']).read_text().splitlines()
        pg = dg.get('playground') if isinstance(dg, dict) else None
        pg = pg if pg and pg['source'] == doc['source'] else {'source': doc['source'], 'available': False}
        for iid, pilots in doc['attachments'].items():
            if ed.out_of_scope(iid):
                continue
            for name in pilots:
                section = doc['pilots'][name].get('section')
                if section is None:
                    continue
                if not isinstance(section, str) or not section:
                    raise EditionError('invalid live section')
                line = next((i for i, text in enumerate(source_lines, 1)
                             if re.match(r'^/\-!\s*##\s+' + re.escape(section) + r'\b', text)), None)
                if line is None:
                    raise EditionError('live section not found: ' + section)
                add(iid, pg, line)
    return found
