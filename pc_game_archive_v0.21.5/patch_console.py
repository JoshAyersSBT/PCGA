import ast

VERSION = '0.21.5'
MARKER = '# PCGA console metadata and profiles 0.21.5'


def patch(source, here, assignment, replace_assignment):
    version = ast.literal_eval(assignment(source, 'VERSION').value)
    if version == VERSION and MARKER in source:
        return source
    if version != '0.21.4':
        raise ValueError('This patch requires PCGA 0.21.4.')
    node = assignment(source, 'INDEX_HTML')
    html = ast.literal_eval(node.value)
    start = html.index('async function gameDetails(')
    end = html.index('\n', start)
    html = html[:start] + (here / 'components/console-game-profile.js').read_text(encoding='utf-8') + html[end:]
    start = html.index('async function refreshRomMetadata(')
    end = html.index('\n', start)
    html = html[:start] + (here / 'components/console-refresh.js').read_text(encoding='utf-8') + html[end:]
    html = html.replace('</head>', '<style id="console-game-profile-style">' +
                        (here / 'components/console-game-profile.css').read_text(encoding='utf-8') + '</style></head>', 1)
    start = html.index('async function openGameBrowser(')
    end = html.index('\n', start)
    browser = html[start:end]
    browser = browser.replace('Media library unavailable', 'Console library unavailable').replace('PCGA could not reach Jellyfin or load your library. Your stored media is not being changed.', 'PCGA could not reach RomM or load your console library. Your stored ROMs are unchanged.')
    browser = browser.replace('data-library-retry', 'data-console-library-retry').replace('data-library-diagnostics', 'data-console-library-diagnostics').replace('Media diagnostics', 'Console settings')
    html = html[:start] + browser + html[end:]
    for old, new in [("PORTAL_BUILD_VERSION='0.21.4'", "PORTAL_BUILD_VERSION='0.21.5'"),
                     ('id="cc-system-version">0.21.4<', 'id="cc-system-version">0.21.5<'),
                     ("x.metadata_state==='identified'?'Metadata ready'", "x.metadata_state==='identified'?'Title matched'"),
                     ('PCGA asks RomM to identify ROMs during library scans. Enabled metadata providers can add canonical titles, descriptions, dates, genres and cover art; select a game to inspect the collected profile before launching it.',
                      'Choose a game to view its details, screenshots and play options. Metadata sources and refresh tools are inside each game profile.')]:
        if html.count(old) != 1:
            raise ValueError('Unsupported console page near ' + old)
        html = html.replace(old, new, 1)
    source = replace_assignment(source, node, 'INDEX_HTML = ' + repr(html))

    def replace_function(text, name, code):
        nodes = [n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == name]
        if len(nodes) != 1:
            raise ValueError('Unsupported console function ' + name)
        n = nodes[0]
        lines = text.splitlines(keepends=True)
        lines[n.lineno-1:n.end_lineno] = [code.rstrip() + '\n']
        return ''.join(lines)

    helpers = (here / 'components/console_metadata.py').read_text(encoding='utf-8')
    for n in ast.parse(helpers).body:
        if isinstance(n, ast.FunctionDef) and n.name in ('_romm_meta_value', '_romm_image_url', '_romm_screenshots'):
            source = replace_function(source, n.name, '\n'.join(helpers.splitlines()[n.lineno-1:n.end_lineno]))
    theme = (here / 'components/console-player-theme.html').read_text(encoding='utf-8')
    additions = helpers[helpers.index('def console_screenshot_urls'):]
    additions += '\nCONSOLE_PLAYER_THEME = ' + repr(theme) + '\n'
    additions += '\ndef console_player_theme(payload):\n    return payload.replace(b"</head>", CONSOLE_PLAYER_THEME.encode()+b"</head>", 1)\n\n'
    source = source.replace('def _romm_meta_value(', additions + '\ndef _romm_meta_value(', 1)
    replacements = [
        ('name = str(_pick(item, "platform_name",', 'name = str(_pick(item, "platform_display_name", "platform_custom_name", "platform_name",', 1),
        ('"screenshots": _romm_screenshots(item),', '"screenshots": console_screenshot_urls(item, rid),', 1),
        ('"rating": _romm_meta_value(item, "total_rating", "rating", "aggregated_rating"),',
         '"rating": _romm_meta_value(item, "average_rating", "total_rating", "rating", "aggregated_rating"),\n        "player_count": _romm_meta_value(item, "player_count"),\n        "age_ratings": _romm_text_list(item, "age_ratings"),\n        "metadata_updated_at": item.get("updated_at"),', 1),
        ('"playable": bool(rid and fs_name and cores),',
         '"playable": bool(rid and console_file_available(item, fs_name) and cores),\n        "play_reason": "This record is artwork or another non-game file." if Path(fs_name).suffix.lower() in CONSOLE_NON_GAME_EXTENSIONS else "ROM file is missing from storage." if item.get("missing_from_fs") else "",', 1),
        ('f"/games/play/{rid}" if rid and fs_name and cores else None', 'f"/games/play/{rid}" if rid and console_file_available(item, fs_name) and cores else None', 1),
        ('"path_cover_small", "path_cover_large", "path_cover_s", "path_cover_l", default=""', '"path_cover_large", "path_cover_small", "path_cover_l", "path_cover_s", default=""', 2),
        ('not multifile and ready)', 'not multifile and ready and not item.get("missing_from_fs"))', 1),
        ('target = romm_cover_target(int(path.rsplit("/", 1)[-1]))', 'target = console_asset_path(romm_cover_target(int(path.rsplit("/", 1)[-1])))', 1),
        ('reason = (\'Play! runtime is not installed.\' if not ready else', 'reason = (\'ROM file is missing from storage.\' if item.get("missing_from_fs") else \'Play! runtime is not installed.\' if not ready else', 1),
    ]
    for old, new, count in replacements:
        if source.count(old) != count:
            raise ValueError('Unsupported console mapper near ' + old)
        source = source.replace(old, new)
    old = 'value = _pick(value, "name", "title", "display_name", "identifier", default="")'
    if source.count(old) != 1:
        raise ValueError('Unsupported metadata text list')
    source = source.replace(old, 'value = " ".join(str(value.get(k) or "") for k in ("category", "rating")).strip() if value.get("rating") else ' + old.split(' = ', 1)[1], 1)
    marker = '        elif path == "/api/games/firmware":'
    route = '''        elif re.fullmatch(r"/api/games/media/[0-9]+/[0-9]+", path):
            try:
                _, _, _, _, rid, index = path.split('/')
                target = romm_screenshot_target(int(rid), int(index))
                if target:
                    self.proxy_romm_stream(target, cache_control="private, max-age=3600")
                else:
                    self.send_bytes(HTTPStatus.NOT_FOUND, b"screenshot unavailable\\n", "text/plain; charset=utf-8")
            except Exception:
                self.send_bytes(HTTPStatus.BAD_GATEWAY, b"screenshot unavailable\\n", "text/plain; charset=utf-8")
'''
    if source.count(marker) != 1:
        raise ValueError('Unsupported console media route')
    source = source.replace(marker, route + marker, 1)
    old = "handler.send_player((PLAYJS_ROOT / 'player.html').read_bytes())"
    if source.count(old) != 1:
        raise ValueError('Unsupported Play! page delivery')
    source = source.replace(old, "handler.send_player(console_player_theme((PLAYJS_ROOT / 'player.html').read_bytes()))", 1)
    n = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'emulator_player_html')
    code = '\n'.join(source.splitlines()[n.lineno-1:n.end_lineno])
    quotes = "'" * 3
    code = code.replace('return f' + quotes, 'return console_player_theme(f' + quotes, 1)
    code = code.replace('</script></body></html>' + quotes + '.encode()', '</script></body></html>' + quotes + '.encode())', 1)
    code = code.replace("window.EJS_color='#e8a15e'", "window.EJS_color=getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()||'#e8a15e'")
    source = replace_function(source, 'emulator_player_html', code)
    source = replace_assignment(source, assignment(source, 'VERSION'), "VERSION = '0.21.5'")
    source += '\n' + MARKER + '\n'
    compile(source, 'portal.py', 'exec')
    return source
