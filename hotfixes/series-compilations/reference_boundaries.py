"""Match individually labeled reference episode imagery to a compilation."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
import hashlib
import json
import math
import subprocess
import tempfile
from urllib.parse import urlparse

import sequence_boundaries as sequences

WIDTH, HEIGHT=32,24
SAMPLE_FPS=4
REFERENCE_ROOT=Path('/var/lib/pcga-dialogue/references')
REFERENCE_VERSION=1


def validate_url(url):
    parsed=urlparse(url)
    if parsed.scheme!='https' or parsed.hostname!='archive.org' or not parsed.path.startswith('/download/') or parsed.username or parsed.password:
        raise ValueError('Reference URLs must use a registered public Archive.org download path.')


def extract(video,start,length,fps=4,remote=False,size=(WIDTH,HEIGHT)):
    if remote:validate_url(str(video))
    protocols='http,https,tcp,tls,crypto' if remote else 'file'
    cmd=['ffmpeg','-nostdin','-v','error','-threads','2','-protocol_whitelist',protocols]
    if remote:cmd+=['-rw_timeout','20000000']
    width,height=size
    cmd+=['-ss',str(start),'-i',str(video),'-t',str(length),'-map','0:v:0','-an',
          '-vf',f'fps={fps},crop=iw*0.90:ih*0.90,scale={width}:{height}:flags=area,format=gray',
          '-f','rawvideo','pipe:1']
    data=subprocess.check_output(cmd,timeout=360)
    size=width*height
    if len(data)%size:raise ValueError('Partial reference fingerprint frame.')
    return [data[i:i+size] for i in range(0,len(data),size)]


def frame_hash(frame):
    # Horizontal/vertical gradients on a central 8x8 grid are resistant to
    # compression, brightness shifts and modest cropping differences.
    value=0
    for y in range(2,22,3):
        for x in range(2,30,4):
            a=frame[y*WIDTH+x]
            b=frame[y*WIDTH+x+3]
            value=(value<<1)|int(a>b)
    # 49 bits; add vertical comparisons for 98-bit total.
    for y in range(2,22,3):
        for x in range(2,30,4):
            a=frame[y*WIDTH+x]
            b=frame[(y+2)*WIDTH+x]
            value=(value<<1)|int(a>b)
    return value


def frame_distance(a,b):
    # Remove brightness and contrast differences before comparison.
    ma=sum(a)/len(a);mb=sum(b)/len(b)
    da=sum(abs(x-ma) for x in a)/len(a)
    db=sum(abs(x-mb) for x in b)/len(b)
    if min(da,db)<5:return 1.0
    return sum(abs((x-ma)/da-(y-mb)/db) for x,y in zip(a,b))/len(a)


def informative(frame):
    mean=sum(frame)/len(frame)
    return max(frame)-min(frame)>=30 and sum(abs(x-mean) for x in frame[::8])/(len(frame)//8)>=9


def fine_informative(frame):
    # Near-black animation can still contain distinctive gradients. Fine
    # alignment already constrains its temporal offset on both sides.
    mean=sum(frame)/len(frame)
    return max(frame)-min(frame)>=15 and sum(abs(x-mean) for x in frame[::8])/(len(frame)//8)>=5


def align(local,reference,fps=4):
    if not local or not reference:return None
    hashes=[frame_hash(f) for f in reference]
    bands=defaultdict(list)
    for i,h in enumerate(hashes):
        for b in range(7):
            bands[b,(h>>(14*b))&16383].append(i)
    votes=defaultdict(list)
    for j in range(0,len(local),3):
        frame=local[j]
        if not informative(frame):continue
        h=frame_hash(frame)
        possible=set()
        for b in range(7):
            found=bands[b,(h>>(14*b))&16383]
            if len(found)<150:possible.update(found)
        ranked=[]
        for i in possible:
            distance=(h^hashes[i]).bit_count()
            if distance<=24:ranked.append((distance,i))
        for _,i in sorted(ranked)[:6]:
            dist=frame_distance(frame,reference[i])
            if dist<=.55:
                off=j-i
                votes[off].append((j,i,dist))
    candidates=[]
    for offset in votes:
        rows=[r for k in range(offset-2,offset+3) for r in votes.get(k,[])]
        distinct={j//(fps*2) for j,_,_ in rows}
        if len(distinct)>=3:
            candidates.append((len(distinct),len(rows),-median(r[2] for r in rows),offset))
    if not candidates:return None
    candidates.sort(reverse=True)
    best=candidates[0]
    alternate=next((r for r in candidates[1:] if abs(r[3]-best[3])>fps*2),None)
    if alternate and alternate[0]>=best[0]*.8:return None
    offset=best[3]
    evidence=[]
    for j,frame in enumerate(local):
        if not informative(frame):continue
        distances=[(frame_distance(frame,reference[i]),i) for i in range(j-offset-2,j-offset+3) if 0<=i<len(reference)]
        if distances:
            dist,i=min(distances)
            if dist<=.52:evidence.append((j,i,round(dist,3)))
    support=len({j//(fps*2) for j,_,_ in evidence})
    if support<3:return None
    # Median frame offset is more accurate than the band-vote center.
    offset=median(j-i for j,i,_ in evidence)
    return dict(offset=offset,support=support,matches=evidence,median_distance=median(r[2] for r in evidence))


def cached_reference_frames(video,source,start,length,fps=4,size=(WIDTH,HEIGHT)):
    key_data=[REFERENCE_VERSION,source['episode'],source['url'],source.get('sha1'),start,length,fps]
    if size!=(WIDTH,HEIGHT):key_data.append(size)
    key=hashlib.sha256(json.dumps(key_data).encode()).hexdigest()
    cached=sequences.cached_scan(video,'reference-'+key)
    if cached:
        data=cached[0]
        width,height=size
        stride=width*height
        return [data[i:i+stride] for i in range(0,len(data),stride)]
    identity=sequences.scan_identity(video)
    frames=extract(source['url'],start,length,fps,remote=True,size=size)
    sequences.save_scan(video,'reference-'+key,b''.join(frames),identity)
    return frames


def cached_local_frames(video,start,length,fps=4,size=(WIDTH,HEIGHT)):
    key_data=[REFERENCE_VERSION,start,length,fps]
    if size!=(WIDTH,HEIGHT):key_data.append(size)
    key=hashlib.sha256(json.dumps(key_data).encode()).hexdigest()
    cached=sequences.cached_scan(video,'local-reference-'+key)
    if cached:
        width,height=size
        stride=width*height
        return [cached[0][i:i+stride] for i in range(0,len(cached[0]),stride)]
    identity=sequences.scan_identity(video)
    frames=extract(video,start,length,fps,size=size)
    sequences.save_scan(video,'local-reference-'+key,b''.join(frames),identity)
    return frames


def reference_catalog(series_id,season,count):
    if not series_id.startswith('tt') or not series_id[2:].isdigit():raise ValueError('Invalid IMDb identity.')
    path=REFERENCE_ROOT/f'{series_id}-s{season:02d}-video.json'
    if not path.is_file():raise ValueError('No individually labeled video reference is registered.')
    data=json.loads(path.read_text())
    sources=data['episodes']
    if data['series_id']!=series_id or data['season']!=season or [x['episode'] for x in sources]!=list(range(1,count+1)):
        raise ValueError('Reference catalogue does not match the season.')
    for row in sources:
        for edition in [row]+row.get('alternates',[]):
            validate_url(edition['url'])
            if edition['episode']!=row['episode'] or not 60<float(edition['duration'])<10800:
                raise ValueError('Invalid reference identity or runtime.')
    return sources


def join_alignment(video,join,previous,following,padding=10):
    lo,hi=join['lo'],join['hi']
    start=math.floor(max(0,lo-padding))
    end=math.ceil(hi+padding)
    local=cached_local_frames(video,start,end-start)
    left_start=max(0,float(previous['duration'])-360)
    left=cached_reference_frames(video,previous,left_start,float(previous['duration'])-left_start)
    right=cached_reference_frames(video,following,0,360)
    a=align(local,left)
    b=align(local,right)
    result=dict(after_episode=join['after_episode'],range=[lo,hi])
    for label,alignment,refstart in (('previous',a,left_start),('next',b,0)):
        if alignment:
            matches=alignment['matches']
            result[label]=dict(support=alignment['support'],distance=alignment['median_distance'],
                offset=round(start-refstart+alignment['offset']/SAMPLE_FPS,3),
                first=round(start+matches[0][0]/SAMPLE_FPS,3),last=round(start+matches[-1][0]/SAMPLE_FPS,3))
    if not a or not b:return result
    # Keep the evidence at each matched frame. Distinct matches on both
    # sides are required to establish an actual change of episode.
    left_set={j for j,i,d in a['matches'] if d<=.48}
    right_set={j for j,i,d in b['matches'] if d<=.48}
    left_only=left_set-right_set
    right_only=right_set-left_set
    if not left_only or not right_only:return result
    candidates=[]
    for i in range(max(4,int((lo-start)*SAMPLE_FPS)),min(len(local)-4,int((hi-start)*SAMPLE_FPS)+1)):
        left_support=sum(j in left_only for j in range(i-12,i))
        right_support=sum(j in right_only for j in range(i,i+12))
        contamination=sum(j in right_only for j in range(i-12,i))+sum(j in left_only for j in range(i,i+12))
        if left_support>=4 and right_support>=4 and contamination<=2:
            candidates.append((left_support+right_support-contamination,i))
    if candidates:
        score=max(c[0] for c in candidates)
        best=[i for s,i in candidates if s>=score-1]
        if max(best)-min(best)<=8:
            result['coarse_transition']=[round(start+min(best)/SAMPLE_FPS,3),round(start+(max(best)+1)/SAMPLE_FPS,3)]
    if 'coarse_transition' not in result:
        # Allow a longer visual transition or fade between exact reference
        # matches. Whole-episode identity still constrains the candidate.
        longer=[]
        for i in range(max(4,int((lo-start)*SAMPLE_FPS)),min(len(local)-4,int((hi-start)*SAMPLE_FPS)+1)):
            left_support=sum(j in left_only for j in range(i-40,i))
            right_support=sum(j in right_only for j in range(i,i+40))
            wrong=sum(j in right_only for j in range(i-40,i))+sum(j in left_only for j in range(i,i+40))
            if left_support>=8 and right_support>=8 and wrong<=5:
                longer.append((left_support+right_support-2*wrong,i))
        if longer:
            best=max(score for score,_ in longer)
            choices=[i for score,i in longer if score>=best-2]
            if max(choices)-min(choices)<=SAMPLE_FPS*6:
                result['coarse_transition']=[round(start+min(choices)/SAMPLE_FPS,3),round(start+(max(choices)+1)/SAMPLE_FPS,3)]
    if 'coarse_transition' not in result:
        # A short fade can leave a gap where neither frame is distinctive.
        # Require a supported episode change on both sides of that gap.
        left_last=max(left_only)
        right_first=min(right_only)
        if 0<=right_first-left_last<=SAMPLE_FPS*6:
            start_gap=start+left_last/SAMPLE_FPS
            end_gap=start+right_first/SAMPLE_FPS
            if lo<=start_gap<=end_gap<=hi:
                result['coarse_transition']=[round(start_gap,3),round(end_gap,3)]
    return result


def segmented_alignment(video,result,previous,following):
    """Find additional labeled reference runs across an edited compilation gap."""
    if not all(k in result for k in ('previous','next')):return result
    old,new=result['previous'],result['next']
    gap=new['first']-old['last']
    if not 7<gap<=180:return result
    start=math.floor(max(0,old['last']-16))
    end=math.ceil(new['first']+16)
    local=cached_local_frames(video,start,end-start)
    left_start=max(0,float(previous['duration'])-360)
    left=cached_reference_frames(video,previous,left_start,float(previous['duration'])-left_start)
    right=cached_reference_frames(video,following,0,360)
    groups=[[],[]]
    for base in range(0,max(1,len(local)-SAMPLE_FPS*20),SAMPLE_FPS*8):
        window=local[base:base+SAMPLE_FPS*24]
        matches=[align(window,ref) for ref in (left,right)]
        for side,(alignment,refstart) in enumerate(zip(matches,(left_start,0))):
            if not alignment or alignment['median_distance']>.25:continue
            other=matches[1-side]
            conflicting={j for j,_,d in other['matches'] if d<=.48} if other else set()
            points={base+j for j,_,d in alignment['matches'] if d<=.48 and j not in conflicting}
            if len({j//8 for j in points})<3:continue
            offset=start-refstart+(base+alignment['offset'])/SAMPLE_FPS
            group=next((g for g in groups[side] if abs(median(g['offsets'])-offset)<=1),None)
            if group is None:
                group=dict(offsets=[],points=set(),distances=[])
                groups[side].append(group)
            group['offsets'].append(offset)
            group['points'].update(points)
            group['distances'].append(alignment['median_distance'])
    candidates=[]
    for side,items in enumerate(groups):
        anchors=[]
        for g in items:
            support=len({j//8 for j in g['points']})
            if len(g['offsets'])<2 or support<6:continue
            anchor=dict(support=support,distance=round(median(g['distances']),3),
                        offset=round(median(g['offsets']),3),
                        first=start+min(g['points'])/SAMPLE_FPS,last=start+max(g['points'])/SAMPLE_FPS)
            if side==0 and old['last']<anchor['last']<=new['first'] and anchor['last']-anchor['offset']>=old['last']-old['offset']-.5:
                anchors.append(anchor)
            elif side==1 and old['last']<=anchor['first']<new['first'] and anchor['first']-anchor['offset']<=new['first']-new['offset']+.5:
                anchors.append(anchor)
        candidates.append(anchors)
    a=max(candidates[0],key=lambda x:x['last'],default=old)
    b=min(candidates[1],key=lambda x:x['first'],default=new)
    if a['last']>b['first'] or (a==old and b==new):return result
    refined=dict(result,previous=a,next=b,segmented_reference=True)
    refined.pop('coarse_transition',None)
    refined.pop('fine_range',None)
    if 0<=b['first']-a['last']<=6:
        refined['coarse_transition']=[a['last'],b['first']]
    return refined


def frame_rate(video):
    raw=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries',
        'stream=avg_frame_rate,r_frame_rate','-of','json',str(video)],timeout=30)
    stream=json.loads(raw)['streams'][0]
    from fractions import Fraction
    value=Fraction(stream['avg_frame_rate'])
    if value!=Fraction(stream['r_frame_rate']) or not 10<=float(value)<=60:
        raise ValueError('Exact frame refinement requires a stable source frame rate.')
    return value


def fine_profile(local,reference,local_start,ref_start,offset,fps,subset,allow_dark=False):
    # Determine the frame shift from a sequence of images on one side.
    eligible=fine_informative if allow_dark else informative
    expected=round((local_start-ref_start-offset)*fps)
    candidates=[]
    for delta in range(-round(fps),round(fps)+1):
        shift=expected+delta
        rows=[]
        for j in subset:
            i=j+shift
            if 0<=i<len(reference) and eligible(local[j]) and eligible(reference[i]):
                rows.append(frame_distance(local[j],reference[i]))
        if len(rows)>=6:
            candidates.append((median(rows),shift,len(rows)))
    if not candidates:return None
    distance,shift,support=min(candidates)
    if distance>.52:return None
    profile=[]
    for j,frame in enumerate(local):
        if not eligible(frame):
            profile.append(None)
            continue
        i=j+shift
        nearby=[frame_distance(frame,reference[k]) for k in range(i-1,i+2) if 0<=k<len(reference) and eligible(reference[k])]
        profile.append(min(nearby) if nearby else None)
    return profile,shift,distance,support


def actual_frame_time(video,center,fps):
    raw=subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file','-select_streams','v:0',
        '-read_intervals',f'{max(0,center-3):.6f}%{center+3:.6f}','-show_frames',
        '-show_entries','frame=best_effort_timestamp_time,key_frame','-of','json',str(video)],timeout=45)
    frames=[r for r in json.loads(raw).get('frames',[]) if 'best_effort_timestamp_time' in r]
    if not frames:return None
    frame=min(frames,key=lambda r:abs(float(r['best_effort_timestamp_time'])-center))
    timestamp=float(frame['best_effort_timestamp_time'])
    if abs(timestamp-center)>.56/fps:return None
    return timestamp,bool(frame.get('key_frame'))


def verify_black_interval(video,result,scan):
    if not scan or not all(k in result for k in ('previous','next')):
        return result
    old,new=result['previous'],result['next']
    if min(old['support'],new['support'])<3 or max(old['distance'],new['distance'])>.35:
        return result
    gap=new['first']-old['last']
    if gap>30 or gap<-.5:
        return result
    if 'coarse_transition' in result:
        lo,hi=result.get('fine_range',result['coarse_transition'])
    else:
        lo,hi=old['last'],new['first']
        if min(old['support'],new['support'])<6 or max(old['distance'],new['distance'])>.2:
            return result
    lo=max(lo,result['range'][0])
    hi=min(hi,result['range'][1])
    # Small rounding allowances are needed at low-resolution sample and
    # FFmpeg scene boundaries, but the audio/video blackout itself must
    # be measured and bracketed by the two independently labeled matches.
    regions=[]
    fps=float(frame_rate(video))
    for a,b in scan['black']:
        for c,d in scan['quiet']:
            left=max(a,c,lo-.30,old['last']-.5)
            right=min(b,d,hi+.30,new['first']+.5)
            if right-left>=1/fps:
                regions.append((left,right))
    grouped=[]
    for a,b in sorted(regions):
        if grouped and a-grouped[-1][1]<=.10:grouped[-1]=(grouped[-1][0],max(grouped[-1][1],b))
        else:grouped.append((a,b))
    if not grouped and 'coarse_transition' in result and gap>7 and min(old['support'],new['support'])>=6 and max(old['distance'],new['distance'])<=.2:
        # A coarse visual likelihood can end before a longer fade has
        # reached black. Recheck the complete, independently matched gap.
        wider=dict(result)
        wider.pop('coarse_transition',None)
        wider.pop('fine_range',None)
        wider=verify_black_interval(video,wider,scan)
        if wider.get('verified'):return wider
    if len(grouped)!=1:return result
    left,right=grouped[0]
    if gap>7 and min(abs(left-old['last']),abs(new['first']-right))>1.25:
        return result
    keys=[k for k in scan['keyframes'] if left<=k<=right]
    chosen=min(keys,key=lambda k:abs(k-(left+right)/2)) if keys else (left+right)/2
    exact=actual_frame_time(video,chosen,fps)
    if not exact or not left<=exact[0]<=right:return result
    result.setdefault('coarse_transition',[round(lo,3),round(hi,3)])
    result.update(verified=True,cut=exact[0],keyframe_verified=exact[1],
        split_reason='Content-preserving frame in unique black and silent reference transition',
        verified_black_interval=[round(left,6),round(right,6)])
    return result


def fine_transition(video,result,previous,following,scene_scan=None,high_resolution=False):
    if 'coarse_transition' not in result:return result
    rate=frame_rate(video)
    fps=float(rate)
    lo,hi=result['coarse_transition']
    start=math.floor((max(0,lo-4))*fps)/fps
    end=math.ceil((hi+4)*fps)/fps
    size=(96,72) if high_resolution else (WIDTH,HEIGHT)
    local=cached_local_frames(video,start,end-start,str(rate),size)
    offsets=[result[side]['offset'] for side in ('previous','next')]
    references=[]
    for source,offset in zip((previous,following),offsets):
        ref_start=max(0,math.floor(start-offset-2))
        ref_end=min(float(source['duration']),math.ceil(end-offset+2))
        if ref_end-ref_start<2:return result
        frames=cached_reference_frames(video,source,ref_start,ref_end-ref_start,str(rate),size)
        references.append((ref_start,frames))
    split_lo=int((lo-start)*fps)
    split_hi=int((hi-start)*fps)
    left_subset=list(range(max(0,split_lo-round(fps*3)),max(1,split_lo-round(fps*.5)),3))
    right_subset=list(range(min(len(local)-1,split_hi+round(fps*.5)),min(len(local),split_hi+round(fps*3)),3))
    a=fine_profile(local,references[0][1],start,references[0][0],offsets[0],fps,left_subset,high_resolution)
    b=fine_profile(local,references[1][1],start,references[1][0],offsets[1],fps,right_subset,high_resolution)
    if not a or not b:
        result['fine_reason']='Frame-level alignment was not stable on both sides.'
        return result
    left,right=a[0],b[0]
    exclusive=[]
    for x,y in zip(left,right):
        if x is not None and x<=.48 and (y is None or y-x>=.16):exclusive.append(-1)
        elif y is not None and y<=.48 and (x is None or x-y>=.16):exclusive.append(1)
        else:exclusive.append(0)
    span=round(fps)
    candidates=[]
    for i in range(max(span,split_lo-span),min(len(local)-span,split_hi+span+1)):
        before=exclusive[i-span:i]
        after=exclusive[i:i+span]
        old_count=before.count(-1)
        new_count=after.count(1)
        wrong=before.count(1)+after.count(-1)
        if old_count>=max(6,span//3) and new_count>=max(6,span//3) and wrong==0:
            candidates.append((old_count+new_count,i))
    if not candidates:
        result['fine_reason']='No clean change from the preceding episode reference to the following reference.'
        return result
    best=max(score for score,_ in candidates)
    choices=[i for score,i in candidates if score>=best-1]
    tlo=start+min(choices)/fps
    thi=start+max(choices)/fps
    result['fine_range']=[round(tlo,6),round(thi,6)]
    result['fine_distance']=[round(a[2],3),round(b[2],3)]
    # A verified frame change must coincide with a measured scene change,
    # or be uniquely bracketed by adjacent exclusive reference frames.
    events=[] if scene_scan is None else [m['time'] for m in scene_scan['scenes'] if tlo-1/fps<=m['time']<=thi+1/fps and m['score']>=5]
    chosen=None
    if len(events)==1 and thi-tlo<=.6:
        chosen=events[0]
    elif max(choices)==min(choices) and exclusive[choices[0]-1]==-1 and exclusive[choices[0]]==1:
        chosen=tlo
    if chosen is None:
        # A change-point likelihood uses the actual normalized image
        # distances instead of counting equally weighted matches. Compare
        # every candidate against the same frames to avoid window bias.
        low=max(1,min(choices)-round(fps*.5))
        high=min(len(local)-1,max(choices)+round(fps*.5))
        differences=[]
        for x,y in zip(left,right):
            if x is None and y is None:differences.append(0.)
            else:differences.append((x if x is not None else .9)-(y if y is not None else .9))
        prefix=[0.]
        for value in differences:prefix.append(prefix[-1]+value)
        score_rows=[(prefix[i],i) for i in range(low,high+1)]
        best_score=min(v for v,_ in score_rows)
        near=[i for v,i in score_rows if v-best_score<=.06]
        if len(near)==1:
            i=near[0]
            if differences[i-1]<-.10 and differences[i]>.10:
                chosen=start+i/fps
        if chosen is None:
            plausible=[]
            if scene_scan:
                for row in scene_scan['scenes']:
                    i=round((row['time']-start)*fps)
                    if low<=i<=high and prefix[i]-best_score<=.12 and row['score']>=5:
                        plausible.append(row)
            if len(plausible)==1:
                chosen=plausible[0]['time']
        if chosen is None and scene_scan and near:
            # If both references are visually indistinguishable during a
            # black and silent interval, a keyframe inside the interval
            # provides a content-preserving split point.
            a=start+min(near)/fps
            b=start+max(near)/fps
            safe=[k for k in scene_scan['keyframes'] if a<=k<=b and
                  any(x<=k<=y for x,y in scene_scan['black']) and
                  any(x<=k<=y for x,y in scene_scan['quiet'])]
            if len(safe)==1:
                chosen=safe[0]
                result['split_reason']='Black and silent reference transition interval'
    if chosen is None:
        result['fine_reason']='More than one frame remains consistent with the reference transition.'
        return result
    verified=actual_frame_time(video,chosen,fps)
    if not verified:return result
    if not result['range'][0]<=verified[0]<=result['range'][1]:
        result['fine_reason']='Verified frame falls outside the dialogue range.'
        return result
    result['verified']=True
    result['cut']=verified[0]
    result['keyframe_verified']=verified[1]
    return result


def detect(video,duration,entries,series_id,season,report):
    from scene_boundaries import scan_ranges
    count=len(entries)
    dialogue=report.get('dialogue_detection') or {}
    joins=dialogue.get('joins',[])
    if dialogue.get('identified_episodes')!=list(range(1,count+1)) or len(joins)!=count-1:
        raise ValueError('Dialogue has not established the complete season.')
    sources=reference_catalog(series_id,season,count)
    scans=scan_ranges(video,joins)
    def process(pair):
        i,(join,scan)=pair
        previous,following=sources[i],sources[i+1]
        def compare(a,b):
            result=join_alignment(video,join,a,b)
            if 'coarse_transition' not in result:
                result=verify_black_interval(video,result,scan)
            if not result.get('verified') and 'coarse_transition' not in result:
                result=segmented_alignment(video,result,a,b)
                result=verify_black_interval(video,result,scan)
            if not result.get('verified') and 'coarse_transition' not in result:
                retry=join_alignment(video,join,a,b,padding=60)
                if 'coarse_transition' in retry or len(retry)>len(result):result=retry
                if 'coarse_transition' not in result:
                    result=segmented_alignment(video,result,a,b)
                result=verify_black_interval(video,result,scan)
            if 'coarse_transition' in result and not result.get('verified'):
                result=fine_transition(video,result,a,b,scan)
                if not result.get('verified'):
                    result=verify_black_interval(video,result,scan)
                if not result.get('verified'):
                    result=fine_transition(video,result,a,b,scan,high_resolution=True)
                if not result.get('verified'):
                    result=verify_black_interval(video,result,scan)
            return result
        try:
            result=compare(previous,following)
            if not result.get('verified'):
                alternatives=[(a,b) for a in previous.get('alternates',[previous])
                              for b in following.get('alternates',[following]) if (a,b)!=(previous,following)]
                for a,b in alternatives:
                    try:
                        other=compare(a,b)
                    except (OSError,ValueError,subprocess.SubprocessError) as exc:
                        result['alternate_error']=str(exc)[:160]
                        continue
                    if other.get('verified') or ('coarse_transition' in other and 'coarse_transition' not in result):
                        result=other
                        result['alternate_reference']=True
                    if result.get('verified'):break
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            result=dict(after_episode=join['after_episode'],range=[join['lo'],join['hi']],error=str(exc)[:160])
        print('Reference join',i+1,'coarse',result.get('coarse_transition'),'frame',result.get('fine_range'),
              'verified',result.get('cut'),result.get('error',''),flush=True)
        return result
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(process,enumerate(zip(joins,scans))))
    verified=[r for r in results if r.get('verified')]
    lossless=sum(bool(r.get('keyframe_verified')) for r in verified)
    matched=sum('coarse_transition' in r for r in results)
    report['reference_detection']=dict(reference_item='registered episode catalogue',
        joins=results,matched_joins=matched,verified_joins=len(verified),lossless_joins=lossless)
    if len(verified)==count-1:
        starts=[0.]+[r['cut'] for r in verified]
        mean=duration/count
        if all(mean*.6<=b-a<=mean*1.5 for a,b in zip(starts,starts[1:]+[duration])):
            report['reference_detection']['method']='Independently labeled reference frame alignment'
            return starts
    raise ValueError(f'Reference footage matched {matched}/{count-1} transitions and verified {len(verified)}/{count-1} exact cuts ({lossless} keyframes).')
