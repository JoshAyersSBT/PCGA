"""Frame-accurate scene transition analysis within dialogue-verified ranges."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
import hashlib
import json
import math
import re
import subprocess
import array

import sequence_boundaries as sequences


def cache_key(joins):
    return 'scene-v1-'+hashlib.sha256(json.dumps([[j['after_episode'],j['lo'],j['hi']] for j in joins]).encode()).hexdigest()


def scan_join(video,join):
    n,lo,hi=join['after_episode'],join['lo'],join['hi']
    if not 0<=lo<hi or hi-lo>1200:
        raise ValueError(f'Invalid dialogue range for episode {n}.')
    start=max(0,lo-1)
    end=hi+1
    result=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','info','-threads','2',
        '-protocol_whitelist','file','-ss',str(start),'-i',str(video),'-t',str(end-start),
        '-map','0:v:0','-map','0:a:0','-vf','scale=160:120:flags=area,scdet=t=5,blackdetect=d=0.08:pic_th=0.98:pix_th=0.10',
        '-af','silencedetect=n=-39dB:d=0.10','-f','null','-'],capture_output=True,text=True,timeout=900,check=True)
    scenes=[dict(time=round(float(t)+start,6),score=float(s)) for s,t in re.findall(r'lavfi.scd.score:\s*([0-9.]+),\s*lavfi.scd.time:\s*([0-9.]+)',result.stderr)]
    black=[(float(a)+start,float(b)+start) for a,b in re.findall(r'black_start:([0-9.]+) black_end:([0-9.]+)',result.stderr)]
    quiet=[(float(t)-float(d)+start,float(t)+start) for t,d in re.findall(r'silence_end: ([0-9.]+) \| silence_duration: ([0-9.]+)',result.stderr)]
    if any(not start-1<=r['time']<=end+1 for r in scenes):
        raise ValueError(f'Scene timestamps left episode {n} dialogue range.')
    raw=subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file','-select_streams','v:0',
        '-read_intervals',f'{start}%{end}','-show_packets','-show_entries','packet=pts_time,flags','-of','json',str(video)],timeout=60)
    keys=[float(p['pts_time']) for p in json.loads(raw)['packets'] if 'K' in p.get('flags','') and 'pts_time' in p and lo<=float(p['pts_time'])<=hi]
    print(f'Scene scan after episode {n}: {len(scenes)} changes',flush=True)
    return dict(after_episode=n,lo=lo,hi=hi,scenes=scenes,black=black,quiet=quiet,keyframes=keys)


def scan_ranges(video,joins):
    key=cache_key(joins)
    cached=sequences.cached_scan(video,key)
    identity=sequences.scan_identity(video)
    if cached:
        receipt=json.loads(cached[0])
        if receipt['identity']==identity and [(j['after_episode'],j['lo'],j['hi']) for j in receipt['joins']]==[(j['after_episode'],j['lo'],j['hi']) for j in joins]:
            return receipt['joins']
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(lambda j:scan_join(video,j),joins))
    sequences.save_scan(video,key,json.dumps(dict(identity=identity,joins=results)).encode(),identity)
    return results


def audio_profile(video,scan):
    """Short RMS and waveform-change measurements around scene timestamps."""
    start=max(0,scan['lo']-1)
    length=scan['hi']+1-start
    raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-threads','1','-protocol_whitelist','file',
        '-ss',str(start),'-i',str(video),'-t',str(length),'-map','0:a:0','-vn','-ac','1','-ar','8000',
        '-f','s16le','pipe:1'],timeout=180)
    samples=array.array('h')
    samples.frombytes(raw)
    blocks=[]
    step=1000
    for i in range(0,len(samples)-step+1,step):
        block=samples[i:i+step]
        rms=math.sqrt(sum(x*x for x in block)/step)
        change=sum(abs(a-b) for a,b in zip(block,block[1:]))/(step*max(rms,1))
        blocks.append((20*math.log10(max(rms,1)/32768),change))
    return start,blocks


def audio_change(profile,t):
    if not profile:return 0.
    start,blocks=profile
    i=round((t-start)/.125)
    if i<3 or i+3>len(blocks):return 0.
    before=blocks[i-3:i]
    after=blocks[i:i+3]
    level=abs(median(x[0] for x in before)-median(x[0] for x in after))
    spectrum=abs(median(x[1] for x in before)-median(x[1] for x in after))
    return round(level+min(10,spectrum*10),3)


def candidate_points(scan,lo=None,hi=None,profile=None):
    lo=scan['lo'] if lo is None else max(lo,scan['lo'])
    hi=scan['hi'] if hi is None else min(hi,scan['hi'])
    points=[]
    # Every scene change is a candidate. Black+silent intervals provide
    # independently corroborated transition regions.
    for scene in scan['scenes']:
        t=scene['time']
        if not lo<=t<=hi:continue
        black=any(a-.12<=t<=b+.12 for a,b in scan['black'])
        silence=any(a-.12<=t<=b+.12 for a,b in scan['quiet'])
        edge=any(abs(t-a)<=.2 or abs(t-b)<=.2 for a,b in scan['quiet'])
        key=min(scan['keyframes'],key=lambda k:abs(k-t),default=None)
        key=key if key is not None and abs(key-t)<=.02 else None
        change=audio_change(profile,t)
        points.append(dict(time=t,scene_score=scene['score'],black=black,silent=silence,
            audio_edge=edge,audio_change=change,keyframe=key,weight=min(30,scene['score'])/6+3*int(silence)+2*int(black)+int(edge)+min(2,change/12)))
    for a,b in scan['black']:
        for c,d in scan['quiet']:
            left=max(a,c,lo)
            right=min(b,d,hi)
            if right-left<.10:continue
            keys=[k for k in scan['keyframes'] if left<=k<=right]
            if keys:
                t=min(keys,key=lambda k:abs(k-(left+right)/2))
                points.append(dict(time=t,scene_score=0,black=True,silent=True,audio_edge=False,
                    keyframe=t,weight=9+min(2,right-left),black_silent_interval=[left,right]))
            else:
                nearby=[r for r in points if left<=r['time']<=right]
                if nearby:
                    candidate=max(nearby,key=lambda r:r['weight'])
                    candidate['black_silent_interval']=[left,right]
                    candidate['weight']+=4
    # Distinct frame times and regions; several samples of a single fade
    # should not appear as multiple independent alternatives.
    chosen=[]
    for point in sorted(points,key=lambda p:-p['weight']):
        if any(abs(point['time']-p['time'])<.25 for p in chosen):continue
        chosen.append(point)
    return chosen


def path_rank(candidates,duration):
    """Rank candidates over the entire season without treating duration as proof."""
    if not candidates or any(not points for points in candidates):return []
    mean=duration/(len(candidates)+1)
    stages=[]
    parents=[]
    for i,points in enumerate(candidates):
        score=[]
        back=[]
        for j,p in enumerate(points):
            own=p['weight']
            if i==0:
                value=own-((p['time']-mean)/max(50,mean*.07))**2
                score.append(value);back.append(-1)
                continue
            best=-math.inf
            parent=-1
            for k,prior in enumerate(candidates[i-1]):
                elapsed=p['time']-prior['time']
                if mean*.55<=elapsed<=mean*1.55:
                    value=stages[-1][k]+own-((elapsed-mean)/max(40,mean*.06))**2
                    if value>best:best,parent=value,k
            score.append(best);back.append(parent)
        stages.append(score);parents.append(back)
    last=[s-((duration-p['time']-mean)/max(50,mean*.07))**2 for s,p in zip(stages[-1],candidates[-1])]
    j=max(range(len(last)),key=lambda k:last[k])
    if not math.isfinite(last[j]):return []
    path=[]
    for i in range(len(candidates)-1,-1,-1):
        path.append(candidates[i][j])
        j=parents[i][j]
    return path[::-1]


def cache_words(video):
    identity=sequences.scan_identity(video)
    key=hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    directory=Path('/var/cache/pcga-boundaries')/key
    windows=[]
    for path in directory.glob('dialogue-*.json'):
        cached=sequences.cached_scan(video,path.stem)
        if not cached:continue
        windows.extend(json.loads(cached[0]))
    return sorted(windows,key=lambda w:w['start'])


def tighten_range(join,windows,reference):
    """Look for distinctive terminal and initial dialogue at each side."""
    n=join['after_episode']
    lo,hi=join['lo'],join['hi']
    before=reference['episodes'][n-1]['words']
    after=reference['episodes'][n]['words']
    # Shorter phrases can help localize a join once the two episode identities
    # are established. Require distinct four-word anchors or two adjacent
    # three-word anchors, unique between the neighboring episodes.
    index={}
    duplicates=set()
    for side,tokens in ((0,before),(1,after)):
        for length in (3,4,5):
            for i in range(len(tokens)-length+1):
                phrase=tuple(tokens[i:i+length])
                if phrase in index:duplicates.add(phrase)
                else:index[phrase]=(side,i,length,len(tokens))
    for phrase in duplicates:index.pop(phrase,None)
    matches=[[],[]]
    for segment in windows:
        if segment['start']>hi+10 or segment['start']+segment['length']<lo-10:continue
        nearby=[w for w in segment['words'] if lo-10<=w[1]<=hi+10]
        for i in range(len(nearby)):
            for length in (5,4,3):
                window=nearby[i:i+length]
                if len(window)!=length or window[-1][2]-window[0][1]>8 or min(w[3] for w in window)<.35:continue
                info=index.get(tuple(w[0] for w in window))
                if not info:continue
                side,pos,size,total=info
                if (side==0 and pos<total*.78) or (side==1 and pos>total*.22):continue
                matches[side].append((window[0][1],window[-1][2],length,pos,total))
                break
    matches=[list(set(rows)) for rows in matches]
    def supported(row,rows):
        return row[2]>=4 or any(other is not row and abs(row[0]-other[0])<=18 and abs(row[3]-other[3])<=70
                                and (other[1]<row[0] or row[1]<other[0]) for other in rows)
    old=[r for r in matches[0] if supported(r,matches[0])]
    new=[r for r in matches[1] if supported(r,matches[1])]
    before_anchor=max(old,key=lambda r:r[1],default=None)
    after_anchor=min(new,key=lambda r:r[0],default=None)
    narrow_lo=max(lo,before_anchor[1]) if before_anchor else lo
    narrow_hi=min(hi,after_anchor[0]) if after_anchor else hi
    if narrow_lo>=narrow_hi:
        return dict(lo=lo,hi=hi,terminal_anchor=False,initial_anchor=False)
    return dict(lo=narrow_lo,hi=narrow_hi,
        terminal_anchor=bool(before_anchor and before_anchor[3]+before_anchor[2]>=before_anchor[4]*.9),
        initial_anchor=bool(after_anchor and after_anchor[3]<=after_anchor[4]*.10))


def verify_candidate(points,anchors):
    # A single strong transition requires both near-end/near-start dialogue
    # anchors and a narrow gap. Scene scores and estimated runtime alone
    # never prove an editorial join.
    if not anchors['terminal_anchor'] or not anchors['initial_anchor'] or anchors['hi']-anchors['lo']>20:
        return None
    strong=[p for p in points if anchors['lo']<=p['time']<=anchors['hi'] and
            (p.get('black_silent_interval') or
             (p['scene_score']>=12 and p['silent'] and p['audio_edge']) or
             (anchors['hi']-anchors['lo']<=8 and p['scene_score']>=18 and p.get('audio_change',0)>=15))]
    if len(strong)!=1:return None
    return strong[0]


def detect(video,duration,entries,series_id,season,report):
    dialogue=report.get('dialogue_detection') or {}
    count=len(entries)
    if dialogue.get('identified_episodes')!=list(range(1,count+1)) or len(dialogue.get('joins',[]))!=count-1:
        raise ValueError('Dialogue has not identified every episode and candidate join.')
    from dialogue_boundaries import load_reference
    reference=load_reference(series_id,season,count)
    scans=scan_ranges(video,dialogue['joins'])
    words=cache_words(video)
    with ThreadPoolExecutor(max_workers=3) as pool:
        profiles=list(pool.map(lambda scan:audio_profile(video,scan),scans))
    results=[]
    all_points=[]
    starts=[0.]
    for scan,join,profile in zip(scans,dialogue['joins'],profiles):
        anchors=tighten_range(join,words,reference)
        points=candidate_points(scan,anchors['lo'],anchors['hi'],profile)
        if not points:points=candidate_points(scan,profile=profile)
        exact=verify_candidate(points,anchors)
        row=dict(after_episode=join['after_episode'],dialogue_range=[join['lo'],join['hi']],
                 refined_range=[round(anchors['lo'],3),round(anchors['hi'],3)],
                 terminal_anchor=anchors['terminal_anchor'],initial_anchor=anchors['initial_anchor'],
                 scene_changes=len(scan['scenes']),candidates=len(points),verified=bool(exact),keyframe_verified=bool(exact and exact['keyframe'] is not None),
                 alternatives=points[:5])
        if exact:
            row['cut']=exact['time']
            if exact['keyframe'] is not None:starts.append(exact['keyframe'])
        results.append(row)
        all_points.append(points[:20])
    ranked=path_rank(all_points,duration)
    for row,p in zip(results,ranked):row['ranked_candidate']=p
    verified=sum(r['verified'] for r in results)
    keyframes=sum(r['keyframe_verified'] for r in results)
    report['scene_detection']=dict(joins=results,verified_joins=verified,lossless_joins=keyframes,
        ranked_joins=len(ranked))
    print('Scene policy verified',verified,'/',count-1,'lossless',keyframes,flush=True)
    mean=duration/count
    if len(starts)==count and all(mean*.6<=b-a<=mean*1.5 for a,b in zip(starts,starts[1:]+[duration])):
        report['scene_detection']['method']='Dialogue endpoints and unique visual/audio transitions'
        return starts
    raise ValueError(f'Scene analysis ranked {len(ranked)}/{count-1} joins, verified {verified}/{count-1} exact cuts and {keyframes}/{count-1} lossless cut points.')
