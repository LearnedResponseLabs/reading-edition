"""New controls: literal semantics, refusal before queueing, optional sections."""
import copy
import json
import pytest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from reading_edition.live import command, defaults, literals, recipe_hash
from reading_edition.config import Edition
from reading_edition.live_runtime import Evaluator
from test_engine import live_fixture, run_build as build, page_data, toy

def declaration(kind='labels'):
    return {'expression':'ReadingLive.text (toString ({n}, {xs}))', 'controls':{
        'n':dict(type='number',lean_type='Nat',min=3,max=8,step=1,default=5),
        'xs':dict(type=kind,count='n',min_size=3,default=[5,1,3])}}

def test_labels_and_subset_order():
    d=declaration(); assert '([5, 1, 3] : List Nat)' in command(d,defaults(d))
    d=declaration('subset'); assert '([1, 3, 5] : List Nat)' in command(d,defaults(d))

@pytest.mark.parametrize('kind',['labels','subset'])
@pytest.mark.parametrize('bad',[[1,1,3],[0,1,3],[1,2,6],[1,2],[True,2,3],['1] ++ (#eval 7)',2,3],None,'[1,2,3]'])
def test_bad_labels(kind,bad):
    d=declaration(kind);v=defaults(d);v['xs']=bad
    with pytest.raises(ValueError):command(d,v)

def test_empty_and_size_bounds():
    d=declaration('subset');d['controls']['xs'].update(min_size=0,max_size=2,default=[])
    assert '([] : List Nat)' in command(d,defaults(d))
    with pytest.raises(ValueError):command(d,{'n':5,'xs':[1,2,3]})

def test_item_only_section(toy):
    doc=live_fixture(toy);doc['pilots']['count'].pop('section')
    (toy/'live.json').write_text(json.dumps(doc))
    r=build(toy); assert r.returncode==0,r.stdout+r.stderr
    assert 'count' in page_data(toy)['live']['attachments']['S01']
    doc['pilots']['count']['section']='missing heading'
    (toy/'live.json').write_text(json.dumps(doc))
    r=build(toy);assert r.returncode and 'live section not found' in r.stdout+r.stderr

def test_page_carries_only_attached_pilots(toy):
    doc=live_fixture(toy);doc['pilots']['spare']=dict(doc['pilots']['count'])
    src=doc['source_sha256'];hlp=doc['helper_sha256']
    doc['pilots']['spare']['precomputed']=dict(doc['pilots']['count']['precomputed'],
        recipe_sha256=recipe_hash(doc['pilots']['spare'],src,hlp))
    (toy/'live.json').write_text(json.dumps(doc))
    r=build(toy); assert r.returncode==0,r.stdout+r.stderr
    assert set(page_data(toy)['live']['pilots'])=={'count'}
    # An unattached pilot is still checked.
    doc['pilots']['spare']['precomputed']['recipe_sha256']='0'*64
    (toy/'live.json').write_text(json.dumps(doc))
    r=build(toy);assert r.returncode and 'missing or stale live default: spare' in r.stdout+r.stderr

def test_notice_correction_names_its_record(toy):
    live_fixture(toy);cfg=toy/'edition.yaml';base=cfg.read_text()
    cfg.write_text(base+"  notices:\n    count:\n      was: Computed by Lean.\n      now: Corrected.\n")
    r=build(toy); assert r.returncode==0,r.stdout+r.stderr
    assert page_data(toy)['live']['pilots']['count']['notice']=='Corrected.'
    cfg.write_text(base+"  notices:\n    count:\n      was: Another text.\n      now: Corrected.\n")
    r=build(toy);assert r.returncode and 'does not match its record: count' in r.stdout+r.stderr
    cfg.write_text(base+"  notices:\n    nobody:\n      was: x\n      now: y\n")
    r=build(toy);assert r.returncode and 'unknown pilot: nobody' in r.stdout+r.stderr

def test_bad_labels_before_evaluator(toy):
    doc=live_fixture(toy);decl=doc['pilots']['count'];decl.update(declaration())
    decl.pop('section',None)
    (toy/'live.json').write_text(json.dumps(doc))
    ev=Evaluator(Edition(toy))
    try:
        with pytest.raises(ValueError):ev.submit('S01','count',{'n':5,'xs':[1,1,3]})
        assert ev.thread is None and not (ev.work/'commands.jsonl').exists()
    finally:ev.close()

@pytest.mark.parametrize('n',[0,65])
def test_existing_permutation_counts_are_preserved(n):
    d={'expression':'f {xs}','controls':{'xs':dict(type='permutation',count=n,default=list(range(1,n+1)))}}
    assert ': List Nat)' in command(d,defaults(d))


def preset_doc(toy):
    from reading_edition.live import preset_hash
    doc=live_fixture(toy);decl=doc['pilots']['count']
    other=dict(defaults(decl),n=4,window=[2,1,4,3])
    decl['presets']=[
        {'label':'small','values':defaults(decl)},
        {'label':'larger','values':other,'precomputed':{'source_sha256':doc['source_sha256'],
            'recipe_sha256':preset_hash(decl,other,doc['source_sha256'],doc['helper_sha256']),
            'evaluation_ms':2,'output':{'kind':'text','value':'4'}}}]
    (toy/'live.json').write_text(json.dumps(doc))
    return doc

def test_presets_reach_the_page_outside_recipe_and_fingerprints(toy):
    assert build(toy).returncode==0
    before=page_data(toy)['fingerprints']
    doc=live_fixture(toy)
    assert build(toy).returncode==0
    default=page_data(toy)['live']['pilots']['count']['precomputed']
    preset_doc(toy)
    assert build(toy).returncode==0
    data=page_data(toy);pilot=data['live']['pilots']['count']
    assert data['fingerprints']==before and pilot['precomputed']==default
    assert [p['label'] for p in pilot['presets']]==['small','larger']
    assert 'precomputed' not in pilot['presets'][0] and pilot['presets'][1]['precomputed']['output']['value']=='4'

@pytest.mark.parametrize('plant,message',[
    (lambda ps:ps[1]['values'].update(n=5,window=[1,2,3,4,5]),'stale live preset'),
    (lambda ps:ps[1].pop('precomputed'),'stale live preset'),
    (lambda ps:ps[1]['precomputed'].update(source_sha256='0'*64),'invalid live preset'),
    (lambda ps:ps[1]['precomputed'].update(output={'kind':'script','value':'x'}),'invalid live preset'),
    (lambda ps:ps[1]['values'].update(window=[1,1,2,3]),'invalid live preset values'),
    (lambda ps:ps[1]['values'].pop('mode'),'invalid live preset values'),
    (lambda ps:ps[1].update(label='small'),'repeated live preset label'),
    (lambda ps:ps.pop(),'at least two presets'),
    (lambda ps:ps[0].update(precomputed=ps[1]['precomputed']),'uses the pilot default'),
    (lambda ps:ps[0]['values'].update(n=4,window=[2,3,4,1]),'preset'),
])
def test_bad_presets_fail_the_build(toy,plant,message):
    doc=preset_doc(toy);plant(doc['pilots']['count']['presets'])
    (toy/'live.json').write_text(json.dumps(doc))
    r=build(toy);assert r.returncode and message in r.stdout+r.stderr

def test_preset_values_are_data_never_lean_source(toy):
    doc=preset_doc(toy)
    doc['pilots']['count']['presets'][1]['values']['window']=['1] ++ (#eval 7)',2,3,4]
    (toy/'live.json').write_text(json.dumps(doc))
    r=build(toy);assert r.returncode and 'invalid live preset values' in r.stdout+r.stderr

def test_presets_must_include_the_defaults_once_and_differ(toy):
    from reading_edition.live import preset_hash
    doc=preset_doc(toy);decl=doc['pilots']['count'];src,helper=doc['source_sha256'],doc['helper_sha256']
    moved=dict(defaults(decl),n=5,window=[1,2,3,4,5])
    decl['presets'][0]={'label':'small','values':moved,'precomputed':{'source_sha256':src,
        'recipe_sha256':preset_hash(decl,moved,src,helper),'evaluation_ms':1,'output':{'kind':'text','value':'5'}}}
    (toy/'live.json').write_text(json.dumps(doc))
    r=build(toy);assert r.returncode and 'exactly one live preset must be the defaults' in r.stdout+r.stderr
    doc=preset_doc(toy);ps=doc['pilots']['count']['presets']
    ps.append({'label':'again','values':ps[1]['values'],'precomputed':ps[1]['precomputed']})
    (toy/'live.json').write_text(json.dumps(doc))
    r=build(toy);assert r.returncode and 'two live presets have the same values' in r.stdout+r.stderr


def test_fixed_size_selection_can_change():
    import shutil, subprocess
    if not shutil.which('node'):
        pytest.skip('node is not installed')
    here=Path(__file__).resolve().parent
    r=subprocess.run(['node',str(here/'live_fixed_size.cjs')],capture_output=True,text=True)
    assert r.returncode==0 and 'FIXED_SIZE_OK' in r.stdout,r.stdout+r.stderr

def test_evaluate_false_keeps_pinned_outputs_and_starts_no_lean(toy):
    live_fixture(toy);cfg=toy/'edition.yaml';cfg.write_text(cfg.read_text()+"  evaluate: false\n")
    r=build(toy); assert r.returncode==0,r.stdout+r.stderr
    live=page_data(toy)['live']
    assert live['static'] is True and live['pilots']['count']['precomputed']['output']['kind'] in ('html','table','text')
    import subprocess
    js=r"""const api=require(process.argv[1]);
const N=t=>({tag:t,children:[],className:'',append(...x){this.children.push(...x)},setAttribute(){},addEventListener(){},textContent:''});
const doc={createElement:N,createElementNS:(n,t)=>N(t),createTextNode:t=>({tag:'#text',children:[],textContent:t})};
const data={live:{static:true,attachments:{S02:['count']},pilots:{count:{title:'T',notice:'n',precomputed:{output:{kind:'text',value:'42'}}}}}};
const box=api.outputs(doc,data,'S02',x=>[doc.createTextNode(x)]);
const walk=n=>[n,...(n.children||[]).flatMap(walk)];
if(!box||!walk(box).some(n=>n.tag==='pre'))process.exit(1);
if(api.outputs(doc,{live:{...data.live,static:false}},'S02',x=>[])!==null)process.exit(2);
if(api.outputs(doc,data,'S99',x=>[])!==null)process.exit(3);
data.live.pilots.count.title='Try S02: edit it';
if(walk(api.outputs(doc,data,'S02',x=>[])).some(n=>n.tag==='h4'))process.exit(4);"""
    p=subprocess.run(['node','-e',js,str(Path(__file__).resolve().parents[1]/'reading_edition/live.js')],capture_output=True,text=True)
    assert p.returncode==0,p.stdout+p.stderr
