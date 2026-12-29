"""Run against the local portal capture and PCGA review source."""
import ast
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from types import SimpleNamespace

import install

here = install.HERE
repo = here.parents[1]
base = repo / 'installer/payload/pc_game_archive_v0.20.0/components/pcga-manual-review'
sys.path.insert(0, str(here.parent / 'bluray-disc-reference'))
blu = runpy.run_path(str(here.parent / 'bluray-disc-reference/install.py'))
source = install.service(blu['patch_review'](base.read_text('utf8')))
assert install.service(source) == source
ns = {'__name__': 'install'}
exec(compile(source, 'review', 'exec'), ns)


def hints(files, durations=(), mapping=None):
    root = Path('queue')
    item = SimpleNamespace(path=root, files=[root / file for file in files],
                           media_kind='video', series='', year='')
    optical = [dict(key=file, duration_seconds=d) for file, d in zip(files, durations)]
    plan = dict(mode='discdb' if mapping else 'none', rows=mapping or [])
    return [r['label'] for r in ns['review_file_hints'](item, optical, plan)]


assert hints(['S01E03.mkv', 'Film.2x04.mp4', 'Extras/interview.mkv', 'subs.srt',
              'Show.S01E05-E06.mkv']) == ['Episode', 'Episode', 'Extra', 'Subtitles', 'Episodes']
assert hints(['a.mkv','b.mkv'], [6200,240]) == ['Likely movie','Likely extra']
assert hints(['Film.mkv','Trailer.mp4']) == ['Likely movie','Extra']
assert hints(['a.mkv','b.mkv'], [1400,1410]) == ['Likely episode'] * 2
assert hints(['a.mkv']) == ['Check manually']
assert hints(['a/t.mkv','b/t.mkv'], mapping=[dict(file='b/t.mkv',target='S01E02')]) == ['Possible episode','Episode']
assert len(hints([f't{i}.mkv' for i in range(50)])) == 50

fixture = Path(os.environ.get('PCGA_PORTAL_FIXTURE', repo.parent / 'pcga-tv-filters-server-0.22.16.py'))
portal = install.portal(fixture.read_text('utf-8-sig'))
assert install.portal(portal) == portal
compile(portal, 'server', 'exec')
html = ast.literal_eval(next(n.value for n in ast.parse(portal).body
                             if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'INDEX_HTML'))
script, = [s for s in re.findall(r'<script[^>]*>(.*?)</script>', html, re.S) if 'function reviewStartLookup' in s]
assert 'reviewStartLookup(queueSelected)' in script and 'id="review-match"' in script
subprocess.run(['node','--check'], input=script.encode(), check=True)
js = script[script.index('function reviewMetadataHtml'):script.index('function reviewPreviewHtml')]
js += (here / 'suggestions.js').read_text('utf8')
js += r"""
const assert = require('node:assert/strict');
const box = {isConnected:true,querySelector:()=>null};
const document = {getElementById:()=>box};
const esc = s => String(s).replaceAll('<','&lt;');
let reviewMetadataSource, reviewMetadataResults, reviewSelectedId = 'a';
const x = {id:'a',title:'Example.S02E04.mkv',media_kind:'tv',year:'2024'};
const guess = reviewGuess(x);
assert.deepEqual(guess,{query:'Example',kind:'tv'});
const rows = [{title:'Other',kind:'tv'}, {title:'Example',kind:'tv',year:'2024',
  provider:'tmdb',provider_id:23,provider_ids:{Imdb:'tt34',Tvdb:45},overview:'<img>'}];
assert.equal(reviewRank(rows,guess,x)[0].provider,'tvdb');
assert.equal(reviewRank([{...rows[1],kind:'movie'}],guess,x)[0].provider,'imdb');
let resolve, calls=0;
let reviewRequest = async path => {
  calls++; assert.equal(path,'metadata-search');
  return {results:rows};
};
(async()=>{
  reviewStartLookup(x);
  await new Promise(r=>setTimeout(r,420));
  assert.equal(reviewMetadataResults.length,1);
  assert.match(box.innerHTML,/Suggested match/);
  assert.match(box.innerHTML,/&lt;img/);
  await reviewFindMatches(x,guess,true);
  assert.equal(calls,1);
  await reviewFindMatches(x,guess,false);
  assert.equal(reviewMetadataResults.length,2);
  reviewRequest=()=>new Promise(r=>resolve=r);
  const pending=reviewFindMatches(x,guess,false);
  reviewSelectedId='b';
  resolve({results:rows});
  await pending;
  assert.equal(reviewMetadataResults.length,0);
  reviewRequest=async()=>{throw Error()};
  await reviewFindMatches({...x,id:'b'},guess,true);
  assert.match(box.textContent,/provider access/);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
subprocess.run(['node'], input=js.encode(), check=True)
print('Service, portal, ranking and asynchronous lookup checks passed.')
