# Deterministic routing rules. Archive metadata is evidence, never instructions.
CLASSIFIER_REVISION = 1
ROM_RULES = {
    'nes': ({'.nes'}, ('nes', 'nintendo entertainment system', 'famicom')),
    'snes': ({'.sfc', '.smc'}, ('snes', 'super nintendo', 'super famicom')),
    'gb': ({'.gb'}, ('gb', 'game boy', 'gameboy')),
    'gbc': ({'.gbc'}, ('gbc', 'game boy color', 'gameboy color')),
    'gba': ({'.gba'}, ('gba', 'game boy advance', 'gameboy advance')),
    'n64': ({'.z64', '.n64', '.v64'}, ('n64', 'nintendo 64', 'nintendo64')),
    'nds': ({'.nds'}, ('nds', 'nintendo ds', 'ds roms', 'ds games')),
    'genesis': ({'.md', '.gen', '.bin'}, ('genesis', 'mega drive', 'megadrive')),
    'sms': ({'.sms'}, ('sms', 'master system')),
    'gamegear': ({'.gg'}, ('game gear', 'gamegear')),
    'sega32': ({'.32x'}, ('32x', 'sega 32x')),
    'atari2600': ({'.a26'}, ('atari 2600', 'atari2600')),
    'atari5200': ({'.a52'}, ('atari 5200', 'atari5200')),
    'atari7800': ({'.a78'}, ('atari 7800', 'atari7800')),
    'lynx': ({'.lnx'}, ('lynx', 'atari lynx')),
    'jaguar': ({'.j64', '.jag'}, ('jaguar', 'atari jaguar')),
    'tg16': ({'.pce'}, ('turbografx 16', 'turbografx', 'pc engine')),
    'virtualboy': ({'.vb'}, ('virtual boy', 'virtualboy')),
    'wonderswan': ({'.ws'}, ('wonderswan',)),
    'wonderswan-color': ({'.wsc'}, ('wonderswan color',)),
    'neo-geo-pocket': ({'.ngp'}, ('neo geo pocket', 'ngp')),
    'neo-geo-pocket-color': ({'.ngc'}, ('neo geo pocket color', 'ngpc')),
    'colecovision': ({'.col'}, ('colecovision',)),
    'c64': ({'.d64', '.t64', '.crt'}, ('commodore 64', 'c64')),
    'amiga': ({'.adf', '.adz', '.hdf'}, ('amiga',)),
    'zxs': ({'.tap', '.tzx', '.z80', '.sna'}, ('zx spectrum', 'spectrum')),
    'psx': ({'.bin', '.cue', '.m3u', '.ccd', '.img', '.sub', '.sbi', '.chd', '.pbp', '.iso'}, ('psx', 'ps1', 'playstation', 'playstation 1')),
    'psp': ({'.iso', '.cso', '.pbp'}, ('psp', 'playstation portable')),
    'saturn': ({'.bin', '.cue', '.m3u', '.ccd', '.img', '.sub', '.sbi', '.chd', '.iso'}, ('sega saturn', 'saturn')),
    'segacd': ({'.bin', '.cue', '.m3u', '.ccd', '.img', '.sub', '.sbi', '.chd', '.iso'}, ('sega cd', 'mega cd')),
    '3do': ({'.bin', '.cue', '.m3u', '.ccd', '.img', '.sub', '.sbi', '.chd', '.iso'}, ('3do',)),
    'pc-fx': ({'.bin', '.cue', '.m3u', '.ccd', '.img', '.sub', '.sbi', '.chd'}, ('pc fx', 'pcfx')),
    'turbografx-cd': ({'.bin', '.cue', '.m3u', '.ccd', '.img', '.sub', '.sbi', '.chd'}, ('turbografx cd', 'pc engine cd')),
    'philips-cd-i': ({'.bin', '.cue', '.m3u', '.ccd', '.img', '.sub', '.sbi', '.chd'}, ('philips cd i', 'cd i', 'cdi')),
    'ps2': ({'.iso', '.bin', '.chd', '.cso', '.elf', '.isz', '.cue', '.m3u', '.ccd', '.img', '.sub', '.sbi'}, ('ps2', 'playstation 2')),
    'ngc': ({'.iso', '.gcm', '.rvz'}, ('gamecube', 'game cube', 'nintendo gamecube')),
    'wii': ({'.iso', '.wbfs', '.rvz'}, ('wii', 'nintendo wii')),
}
SAVE_EXTENSIONS = {'.srm', '.sav', '.state', '.rtc', '.eep', '.fla', '.sra', '.mcr', '.mcd', '.dsv'}
DISC_COMPANIONS = {'.cue', '.m3u', '.ccd', '.sub', '.sbi', '.mds'}


def classification_text(value):
    if isinstance(value, (list, tuple)):
        value = ' '.join(str(item) for item in value)
    value = re.sub(r'<[^>]*>', ' ', str(value or '')[:16000])
    for brand in ('playstation', 'wonderswan', 'turbografx'):
        value = re.sub('(?i)' + {'playstation': r'play\s*station', 'wonderswan': r'wonder\s*swan', 'turbografx': r'turbo\s*grafx'}[brand], brand, value)
    value = re.sub(r'([A-Z0-9]{2,})([A-Z][a-z])', r'\1 \2', value)
    value = re.sub(r'([a-z])([A-Z])', r'\1 \2', value)
    value = re.sub(r'(?i)(snes|nes|n64|nds|gba|gbc|ps2|ps1|psx|psp)(roms?|games?)\b', r' \1 \2', value)
    return re.sub(r'[^a-z0-9]+', ' ', value.lower()).strip()


def classification_mentions(value):
    text = classification_text(value)
    hits = []
    for platform, (_, terms) in ROM_RULES.items():
        for term in terms:
            for match in re.finditer(r'(?<![a-z0-9])' + re.escape(term) + r'(?![a-z0-9])', text):
                hits.append((match.start(), match.end(), platform))
    # "Game Boy Color" must not also imply Game Boy; likewise PS2 vs PS1.
    return {platform for start, end, platform in hits if not any(a <= start and b >= end and b-a > end-start for a, b, _ in hits)}


def classification_context(job, source, boundary):
    item = next((row for row in job.get('items', []) if row.get('identifier') == source.get('item')), {})
    return {'boundary': str(boundary), 'source_name': source.get('name', ''),
            'title': item.get('title', ''), 'subject': item.get('subject', ''),
            'collection': item.get('collection', ''), 'identifier': source.get('item', ''),
            'description': item.get('description', '')}


def classification_tiers(path, context):
    context = context or {}
    boundary = Path(context.get('boundary') or path.parent)
    try:
        relative_path = path.relative_to(boundary)
    except ValueError:
        relative_path = Path(path.name)
    yield 'filename', path.stem, True
    for parent in list(relative_path.parents)[:8]:
        if str(parent) != '.':
            yield 'folder', parent.name, True
    yield 'source archive', Path(str(context.get('source_name') or '')).stem, False
    yield 'Archive.org title', context.get('title', ''), False
    yield 'Archive.org subjects', context.get('subject', ''), False
    yield 'Archive.org collection', context.get('collection', ''), False
    yield 'Archive.org identifier', context.get('identifier', ''), False
    yield 'Archive.org description', context.get('description', ''), False


def classification_platform(path, context, candidates):
    for label, text, local in classification_tiers(path, context):
        mentions = classification_mentions(text)
        matched = mentions & candidates
        if len(matched) == 1:
            return next(iter(matched)), label + ' names ' + next(iter(matched))
        if len(matched) > 1:
            return '', 'Conflicting platform context in ' + label + ': ' + ', '.join(sorted(matched))
        if local and mentions:
            return '', 'File type conflicts with the platform named in its ' + label
    return '', 'No single compatible platform found in the filename, folders or Archive.org metadata'


def classification_disc_set(path):
    if not path.is_dir():
        return False, 'Optical set must retain its descriptor and companion files'
    files = sorted(p for p in path.rglob('*') if p.is_file())
    descriptors = [p for p in files if p.suffix.lower() in {'.cue', '.m3u'}]
    referenced = set(descriptors)
    if not descriptors:
        return False, 'No supported optical descriptor found'
    for descriptor in descriptors:
        if descriptor.stat().st_size > 1024**2:
            return False, 'Optical descriptor exceeds the supported size'
        text = descriptor.read_text(encoding='utf-8-sig', errors='replace')
        refs = re.findall(r'(?im)^\s*FILE\s+(?:"([^"]+)"|(\S+))', text) if descriptor.suffix.lower() == '.cue' else [(line.strip(), '') for line in text.splitlines() if line.strip() and not line.startswith('#')]
        if not refs or len(refs) > 4096:
            return False, 'Empty or oversized optical companion list'
        for first, second in refs:
            try:
                target = guarded(descriptor.parent / str(relative(first or second)), path)
            except ValueError:
                return False, 'Unsafe optical companion reference'
            if not target.is_file():
                return False, 'Missing optical companion file'
            referenced.add(target)
    if set(files) != referenced:
        return False, 'Optical unit contains unrelated files; preserve the mixed set for review'
    return True, 'Optical descriptors and all companion files validated'


def classify_rom_payload(path, context=None, signature=None):
    """Return category, platform, evidence. No publishing, mutation or execution."""
    if path.is_dir():
        valid, reason = classification_disc_set(path)
        if not valid:
            return 'review', '', reason
        files = list(p for p in path.rglob('*') if p.is_file())
        candidates = {slug for slug, (extensions, _) in ROM_RULES.items() if all(p.suffix.lower() in extensions for p in files) and any(p.suffix.lower() not in DISC_COMPANIONS for p in files)}
        platform, evidence = classification_platform(path, context, candidates)
        return ('rom', platform, reason + '; ' + evidence) if platform else ('review', '', evidence)
    size, suffix = path.stat().st_size, path.suffix.lower()
    with path.open('rb') as stream:
        head = stream.read(0x10200)
    if suffix in SAVE_EXTENSIONS:
        return 'support', '', 'Recognized emulator save/progress file; preserved outside ROMs without overwriting saves'
    if head.startswith((b'MZ', b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1')):
        return 'software', '', 'Executable/compound-file signature; preserved without execution'
    if head.startswith((b'%PDF', b'\x89PNG', b'\xff\xd8\xff')) or suffix in {'.txt', '.nfo'}:
        return 'support', '', 'Supporting document or artwork; preserved outside the ROM tree'
    if suffix == '.md' and head and sum(byte in b'\t\r\n' or 32 <= byte < 127 for byte in head) / len(head) > .95:
        return 'support', '', 'Text/Markdown document, not a Mega Drive ROM'
    detected, evidence = signature if signature is not None else rom_signature(path)
    candidates = {slug for slug, (extensions, _) in ROM_RULES.items() if suffix in extensions}
    if detected:
        if detected not in candidates:
            return 'review', '', 'Detected ' + detected + ' header conflicts with file extension ' + suffix
        return 'rom', detected, evidence
    # Firmware only with a platform and explicit BIOS/firmware context. A broad
    # collection description must never turn every .bin file into firmware.
    firmware_context = ' '.join(str(text) for label, text, _ in classification_tiers(path, context) if label in {'filename', 'folder', 'source archive'} and not re.search(r'\b(?:games?|roms?)\b', classification_text(text)))
    if suffix in {'.bin', '.rom', '.img', '.fd', '.dat', '.bios'} and re.search(r'\b(?:bios|firmware|bootrom)\b', classification_text(firmware_context)):
        platform, evidence = classification_platform(path, context, set(ROM_RULES))
        if platform and 1024 <= size <= 32*1024**2:
            return 'firmware', platform, 'Explicit firmware context; ' + evidence + '; file bytes preserved (firmware checksum not identified)'
        return 'review', '', 'Firmware context found, but a single platform and plausible firmware size could not be established'
    if not candidates:
        return 'review', '', 'No built-in ROM type or supporting-file rule matched; choose a destination'
    if size < 1024 or head.startswith((b'PK\x03\x04', b'7z\xbc\xaf\x27\x1c', b'Rar!', b'\x7fELF')):
        return 'review', '', 'Recognized extension but payload is too small or has a conflicting container/executable signature'
    if suffix in {'.nes', '.z64', '.v64', '.n64', '.lnx'}:
        return 'review', '', 'The expected cartridge header is missing or truncated'
    if suffix == '.nds':
        return 'review', '', 'Nintendo DS ARM sections are missing or outside the downloaded file'
    if suffix in {'.sfc', '.smc'} and (not 32768 <= size <= 32*1024**2 or size % 1024 not in {0, 512}):
        return 'review', '', 'SNES file size does not fit a ROM with an optional copier header'
    if suffix in {'.gb', '.gbc', '.gba'}:
        return 'review', '', 'The cartridge header could not be validated'
    if len(candidates) == 1:
        platform = next(iter(candidates))
        contextual, context_evidence = classification_platform(path, context, candidates)
        if context_evidence.startswith(('Conflicting', 'File type conflicts')):
            return 'review', '', context_evidence
        return 'rom', platform, 'Standard ' + suffix + ' ROM extension and plausible payload size' + ('; ' + context_evidence if contextual else '')
    platform, evidence = classification_platform(path, context, candidates)
    if platform:
        if suffix in {'.iso', '.bin', '.img'} and size < 32768:
            return 'review', '', 'Disc/shared binary payload is too small for automatic game routing'
        if suffix == '.bin' and platform != 'genesis' and size < 1024**2:
            return 'review', '', 'Small unrecognized binary could be firmware or a disc fragment; retain it for review'
        return 'rom', platform, 'Shared ' + suffix + ' format; ' + evidence
    return 'review', '', evidence


def reclassify_pending_units(identifier):
    job = load(identifier)
    for unit in job.get('units', []):
        check_cancel(identifier)
        if unit['state'] != 'review' or unit.get('reviewed') or unit.get('error') or unit.get('classifier_revision') == CLASSIFIER_REVISION:
            continue
        if Path(unit['path']).suffix.lower() in AUDIO_EXTENSIONS:
            continue
        path = guarded(stage(identifier)/unit['path'], stage(identifier))
        if inventory(path)[1] != unit['digest']:
            update_row(identifier, 'units', unit['id'], error='Staged bytes changed; automatic routing refused')
            continue
        source = next(row for row in job['sources'] if row['id'] == unit['source_id'])
        context = classification_context(job, source, stage(identifier)/'extracted'/source['id'])
        category, platform, evidence = classify_rom_payload(path, context)
        values = {'classifier_revision': CLASSIFIER_REVISION, 'evidence': evidence}
        if category != 'review':
            values.update(category=category, platform=platform, state='ready')
        update_row(identifier, 'units', unit['id'], **values)
