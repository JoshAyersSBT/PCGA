# Album downloads are mediated through the configured Jellyfin account. No host
# filesystem paths, API tokens, or temporary ZIP files are exposed to clients.
import zipfile

_PCGA_ALBUM_DOWNLOAD_SLOTS = threading.BoundedSemaphore(2)
_PCGA_AUDIO_FORMATS = {
    '.flac', '.mp3', '.m4a', '.mp4', '.aac', '.ogg', '.oga', '.opus',
    '.wav', '.wave', '.aif', '.aiff', '.wma', '.ape', '.wv', '.alac',
    '.mka', '.dsf', '.dff', '.mpc', '.tta', '.ac3', '.caf', '.mid', '.midi'
}


def _pcga_album_safe_name(value, fallback='Album', max_length=110):
    text = unicodedata.normalize('NFKC', str(value or ''))
    text = ''.join(ch for ch in text if ch.isprintable() and
                   unicodedata.category(ch) not in ('Cf', 'Cc', 'Cs'))
    text = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip(' .')
    if not text or text in ('.', '..'):
        text = fallback
    return text[:max_length].rstrip(' .') or fallback


def _pcga_album_json(path):
    status, _, body = jellyfin_request(path, timeout=12.0)
    if status == HTTPStatus.NOT_FOUND:
        raise FileNotFoundError('Album not found or unavailable to the configured Jellyfin user')
    if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        raise PermissionError('Jellyfin denied access to this album')
    if status < 200 or status >= 300:
        raise RuntimeError(f'Jellyfin returned HTTP {status} while reading the album')
    try:
        return json.loads(body.decode('utf-8'))
    except (UnicodeError, ValueError) as exc:
        raise RuntimeError('Jellyfin returned malformed album metadata') from exc


def pcga_album_download_manifest(album_id):
    # Strictly an album lookup, never a filesystem path or caller-supplied URL.
    album_id = _pcga_playlist_id(album_id)
    user_id, _ = jellyfin_playback_user()
    user_id = _pcga_playlist_id(user_id)
    album = _pcga_album_json(f'/Users/{user_id}/Items/{album_id}')
    if not isinstance(album, dict) or album.get('Type') != 'MusicAlbum':
        raise ValueError('Only music albums can be downloaded')

    rows = []
    offset = 0
    while True:
        params = urlencode({
            'ParentId': album_id, 'IncludeItemTypes': 'Audio', 'Recursive': 'true',
            'StartIndex': str(offset), 'Limit': '100',
            'Fields': 'Path,MediaSources,AlbumId,Artists,IndexNumber,ParentIndexNumber',
            'SortBy': 'ParentIndexNumber,IndexNumber,SortName', 'SortOrder': 'Ascending',
        })
        page = _pcga_album_json(f'/Users/{user_id}/Items?{params}')
        items = page.get('Items') if isinstance(page, dict) else None
        if not isinstance(items, list):
            raise RuntimeError('Jellyfin did not return a track listing')
        for item in items:
            if not isinstance(item, dict) or item.get('Type') != 'Audio':
                raise RuntimeError('Unexpected non-audio track in the album')
            _pcga_playlist_id(item.get('Id'))
            # ParentId scopes the Jellyfin query; check AlbumId too if populated.
            if item.get('AlbumId') and str(item['AlbumId']).lower() != album_id.lower():
                raise RuntimeError('Jellyfin returned a track from another album')
            rows.append(item)
            if len(rows) > 500:
                raise ValueError('Album exceeds the 500-track download limit')
        offset += len(items)
        count = page.get('TotalRecordCount')
        if not items or (isinstance(count, int) and offset >= count) or len(items) < 100:
            break
    if not rows:
        raise FileNotFoundError('Album has no downloadable audio tracks')

    album_name = _pcga_album_safe_name(album.get('Name'), 'Album')
    artist_name = _pcga_album_safe_name(album.get('AlbumArtist') or 'Unknown Artist', 'Artist')
    folder = _pcga_album_safe_name(f'{artist_name} - {album_name}', 'Album', 150)
    used_names = set()
    result = []
    for i, item in enumerate(rows, 1):
        sources = item.get('MediaSources') or []
        source = sources[0] if sources and isinstance(sources[0], dict) else {}
        full_name = str(source.get('Path') or item.get('Path') or '').replace('\\', '/')
        ext = os.path.splitext(full_name.rsplit('/', 1)[-1])[1].lower()
        if ext not in _PCGA_AUDIO_FORMATS:
            container = str(source.get('Container') or '').lower().strip(' .')
            ext = '.' + container if '.' + container in _PCGA_AUDIO_FORMATS else '.audio'
        try:
            disc = max(1, min(99, int(item.get('ParentIndexNumber') or 1)))
        except (ValueError, TypeError):
            disc = 1
        try:
            number = max(1, min(9999, int(item.get('IndexNumber') or i)))
        except (ValueError, TypeError):
            number = i
        title = _pcga_album_safe_name(item.get('Name'), 'Track', 110)
        disc_dir = f'Disc {disc:02d}/' if len({str(x.get('ParentIndexNumber') or 1) for x in rows}) > 1 else ''
        stem = f'{folder}/{disc_dir}{number:02d} - {title}'
        arcname = stem + ext
        duplicate = 2
        while arcname.casefold() in used_names:
            arcname = f'{stem} ({duplicate}){ext}'
            duplicate += 1
        used_names.add(arcname.casefold())
        result.append({'id': _pcga_playlist_id(item['Id']), 'filename': arcname})
    return {'album': album_name, 'artist': artist_name, 'folder': folder,
            'filename': _pcga_album_safe_name(folder, 'Album', 130) + '.zip',
            'tracks': result}


def _pcga_album_open_track(track_id):
    track_id = _pcga_playlist_id(track_id)
    headers = jellyfin_headers()
    if not headers:
        raise RuntimeError('Jellyfin authentication is not configured')
    headers['Accept'] = '*/*'
    conn = http.client.HTTPConnection(TOOL_HOST, JELLYFIN_PORT, timeout=90)
    try:
        conn.request('GET', f'/Items/{track_id}/Download', headers=headers)
        response = conn.getresponse()
        if response.status != HTTPStatus.OK:
            raise RuntimeError(f'Jellyfin could not download track (HTTP {response.status})')
        return conn, response
    except BaseException:
        conn.close()
        raise


def _pcga_album_cover(album_id):
    # Small optional cover; failure does not block an otherwise complete album.
    album_id = _pcga_playlist_id(album_id)
    headers = jellyfin_headers()
    if not headers:
        return None
    conn = http.client.HTTPConnection(TOOL_HOST, JELLYFIN_PORT, timeout=8)
    try:
        conn.request('GET', f'/Items/{album_id}/Images/Primary?maxWidth=900&quality=85', headers=headers)
        resp = conn.getresponse()
        if resp.status != HTTPStatus.OK:
            return None
        media_type = resp.getheader('Content-Type', '').split(';', 1)[0].lower()
        ext = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}.get(media_type)
        if not ext:
            return None
        raw = resp.read(3 * 1024 * 1024 + 1)
        if not raw or len(raw) > 3 * 1024 * 1024:
            return None
        return f'cover.{ext}', raw
    except (OSError, http.client.HTTPException):
        return None
    finally:
        conn.close()
