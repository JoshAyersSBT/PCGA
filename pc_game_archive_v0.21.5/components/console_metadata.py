def _romm_meta_value(item: dict, *keys, default=None):
    # Top-level and RomM's resolved metadatum take precedence over raw providers.
    manual = item.get('manual_metadata')
    if isinstance(manual, dict):
        for key in keys:
            if key in manual and manual[key] is not None:
                resolved = item.get('metadatum') if isinstance(item.get('metadatum'), dict) else {}
                return resolved.get(key, manual[key])
    blocks = [item]
    blocks.extend(item[key] for key in ('metadatum', 'manual_metadata') if isinstance(item.get(key), dict))
    blocks.extend(block for _, block in _romm_provider_blocks(item))
    for block in blocks:
        for key in keys:
            value = block.get(key)
            if value not in (None, '', [], {}):
                return value
    return default


def _romm_image_url(value) -> str | None:
    if isinstance(value, dict):
        value = _pick(value, 'url', 'image_url', 'cover_url', 'src', default='')
    raw = str(value or '').strip()
    if raw.startswith('//'):
        raw = 'https:' + raw
    parsed = urlparse(raw)
    if parsed.scheme in ('http', 'https') and parsed.netloc:
        return raw
    decoded = unquote(parsed.path)
    if (not parsed.scheme and not parsed.netloc and decoded.startswith('/assets/')
            and '\\' not in decoded and '..' not in decoded.split('/') and '\x00' not in decoded):
        return raw
    return None


def _romm_screenshots(item: dict, limit: int = 24) -> list[str]:
    candidates = []
    for block in [item] + [block for _, block in _romm_provider_blocks(item)]:
        for key in ('merged_screenshots', 'screenshots', 'url_screenshots', 'artworks'):
            if isinstance(block.get(key), list):
                candidates.extend(block[key])
    out = []
    for value in candidates:
        url = _romm_image_url(value)
        if url and url not in out:
            out.append(url)
        if len(out) >= limit:
            break
    return out


def console_screenshot_urls(item: dict, rid: int) -> list[str]:
    return [f'/api/games/media/{rid}/{index}' if url.startswith('/assets/') else url
            for index, url in enumerate(_romm_screenshots(item))]


def console_asset_path(target):
    url = _romm_image_url(target)
    if not url or not url.startswith('/assets/'):
        return None
    # RomM cache-busting timestamps can contain spaces; urllib requires encoding.
    return quote(url, safe='/%?=&:+@,;~-._')


def romm_screenshot_target(rom_id: int, index: int) -> str | None:
    data = romm_json(f'/api/roms/{int(rom_id)}')
    if not isinstance(data, dict):
        return None
    images = _romm_screenshots(data)
    if not 0 <= index < len(images):
        return None
    target = images[index]
    # Only RomM-owned asset paths are proxied; never fetch a supplied remote URL.
    return console_asset_path(target)


CONSOLE_NON_GAME_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.svg', '.pdf',
                               '.txt', '.nfo', '.md', '.mp3', '.flac', '.mp4', '.mkv', '.avi'}


def console_file_available(item: dict, fs_name: str) -> bool:
    return bool(fs_name and Path(fs_name).suffix.lower() not in CONSOLE_NON_GAME_EXTENSIONS
                and not item.get('missing_from_fs'))
