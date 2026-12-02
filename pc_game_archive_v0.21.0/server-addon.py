# PCGA Play! web integration 0.21.0
PLAYJS_ROOT = Path('/app/playjs')
PLAYJS_FILES = {'Play.js': 'text/javascript', 'Play.wasm': 'application/wasm',
                'player.mjs': 'text/javascript', 'romm-disc.mjs': 'text/javascript',
                'player.html': 'text/html; charset=utf-8', 'Play-LICENSE.txt': 'text/plain'}
PLAYJS_EXTENSIONS = {'.iso', '.cso', '.chd', '.isz', '.bin', '.elf'}


def playjs_ready():
    return all((PLAYJS_ROOT / name).is_file() for name in PLAYJS_FILES)


_playjs_original_platform = normalize_romm_platform
def normalize_romm_platform(item):
    out = _playjs_original_platform(item)
    if out['slug'] == 'ps2':
        out.update(engine='playjs', playable=playjs_ready(), experimental=True)
    return out


_playjs_original_rom = normalize_romm_rom
def normalize_romm_rom(item):
    out = _playjs_original_rom(item)
    if out['platform_slug'] == 'ps2':
        supported = (Path(out['fs_name']).suffix.lower() in PLAYJS_EXTENSIONS and
                     not any(char in out['fs_name'] for char in ('/', '\\')) and '..' not in out['fs_name'])
        # RomM directories/multi-file records are delivered as archives. Do not
        # mistake an archive for a seekable disc or guess an arbitrary child.
        multifile = bool(item.get('fs_is_folder') or item.get('is_multi_file') or
                         isinstance(item.get('files'), list) and len(item['files']) > 1)
        ready = playjs_ready()
        playable = bool(out['id'] and out['fs_name'] and supported and not multifile and ready)
        reason = ('Play! runtime is not installed.' if not ready else
                  'Select a single ISO, CSO, CHD, ISZ, BIN or ELF image in RomM.' if not supported or multifile else '')
        out.update(engine='playjs', playable=playable, player_url=f"/games/ps2/{out['id']}" if playable else None,
                   experimental=True, bios_required=False, threads_required=True, play_reason=reason)
    return out


_playjs_original_capabilities = emulator_capabilities
def emulator_capabilities():
    out = _playjs_original_capabilities()
    out['engines'].append({'id':'playjs', 'source':'jpd002/Play-', 'asset_base':'/api/games/playjs/',
                           'player':'/games/ps2/{rom_id}', 'available':playjs_ready(),
                           'experimental':True, 'bios_required':False})
    out['platforms'].append({'platform_slug':'ps2', 'engine':'playjs', 'cores':[], 'default_core':None})
    return out


def serve_playjs(handler, path, head_only=False):
    if path == '/api/games/playjs/health':
        handler.send_bytes(HTTPStatus.OK if playjs_ready() else HTTPStatus.SERVICE_UNAVAILABLE,
                           json.dumps({'available':playjs_ready(), 'engine':'playjs', 'experimental':True}).encode(),
                           'application/json')
        return True
    if re.fullmatch(r'/games/ps2/[0-9]+', path):
        if not playjs_ready():
            handler.send_bytes(HTTPStatus.SERVICE_UNAVAILABLE, b'Play! runtime unavailable\n', 'text/plain')
        else:
            handler.send_player((PLAYJS_ROOT / 'player.html').read_bytes())
        return True
    if path.startswith('/api/games/playjs/'):
        name = path[len('/api/games/playjs/'):]
        if name not in PLAYJS_FILES:
            handler.send_bytes(HTTPStatus.NOT_FOUND, b'asset not found\n', 'text/plain')
        else:
            handler.send_local_file(PLAYJS_ROOT / name, PLAYJS_FILES[name], head_only=head_only,
                                    cache_control='private, max-age=0, must-revalidate')
        return True
    return False
