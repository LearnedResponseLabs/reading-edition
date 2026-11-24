"""Private navigator data follows related: outside fingerprints, absent publicly."""
import copy
import json
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
import yaml

from reading_edition.build import build, TEMPLATE
from reading_edition.config import Edition, sha
from reading_edition.export import public_data
from reading_edition.navigator import load_navigator

REPO = Path(__file__).resolve().parents[1]

def page_data(ed):
    return json.loads(re.search(r'id="edition-data">(.*?)</script>', ed.page.read_text(), re.S).group(1))

@pytest.fixture
def linked(tmp_path, monkeypatch):
    d = tmp_path / 'toy'
    shutil.copytree(REPO / 'examples/toy', d, ignore=shutil.ignore_patterns('out','ledgers','notes.json'))
    config = tmp_path / 'navigator.json'
    config.write_text(json.dumps({'port':18900, 'path':'/res/site-preview/claims/'}))
    monkeypatch.setenv('READING_EDITION_NAVIGATOR', str(config))
    ed = Edition(d)
    build(ed, reports=False)
    before = page_data(ed)
    m = {'schema':'claims-edition-coverage/v1','edition':'toy','paper':'toy_paper',
         'statements_sha256':sha(ed.data_path('statements','edition/statements.json')),
         'paper_claims_sha256':'a'*64,
         'pairs':[{'item_id':'S02','claim_id':'TOY-2','coverage':'component_or_related_only',
                   'reason':'The same doubling statement.'}]}
    (d / 'map.json').write_text(json.dumps(m))
    ed.cfg['navigator'] = {'file':'map.json'}
    (d / 'edition.yaml').write_text(yaml.safe_dump(ed.cfg, sort_keys=False))
    return ed, before, m, config

def test_fingerprints_identical(linked):
    ed, before, m, config = linked
    build(ed, reports=False)
    after = page_data(ed)
    assert after['navigator']['items']['S02'][0]['record_id'] == 'toy_paper:TOY-2'
    assert before['fingerprints'] == after['fingerprints'], 'navigation changed an item fingerprint'

def test_unpaired_item_and_missing_config(linked):
    ed, _, _, config = linked
    nav = load_navigator(ed, {'S01','S02','UF-INJ'})
    assert 'S01' not in nav['items'], 'unpaired item acquired a navigator option'
    config.unlink()
    assert load_navigator(ed, {'S01','S02','UF-INJ'}) is None

def test_unknown_item_and_stale_map_fail_even_without_config(linked):
    ed, _, m, config = linked
    config.unlink()
    m['pairs'][0]['item_id'] = 'NO-SUCH-ITEM'
    (ed.dir / 'map.json').write_text(json.dumps(m))
    with pytest.raises(SystemExit): build(ed, reports=False)
    m['pairs'][0]['item_id'] = 'S02'; m['statements_sha256'] = 'b'*64
    (ed.dir / 'map.json').write_text(json.dumps(m))
    with pytest.raises(SystemExit): build(ed, reports=False)

def test_public_export_drops_navigation(linked):
    ed, _, _, _ = linked
    build(ed, reports=False)
    data = page_data(ed)
    public = public_data(ed, data, {}, {}, 'reader', None, {}, '', 'preview', '', [])
    assert public['navigator'] is None, 'public export retained private navigator data'
    assert data['navigator'] is not None

def test_config_and_claim_header_characters_are_refused(linked):
    ed, _, m, config = linked
    for bad in ['//host/path/','/res/\r\nLocation:bad/','/claims/#bad']:
        config.write_text(json.dumps({'port':18900, 'path':bad}))
        with pytest.raises(SystemExit): build(ed, reports=False)
    m['pairs'][0]['claim_id'] = 'TOY-2\r\nLocation:bad'
    (ed.dir / 'map.json').write_text(json.dumps(m))
    with pytest.raises(SystemExit): build(ed, reports=False)
