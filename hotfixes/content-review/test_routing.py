from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import subprocess
import json
import upgrade
import install
import runpy

here = install.HERE
blu = here.parent / "bluray-disc-reference"
sys.path.insert(0, str(blu))
base = here.parents[1] / 'installer/payload/pc_game_archive_v0.20.0/components/pcga-manual-review'
service = upgrade.review_service(install.service(runpy.run_path(str(blu/'install.py'))['patch_review'](base.read_text('utf8'))))
assert service == upgrade.review_service(service)
compile(service, 'service','exec')
text = upgrade.publisher((blu/'pcga_discdb_publish.py').read_text('utf8'))
assert upgrade.publisher(text) == text
ns = {'__name__':'test'}
exec(text,ns)
files = {'ep1.mkv':1450,'ep2.mkv':1451,'all.mkv':2901,'short.mkv':100}
structure = dict(extracted_title_checks=[dict(file=k,duration_seconds=v,makemkv_index=i) for i,(k,v) in enumerate(files.items())],
                 logical_titles=[dict(duration_seconds=v,makemkv_index=i) for i,v in enumerate(files.values())])
plan = dict(title='Test',year='1998',provider='imdb',provider_id='tt12345',season=1,
            sources=[dict(path=k,runtime=v,episodes=[dict(episode=i+1,season=1,title='')]) for i,(k,v) in enumerate(list(files.items())[:2])])
with tempfile.TemporaryDirectory(dir=here) as tmp:
    root = Path(tmp).resolve()
    item = root/'item'
    item.mkdir()
    for k in files:
        (item/k).touch()
    ns['probe'] = lambda p: {'format':{'duration':files[p.name]}}
    verify = lambda: ns['verify_disc_tracks'](item,dict(pcga_disc_structure=structure),plan,{'.mkv'})
    roles = verify()
    assert [r['role'] for r in roles.values()] == ['Episode','Episode','Play-all','Extra']
    for seconds in [1000,2910]:
        files['all.mkv'] = seconds
        try: verify()
        except ValueError: pass
        else: raise AssertionError('runtime change accepted')
    files['all.mkv'] = 2901
    (item/'short.mkv').unlink()
    try: verify()
    except ValueError: pass
    else: raise AssertionError('missing track accepted')
    (item/'short.mkv').touch()
    plan['tracks'] = verify()
    archive=root/'archive'
    archive.mkdir()
    state=ns['snapshot'](item,plan)
    ready=ns['build_outputs'](item,archive,plan,lambda t,s,e,**kw:f'S01E0{e}',state)
    series=root/'media/library/tv/Test'
    extras=series/'extras'
    extras.mkdir(parents=True)
    conflict=extras/'short.mkv'
    conflict.touch()
    ns['open']=lambda *a,**kw: (root/'lock').open('a')
    sys.modules['fcntl']=SimpleNamespace(flock=lambda *args:None,LOCK_EX=1)
    classifier=dict(Decision=lambda *a,**kw:None,tv_series_folder_name=lambda *a,**kw:'Test',
                    write_series_identity=lambda *args:None,VIDEO_EXTS={'.mkv'})
    finish=lambda:ns['finish'](root,item,plan,state,archive,ready,classifier)
    try: finish()
    except ValueError: pass
    else: raise AssertionError('existing extra overwritten')
    assert item.exists() and not (series/'Season 01').exists()
    conflict.unlink()
    finish()
    assert len(list(series.rglob('*.mkv')))==3
    assert len(list((archive/'Original rip').glob('*.mkv')))==4
    assert conflict.samefile(archive/'Original rip/short.mkv')
js=(here/'routing.js').read_text('utf8')+"""
const esc=String,fmt=String,fmtBytes=String,reviewRoleOptions=()=>'';
const x={file_hints:[{file:'file1',label:'Episode'},{file:'file2',label:'Play-all'}],
  optical_titles:[{key:'file1'},{key:'file2'}],episode_plan:{mode:'discdb',rows:[{file:'file1',target:'S01E01'}]}};
const s=reviewRoutingPlan(x);
if(s.split('<li>').length!==3 || !s.includes('S01E01') || !s.includes('Original rip only'))throw Error(s);
"""
subprocess.run(['node'],input=js.encode(),check=True)
print('Disc publication, conflicts, retention, routing view passed')
