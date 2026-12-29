"""Run on Linux with a temporary archive root or on Windows with fake probe data."""
import ast
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace

if os.name == 'nt':
    sys.modules['fcntl'] = SimpleNamespace(flock=lambda *a:None,LOCK_EX=1)
import patch


def run(source, directory):
    w = {'__name__':'fixture'}
    exec(compile(source,'worker','exec'),w)
    directory.mkdir(exist_ok=True)
    w['STATE']=directory/'state'
    w['ROOT_FILE']=directory/'root'
    w['ROOT_FILE'].write_text(str(directory))
    w['intake_module']=lambda:SimpleNamespace(ROM_PLATFORMS={})
    if os.name=='nt':
        w['sync_dir']=lambda p:None
        w['check_video']=lambda path:1
        body=b'test stream'
    else:
        video=directory/'fixture.mp4'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=black:size=64x64:rate=10','-t','1','-c:v','mpeg4',str(video)],check=True)
        body=video.read_bytes()
        try: w['check_video'](w['ROOT_FILE'])
        except ValueError: pass
        else: raise AssertionError('accepted invalid stream')
    def entry(name,**options):
        return dict(name=name,size=str(len(body)),sha1=hashlib.sha1(body).hexdigest(),**options)
    files=[entry('Test.S01E01.mp4'),entry('small.webm',source='derivative',original='Test.S01E01.mp4'),
           entry('no.mp4',private=True),entry('console.zip'),entry('poster.jpg'),entry('Test.S01E02.mp4')]
    w['metadata']=lambda key:dict(metadata=dict(title=key,mediatype='collection' if key=='set' else 'movies'),files=files)
    w['http_json']=lambda link:dict(items=[dict(identifier='episode')])
    class Response(io.BytesIO):
        status=200
    w['open_url']=lambda *a:Response(body)
    def create(url,mode):
        return w['rpc'](dict(operation='create',url='https://archive.org/'+url,mode=mode))['id']
    mixed=create('details/set','mixed')
    identifier=create('details/set','video')
    assert mixed!=identifier
    w['process'](mixed)
    assert 'console.zip' in [r['name'] for r in w['load'](mixed)['sources']]
    w['process'](identifier)
    state=w['rpc'](dict(operation='state',mode='video'))
    assert len(state['jobs'])==1 and state['job']['id']==identifier
    rows=state['job']['sources']
    assert [r['name'] for r in rows]==['Test.S01E01.mp4','Test.S01E02.mp4'],state
    pending=directory/'media/metadata-pending'
    assert not pending.exists()
    def start(key,excluded):
        w['rpc'](dict(operation='start',id=key,excluded=excluded))
        w['process'](key)
        assert w['load'](key)['state']=='complete',w['load'](key)['detail']
    start(identifier,[rows[1]['id']])
    folder,=pending.iterdir()
    assert (folder/'Test.S01E01.mp4').read_bytes()==body and (folder/'.pcga-source-hint').read_text().strip()=='archive-video'
    assert not w['stage'](identifier).exists()
    folder.rename(directory/'routed')
    direct=create('download/episode/small.webm','video')
    w['process'](direct)
    assert w['load'](direct)['sources'][0]['name']=='small.webm'
    start(direct,[])
    assert not list(pending.iterdir())
    if os.name!='nt':
        import runpy
        classifier=runpy.run_path('/usr/local/sbin/pcga-classify')
        decision=classifier['inspect_local'](directory/'routed')
        print('Test classifier decision',decision.classification,decision.subtype)
        assert decision.classification=='tv'
    print('Video preview, selection, classifier handoff, duplicate and mixed job tests passed')


if __name__=='__main__':
    worker=Path('/usr/local/sbin/pcga-archive-import')
    if not worker.exists():
        worker=patch.HERE.parents[1]/'pc_game_archive_v0.22.4/components/pcga-archive-import'
    source=patch.worker(worker.read_text('utf8'))
    assert patch.worker(source)==source
    with tempfile.TemporaryDirectory(dir=patch.HERE) as tmp:
        run(source,Path(tmp).resolve())
    if os.name=='nt' or 'PCGA_PORTAL_FIXTURE' in os.environ:
        fixture=Path(os.environ.get('PCGA_PORTAL_FIXTURE',patch.HERE.parents[2]/'pcga-tv-filters-server-0.22.16.py'))
        server=fixture.read_text('utf-8-sig')
        server=patch.portal(server)
        assert patch.portal(server)==server
        html=ast.literal_eval(next(n.value for n in ast.parse(server).body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id','')=='INDEX_HTML'))
        assert html.count('data-archive-import-open data-archive-video')==2
        for script in re.findall(r'<script[^>]*>(.*?)</script>',html,re.S):
            if 'videoMode' in script or 'function renderJellyfinLibrary' in script:
                subprocess.run(['node','--check'],input=script.encode(),check=True)
        print('Portal and JavaScript passed')
