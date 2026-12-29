"""Embedded by install.py in the Archive.org import worker."""

VIDEO_FORMATS = {'.mp4', '.m4v', '.mov', '.mkv', '.webm', '.avi', '.mpg', '.mpeg', '.ts', '.m2ts'}


def video_entries(entries, link):
    """Prefer each original over its transcodes. Direct links select the exact file."""
    originals, fallback = {}, {}
    for entry in entries:
        name = str(entry.get('name') or '')
        suffix = Path(name).suffix.lower()
        if suffix not in VIDEO_FORMATS or name.startswith('__ia_'):
            continue
        if link['filename'] and name != link['filename']:
            continue
        if link['formats'] and not any(v in str(entry.get('format') or '').lower() or v == suffix[1:] for v in link['formats']):
            continue
        if entry.get('private') in (True, 'true', '1') or not str(entry.get('size','')).isdigit() or int(entry['size']) <= 0:
            continue
        if entry.get('source') != 'derivative' or link['filename']:
            originals[name] = entry
        else:
            key = str(entry.get('original') or Path(name).with_suffix(''))
            if key not in fallback or (suffix == '.mp4' and not fallback[key]['name'].lower().endswith('.mp4')):
                fallback[key] = entry
    return list(originals.values()) + [row for key,row in fallback.items() if key not in originals]


def check_video(path):
    import math
    result = subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file',
        '-format_whitelist','matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,avi,mpeg,mpegts',
        '-show_entries','stream=codec_type,codec_name,width,height:stream_disposition=attached_pic:format=duration',
        '-of','json',str(path)], capture_output=True, text=True, timeout=45)
    if result.returncode:
        raise ValueError('Could not validate this video. The download is retained for retry.')
    info = json.loads(result.stdout)
    seconds = float(info.get('format',{}).get('duration') or 0)
    if not math.isfinite(seconds) or seconds <= 0 or not any(
            s.get('codec_type') == 'video' and s.get('codec_name') not in (None,'unknown')
            and s.get('width',0)>0 and s.get('height',0)>0 and not s.get('disposition',{}).get('attached_pic')
            for s in info.get('streams',[])):
        raise ValueError('No playable video stream with a duration was found.')
    return seconds


def queue_video(identifier, row, path, digest):
    """Publish a complete directory atomically on the shared archive filesystem."""
    name = Path(row['name']).name
    if Path(name).suffix.lower() not in VIDEO_FORMATS or name.startswith('.') or len(name.encode()) > 240:
        raise ValueError('Unsupported video filename')
    job = load(identifier)
    key = hashlib.sha256(('video:' + digest).encode()).hexdigest()
    receipt = STATE/'receipts'/(key+'.json')
    record = read(receipt)
    if not record:
        update(identifier, phase='validating', detail='Validating video stream: '+name)
        seconds = check_video(path)
        check_cancel(identifier)
        base = guarded(root()/'media/metadata-pending', root())
        base.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime('%Y%m%d-%H%M%S',time.gmtime(job['created_at']))
        label = Path(name).stem.encode()[:175].decode('utf8','ignore')
        folder = guarded(base/(stamp+'-'+str(int(key[:16],16))+'-'+label),base)
        work = guarded(stage(identifier)/('video-'+row['id']),stage(identifier))
        record = dict(category='video',source_url=job['url'],archive_item=row['item'],archive_file=row['name'],
                      download_sha256=digest,duration_seconds=seconds,destination=str(folder/name),
                      verified_at=time.time(),installation='not_applicable',runtime_test='stream_verified')
        if folder.exists():
            if not (folder/name).samefile(path):
                raise ValueError('A different file already occupies the classifier destination')
        else:
            work.mkdir(exist_ok=True)
            target = guarded(work/name,work)
            if not target.exists():
                os.link(path,target)
            if not target.samefile(path):
                raise ValueError('Staging conflict. Original download retained.')
            os.chmod(target,0o644)
            atomic(work/'.pcga-archive-import.json',record)
            (work/'.pcga-source-hint').write_text('archive-video\n',encoding='utf8')
            os.chmod(work,0o755)
            sync_dir(work)
            work.rename(folder)
            sync_dir(base)
        atomic(receipt,record)
    elif record.get('download_sha256') != digest:
        raise ValueError('Archive import receipt mismatch')
    with edit(identifier) as data:
        if not any(u['source_id']==row['id'] for u in data['units']):
            data['units'].append(dict(id=row['id'],source_id=row['id'],name=name,category='video',
                state='imported',file_count=1,bytes=row['bytes'],digest=digest,receipt=record,
                validation='Verified and sent to the media classifier.' if record['archive_file']==row['name'] else 'Previously submitted video. No duplicate queued.'))
        data['classified']=True
        next(r for r in data['sources'] if r['id']==row['id']).update(state='cleaned',classified=True,temporary_files_removed=True)
    path.unlink(missing_ok=True)
