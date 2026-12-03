
def _pcga_playlist_id(value):
    value = str(value or '').strip()
    if not re.fullmatch(r'[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', value):
        raise ValueError('Invalid Jellyfin item ID')
    return value


def _pcga_playlist_http(path, method='GET', payload=None, mime=None):
    headers = jellyfin_headers()
    if not headers:
        raise RuntimeError('Jellyfin authentication is not configured')
    headers['Accept'] = 'application/json'
    if mime:
        headers['Content-Type'] = mime
    elif payload is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(
        f'http://{TOOL_HOST}:{JELLYFIN_PORT}{path}',
        data=payload, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15.0) as reply:
            status, raw = reply.status, reply.read(2_000_000)
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read(1024)
    if not 200 <= status < 300:
        hint = raw.decode('utf-8', 'replace').strip()[:200]
        raise RuntimeError(f'Jellyfin HTTP {status}: {hint or "request failed"}')
    if not raw:
        return {}
    return json.loads(raw.decode('utf-8'))


def _pcga_playlist_verified(pid, user_id):
    item = _pcga_playlist_http(f'/Users/{user_id}/Items/{pid}')
    if item.get('Type') != 'Playlist':
        raise ValueError('Item is not a playlist')
    if item.get('MediaType') not in (None, '', 'Audio'):
        raise ValueError('Not an audio playlist')
    return item


def _pcga_playlist_info(item):
    iid = _pcga_playlist_id(item.get('Id'))
    image_tags = item.get('ImageTags') or {}
    has_art = bool(image_tags.get('Primary'))
    return {'id': iid, 'name': str(item.get('Name') or 'Unnamed playlist'),
            'track_count': int(item.get('ChildCount') or 0),
            'has_art': has_art,
            'art_url': f'/api/jellyfin/art/{iid}' if has_art else None}


def _pcga_playlist_tracks(pid, uid):
    query = urlencode({'UserId':uid,'Limit':'500','Fields':'Album,Artists,AlbumArtist,AlbumId,PrimaryImageItemId,RunTimeTicks'})
    data = _pcga_playlist_http(f'/Playlists/{pid}/Items?{query}')
    tracks = []
    for item in data.get('Items', []):
        iid = str(item.get('Id') or '')
        entry = str(item.get('PlaylistItemId') or '')
        if not valid_jellyfin_id(iid) or str(item.get('Type')) != 'Audio':
            continue
        artists = item.get('Artists') or []
        artist = ', '.join(str(a) for a in artists) if isinstance(artists, list) else str(artists)
        image_id = str(item.get('AlbumId') or item.get('PrimaryImageItemId') or iid)
        tracks.append({'id':iid,'entry_id':entry,'name':str(item.get('Name') or 'Unknown track'),
                       'album':str(item.get('Album') or ''), 'artist':artist or str(item.get('AlbumArtist') or ''),
                       'runtime_seconds':round(int(item.get('RunTimeTicks') or 0)/10000000,1),
                       'art_url':f'/api/jellyfin/art/{image_id}' if valid_jellyfin_id(image_id) else None})
    return tracks


def pcga_playlist_action(method, path, payload=None):
    """Only operate on the configured PCGA Jellyfin user and audio playlists."""
    payload = payload or {}
    user_id, _ = jellyfin_playback_user()
    user_id = _pcga_playlist_id(user_id)
    parts = path.removeprefix('/api/jellyfin/music/playlists').strip('/').split('/')
    if parts == ['']:
        if method == 'GET':
            query = urlencode({'IncludeItemTypes':'Playlist','Recursive':'true','Limit':'200',
                               'Fields':'ChildCount,ImageTags','SortBy':'SortName'})
            data = _pcga_playlist_http(f'/Users/{user_id}/Items?{query}')
            items = [_pcga_playlist_info(x) for x in data.get('Items', [])
                     if x.get('Type') == 'Playlist' and x.get('MediaType') in (None,'','Audio')]
            return {'ok':True,'items':items}
        if method == 'POST':
            name = str(payload.get('name') or '').strip()
            if not 1 <= len(name) <= 100:
                raise ValueError('Playlist name must be 1–100 characters')
            body = json.dumps({'Name':name,'Ids':[],'UserId':user_id,'MediaType':'Audio','IsPublic':False}).encode()
            result = _pcga_playlist_http('/Playlists', 'POST', body)
            return {'ok':True,'id':_pcga_playlist_id(result.get('Id'))}
    if not parts or len(parts) > 2:
        raise ValueError('Unsupported playlist operation')
    pid = _pcga_playlist_id(parts[0])
    item = _pcga_playlist_verified(pid, user_id)
    if len(parts) == 1:
        if method == 'GET':
            info = _pcga_playlist_info(item)
            return {'ok':True,'playlist':info,'items':_pcga_playlist_tracks(pid,user_id)}
        if method == 'DELETE':
            _pcga_playlist_http(f'/Items/{pid}','DELETE')
            return {'ok':True}
    if len(parts) == 2 and parts[1] == 'items':
        if method == 'POST':
            tid = _pcga_playlist_id(payload.get('track_id'))
            track = _pcga_playlist_http(f'/Users/{user_id}/Items/{tid}')
            if track.get('Type') != 'Audio':
                raise ValueError('Only music tracks can be added')
            qs = urlencode({'ids':tid,'userId':user_id})
            _pcga_playlist_http(f'/Playlists/{pid}/Items?{qs}', 'POST')
            return {'ok':True}
        if method == 'DELETE':
            eid = _pcga_playlist_id(payload.get('entry_id'))
            qs = urlencode({'entryIds':eid})
            _pcga_playlist_http(f'/Playlists/{pid}/Items?{qs}', 'DELETE')
            return {'ok':True}
    if len(parts) == 2 and parts[1] == 'art' and method == 'POST':
        mime = str(payload.get('mime') or '')
        if mime not in ('image/jpeg','image/png','image/webp'):
            raise ValueError('Artwork must be JPEG, PNG or WebP')
        encoded = str(payload.get('data') or '')
        if not encoded or len(encoded) > 5_600_000:
            raise ValueError('Artwork is missing or exceeds 4 MiB')
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, base64.binascii.Error):
            raise ValueError('Invalid base64 artwork')
        if len(raw) > 4*1024*1024 or not (raw.startswith(b'\xff\xd8') if mime == 'image/jpeg'
           else raw.startswith(b'\x89PNG\r\n\x1a\n') if mime == 'image/png'
           else raw.startswith(b'RIFF') and raw[8:12] == b'WEBP'):
            raise ValueError('Artwork content or size is invalid')
        _pcga_playlist_http(f'/Items/{pid}/Images/Primary','POST',encoded.encode('ascii'),mime)
        return {'ok':True,'art_url':f'/api/jellyfin/art/{pid}'}
    raise ValueError('Unsupported playlist operation')
