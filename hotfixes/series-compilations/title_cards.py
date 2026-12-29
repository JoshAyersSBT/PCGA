"""Identify episode title cards from OCR and verify the season order."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unicodedata

import sequence_boundaries as sequences

WIDTH, HEIGHT = 640,480
CARD_CACHE_VERSION = 1


def normal(value):
    return ''.join(c for c in unicodedata.normalize('NFKC',str(value)).casefold() if c.isalnum())


def episode_aliases(entries,series_id):
    aliases={int(e['Episode']):[e['Title']] for e in entries}
    metadata=Path(__file__).with_name('episode_title_aliases.json')
    if metadata.is_file():
        catalog=json.loads(metadata.read_text(encoding='utf8')).get(series_id,{})
        for number, names in catalog.get('titles',{}).items():
            if int(number) in aliases: aliases[int(number)].extend(names)
    return {number:{normal(name) for name in names if normal(name)} for number,names in aliases.items()}


def recognized_titles(text,aliases):
    # Compare complete OCR lines; dialogue, credits and title substrings do not count.
    lines=[normal(line) for line in text.splitlines() if normal(line)]
    matches=set()
    possible=set(lines)
    possible.update(a+b for a,b in zip(lines,lines[1:]))
    for number,names in aliases.items():
        if any(name in possible for name in names):
            matches.add(number)
        if any(re.fullmatch(r'(?:episode|ep|第)0*'+str(number)+r'(?:話)?'+re.escape(name),line) for line in possible for name in names):
            matches.add(number)
    return matches


def candidate_indices(raw):
    frames=[raw[i:i+384] for i in range(0,len(raw)-383,384)]
    selected=[]
    for i,frame in enumerate(frames):
        if max(frame)-min(frame)<35:
            continue
        bins=[0]*16
        for pixel in frame:bins[pixel//16]+=1
        flat=max(bins)/384
        distance=min((sum(abs(a-b) for a,b in zip(frame,frames[j]))/384 for j in (i-1,i+1) if 0<=j<len(frames)),default=100)
        # Keep still scenes and high contrast text over uniform backgrounds.
        if distance<=12 or flat>=.43:
            selected.append(i)
    return selected


def ocr_frame(frame,languages):
    pgm=f'P5\n{WIDTH} {HEIGHT}\n255\n'.encode()+frame
    env=os.environ.copy()
    env['OMP_THREAD_LIMIT']='1'
    result=subprocess.run(['tesseract','stdin','stdout','-l',languages,'--psm','11','tsv'],input=pgm,
        capture_output=True,timeout=25,env=env,check=True)
    lines=defaultdict(list)
    for line in result.stdout.decode('utf8','replace').splitlines()[1:]:
        fields=line.split('\t')
        if len(fields)!=12 or not fields[11].strip():continue
        try:confidence=float(fields[10])
        except ValueError:continue
        if confidence>=45:lines[tuple(fields[1:5])].append(fields[11])
    return '\n'.join(' '.join(words) for words in lines.values())


def confirm_single(video,hit,aliases,languages):
    # A card can be shorter than the source keyframe interval. Read another
    # independently decoded frame to establish persistence.
    for delta in (.75,-.75):
        timestamp=hit['time']+delta
        if timestamp<0:continue
        raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-threads','2',
            '-protocol_whitelist','file','-ss',str(timestamp),'-i',str(video),
            '-frames:v','1','-vf',f'scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,format=gray',
            '-f','rawvideo','pipe:1'],timeout=30)
        if len(raw)!=WIDTH*HEIGHT:continue
        text=ocr_frame(raw,languages)
        if recognized_titles(text,aliases)=={hit['episode']}:
            return dict(episode=hit['episode'],time=round(timestamp,3),text=text[:160])
    return None


def scan(video,duration,entries,series_id,report):
    if not shutil.which('tesseract'):
        raise ValueError('Tesseract OCR is unavailable.')
    available=subprocess.check_output(['tesseract','--list-langs'],text=True)
    available=set(available.splitlines()[1:])
    languages='jpn+eng' if 'jpn' in available and 'eng' in available else 'eng'
    aliases=episode_aliases(entries,series_id)
    signature=hashlib.sha256(json.dumps([CARD_CACHE_VERSION,languages,{n:sorted(a) for n,a in aliases.items()}],sort_keys=True).encode()).hexdigest()
    cached=sequences.cached_scan(video,'titles-'+signature)
    if cached:
        data=json.loads(cached[0])
        report.update(data)
        return data['cards']
    identity=sequences.scan_identity(video)
    with tempfile.TemporaryDirectory(prefix='pcga-ocr-') as tmp:
        raw,hop=sequences.extract_visual(video,Path(tmp))
        indices=candidate_indices(raw)
        total=len(raw)//384
        report.update(sampled_keyframes=total,candidates=len(indices),languages=languages)
        print('OCR candidate frames:',len(indices),'of',total,flush=True)
        if not indices:
            return []
        # The visual scan verified a regular keyframe clock; FFmpeg's n
        # indexes that same decoded keyframe stream. Compress contiguous ranges.
        ranges=[]
        for index in indices:
            if ranges and index==ranges[-1][1]+1:ranges[-1][1]=index
            else:ranges.append([index,index])
        selection='+'.join(f'between(n,{a},{b})' for a,b in ranges)
        filters=Path(tmp)/'frames.filter'
        filters.write_text(f"select='{selection}',scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,format=gray")
        log=Path(tmp)/'decode.log'
        hits=[]
        with log.open('wb') as errors:
            proc=subprocess.Popen(['ffmpeg','-nostdin','-v','error','-threads','2','-protocol_whitelist','file','-skip_frame','nokey',
                '-i',str(video),'-an','-filter_script:v',str(filters),'-fps_mode','passthrough','-f','rawvideo','pipe:1'],
                stdout=subprocess.PIPE,stderr=errors)
            try:
                assert proc.stdout is not None
                with ThreadPoolExecutor(max_workers=3) as pool:
                    pending=[]
                    def collect():
                        index,future=pending.pop(0)
                        text=future.result()
                        matches=recognized_titles(text,aliases)
                        if len(matches)==1:
                            hit=dict(episode=next(iter(matches)),time=round(index*hop,3),text=text[:160])
                            hits.append(hit)
                            print('OCR title candidate:',hit,flush=True)
                    for j,index in enumerate(indices):
                        frame=proc.stdout.read(WIDTH*HEIGHT)
                        if len(frame)!=WIDTH*HEIGHT:
                            raise ValueError('Title-card scan ended before all selected frames were decoded.')
                        pending.append((index,pool.submit(ocr_frame,frame,languages)))
                        if len(pending)>=9:collect()
                        if j and j%250==0:print('OCR scanned',j,'/',len(indices),flush=True)
                    while pending:collect()
                if proc.stdout.read(1):
                    raise ValueError('Title-card frame count changed during decoding.')
                if proc.wait(timeout=60):
                    raise ValueError('Title-card frame decoder failed.')
            finally:
                if proc.poll() is None:proc.kill();proc.wait()
        for hit in hits[:]:
            if not any(other is not hit and other['episode']==hit['episode'] and abs(other['time']-hit['time'])<=7 for other in hits):
                confirmed=confirm_single(video,hit,aliases,languages)
                if confirmed:hits.append(confirmed)
        report['cards']=hits
        sequences.save_scan(video,'titles-'+signature,json.dumps(report).encode(),identity)
        return hits


def card_groups(hits,count):
    groups=defaultdict(list)
    for hit in sorted(hits,key=lambda e:e['time']):
        episode=hit['episode']
        if not 1<=episode<=count:continue
        if groups[episode] and hit['time']-groups[episode][-1][-1]['time']<=7:
            groups[episode][-1].append(hit)
        else:
            groups[episode].append([hit])
    return {number:[g for g in entries if len(g)>=2] for number,entries in groups.items()}


def ordered_cards(hits,duration,count):
    # Multiple observations per card and a unique chronological season path.
    groups=card_groups(hits,count)
    mean=duration/count
    paths=[[]]
    for episode in range(1,count+1):
        next_paths=[]
        for path in paths:
            for group in groups.get(episode,[]):
                stamp=group[0]['time']
                if not path and stamp>min(300,mean*.25):continue
                if path and not mean*.65<=stamp-path[-1][0]['time']<=mean*1.4:continue
                next_paths.append(path+[group])
        if len(next_paths)>50:return None
        paths=next_paths
        if not paths:return None
    paths=[p for p in paths if mean*.55<=duration-p[-1][0]['time']<=mean*1.45]
    return paths[0] if len(paths)==1 else None


def combine(video,duration,entries,series_id,report,families):
    count=len(entries)
    details={}
    report['title_detection']=details
    hits=scan(video,duration,entries,series_id,details)
    groups=card_groups(hits,count)
    confirmed=sorted(number for number, observed in groups.items() if observed)
    details['confirmed_episodes']=confirmed
    details['verified_joins']=0
    path=ordered_cards(hits,duration,count)
    if path is None:
        raise ValueError(f'Title-card OCR confirmed {len(confirmed)}/{count} episodes. A complete ordered set of title cards and sequence boundaries was not verified.')
    cards=[g[0]['time'] for g in path]
    # The titles identify the episode, but may appear after a prologue.
    # Find recurring opening and closing motifs near the cards and use
    # the prior detector to verify exact lossless transitions.
    average=duration/count
    def attach(family,opening):
        matches={}
        for i,card in enumerate(cards):
            eligible=[(abs(card-t),t) for t in family['occurrences'] if
                      (-20<=card-t<=240 if opening else 15<=card-t<=240)]
            if eligible:matches[i]=min(eligible)[1]
        if len(matches)<3 or len(set(matches.values()))!=len(matches):return {}
        offsets=[cards[i]-t for i,t in matches.items()]
        return matches if max(offsets)-min(offsets)<=80 else {}

    # Partial motif families can corroborate joins even when the opening or
    # closing was trimmed from some episodes.
    opening_options=[(f,attach(f,True)) for f in families]
    closing_options=[(f,attach(f,False)) for f in families]
    partial=[]
    for opening,opens in opening_options:
        for closing,closes in closing_options:
            if opening is closing:continue
            joins={i:(closes[i],opens[i]) for i in opens.keys() & closes.keys()
                   if i>0 and 15<=opens[i]-closes[i]<=220}
            if len(joins)>=3:partial.append((len(joins),opening,closing,joins))
    for _,opening,closing,joins in sorted(partial,key=lambda row:-row[0])[:4]:
        if not sequences.corroborate_visual(video,opening) or not sequences.corroborate_visual(video,closing):continue
        verified={}
        for i,(a,b) in joins.items():
            cut=sequences.verified_join(video,a,b)
            if cut is not None and 0<=cards[i]-cut<=240:verified[i]=cut
        details['verified_joins']=max(details['verified_joins'],len(verified))
        offsets=[cards[i]-cut for i,cut in verified.items()]
        if len(verified)>=3 and max(offsets)<=12:
            for i in range(1,count):
                if i in verified:continue
                cut=sequences.verified_join(video,cards[i]-20,cards[i]+.5)
                if cut is not None and 0<=cards[i]-cut<=12:verified[i]=cut
        if len(verified)==count-1:
            starts=[0.0]+[verified[i] for i in range(1,count)]
            if all(average*.65<=b-a<=average*1.4 for a,b in zip(starts,starts[1:]+[duration])):
                details['verified_joins']=count-1
                details['method']='Ordered title cards and corroborated partial opening/closing sequences'
                return starts
    for opening in families:
        if len(opening['occurrences'])!=count:continue
        offsets=[card-anchor for card,anchor in zip(cards,opening['occurrences'])]
        if not all(-20<=offset<=240 for offset in offsets):continue
        if max(offsets)-min(offsets)>80:continue
        for closing in families:
            if closing is opening or len(closing['occurrences'])!=count:continue
            if not all(15<=b-a<=220 for a,b in zip(closing['occurrences'][:-1],opening['occurrences'][1:])):continue
            if not all(b-a>=average*.48 for a,b in zip(opening['occurrences'],closing['occurrences'])):continue
            if not sequences.corroborate_visual(video,opening) or not sequences.corroborate_visual(video,closing):continue
            cuts=[]
            for a,b in zip(closing['occurrences'][:-1],opening['occurrences'][1:]):
                cut=sequences.verified_join(video,a,b)
                if cut is None:break
                cuts.append(cut)
            details['verified_joins']=max(details['verified_joins'],len(cuts))
            if len(cuts)==count-1:
                starts=[0.0]+cuts
                if all(start<=card<=end for start,card,end in zip(starts,cards,starts[1:]+[duration])):
                    details['method']='Ordered title cards and paired opening/closing transitions'
                    return starts
    # A compilation may retain title cards but remove the recurring credits.
    # Use a visible title at an actual black/silent transition as an alternate
    # boundary when the transition immediately precedes the card. Require
    # the first card to be near the start and all 24 joins to be unique.
    if cards[0]<=20:
        starts=[0.0]
        for card in cards[1:]:
            cut=sequences.verified_join(video,card-20,card+.5)
            if cut is None or not 0<=card-cut<=12:break
            starts.append(cut)
        details['verified_joins']=max(details['verified_joins'],len(starts)-1)
        if len(starts)==count and all(average*.65<=b-a<=average*1.4 for a,b in zip(starts,starts[1:]+[duration])):
            details['method']='Ordered title cards at verified black/silent transitions'
            return starts
    raise ValueError(f'Title cards verified for {count} episodes, but exact opening/closing transitions were verified for only {details["verified_joins"]}/{count-1} joins.')
