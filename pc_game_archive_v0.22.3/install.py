#!/usr/bin/env python3
"""PCGA 0.22.2 -> 0.22.3: open compatible RomM saved states in the console player."""
import argparse
import ast
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import time
import urllib.request

HERE=Path(__file__).resolve().parent
VERSION='0.22.3'
MARKER='# PCGA RomM saved-state resume 0.22.3'


def assignment(source,name):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
    if len(nodes)!=1:raise ValueError('Unsupported '+name+' declaration')
    return nodes[0]


def replace_assignment(source,node,value):
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[value+'\n'];return ''.join(lines)


def patch_portal(source):
    version=ast.literal_eval(assignment(source,'VERSION').value)
    if version==VERSION and MARKER in source:return source
    if version!='0.22.2':raise ValueError('This upgrade requires PCGA 0.22.2.')
    node=assignment(source,'INDEX_HTML');html=ast.literal_eval(node.value)
    def once(old,new):
        nonlocal html
        if html.count(old)!=1:raise ValueError('Unsupported portal insertion: '+old[:100])
        html=html.replace(old,new,1)
    once('</head>','<style id="console-saved-states">'+(HERE/'components/console-states.css').read_text(encoding='utf-8')+'</style></head>')
    once('let consoleProfileGeneration=0,consoleProfileIndex=-1;',(HERE/'components/console-states.js').read_text(encoding='utf-8')+'\nlet consoleProfileGeneration=0,consoleProfileIndex=-1;')
    once('   <section class="pc-profile-section" aria-labelledby="console-profile-gallery-title">','   <section class="pc-profile-section" aria-labelledby="console-profile-states-title"><div class="pc-profile-section-heading"><h3 id="console-profile-states-title">Saved progress</h3><span>RomM saved states</span></div><div data-console-states><p role="status">Loading RomM saved states…</p></div></section>\n   <section class="pc-profile-section" aria-labelledby="console-profile-gallery-title">')
    console_start=html.index('async function gameDetails(index){')
    console_end=html.index('function rememberConsoleTheme()',console_start)
    console_code=html[console_start:console_end]
    if console_code.count('  pcProfileGallery(panel,shots,title);')!=1:raise ValueError('Unsupported console profile')
    once(console_code,console_code.replace('  pcProfileGallery(panel,shots,title);','  pcProfileGallery(panel,shots,title);\n  consoleSavedStates(d.id,panel.querySelector("[data-console-states]"));',1))
    for old,new in [("PORTAL_BUILD_VERSION='0.22.2'","PORTAL_BUILD_VERSION='0.22.3'"),('id="cc-system-version">0.22.2<','id="cc-system-version">0.22.3<')]:once(old,new)
    source=replace_assignment(source,node,'INDEX_HTML = '+repr(html))
    source=replace_assignment(source,assignment(source,'VERSION'),"VERSION = '0.22.3'")
    tree=ast.parse(source)
    player=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='emulator_player_html')
    template=(HERE/'components/romm-player.html').read_text(encoding='utf-8').replace('/* PCGA_PLAYER_SCRIPT */',(HERE/'components/romm-player.js').read_text(encoding='utf-8'))
    renderer="ROMM_PLAYER_HTML = "+repr(template)+"\n\ndef emulator_player_html(rom_id: int) -> bytes:\n    return console_player_theme(ROMM_PLAYER_HTML.replace('__PCGA_ROM_ID__', str(int(rom_id))).encode('utf-8'))\n"
    lines=source.splitlines(keepends=True);lines[player.lineno-1:player.end_lineno]=[renderer];source=''.join(lines)
    anchor='def _romm_meta_value('
    if source.count(anchor)!=1:raise ValueError('Unsupported backend helper anchor')
    source=source.replace(anchor,(HERE/'components/romm-states.py').read_text(encoding='utf-8')+'\n\n'+anchor,1)
    anchor='    def do_GET(self) -> None:\n'
    if source.count(anchor)!=1:raise ValueError('Unsupported GET handler')
    source=source.replace(anchor,anchor+'        if serve_romm_states(self, urlparse(self.path).path): return\n',1)
    compile(source,'portal.py','exec');return source


def patch_control(source):
    node=assignment(source,'VERSION');version=ast.literal_eval(node.value)
    if version==VERSION:return source
    if version!='0.22.2':raise ValueError('Expected PCGA 0.22.2 control plane')
    if 'compression-' not in source:raise ValueError('Compression API is unavailable')
    source=replace_assignment(source,node,"VERSION = '0.22.3'");compile(source,'control','exec');return source


def compose(stack):
    names=('compose.yml','compose.jellyfin-gpu.yml','compose.immich.yml','compose.romm.yml','compose.arm.yml','compose.status.yml','compose.wolf.yml','compose.moonlight-web.yml','compose.game-lan.yml','compose.nas.yml','compose.netbird.yml','compose.soulbeet.yml')
    return ['docker','compose']+[v for n in names if (stack/n).is_file() for v in ('-f',str(stack/n))]


def run(command,stack):
    result=subprocess.run(command,cwd=stack,text=True,capture_output=True,timeout=150)
    if result.returncode:raise RuntimeError('Command failed: '+' '.join(command[:4])+'\n'+(result.stderr or result.stdout)[-900:])
    return result


def atomic(path,data,mode,owner):
    temp=path.with_name(path.name+'.ui-new');temp.write_bytes(data);temp.chmod(mode);os.chown(temp,*owner);temp.replace(path)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',action='store_true');parser.add_argument('--stack',type=Path,default=Path('/opt/pc-game-archive'));args=parser.parse_args()
    for name,expected in json.loads((HERE/'manifest.json').read_text())['files'].items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=expected:raise ValueError('Package checksum mismatch: '+name)
    stack=args.stack.resolve();portal=stack/'status/server.py';control=Path('/usr/local/sbin/pcga-control')
    updates={portal:patch_portal(portal.read_text(encoding='utf-8')).encode(),control:patch_control(control.read_text(encoding='utf-8')).encode()}
    command=compose(stack);run(command+['config','--quiet'],stack)
    print('Plan: add read-only RomM saved-state listing and core-matched resume. Archive/compression workers and sessions keep running.')
    if args.check:print('Preflight passed; no stack changes.');return
    if os.name!='posix' or os.geteuid()!=0:raise SystemExit('Run on the Linux appliance with sudo.')
    backup=Path('/var/backups/pc-game-archive')/('v0.22.3-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));backup.mkdir(parents=True,mode=0o700)
    original={p:(p.read_bytes(),p.stat().st_mode&0o777,(p.stat().st_uid,p.stat().st_gid)) for p in updates}
    for n,p in enumerate(updates):
        if p.is_symlink():raise ValueError('Symlinked target refused')
        (backup/str(n)).write_bytes(original[p][0])
    (backup/'manifest.json').write_text(json.dumps([{'path':str(p),'backup':str(n),'mode':original[p][1],'owner':original[p][2]} for n,p in enumerate(updates)],indent=2))
    restart=command+['up','-d','--no-deps','--no-build','--pull','never','--force-recreate','pcga-status']
    print('Backup:',backup)
    try:
        for p,payload in updates.items():atomic(p,payload,original[p][1],original[p][2])
        run(['systemctl','restart','pcga-control.service'],stack);run(restart,stack)
        ctx=ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt');opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx))
        for attempt in range(20):
            try:
                with opener.open('https://127.0.0.1:8443/api/status',timeout=15) as r:
                    if json.load(r).get('version')!=VERSION:raise ValueError('Portal version not active')
                request=urllib.request.Request('https://127.0.0.1:8443/api/control/action',data=b'{"action":"compression-state"}',headers={'Content-Type':'application/json'})
                with opener.open(request,timeout=15) as r:
                    if not json.load(r).get('ok'):raise ValueError('Compression API unavailable')
                with opener.open('https://127.0.0.1:8443/api/games/library?limit=1',timeout=20) as r:
                    library=json.load(r)
                if not library.get('available'):raise ValueError('Console library unavailable')
                if library.get('items'):
                    rid=int(library['items'][0]['id'])
                    with opener.open(f'https://127.0.0.1:8443/api/games/rom/{rid}/states',timeout=20) as r:
                        if not json.load(r).get('available'):raise ValueError('RomM saved states unavailable')
                    with opener.open(f'https://127.0.0.1:8443/games/play/{rid}?setup=1',timeout=15) as r:
                        if b'id="state"' not in r.read():raise ValueError('Saved-state player unavailable')
                break
            except Exception:
                if attempt==19:raise
                time.sleep(2)
    except BaseException:
        for p,old in original.items():atomic(p,*old)
        run(['systemctl','restart','pcga-control.service'],stack);run(restart,stack)
        print('Original portal and control restored; backup:',backup);raise
    print('PCGA 0.22.3 verified. Compression worker, settings and media jobs were not restarted or reset.')


if __name__=='__main__':main()
