"""Install content review suggestions on a PCGA appliance."""
import argparse
import ast
from datetime import datetime, timezone
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import upgrade
import counts

HERE = Path(__file__).resolve().parent
STACK = Path('/opt/pc-game-archive')
REVIEW = Path('/usr/local/sbin/pcga-manual-review')
PORTAL = STACK / 'status/server.py'


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Unexpected PCGA source near {old[:70]}')
    return source.replace(old, new, 1)


def service(source):
    if 'def review_file_hints(' in source:
        return source
    start = 'def review_item_payload('
    source = replace(source, start, (HERE / 'hints.py').read_text('utf8') + '\n\n' + start)
    source = replace(source, '    return {\n        "id": item.id, "source": item.source, "path": item.display_path,',
                     '    optical = optical_review_title_rows(item)\n    return {\n'
                     '        "file_hints": review_file_hints(item, optical, episode_plan),\n'
                     '        "id": item.id, "source": item.source, "path": item.display_path,')
    return replace(source, '"optical_titles": optical_review_title_rows(item)', '"optical_titles": optical')


def markup(html):
    if 'function reviewStartLookup(' in html:
        return html
    start = html.index('async function reviewMetadataSearch()')
    end = html.index('async function reviewApplyMetadata(', start)
    html = html[:start] + (HERE / 'suggestions.js').read_text('utf8') + '\n' + html[end:]
    start = html.index('<div class="review-block"><h3>Search metadata</h3>')
    end = html.index('${reviewEpisodePlan(x)}', start)
    form = html[start:end].replace('<h3>Search metadata</h3>',
        '<h3>Movie or series</h3><div id="review-match" role="status" aria-live="polite"></div>')
    form = form.replace('${reviewMetadataHtml()}', '').replace('x.series||x.title||\'\'', 'reviewGuess(x).query')
    html = html[:start] + html[end:]
    for old, new in [
        ('${reviewPreviewHtml(x)}', form + '${reviewPreviewHtml(x)}'),
        ('if(!existing)syncReviewFields()', 'if(!existing){syncReviewFields();reviewStartLookup(queueSelected)}else ++reviewLookupVersion'),
        ('function closeReviewBrowser(){', 'function closeReviewBrowser(){++reviewLookupVersion;'),
        ('<h3>Files</h3><ul class="review-list">${files}</ul>',
         '<h3>Suggested file types</h3><div class="settings-note">Suggestions do not change routing.</div>'
         '<ul class="review-list">${reviewHintList(x)||files}</ul>'),
        ('</span></div><button class="review-action tv-focus" data-review-use-meta=',
         '</span><small>${esc(String(r.overview||"").slice(0,240))}</small></div><button class="review-action tv-focus" data-review-use-meta='),
        ("const note=p.mode==='sequential'?", "const note=p.mode==='discdb'?'Episode numbers come from the disc map.':p.mode==='sequential'?"),
    ]:
        html = replace(html, old, new)
    css = """<style>
#review-match{margin:8px 0 16px;overflow-wrap:anywhere}
#review-match small,.review-hint small{display:block;margin-top:4px;color:var(--muted)}
.review-hint{display:grid;grid-template-columns:minmax(0,1fr) minmax(9rem,36%);gap:8px;padding:8px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
.review-hint strong{color:var(--accent)}
#review-match button{min-height:44px}
@media(max-width:600px){.review-hint,#review-match .review-metadata-result{grid-template-columns:1fr;flex-wrap:wrap}}
</style>"""
    return html.replace('</head>', css + '</head>', 1)


def portal(source):
    source = counts.status(source)
    node, = [n for n in ast.parse(source).body if isinstance(n, ast.Assign)
             and getattr(n.targets[0], 'id', '') == 'INDEX_HTML']
    old = ast.literal_eval(node.value)
    updated = counts.ui(upgrade.ui(markup(old)))
    if old == updated:
        return source
    lines = source.splitlines(keepends=True)
    lines[node.lineno-1:node.end_lineno] = [f'INDEX_HTML = {updated!r}\n']
    return ''.join(lines)
COMPOSE = (
    'compose.yml', 'compose.jellyfin-gpu.yml', 'compose.immich.yml', 'compose.romm.yml',
    'compose.arm.yml', 'compose.status.yml', 'compose.wolf.yml', 'compose.moonlight-web.yml',
    'compose.game-lan.yml', 'compose.nas.yml', 'compose.netbird.yml', 'compose.soulbeet.yml',
)


def atomic_write(path, content, metadata):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(content)
            handle.flush()
            os.fchown(handle.fileno(), metadata.st_uid, metadata.st_gid)
            os.fchmod(handle.fileno(), stat.S_IMODE(metadata.st_mode))
            os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def compose(*arguments):
    files = [flag for name in COMPOSE if (STACK / name).is_file() for flag in ('-f', str(STACK / name))]
    subprocess.run(['docker', 'compose', *files, *arguments], cwd=STACK, check=True, timeout=120)




def restart():
    subprocess.run(['systemctl', 'restart', 'pcga-manual-review.service'], check=True, timeout=45)
    compose('up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', 'pcga-status')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    changes = {}
    for path, patch in ((REVIEW, lambda text: counts.service(upgrade.review_service(service(text)))), (PORTAL, portal),
                        (REVIEW.with_name('pcga_discdb_publish.py'), upgrade.publisher)):
        old = path.read_bytes()
        new = patch(old.decode('utf8')).encode('utf8')
        compile(new, str(path), 'exec')
        if new != old:
            changes[path] = old, new, path.stat()
    print('Validated. Files to update:', len(changes))
    if not args.apply or not changes:
        return
    backup = Path('/var/backups/pc-game-archive/content-review') / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup.mkdir(mode=0o700, parents=True)
    print('Original files saved in', backup)
    for path, (old, _, _) in changes.items():
        (backup / path.name).write_bytes(old)
    try:
        for path, (_, new, metadata) in changes.items():
            atomic_write(path, new, metadata)
        restart()
    except Exception:
        for path, (old, _, metadata) in changes.items():
            atomic_write(path, old, metadata)
        restart()
        raise


if __name__ == '__main__':
    main()
