"""Repeated audio fingerprint detection for concatenated video recordings."""
from collections import defaultdict
from statistics import median
from pathlib import Path
import hashlib
import json
import struct

HOP = 4096 / (3 * 11025)


def scan_identity(video):
    state=video.stat()
    return [str(video.resolve()),state.st_dev,state.st_ino,state.st_size,state.st_mtime_ns]


def cached_scan(video,kind):
    identity=scan_identity(video)
    key=hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    directory=Path('/var/cache/pcga-boundaries')/key
    try:
        receipt=json.loads((directory/(kind+'.json')).read_text())
        if receipt['identity']!=identity:return None
        payload=(directory/(kind+'.raw')).read_bytes()
        if hashlib.sha256(payload).hexdigest()!=receipt['sha256']:return None
        return payload,receipt
    except (OSError,ValueError,KeyError):
        return None


def save_scan(video,kind,payload,identity,**details):
    import os
    import tempfile
    if scan_identity(video)!=identity:
        raise ValueError('Source changed during sequence scan.')
    key=hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    directory=Path('/var/cache/pcga-boundaries')/key
    directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    receipt=dict(identity=identity,sha256=hashlib.sha256(payload).hexdigest(),**details)
    for suffix,content in (('.raw',payload),('.json',json.dumps(receipt).encode())):
        with tempfile.NamedTemporaryFile(dir=directory,delete=False) as stream:
            stream.write(content)
        os.replace(stream.name,directory/(kind+suffix))


def read_fingerprints(raw):
    return struct.unpack('<%dI' % (len(raw)//4), raw)


def fingerprint_index(values):
    # At 4 anchors separated by about half a second, sample two distinct
    # portions of each fingerprint. A full sequence comparison follows.
    index = defaultdict(list)
    for pos in range(len(values)-24):
        for shift in (0,8,16,24):
            key = tuple((values[pos+i] >> shift) & 255 for i in (0,8))
            index[shift,key].append(pos)
    return index


def recurring_windows(values, duration, count):
    if count<3 or len(values)<1000:
        return []
    index=fingerprint_index(values)
    min_gap=int(duration/count*.42/HOP)
    max_reference=min(len(values)-120, int(duration/count*2.2/HOP))
    window=80
    candidates=[]
    for start in range(0,max_reference,8):
        matches={start}
        for shift in (0,8,16,24):
            key=tuple((values[start+i] >> shift)&255 for i in (0,8))
            hits=index[shift,key]
            if len(hits)>800:
                continue
            for pos in hits:
                if abs(pos-start)<min_gap or pos+window>=len(values):
                    continue
                distance=sum((values[start+i]^values[pos+i]).bit_count() for i in range(0,window,4))
                if distance<=20*6:
                    matches.add(pos)
        groups=[]
        for pos in sorted(matches):
            if groups and pos-groups[-1][-1]<min_gap:
                groups[-1].append(pos)
            else:
                groups.append([pos])
        if len(groups)>=max(3,count//3):
            candidates.append((start,[min(g,key=lambda pos:sum((values[start+i]^values[pos+i]).bit_count() for i in range(0,window,4))) for g in groups]))
    # Report only one representative per nearby reference region, favoring coverage.
    chosen=[]
    for start, matches in sorted(candidates,key=lambda row:-len(row[1])):
        if any(abs(start-row[0])*HOP<18 for row in chosen):
            continue
        chosen.append((start,matches))
        if len(chosen)>=24:
            break
    return sorted(chosen)


def describe(values, duration, count):
    result=[]
    for start,matches in recurring_windows(values,duration,count):
        result.append(dict(reference=round(start*HOP,2),occurrences=[round(p*HOP,2) for p in matches]))
    return result


def visual_hash(frame, width=24, height=16):
    value=0
    # Downsample gradient comparisons; brightness-insensitive.
    for y in range(1,height,2):
        for x in range(1,width-1,2):
            value=(value<<1) | int(frame[y*width+x]>frame[y*width+x+1])
    return value


def visual_windows(raw,duration,count,hops=3):
    frames=[raw[pos:pos+384] for pos in range(0,len(raw)-383,384)]
    hashes=[visual_hash(frame) for frame in frames]
    idx=defaultdict(list)
    for i,v in enumerate(hashes):
        for band in range(4):
            idx[band,(v>>(band*22))&((1<<22)-1)].append(i)
    minimum=int(duration/count*.42/hops)
    maximum=min(len(frames)-3,int(duration/count*2.2/hops))
    found=[]
    for i in range(maximum):
        if max(frames[i])-min(frames[i])<36:
            continue
        possibles=set()
        for band in range(4):
            rows=idx[band,(hashes[i]>>(band*22))&((1<<22)-1)]
            if len(rows)<=120:
                possibles.update(rows)
        matches=[i]
        for j in sorted(possibles):
            if abs(j-i)<minimum or j+2>=len(frames):
                continue
            if sum((hashes[i+k]^hashes[j+k]).bit_count() for k in range(3))>48:
                continue
            if sum(abs(a-b) for k in range(3) for a,b in zip(frames[i+k],frames[j+k]))>384*3*21:
                continue
            matches.append(j)
        grouped=[]
        for j in sorted(matches):
            if grouped and j-grouped[-1]<minimum:continue
            grouped.append(j)
        if len(grouped)>=max(3,count//3):
            found.append((i,grouped))
    chosen=[]
    for i,matches in sorted(found,key=lambda row:-len(row[1])):
        if any(abs(i-j)*hops<18 for j,_ in chosen):continue
        chosen.append((i,matches))
        if len(chosen)>=24:break
    return [dict(reference=i*hops,occurrences=[j*hops for j in matches]) for i,matches in sorted(chosen)]


# The timestamp of a Chromaprint frame has uncertainty because the fingerprint
# describes a window of audio. It is used only for locating sequences, never cuts.
def plausible_pairs(families,duration,count):
    average=duration/count
    reliable=[f for f in families if len(f['occurrences'])==count and all(
        average*.65 <= b-a <= average*1.40 for a,b in zip(f['occurrences'],f['occurrences'][1:]))]
    pairs=[]
    for opening in reliable:
        if not 0<=opening['occurrences'][0]<=min(240,average*.23):
            continue
        for closing in reliable:
            if closing is opening or duration-closing['occurrences'][-1]>240:
                continue
            gaps=[b-a for a,b in zip(closing['occurrences'][:-1],opening['occurrences'][1:])]
            if not all(15<=gap<=220 for gap in gaps):
                continue
            if not all(b-a>=average*.48 for a,b in zip(opening['occurrences'],closing['occurrences'])):
                continue
            # Prefer anchors near the join while leaving room for transition analysis.
            pairs.append((sum(gaps)/len(gaps),opening,closing))
    return sorted(pairs,key=lambda pair:pair[0])


def summarize_families(families):
    return sorted([len(f['occurrences']) for f in families],reverse=True)[:5]


def extract_audio(video, output):
    import subprocess
    cached=cached_scan(video,'audio')
    if cached:return read_fingerprints(cached[0])
    identity=scan_identity(video)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-threads','2','-protocol_whitelist','file',
        '-i',str(video),'-map','0:a:0','-vn','-f','chromaprint','-fp_format','raw','-y',str(output)],
        check=True,timeout=1800)
    payload=output.read_bytes()
    save_scan(video,'audio',payload,identity)
    return read_fingerprints(payload)


def frame_samples(video, anchor):
    import subprocess
    data=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-threads','2','-protocol_whitelist','file',
        '-ss',str(max(0,anchor-2)),'-i',str(video),'-an','-vf','fps=2,scale=24:16,format=gray',
        '-frames:v','24','-f','rawvideo','pipe:1'],timeout=60)
    return [data[i:i+384] for i in range(0,len(data)-383,384)]


def corroborate_visual(video, family):
    # Match the sampled motion and imagery around a repeated audio motif.
    # Allow one second of relative shift to compensate for fingerprint timing.
    first=frame_samples(video,family['occurrences'][0])
    if len(first)<20 or max(sum(abs(a-b) for a,b in zip(first[i],first[i+4]))/384 for i in range(3,12))<12:
        return False
    for timestamp in family['occurrences'][1:]:
        frames=frame_samples(video,timestamp)
        if len(frames)<20:return False
        distance=min(sum(abs(a-b) for i in range(4,16) for a,b in zip(first[i],frames[i+shift]))/(12*384)
                     for shift in range(-2,3))
        if distance>23:return False
    return True


def transition_intervals(log, start, duration):
    import re
    black=[(float(a)+start,float(b)+start) for a,b in re.findall(r'black_start:([0-9.]+) black_end:([0-9.]+)',log)]
    quiet=[]
    for end,length in re.findall(r'silence_end: ([0-9.]+) \| silence_duration: ([0-9.]+)',log):
        quiet.append((float(end)-float(length)+start,float(end)+start))
    return [(max(a,c),min(b,d)) for a,b in black for c,d in quiet if min(b,d)-max(a,c)>=.16]


def verified_join(video, closing, opening):
    import subprocess,json
    start=max(0,closing+8)
    end=opening+2
    if end-start<.2:return None
    # The transition must be a black and silent interval that contains a
    # lossless video keyframe. Multiple candidates are ambiguous.
    result=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','info','-threads','2',
        '-protocol_whitelist','file','-ss',str(start),'-i',str(video),'-t',str(end-start),
        '-map','0:v:0','-map','0:a:0','-vf','blackdetect=d=0.16:pic_th=0.98:pix_th=0.10',
        '-af','silencedetect=n=-38dB:d=0.16','-f','null','-'],capture_output=True,text=True,timeout=240,check=True)
    intervals=transition_intervals(result.stderr,start,end-start)
    if len(intervals)!=1:return None
    lo,hi=intervals[0]
    raw=subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file','-select_streams','v:0',
        '-read_intervals',f'{max(0,lo-2):.6f}%{hi+2:.6f}','-show_packets','-show_entries','packet=pts_time,flags',
        '-of','json',str(video)],timeout=30)
    keys=[float(p['pts_time']) for p in json.loads(raw)['packets'] if 'K' in p.get('flags','') and lo<=float(p.get('pts_time','-1'))<=hi]
    if len(keys)!=1:return None
    return keys[0]


def detect(video,duration,count,report,families_out=None):
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory(prefix='pcga-sequences-') as temp:
        values=extract_audio(video,Path(temp)/'audio.raw')
    if abs(len(values)*HOP-duration)>15:
        raise ValueError('Audio fingerprint does not cover the full recording.')
    families=describe(values,duration,count)
    if families_out is not None:families_out.extend(families)
    report['sequence_detection']={'audio_coverage':summarize_families(families),'expected':count,'verified_joins':0}
    print('Episode sequence audio coverage:',report['sequence_detection']['audio_coverage'],flush=True)
    pairs=plausible_pairs(families,duration,count)
    if not pairs:
        try:
            with tempfile.TemporaryDirectory(prefix='pcga-sequences-') as temp:
                raw,hop=extract_visual(video,Path(temp))
            visual=visual_windows(raw,duration,count,hop)
        except ValueError as exc:
            report['sequence_detection']['visual_error']=str(exc)
            visual=[]
        report['sequence_detection']['visual_coverage']=summarize_families(visual)
        if families_out is not None:families_out.extend(visual)
        print('Episode sequence visual coverage:',report['sequence_detection']['visual_coverage'],flush=True)
        pairs=plausible_pairs(visual,duration,count)
    if not pairs:
        coverage=max(report['sequence_detection']['audio_coverage']+report['sequence_detection'].get('visual_coverage',[])+[0])
        raise ValueError(f'No opening and closing sequence pair verified for all {count} episodes. Best recurring motif: {coverage}/{count}.')
    checked={}
    for _,opening,closing in pairs[:8]:
        for family in (opening,closing):
            key=family['reference']
            if key not in checked:checked[key]=corroborate_visual(video,family)
        if not all(checked[f['reference']] for f in (opening,closing)):continue
        cuts=[]
        for a,b in zip(closing['occurrences'][:-1],opening['occurrences'][1:]):
            cut=verified_join(video,a,b)
            if cut is None:break
            cuts.append(cut)
        report['sequence_detection']['verified_joins']=max(report['sequence_detection']['verified_joins'],len(cuts))
        if len(cuts)==count-1:
            starts=[0.0]+cuts
            if all(duration/count*.65<=b-a<=duration/count*1.4 for a,b in zip(starts,starts[1:]+[duration])):
                report['sequence_detection']['method']='Repeated audiovisual openings and closings, black/silent keyframes'
                return starts
    raise ValueError('Recurring sequences found, but exact episode joins could not all be verified.')

def extract_visual(video, directory):
    import re
    import subprocess
    cached=cached_scan(video,'visual')
    if cached:return cached[0],float(cached[1]['hop'])
    identity=scan_identity(video)
    output=directory/'frames.gray'
    log=directory/'timestamps.log'
    with log.open('wb') as stream:
        subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','info','-threads','2',
            '-protocol_whitelist','file','-skip_frame','nokey','-i',str(video),'-an',
            '-vf','scale=24:16,format=gray,showinfo','-fps_mode','passthrough',
            '-f','rawvideo','-y',str(output)],stdout=subprocess.DEVNULL,stderr=stream,check=True,timeout=1800)
    times=[float(t) for t in re.findall(r'\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([0-9.]+)',log.read_text(errors='replace'))]
    raw=output.read_bytes()
    if len(times)!=len(raw)//384 or len(times)<3:
        raise ValueError('Video fingerprint timestamps could not be validated.')
    hop=median(b-a for a,b in zip(times,times[1:]))
    if not .25<=hop<=6 or abs(times[0])>.25 or any(abs(t-i*hop)>.5 for i,t in enumerate(times)):
        raise ValueError('Sparse video frames do not have a consistent time base.')
    save_scan(video,'visual',raw,identity,hop=hop)
    return raw,hop
