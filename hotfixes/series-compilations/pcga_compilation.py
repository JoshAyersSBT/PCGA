"""Re-evaluate single-file series independently of optical disc routing."""
import collections
from contextlib import nullcontext
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse


def probe(video):
    raw = subprocess.check_output([
        'ffprobe','-v','error','-protocol_whitelist','file','-show_entries',
        'format=duration:chapter=start_time,end_time:chapter_tags=title:stream=codec_type,codec_name',
        '-of','json',str(video)],timeout=45)
    info = json.loads(raw)
    duration = float(info['format']['duration'])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('Cannot verify video duration.')
    return duration, info.get('chapters',[]), collections.Counter(
        (s['codec_type'],s['codec_name']) for s in info['streams'] if s['codec_type']!='data')


def normal(text):
    return ''.join(c for c in str(text).casefold() if c.isalnum())


def series_lookup(c, name, year, selected):
    provider, key = c['provider_config']()
    if provider != 'omdb' or not key:
        raise ValueError('IMDb season verification needs the configured OMDb provider.')
    def query(**params):
        url = os.environ.get('PCGA_OMDB_ENDPOINT','https://www.omdbapi.com/')
        return c['get_json'](url+'?'+urllib.parse.urlencode(dict(apikey=key,**params)),8)
    if selected:
        if not re.fullmatch(r'tt\d+',str(selected)):
            raise ValueError('Choose an IMDb series to verify episode identities.')
        ident = selected
    else:
        if not re.fullmatch(r'\d{4}',str(year)):
            raise ValueError('Choose a series and release year to verify this recording.')
        hits = query(s=name,y=year)
        if not hits.get('Search'):
            hits = query(s=name)
        matches = {(r['imdbID'],r['Type']) for r in hits.get('Search',[])
                   if normal(r['Title'])==normal(name) and str(r['Year'])[:4]==year}
        if len(matches)!=1 or next(iter(matches))[1]!='series':
            raise ValueError('No unique series and year match. Select the correct series.')
        ident = next(iter(matches))[0]
    data = query(i=ident)
    if (data.get('Type')!='series' or data.get('imdbID')!=ident
            or (not selected and normal(data.get('Title'))!=normal(name))
            or (year and str(data.get('Year'))[:4]!=year)):
        raise ValueError('Series identity or release year did not match.')
    return data,query


def episode_starts(chapters, duration, season, listings):
    if not chapters:
        raise ValueError('No chapter markers. Episode start times cannot be verified from the series listing alone.')
    starts=[]
    for ch in chapters:
        label=str(ch.get('tags',{}).get('title','')).strip()
        m=re.match(r'(?i)^(?:S(\d{1,3})\s*E|Episode\s*|Ep\.?\s*)(\d{1,4})(?!\w)',label)
        if not m:
            continue
        if m[1] and int(m[1])!=season or int(m[2])!=len(starts)+1:
            raise ValueError('Episode labels conflict or skip numbers.')
        starts.append(float(ch['start_time']))
    if len(starts)<2 or len(starts)!=len(listings) or abs(starts[0])>.25:
        raise ValueError('Numbered episode chapters do not cover the complete season.')
    starts[0]=0.0
    if any(not 120 <= b-a <= 10800 for a,b in zip(starts,starts[1:]+[duration])):
        raise ValueError('Episode markers have invalid or unexpected durations.')
    return starts


def publish(c, root, src, video, duration, streams, starts, meta, listing, unchanged, classifier_lock_held=False):
    from pcga_bluray_autopublish import keyframe
    from pcga_discdb_publish import snapshot, finish, write_nfo
    if sum(n for (kind,_),n in streams.items() if kind=='video')!=1:
        raise ValueError('Multiple video tracks need manual verification.')
    report=meta.get('compilation',{})
    references=report.get('reference_detection') or {}
    smart=references.get('verified_joins')==len(starts)-1 and references.get('lossless_joins')!=len(starts)-1
    if smart:
        import smart_split
        marker=Path('/var/lib/pcga-dialogue/smart-split-verified.json')
        if not marker.is_file() or json.loads(marker.read_text()).get('sha256')!=hashlib.sha256(Path(smart_split.__file__).read_bytes()).hexdigest():
            raise ValueError('All boundaries verified. The exact-frame splitter has not passed its deployment verification.')
        source_info=smart_split.media_info(video)
        report['split_method']='Verified frame-accurate HEVC edges'
    else:
        cuts=[keyframe(video,t) for t in starts[1:]]
    if not smart and any(abs(t-k)>.06 for t,k in zip(starts[1:],cuts)):
        raise ValueError('A chapter does not align with a frame suitable for lossless splitting.')
    state=video.stat()
    archive=root/'media/episode-archive/series'/hashlib.sha256(str(src).encode()).hexdigest()
    if archive.resolve()!=archive or (archive/'Original rip').exists():
        raise ValueError('The source archive already exists or is unavailable.')
    archive.mkdir(parents=True,exist_ok=True)
    plan={k:meta[k] for k in ('title','year','provider','provider_id','season')}
    plan['sources']=[{'path':video.relative_to(src).as_posix()}]
    original=snapshot(src,plan)
    staged=archive/'.verified-compilation'
    resume=smart and staged.is_dir() and staged.resolve()==staged
    if archive.stat().st_dev!=state.st_dev or (not resume and shutil.disk_usage(archive).free < state.st_size*1.03+4*1024**3):
        raise ValueError('Insufficient local space to preserve the original while splitting.')
    with (nullcontext() if resume else tempfile.TemporaryDirectory(dir=archive)) as tmp:
        if resume:
            ready=staged
            receipt=json.loads((ready/'receipt.json').read_text())
            proof=receipt.get('verification',{})
            receipts=proof.get('smart_split',[])
            if (receipt.get('plan')!=plan or receipt.get('starts')!=starts or receipt.get('episodes')!=listing
                    or proof.get('identity')!=report.get('identity') or len(receipts)!=len(starts)):
                raise ValueError('Staged episodes no longer match the verified source and season.')
            report['smart_split']=receipts
            print('Compilation resuming verified staged episodes',len(receipts),flush=True)
        else:
            ready=Path(tmp)/'verified'
            ready.mkdir()
        if smart and not resume:
            receipts=[]
            for i,(start,end) in enumerate(zip(starts,starts[1:]+[duration]),1):
                if not unchanged():
                    raise ValueError('Selection changed during verification.')
                if shutil.disk_usage(archive).free<4*1024**3:
                    raise ValueError('Insufficient space to finish exact splitting.')
                result=smart_split.split_episode(video,start,end,Path(tmp)/f'{i:04d}.mkv',source_info)
                receipts.append(result)
                print('Compilation episode',i,'verified',json.dumps(result),flush=True)
            report['smart_split']=receipts
        elif not resume:
            subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-protocol_whitelist','file','-i',str(video),
                '-map','0:v','-map','0:a?','-map','0:s?','-map','0:t?','-map_chapters','-1','-c','copy',
                '-f','segment','-segment_times',','.join(f'{t:.6f}' for t in cuts),'-segment_time_delta','0.01',
                '-reset_timestamps','1',str(Path(tmp)/'%04d.mkv')],check=True,timeout=3600)
        parts=sorted((ready if resume else Path(tmp)).glob('*.mkv'))
        if len(parts)!=len(starts):
            raise ValueError('Unexpected episode count after splitting.')
        for i,(part,start,end,entry) in enumerate(zip(parts,starts,starts[1:]+[duration],listing),1):
            seconds,_,tracks=probe(part)
            if abs(seconds-(end-start))>0.5 or (not smart and tracks!=streams):
                raise ValueError(f'Episode {i} has a runtime or track mismatch.')
            name=c['canonical_episode_stem'](meta['title'],meta['season'],i)
            if resume:
                if part.name!=name+'.mkv' or part.is_symlink() or not (ready/(name+'.nfo')).is_file():
                    raise ValueError(f'Episode {i} has an invalid staged filename.')
            else:
                part.rename(ready/(name+'.mkv'))
                write_nfo(ready/(name+'.nfo'),'episodedetails',{'title':entry['Title'],'season':meta['season'],'episode':i,'imdbid':entry['imdbID']})
        if not resume:
            (ready/'receipt.json').write_text(json.dumps(dict(plan=plan,starts=starts,episodes=listing,verification=report)))
        if not unchanged():
            raise ValueError('Selection changed during verification.')
        lock_args={'classifier_lock_held':True} if classifier_lock_held else {}
        finish(root,src,plan,original,archive,ready,c,**lock_args)


def consider(c, root, src, dry_run=False, *, classifier_lock_held=False):
    """None delegates to normal classification, False holds for review, True published."""
    if src.is_symlink() or not src.is_dir() or src.parent not in (root/'media/metadata-pending',root/'media/quarantine/unidentified'):
        return None
    manifest=c['manifest_path'](src)
    previous=manifest.read_bytes() if manifest.is_file() else b'{}'
    try:
        meta=json.loads(previous)
    except ValueError:
        return None
    manual=meta.get('review_choice') or ('tv' if meta.get('review_tv_selection') else '')
    if c['media_manifest'](src) or c['optical_fingerprint'](src):
        return None
    if src.parent != root/'media/metadata-pending':
        return False if manual else None
    if manual=='movie':
        return False
    if not manual and c['source_hint'](src)!='archive-video':
        return None
    videos=[p for p in c['iter_files'](src) if p.suffix.lower() in c['VIDEO_EXTS']]
    if len(videos)!=1 or c['parse_episode_identity'](videos[0].name):
        return False if manual else None
    video=videos[0]
    if video.is_symlink() or video.resolve()!=video:
        return False
    stat=video.stat()
    identity=[stat.st_ino,stat.st_size,stat.st_mtime_ns]
    old=meta.get('compilation') or {}
    if old.get('identity')==identity and old.get('detector_version')==11 and time.time()-old.get('checked',0)<21600:
        return False
    def unchanged():
        return (manifest.read_bytes() if manifest.exists() else b'{}')==previous
    try:
        duration,chapters,streams=probe(video)
    except Exception:
        return False if manual else None
    if not manual and duration<14400 and not any(re.match(r'(?i)^(S\d+E|Ep(?:isode)?\.?\s*)\d+',ch.get('tags',{}).get('title','')) for ch in chapters):
        return None
    if manual and duration<3600 and len(chapters)<2 and not old:
        return False
    if dry_run:
        return False
    name,year=c['clean_name'](src.name)
    if manual:
        name,year=meta.get('series') or meta.get('title'),meta.get('year')
    else:
        meta=dict(title=name,year=year or '',classification='video',confidence=0.0)
    report=dict(identity=identity,checked=time.time(),duration=duration,chapters=len(chapters),detector_version=11)
    meta.update(action='review',compilation=report,episode_assignment='boundaries-required',
                source=str(src),subtype='series-compilation',episodes=None,episode=None,episode_title=None)
    try:
        if manual and (meta.get('provider') not in ('imdb','omdb') or not meta.get('provider_id')):
            raise ValueError('Select an IMDb series for automatic season verification.')
        info,query=series_lookup(c,name,year,meta['provider_id'] if manual else None)
        title=info['Title']
        meta.update(classification='tv',series=title,title=title,provider='imdb',provider_id=info['imdbID'],
                    confidence=1.0 if manual else .99,year=info['Year'][:4])
        seasons={int(m[1]) for ch in chapters if (m:=re.match(r'(?i)^S(\d+)E\d+',ch.get('tags',{}).get('title','')))}
        if len(seasons)>1 or (not seasons and str(info.get('totalSeasons'))!='1'):
            raise ValueError('Season cannot be confirmed from the chapter markers.')
        season=next(iter(seasons),1)
        meta['season']=season
        listing=query(i=info['imdbID'],Season=season)
        entries=listing.get('Episodes') or []
        if (str(listing.get('Season'))!=str(season) or not entries or
                normal(listing.get('Title'))!=normal(title) or len(set(e.get('imdbID') for e in entries))!=len(entries) or
                any(str(e.get('Episode'))!=str(i) or not re.fullmatch('tt[0-9]+',str(e.get('imdbID'))) for i,e in enumerate(entries,1))):
            raise ValueError('Cannot verify a complete, ordered season listing.')
        report['episodes']=len(entries)
        try:
            starts=episode_starts(chapters,duration,season,entries)
        except ValueError:
            if not any(kind=='audio' for kind,_ in streams):
                raise
            from sequence_boundaries import detect
            families=[]
            try:
                starts=detect(video,duration,len(entries),report,families_out=families)
            except ValueError:
                from title_cards import combine
                try:
                    starts=combine(video,duration,entries,info['imdbID'],report,families)
                except ValueError as title_error:
                    from dialogue_boundaries import detect as dialogue_detect
                    try:
                        starts=dialogue_detect(video,duration,entries,info['imdbID'],season,report)
                    except ValueError as dialogue_error:
                        report['title_reason']=str(title_error)
                        report['dialogue_reason']=str(dialogue_error)
                        from scene_boundaries import detect as scene_detect
                        try:
                            starts=scene_detect(video,duration,entries,info['imdbID'],season,report)
                        except ValueError as scene_error:
                            report['scene_reason']=str(scene_error)
                            from reference_boundaries import detect as reference_detect
                            starts=reference_detect(video,duration,entries,info['imdbID'],season,report)
        if c['auto_threshold']()>meta['confidence']:
            raise ValueError('Automatic publication threshold not met.')
        publish(c,root,src,video,duration,streams,starts,meta,entries,unchanged,classifier_lock_held)
        return True
    except ValueError as exc:
        report['reason']=str(exc)[:240]
    except Exception as exc:
        report['reason']='Verification deferred ('+type(exc).__name__+'). The original is retained.'
    if unchanged():
        meta['evidence']=[report['reason'],f"{duration/60:.1f} minutes · {len(chapters)} embedded chapters"]
        if report.get('episodes'):
            meta['evidence'].append(f"IMDb {meta['provider_id']} · {report['episodes']} episodes in season {meta['season']}")
        with tempfile.NamedTemporaryFile(dir=src,prefix='.pcga-compilation-',mode='w',delete=False) as f:
            json.dump(meta,f,indent=2)
        os.replace(f.name,manifest)
    return False
