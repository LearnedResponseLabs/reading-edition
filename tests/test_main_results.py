"""Result shortcuts must not change reading identity or accept broken destinations."""
import json
import yaml
import pytest
from test_engine import toy, run_build, page_data


def test_shortcuts_preserve_item_identity_and_sittings(toy):
    assert run_build(toy).returncode == 0
    before = page_data(toy)
    config = toy / 'edition.yaml'
    data = yaml.safe_load(config.read_text())
    data.setdefault('page', {})['main_results'] = [dict(title='Conclusions', links=[dict(id='S02', label='Main conclusion')])]
    config.write_text(yaml.safe_dump(data))
    result = run_build(toy)
    assert result.returncode == 0, result.stdout + result.stderr
    after = page_data(toy)
    assert after['fingerprints'] == before['fingerprints']
    assert after['sittings'] == before['sittings']
    assert after['config']['main_results'] == data['page']['main_results']


@pytest.mark.parametrize('links, error', [
    ([dict(id='missing', label='Absent')], 'unknown item'),
    ([dict(id='S02', label='One'), dict(id='S02', label='Two')], 'duplicate item'),
    ([], 'nonempty links'),
    ([dict(id='S02', label='One', number='')], 'number must be nonempty text'),
])
def test_bad_shortcuts_refused(toy, links, error):
    config = toy / 'edition.yaml'
    data = yaml.safe_load(config.read_text())
    data.setdefault('page', {})['main_results'] = [dict(title='Conclusions', links=links)]
    config.write_text(yaml.safe_dump(data))
    result = run_build(toy)
    assert result.returncode != 0
    assert error in result.stdout + result.stderr


def test_link_number_kept(toy):
    config = toy / 'edition.yaml'
    data = yaml.safe_load(config.read_text())
    data.setdefault('page', {})['main_results'] = [dict(title='Conclusions', links=[dict(id='S02', label='Main conclusion', number='Theorem 1')])]
    config.write_text(yaml.safe_dump(data))
    result = run_build(toy)
    assert result.returncode == 0, result.stdout + result.stderr
    assert page_data(toy)['config']['main_results'][0]['links'][0]['number'] == 'Theorem 1'
