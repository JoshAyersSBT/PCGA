"""Align recognized dialogue with season subtitle or transcript references."""
from collections import defaultdict
from pathlib import Path
from statistics import median
import hashlib
import json
import os
import re
import subprocess
import tempfile
import zipfile

import sequence_boundaries as sequences

REFERENCE_ROOT=Path('/var/lib/pcga-dialogue/references')
PYTHON=Path('/opt/pcga-dialogue/venv/bin/python')
WORKER=Path(__file__).with_name('dialogue_worker.py')
VERSION=1


def tokenize(text):
    return re.findall(r'[a-z0-9]+',text.casefold().replace("'",'').replace('’',''))


def word_hash(word):
    return hashlib.blake2b(word.encode(),digest_size=8).hexdigest()


def read_subtitle(path_or_text):
    text=path_or_text.read_text(encoding='utf-8-sig',errors='replace') if isinstance(path_or_text,Path) else str(path_or_text)
    tokens=[]
    times=[]
    def sec(stamp):
        h,m,s=re.split(':',stamp.replace(',','.'))
        return int(h)*3600+int(m)*60+float(s)
    if '[Events]' in text and 'Dialogue:' in text:
        cues=[]
        for line in text.splitlines():
            if not line.startswith('Dialogue:'):continue
            cols=line.split(',',9)
            if len(cols)==10:cues.append((sec(cols[1]),sec(cols[2]),re.sub(r'\{[^}]*\}','',cols[9]).replace(r'\N',' ')))
    else:
        cues=[]
        for block in re.split(r'\r?\n\s*\r?\n',text):
            m=re.search(r'(\d{1,2}:\d{2}:\d{2}[,.]\d+)\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,.]\d+)[^\n]*\n(.*)',block,re.S)
            if m:cues.append((sec(m[1]),sec(m[2]),m[3]))
    for start,end,line in sorted(cues):
        line=re.sub(r'\[[^]]*\]|\([^)]*\)|<[^>]*>',' ',line)
        words=tokenize(line)
        if end<=start or not words:continue
        for i,w in enumerate(words):
            tokens.append(word_hash(w))
            times.append(round(start+(end-start)*(i+.5)/len(words),3))
    if len(tokens)<30:raise ValueError('Subtitle file has insufficient timed dialogue.')
    return tokens,times


def import_subtitle_pack(path,series_id,season,count):
    entries=[]
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            name=Path(member.filename).name
            if Path(name).suffix.lower() not in ('.srt','.vtt','.ass') or member.file_size>2**20:continue
            match=re.search(r'(?i)s0*'+str(season)+r'e(\d{1,3})(?!\d)',name)
            if not match:match=re.search(r'(?i)(?:episode|ep)[ ._-]*0*(\d{1,3})(?!\d)',name)
            if not match:continue
            episode=int(match[1])
            if not 1<=episode<=count:continue
            text=archive.read(member).decode('utf-8-sig',errors='replace')
            words,times=read_subtitle(text)
            entries.append({'episode':episode,'source':name,'words':words,'times':times})
    if sorted(e['episode'] for e in entries)!=list(range(1,count+1)):
        raise ValueError('Subtitle pack does not contain exactly one identifiable file per season episode.')
    return dict(series_id=series_id,season=season,kind='timed_subtitle',episodes=entries)


def reference_file(series_id,season):
    if not re.fullmatch(r'tt\d+',series_id):raise ValueError('Invalid series identity for dialogue reference.')
    return REFERENCE_ROOT/f'{series_id}-s{season:02d}.json'


def load_reference(series_id,season,count):
    path=reference_file(series_id,season)
    if not path.is_file():
        raise ValueError('No dialogue reference or subtitle pack is registered for this series and season.')
    data=json.loads(path.read_text())
    if data.get('series_id')!=series_id or data.get('season')!=season or sorted(e['episode'] for e in data['episodes'])!=list(range(1,count+1)):
        raise ValueError('Dialogue reference does not match the verified season.')
    for e in data['episodes']:
        if not all(re.fullmatch('[0-9a-f]{16}',w) for w in e['words']) or len(e['words'])<30:
            raise ValueError('Invalid reference word fingerprints.')
        if 'times' in e and (len(e['times'])!=len(e['words']) or e['times']!=sorted(e['times'])):
            raise ValueError('Invalid reference subtitle time axis.')
    return data


def build_index(reference):
    index=defaultdict(list)
    for episode in reference['episodes']:
        words=episode['words']
        number=episode['episode']
        for length in (2,3,4,5):
            for i in range(len(words)-length+1):
                index[tuple(words[i:i+length])].append((number,i))
    return {phrase:places[0] for phrase,places in index.items() if len(places)==1}


def best_chain(matches):
    # Match non-overlapping phrases in the same order as the reference.
    matches=sorted(matches)
    if not matches:return []
    scores=[]
    parents=[]
    weights={2:1,3:3,4:5,5:8}
    for i,(q,r,n) in enumerate(matches):
        score=weights[n]
        parent=-1
        for j,(pq,pr,pn) in enumerate(matches[:i]):
            if pq+pn<=q and pr+pn<=r and r-pr<=max(35,(q-pq)*4):
                candidate=scores[j]+weights[n]
                if candidate>score:score,parent=candidate,j
        scores.append(score);parents.append(parent)
    i=max(range(len(scores)),key=lambda j:scores[j])
    chain=[]
    while i!=-1:
        chain.append(matches[i]);i=parents[i]
    return chain[::-1]


def match_window(words,index,reference):
    groups=defaultdict(list)
    hashes=[w[0] for w in words]
    for i in range(len(hashes)):
        for length in (5,4,3,2):
            place=index.get(tuple(hashes[i:i+length])) if i+length<=len(hashes) else None
            if place and min(w[3] for w in words[i:i+length])>=.25:
                number,offset=place
                groups[number].append((i,offset,length))
    ranked=[]
    for number,matches in groups.items():
        chain=best_chain(matches)
        score=sum({2:1,3:3,4:5,5:8}[n] for _,_,n in chain)
        ranked.append((score,number,chain))
    ranked.sort(reverse=True)
    if not ranked:return None
    score,number,chain=ranked[0]
    if score<7 or len(chain)<2 or not any(n>=3 for _,_,n in chain) or (len(ranked)>1 and score<ranked[1][0]*1.6):
        return None
    episode=reference['episodes'][number-1]
    first,last=chain[0],chain[-1]
    result=dict(episode=number,score=score,phrases=len(chain),first=words[first[0]][1],
        last=words[last[0]+last[2]-1][2],ref_first=first[1],ref_last=last[1]+last[2],ref_words=len(episode['words']))
    if 'times' in episode:
        offsets=[words[q][1]-episode['times'][r] for q,r,n in chain]
        result['offset']=median(offsets)
        result['offset_spread']=max(offsets)-min(offsets)
    return result


def recognize(video,ranges):
    key=hashlib.sha256(json.dumps([VERSION,ranges]).encode()).hexdigest()
    cached=sequences.cached_scan(video,'dialogue-'+key)
    if cached:return json.loads(cached[0])
    if not PYTHON.is_file() or not WORKER.is_file():
        raise ValueError('Dialogue speech recognition engine is unavailable.')
    identity=sequences.scan_identity(video)
    with tempfile.TemporaryDirectory(prefix='pcga-dialogue-') as tmp:
        request=Path(tmp)/'ranges.json'
        output=Path(tmp)/'result.jsonl'
        request.write_text(json.dumps(ranges))
        subprocess.run([str(PYTHON),'-B',str(WORKER),str(video),str(request),str(output)],check=True,timeout=3600)
        windows=[json.loads(line) for line in output.read_text().splitlines()]
        if len(windows)!=len(ranges):raise ValueError('Dialogue recognition did not cover all requested windows.')
    sequences.save_scan(video,'dialogue-'+key,json.dumps(windows).encode(),identity)
    return windows


def recognize_matches(video,ranges,index,ref):
    matches=[]
    for window in recognize(video,ranges):
        match=match_window(window['words'],index,ref)
        if match:matches.append(match)
    return matches


def ordered_groups(matches,duration,count):
    # For every episode select its main time cluster, excluding recaps and
    # stray cross-episode matches from the dialogue evidence.
    mean=duration/count
    candidates=[]
    for number in range(1,count+1):
        rows=sorted((m for m in matches if m['episode']==number),key=lambda m:m['first'])
        if not rows:continue
        clusters=[]
        for row in rows:
            if clusters and row['first']-clusters[-1][-1]['first']<mean*.6:clusters[-1].append(row)
            else:clusters.append([row])
        for cluster in clusters:
            score=sum(r['score'] for r in cluster)
            if len(cluster)>=2 and score>=16:
                center=median((r['first']+r['last'])/2 for r in cluster)
                candidates.append((number,center,score,cluster))
    if not candidates:return {}
    scores=[]
    parents=[]
    for i,(number,center,score,rows) in enumerate(candidates):
        best,parent=score,-1
        for j,(earlier,stamp,_,_) in enumerate(candidates[:i]):
            gap=number-earlier
            if gap>0 and mean*.35*gap<=center-stamp<=mean*1.65*gap:
                if scores[j]+score>best:best,parent=scores[j]+score,j
        scores.append(best);parents.append(parent)
    i=max(range(len(scores)),key=lambda j:scores[j])
    groups={}
    while i!=-1:
        number,_,_,rows=candidates[i]
        groups[number]=rows
        i=parents[i]
    return dict(sorted(groups.items()))


def detect(video,duration,entries,series_id,season,report):
    count=len(entries)
    details={}
    report['dialogue_detection']=details
    reference=load_reference(series_id,season,count)
    details['reference_kind']=reference['kind']
    index=build_index(reference)
    # Read 45-second samples at two-minute intervals throughout the season.
    ranges=[[start,min(45,duration-start)] for start in range(0,int(duration),120)]
    matches=recognize_matches(video,ranges,index,reference)
    groups=ordered_groups(matches,duration,count)
    mean=duration/count
    # Search additional, denser windows in the vicinity of unrecognized
    # episodes. The surrounding verified dialogue anchors delimit the search.
    if groups and len(groups)<count:
        additional=[]
        for n in range(1,count+1):
            if n in groups:continue
            before=max([i for i in groups if i<n],default=0)
            after=min([i for i in groups if i>n],default=count+1)
            lo=groups[before][-1]['last'] if before else 0
            hi=groups[after][0]['first'] if after<=count else duration
            middle=lo+(hi-lo)*(n-before)/(after-before)
            for start in range(max(int(lo),int(middle-mean*.6)),min(int(hi),int(middle+mean*.6)),60):
                if start+20<=duration and all(abs(start-r[0])>=25 for r in ranges+additional):
                    additional.append([start,min(45,duration-start)])
        if additional:
            print('Dialogue refinement samples',len(additional),flush=True)
            matches.extend(recognize_matches(video,additional,index,reference))
            ranges.extend(additional)
            groups=ordered_groups(matches,duration,count)
    details.update(sample_windows=len(ranges),matched_windows=len(matches),identified_episodes=sorted(groups),
        episode_ranges=[dict(episode=n,first=round(rows[0]['first'],2),last=round(rows[-1]['last'],2),windows=len(rows)) for n,rows in groups.items()],
        verified_joins=0)
    print('Dialogue episode matches',len(groups),'/',count,'windows',len(matches),flush=True)
    # Refine each join by transcribing contiguous overlapping blocks between
    # the last matching sample of one episode and the first of the next.
    ranges=[]
    for i in range(1,count):
        if i not in groups or i+1 not in groups:continue
        lo=groups[i][-1]['last']
        hi=groups[i+1][0]['first']
        if 0<hi-lo<=mean:
            ranges.extend([[s,min(25,hi-s)] for s in range(int(lo),int(hi)+1,20) if hi-s>=3])
    refined=recognize_matches(video,ranges,index,reference) if ranges else []
    starts=[0.0]
    joins=[]
    for i in range(1,count):
        if i not in groups or i+1 not in groups:continue
        previous=groups[i][-1]
        following=groups[i+1][0]
        a,b=previous['last'],following['first']
        old=[m for m in refined if m['episode']==i and a-25<=m['first']<b]
        new=[m for m in refined if m['episode']==i+1 and a<m['last']<=b+25]
        if old:previous=max([previous]+old,key=lambda x:x['last'])
        if new:following=min([following]+new,key=lambda x:x['first'])
        a,b=previous['last'],following['first']
        join=dict(after_episode=i,lo=round(a,3),hi=round(b,3),verified=False)
        if (0<b-a<=25 and previous['ref_last']>=previous['ref_words']*.9 and following['ref_first']<=following['ref_words']*.1):
            cut=sequences.verified_join(video,a-8,b-2)
            if cut is not None and a<=cut<=b:
                join.update(verified=True,cut=cut);starts.append(cut)
        joins.append(join)
    details['joins']=joins
    details['verified_joins']=sum(j['verified'] for j in joins)
    if len(starts)==count and all(mean*.6<=b-a<=mean*1.5 for a,b in zip(starts,starts[1:]+[duration])):
        details['method']='Ordered dialogue fingerprints with independently verified transitions'
        return starts
    raise ValueError(f'Dialogue identified {len(groups)}/{count} episodes; {details["verified_joins"]}/{count-1} exact transitions verified.')
