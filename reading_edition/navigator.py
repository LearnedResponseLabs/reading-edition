"""Optional private coverage links; deliberately outside item records and fingerprints."""
import json
import os
from pathlib import Path
import re

from .config import fail, sha

def load_navigator(ed, known):
    spec = ed.cfg.get('navigator')
    if not spec:
        return None
    m = json.loads(ed.path(spec['file']).read_text())
    if m.get('schema') != 'claims-edition-coverage/v1' or m.get('edition') != ed.id:
        fail('navigator map schema or edition differs')
    if m.get('statements_sha256') != sha(ed.data_path('statements', 'edition/statements.json')):
        fail('stale navigator statements hash: this edition\'s statements moved after ' + spec['file'] + ' was reviewed. '
             'Re-read the pairs of any statement that changed, then update its statements_sha256 (docs/CONFIG.md).')
    if not re.fullmatch(r'[a-z0-9_]+', m.get('paper', '')):
        fail('invalid navigator paper')
    if not re.fullmatch(r'[0-9a-f]{64}', m.get('paper_claims_sha256', '')):
        fail('invalid navigator claims hash')
    all_statements = {s['id'] for s in json.loads(ed.data_path('statements', 'edition/statements.json').read_text())['statements']}
    items = {}
    for p in m['pairs']:
        iid, cid = p['item_id'], p['claim_id']
        # Validate even when the machine has no navigator config. Typos fail the build.
        if iid not in known:
            if ed.out_of_scope(iid) and iid in all_statements:
                continue
            fail('navigator links for unknown item ' + iid)
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', cid):
            fail('invalid navigator claim id')
        if not p.get('coverage') or not p.get('reason'):
            fail('navigator pairing needs coverage and reason')
        items.setdefault(iid, []).append({'paper': m['paper'], 'claim_id': cid,
            'record_id': m['paper'] + ':' + cid, 'coverage': p['coverage'], 'reason': p['reason']})
    config = Path(os.environ.get('READING_EDITION_NAVIGATOR', '~/.config/reading-edition/navigator.json')).expanduser()
    if not config.is_file():
        return None
    c = json.loads(config.read_text())
    port, path = c.get('port'), c.get('path')
    if type(port) is not int or not 1 <= port <= 65535:
        fail('navigator config needs a valid port')
    if not isinstance(path, str) or not re.fullmatch(r'/[A-Za-z0-9_/-]*/', path) or path.startswith('//'):
        fail('navigator config needs an absolute local path without a host or fragment')
    return {'port': port, 'path': path, 'items': items,
            'note': 'Coverage navigation only. It is not support and changes no claim status.'}
