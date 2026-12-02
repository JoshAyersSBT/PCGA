#!/usr/bin/env python3
"""PCGA 0.21.6 -> 0.22.0: durable mixed Archive.org collection imports."""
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
VERSION='0.22.0'
MARKER='# PCGA durable Archive.org collection ingestion 0.22.0'


def assignment(source,name):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
    if len(nodes)!=1:raise ValueError('Unsupported '+name+' declaration')
    return nodes[0]


def replace_assignment(source,node,value):
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[value+'\n'];return ''.join(lines)


def patch_portal(source):
    version=ast.literal_eval(assignment(source,'VERSION').value)
    if version==VERSION and MARKER in source:return source
    if version!='0.21.6':raise ValueError('This upgrade requires PCGA 0.21.6.')
    node=assignment(source,'INDEX_HTML');html=ast.literal_eval(node.value)
    # Entry points share one collection-import panel from both game libraries.
    for prefix in ('function renderGameBrowser(', 'function renderPcGameBrowser('):
        start=html.index(prefix);end=html.index('\n',start);line=html[start:end]
        anchor='</div></div><' if prefix.startswith('function renderPc') else '<button class="library-filter tv-focus" data-rom-collection-open type="button">Find ROMs</button>'
        button='<button class="control-button tv-focus" data-archive-import-open type="button">Import Archive.org link</button>'
        if prefix.startswith('function renderPc'):
            anchor='<button class="library-upload tv-focus" data-upload-kind="pc-game" type="button">Upload PC game</button>'
        if line.count(anchor)!=1:raise ValueError('Unsupported game library entry point')
        line=line.replace(anchor,anchor+button,1);html=html[:start]+line+html[end:]
    old="const ids=['settings-modal'"
    if html.count(old)!=1:raise ValueError('Unsupported keyboard navigation scope')
    html=html.replace(old,"const ids=['archive-import-browser','settings-modal'",1)
    html=html.replace('</head>','<style id="archive-import-style">'+(HERE/'components/archive-import.css').read_text(encoding='utf-8')+'</style></head>',1)
    addition=(HERE/'components/archive-import.html').read_text(encoding='utf-8')+'<script>\n'+(HERE/'components/archive-import.js').read_text(encoding='utf-8')+'\n</script>'
    if html.count('</body>')!=1:raise ValueError('Unsupported portal body')
    html=html.replace('</body>',addition+'</body>',1)
    for old,new in [("PORTAL_BUILD_VERSION='0.21.6'","PORTAL_BUILD_VERSION='0.22.0'"),('id="cc-system-version">0.21.6<','id="cc-system-version">0.22.0<')]:
        if html.count(old)!=1:raise ValueError('Unsupported portal build display')
        html=html.replace(old,new,1)
    source=replace_assignment(source,node,'INDEX_HTML = '+repr(html))
    source=replace_assignment(source,assignment(source,'VERSION'),"VERSION = '0.22.0'")
    source+='\n'+MARKER+'\n';compile(source,'portal.py','exec');return source


def patch_control(source):
    version=ast.literal_eval(assignment(source,'VERSION').value)
    if version==VERSION and MARKER in source:return source
    if version!='0.21.6':raise ValueError('Expected PCGA 0.21.6 control plane')
    anchor='def action(name: str, payload: dict) -> dict:\n'
    if source.count(anchor)!=1:raise ValueError('Unsupported control action dispatcher')
    code="""    if name.startswith('archive-'):
        operation=name.removeprefix('archive-')
        if operation not in {'create','state','start','cancel','retry','resolve','discard-job'}:raise ValueError('Unknown archive operation')
        response=subprocess.run(['/usr/local/sbin/pcga-archive-import','rpc'],input=json.dumps(dict(payload,operation=operation)),text=True,capture_output=True,timeout=60)
        try:result=json.loads(response.stdout)
        except ValueError:raise ValueError('Archive import service is unavailable')
        if response.returncode or result.get('ok') is False:raise ValueError(result.get('error') or 'Archive import action failed')
        return result
"""
    source=source.replace(anchor,anchor+code,1)
    source=replace_assignment(source,assignment(source,'VERSION'),"VERSION = '0.22.0'")
    source+='\n'+MARKER+'\n';compile(source,'control','exec');return source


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
    import fcntl
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',action='store_true');parser.add_argument('--stack',type=Path,default=Path('/opt/pc-game-archive'));args=parser.parse_args()
    for name,expected in json.loads((HERE/'manifest.json').read_text())['files'].items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=expected:raise ValueError('Package checksum mismatch: '+name)
    stack=args.stack.resolve();portal=stack/'status/server.py';control=Path('/usr/local/sbin/pcga-control');worker=Path('/usr/local/sbin/pcga-archive-import');unit=Path('/etc/systemd/system/pcga-archive-import.service')
    intake=Path('/usr/local/sbin/pcga-public-media');required={'route_rom_unit','route_bios_unit','request_romm_rescan','_move_unit'}
    if not required<={n.name for n in ast.parse(intake.read_text(encoding='utf-8')).body if isinstance(n,ast.FunctionDef)}:raise ValueError('Existing intake routing API is unavailable')
    updates={portal:patch_portal(portal.read_text(encoding='utf-8')).encode(),control:patch_control(control.read_text(encoding='utf-8')).encode(),worker:(HERE/'components/pcga-archive-import').read_bytes(),unit:(HERE/'components/pcga-archive-import.service').read_bytes()}
    command=compose(stack);run(command+['config','--quiet'],stack)
    print('Plan: add durable Archive.org link imports and case-by-case classification. No collection downloads start during installation. Compression workers, uploads and PC sessions remain running.')
    if args.check:print('Preflight passed; no stack changes.');return
    if os.name!='posix' or os.geteuid()!=0:raise SystemExit('Run on the Linux appliance with sudo.')
    upgrade_lock=open('/run/pcga-archive-upgrade.lock','a+');fcntl.flock(upgrade_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    state=Path('/var/lib/pc-game-archive/archive-imports');state.mkdir(parents=True,exist_ok=True,mode=0o700)
    if any(json.loads(path.read_text()).get('state') in ('queued','running') for path in (state/'jobs').glob('*.json')):raise ValueError('Pause active archive imports before replacing this worker')
    backup=Path('/var/backups/pc-game-archive')/('v0.22.0-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));backup.mkdir(parents=True,mode=0o700)
    original={}
    for number,path in enumerate(updates):
        if path.is_symlink():raise ValueError('Symlinked target refused')
        original[path]=(path.read_bytes(),path.stat().st_mode&0o777,(path.stat().st_uid,path.stat().st_gid)) if path.exists() else None
        if original[path]:(backup/str(number)).write_bytes(original[path][0])
    (backup/'manifest.json').write_text(json.dumps([{'path':str(path),'backup':str(number) if original[path] else None} for number,path in enumerate(updates)],indent=2))
    restart=command+['up','-d','--no-deps','--no-build','--pull','never','--force-recreate','pcga-status']
    had_worker=worker.exists()
    print('Backup:',backup)
    try:
        for path,payload in updates.items():
            old=original[path];atomic(path,payload,old[1] if old else (0o755 if path==worker else 0o644),old[2] if old else (0,0))
        run(['systemctl','daemon-reload'],stack);run(['systemctl','enable','--now','pcga-archive-import.service'],stack)
        run(['systemctl','restart','pcga-control.service'],stack);run(restart,stack)
        ctx=ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt');opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx))
        for attempt in range(20):
            try:
                with opener.open('https://127.0.0.1:8443/api/status',timeout=15) as response:
                    if json.load(response).get('version')!=VERSION:raise ValueError('Portal version not active')
                for action in ('compression-state','archive-state'):
                    request=urllib.request.Request('https://127.0.0.1:8443/api/control/action',data=json.dumps({'action':action}).encode(),headers={'Content-Type':'application/json'})
                    with opener.open(request,timeout=20) as response:data=json.load(response)
                    if not data.get('ok'):raise ValueError(action+' unavailable')
                    if action=='archive-state' and (data.get('worker',{}).get('version')!=VERSION or data.get('worker',{}).get('stale',True)):raise ValueError('Archive worker not reporting')
                break
            except Exception:
                if attempt==19:raise
                time.sleep(2)
    except BaseException:
        run(['systemctl','stop','pcga-archive-import.service'],stack)
        if not had_worker:run(['systemctl','disable','pcga-archive-import.service'],stack)
        for path,old in original.items():
            if old:atomic(path,*old)
            else:path.unlink(missing_ok=True)
        run(['systemctl','daemon-reload'],stack);run(['systemctl','restart','pcga-control.service'],stack)
        if had_worker:run(['systemctl','start','pcga-archive-import.service'],stack)
        run(restart,stack);print('Original stack restored; backups:',backup);raise
    print('PCGA 0.22.0 verified. Archive importer ready; existing workers and sessions were preserved.')


if __name__=='__main__':main()
