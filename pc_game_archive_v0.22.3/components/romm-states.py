# PCGA RomM saved-state resume 0.22.3. Read-only: never upload, update or delete states.
ROMM_STATE_LIMIT = 128 * 1024 * 1024


class RommStateError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def normalize_romm_state(item, rom):
    if not isinstance(item, dict):
        return None
    try:
        sid, rid = int(item['id']), int(item['rom_id'])
        size = int(item.get('file_size_bytes') or 0)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if sid <= 0 or rid != int(rom['id']):
        return None
    emulator = str(item.get('emulator') or '').strip()
    core = emulator if emulator in (rom.get('cores') or []) else None
    reason = ''
    if item.get('missing_from_fs'):
        reason = 'The state file is missing from RomM storage.'
    elif not 0 < size <= ROMM_STATE_LIMIT:
        reason = 'The state is empty or exceeds the 128 MiB browser resume limit.'
    elif rom.get('engine') == 'playjs':
        reason = 'Play! cannot open RomM emulator states. Use its memory-card backup controls for PS2 progress.'
    elif not rom.get('playable') or rom.get('engine') != 'emulatorjs':
        reason = 'This game does not have a browser player that supports RomM states.'
    elif not emulator:
        reason = 'No emulator core is recorded. Assign the original core in RomM before resuming.'
    elif not core:
        reason = 'This state uses an emulator core that is not available for this game in the browser.'
    name = str(item.get('file_name') or ('State ' + str(sid)))[:240]
    return {'id': sid, 'rom_id': rid, 'name': name, 'emulator': emulator,
            'core': core, 'size_bytes': max(0, size),
            'updated_at': str(item.get('updated_at') or item.get('created_at') or '')[:64],
            'can_resume': not bool(reason), 'reason': reason,
            'resume_url': f'/games/play/{rid}?state={sid}' if not reason else None,
            'content_url': f'/api/games/rom/{rid}/states/{sid}/content?core={quote(core, safe="")}' if not reason else None}


def romm_saved_states(rom_id):
    rom = romm_rom(int(rom_id))
    raw = romm_json(f'/api/states?rom_id={int(rom_id)}')
    if not isinstance(raw, list):
        raise RommStateError('RomM returned an unsupported saved-state response.', 502)
    items = [state for item in raw if (state := normalize_romm_state(item, rom)) is not None]
    def timestamp(state):
        try:
            date = dt.datetime.fromisoformat(state['updated_at'].replace('Z', '+00:00'))
            return (date if date.tzinfo else date.replace(tzinfo=dt.timezone.utc)).timestamp()
        except (ValueError, OverflowError, OSError):
            return 0
    items.sort(key=lambda state: (timestamp(state), state['id']), reverse=True)
    return {'available': True, 'rom_id': int(rom_id), 'items': items,
            'account_scope': 'connected-romm-account', 'read_only': True,
            'compatibility_note': 'States need the original emulator core and a compatible core version. In-game saves and Play! memory-card backups are separate.'}


def romm_saved_state(rom_id, state_id, core):
    rom = romm_rom(int(rom_id))
    state = normalize_romm_state(romm_json(f'/api/states/{int(state_id)}'), rom)
    if not state:
        raise RommStateError('That saved state is not available for this game.', 404)
    if not state['can_resume']:
        raise RommStateError(state['reason'], 409)
    if not core or core != state['core']:
        raise RommStateError('The selected emulator core does not match this saved state.', 409)
    return state


def romm_state_bytes(state):
    # Fixed upstream path, account token stays on the server, bounded reads even
    # when upstream omits or misreports Content-Length. Never follow redirects.
    class NoStateRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoStateRedirect())
    for attempt in range(2):
        headers = romm_headers(force_token=bool(attempt))
        headers.update({'Accept': 'application/octet-stream', 'Accept-Encoding': 'identity'})
        req = urllib.request.Request(f'http://{TOOL_HOST}:{ROMM_PORT}/api/states/{state["id"]}/content', headers=headers)
        try:
            with opener.open(req, timeout=30) as response:
                if response.status != 200 or response.headers.get_content_type() in {'text/html', 'application/json'}:
                    raise RommStateError('RomM did not return a saved-state file.', 502)
                declared = response.headers.get('Content-Length')
                if declared and (not declared.isdecimal() or not 0 < int(declared) <= ROMM_STATE_LIMIT):
                    raise RommStateError('The saved-state file has an invalid size.', 502)
                data = bytearray()
                while True:
                    chunk = response.read(min(256 * 1024, ROMM_STATE_LIMIT + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > ROMM_STATE_LIMIT:
                        raise RommStateError('The saved-state file exceeds the browser resume limit.', 413)
                if not data or len(data) != state['size_bytes'] or declared and len(data) != int(declared):
                    raise RommStateError('The saved-state download is incomplete or changed. Refresh the state list and retry.', 502)
                return bytes(data)
        except urllib.error.HTTPError as exc:
            status = exc.code
            exc.close()
            if status == 401 and not attempt:
                continue
            raise RommStateError('RomM could not provide this saved-state file.', 404 if status == 404 else 502) from None
    raise RommStateError('RomM saved-state authentication failed.', 502)


def serve_romm_states(handler, path):
    matched = re.fullmatch(r'/api/games/rom/([0-9]+)/states(?:/([0-9]+)/content)?', path)
    if not matched:
        return False
    try:
        rid = int(matched[1])
        if matched[2]:
            core = (parse_qs(urlparse(handler.path).query).get('core') or [''])[0]
            state = romm_saved_state(rid, int(matched[2]), core)
            handler.send_bytes(200, romm_state_bytes(state), 'application/octet-stream')
        else:
            handler.send_bytes(200, json.dumps(romm_saved_states(rid)).encode(), 'application/json; charset=utf-8')
    except Exception as exc:
        status = exc.status if isinstance(exc, RommStateError) else 502
        message = str(exc) if isinstance(exc, RommStateError) else 'RomM saved states are unavailable. Check the connected account and try again.'
        handler.send_bytes(status, json.dumps({'available': False, 'detail': message, 'items': []}).encode(), 'application/json; charset=utf-8')
    return True
