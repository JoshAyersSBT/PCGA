import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import urllib.parse
import pcga_compilation as policy
import patch

here=Path(__file__).resolve().parent
base=Path('/usr/local/sbin')
if os.name=='nt':
    base=here.parents[1]/'installer/payload/pc_game_archive_v0.20.0/components'
sys.path.insert(1,str(base))
c=runpy.run_path(str(base/'pcga-classify'))
episodes=[dict(Episode=str(i),Title=f'Part {i}',imdbID=f'tt400000{i}') for i in [1,2]]
def lookup(url,timeout):
    params=urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    if 's' in params:
        return dict(Search=[dict(Title='Example',Year='1967',Type='movie',imdbID='tt12345'),
                            dict(Title='Example',Year='1997–1998',Type='series',imdbID='tt9876543')])
    assert params['i']==['tt9876543']
    if 'Season' in params:
        return dict(Title='Example',Season='1',Episodes=episodes)
    return dict(Type='series',imdbID='tt9876543',Title='Example',Year='1997',totalSeasons='1')
c.update(get_json=lookup,provider_config=lambda:('omdb','test'),auto_threshold=lambda:.8)
chapters=[dict(start_time=t,tags={'title':f'S01E0{i+1}'}) for i,t in enumerate([0,125])]
assert policy.episode_starts(chapters,250,1,episodes)==[0,125]
for bad in [[],chapters[:1],chapters[::-1],chapters*2]:
    try:policy.episode_starts(bad,250,1,episodes)
    except ValueError:pass
    else:raise AssertionError('Invalid chapters accepted')
with tempfile.TemporaryDirectory(dir=here) as tmp:
    root=Path(tmp).resolve()
    src=root/'media/metadata-pending/Example (1997)'
    src.mkdir(parents=True)
    (root/'media/library/tv').mkdir(parents=True)
    (src/'.pcga-source-hint').write_text('archive-video')
    video=src/'Example.mp4'
    video.touch()
    original=policy.probe
    policy.probe=lambda path:(29200,[],{})
    assert policy.consider(c,root,src) is False
    mp=c['manifest_path'](src)
    info=json.loads(mp.read_text())
    assert info['provider_id']=='tt9876543' and 'No chapter' in info['compilation']['reason'],info
    info.update(review_choice='tv',series='Example',review_tv_selection='Example')
    info.pop('compilation')
    mp.write_text(json.dumps(info))
    assert policy.consider(c,root,src) is False
    assert json.loads(mp.read_text())['review_choice']=='tv' and video.exists()
    print('Verified corrected identity, re-evaluation and unmarked source hold')
    if os.name!='nt':
        policy.probe=original
        marks=root/'chapters.txt'
        marks.write_text(';FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=125000\ntitle=S01E01\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=125000\nEND=250000\ntitle=S01E02\n')
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-f','lavfi','-i','color=black:size=64x64:rate=10',
            '-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-i',str(marks),'-map_metadata','2','-map_chapters','2',
            '-t','250','-c:v','libx264','-g','10','-c:a','aac',str(video)],check=True)
        if not policy.consider(c,root,src):
            raise ValueError(mp.read_text()[:1200])
        assert len(list((root/'media/library/tv').rglob('*.mkv')))==2
        assert len(list((root/'media/episode-archive').rglob('Example.mp4')))==1
        print('Verified real stream-copy split, episode files and preserved source in isolated storage')
    else:
        sys.path.insert(1,str(here.parent/'content-review'))
        sys.path.insert(1,str(here.parent/'bluray-disc-reference'))
        import counts,upgrade
        old=runpy.run_path(str(here.parent/'content-review/install.py'))
        blu=runpy.run_path(str(here.parent/'bluray-disc-reference/install.py'))
        text=counts.service(upgrade.review_service(old['service'](blu['patch_review']((base/'pcga-manual-review').read_text('utf8')))))
        review=patch.service(text)
        compile(review,'review','exec')
        ns={'__name__':'patch'}
        exec(review,ns)
        ns['update_selected_metadata'](src,dict(kind='tv',title='Example',year='1997',provider='imdb',provider_id='tt9876543'))
        assert json.loads(mp.read_text())['episode_assignment']=='boundaries-required'
        ns['update_selected_metadata'](src,dict(kind='movie',title='Example',year='1967'))
        assert 'series' not in json.loads(mp.read_text())
        fixture=Path(os.environ.get('PCGA_PORTAL_FIXTURE',here.parents[2]/'pcga-tv-filters-server-0.22.16.py'))
        portal=patch.portal(old['portal'](fixture.read_text('utf-8-sig')))
        compile(portal,'portal','exec')
        import ast,re
        html=ast.literal_eval(next(n.value for n in ast.parse(portal).body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id','')=='INDEX_HTML'))
        js,=[s for s in re.findall(r'<script[^>]*>(.*?)</script>',html,re.S) if 'function compilationSummary' in s]
        subprocess.run(['node','--check'],input=js.encode(),check=True)
        print('Review switch and portal syntax passed')
