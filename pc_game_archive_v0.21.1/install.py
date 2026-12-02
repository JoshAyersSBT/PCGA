#!/usr/bin/env python3
"""Guarded PCGA 0.21.0 -> 0.21.1 compression settings upgrade."""
from __future__ import annotations
import argparse
import ast
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import time
import urllib.request

HERE=Path(__file__).resolve().parent
VERSION='0.21.1'
MARKER='# PCGA compression settings 0.21.1'


def assignment(source,name):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
    if len(nodes)!=1:raise ValueError('Unsupported '+name+' declaration')
    return nodes[0]


def replace_assignment(source,node,value):
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[value+'\n'];return ''.join(lines)


def patch_portal(source):
    version=ast.literal_eval(assignment(source,'VERSION').value)
    if version==VERSION and MARKER in source:return source
    if version!='0.21.0':raise ValueError('Compression upgrade requires the deployed PCGA 0.21.0 portal.')
    node=assignment(source,'INDEX_HTML');html=ast.literal_eval(node.value)
    if 'id="cc-compression"' in html:raise ValueError('Unexpected pre-existing compression panel')
    anchor='<section class="settings-card wide" id="cc-low-loss">'
    if html.count(anchor)!=1:raise ValueError('Unsupported compression section')
    html=html.replace(anchor,(HERE/'components/compression-panel.html').read_text(encoding='utf-8')+'\n'+anchor,1)
    html=html.replace('No automatic encoding or publication.','Automatic compression and publication are available through the opt-in defaults above. Single-item tools below retain explicit review.')
    html=html.replace('Low-loss playable copies (HEVC / AV1)','Single-item compression and master recovery')
    if html.count('<footer class="footer">')!=1:raise ValueError('Unsupported home activity location')
    html=html.replace('<footer class="footer">','<section id="compression-activity" hidden aria-label="Ingest compression activity"></section><footer class="footer">',1)
    css=(HERE/'components/compression-panel.css').read_text(encoding='utf-8')
    scripts='\n'.join((HERE/'components'/name).read_text(encoding='utf-8') for name in ('settings-behavior.js','compression-panel.js'))
    html=html.replace('</head>','<style>'+css+'</style></head>',1)
    if html.count('</body>')!=1:raise ValueError('Unsupported portal document')
    html=html.replace('</body>','<script>\n'+scripts+'\n</script></body>',1)
    html=html.replace("PORTAL_BUILD_VERSION='0.21.0'","PORTAL_BUILD_VERSION='0.21.1'")
    html=html.replace('id="cc-system-version">0.21.0<','id="cc-system-version">0.21.1<')
    source=replace_assignment(source,node,'INDEX_HTML = '+repr(html))
    source=replace_assignment(source,assignment(source,'VERSION'),"VERSION = '0.21.1'")
    # Match the existing control proxy's boundary: only mutating compression
    # actions require HTTPS and a browser Origin matching the portal host.
    anchor='        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}\n'
    methods=[n for n in ast.walk(ast.parse(source)) if isinstance(n,ast.FunctionDef) and n.name=='proxy_control']
    if len(methods)!=1:raise ValueError('Unsupported authenticated control proxy')
    method=methods[0];lines=source.splitlines(keepends=True)
    proxy=''.join(lines[method.lineno-1:method.end_lineno])
    if proxy.count(anchor)!=1:raise ValueError('Unsupported authenticated control proxy headers')
    guard='''        if data and urlparse(self.path).path == '/api/control/action':
            try: compression_payload = json.loads(data)
            except ValueError: compression_payload = {}
            compression_action = compression_payload.get('action', '') if isinstance(compression_payload, dict) else ''
            if isinstance(compression_action, str) and compression_action.startswith('compression-') and compression_action != 'compression-state':
                if not isinstance(self.connection, ssl.SSLSocket):
                    self.send_bytes(HTTPStatus.UPGRADE_REQUIRED, b'{"ok":false,"error":"https-required"}', 'application/json'); return
                compression_origin = urlparse(self.headers.get('Origin', ''))
                if compression_origin.scheme != 'https' or compression_origin.netloc.lower() != self.headers.get('Host', '').lower():
                    self.send_bytes(HTTPStatus.FORBIDDEN, b'{"ok":false,"error":"same-origin-required"}', 'application/json'); return
'''
    lines[method.lineno-1:method.end_lineno]=[proxy.replace(anchor,guard+anchor,1)]
    source=''.join(lines)
    source+='\n'+MARKER+'\n'
    compile(source,'portal.py','exec');return source


def patch_control(source):
    if MARKER in source:return source
    version=ast.literal_eval(assignment(source,'VERSION').value)
    if version not in ('0.19.49','0.20.0','0.21.0'):raise ValueError('Unsupported control-plane version')
    anchor='def action(name: str, payload: dict) -> dict:\n'
    if source.count(anchor)!=1:raise ValueError('Unsupported control action dispatcher')
    code='''    if name.startswith('compression-'):
        operation = name.removeprefix('compression-')
        if operation not in {'state','save','preview','queue','cancel','retry'}: raise ValueError('Unknown compression action')
        request = dict(payload, operation=operation)
        response = subprocess.run(['/usr/local/sbin/pcga-compression', 'rpc'], input=json.dumps(request), text=True, capture_output=True, timeout=60)
        try: result = json.loads(response.stdout)
        except ValueError: raise ValueError('Compression service unavailable; settings were not changed')
        if response.returncode or result.get('ok') is False: raise ValueError(result.get('error') or 'Compression action failed')
        return result
'''
    source=source.replace(anchor,anchor+code,1)
    source=replace_assignment(source,assignment(source,'VERSION'),"VERSION = '0.21.1'")
    source+='\n'+MARKER+'\n';compile(source,'pcga-control','exec');return source


def compose(stack):
    files=('compose.yml','compose.jellyfin-gpu.yml','compose.immich.yml','compose.romm.yml','compose.arm.yml',
           'compose.status.yml','compose.wolf.yml','compose.moonlight-web.yml','compose.game-lan.yml',
           'compose.nas.yml','compose.netbird.yml','compose.soulbeet.yml')
    return ['docker','compose']+[arg for name in files if (stack/name).is_file() for arg in ('-f',str(stack/name))]


def run(command,stack,check=True):
    result=subprocess.run(command,cwd=stack,capture_output=True,text=True,timeout=150)
    if check and result.returncode:raise RuntimeError('Command failed: '+' '.join(command[:4])+'\n'+(result.stderr or result.stdout)[-1000:])
    return result


def atomic(path,data,mode=0o644,owner=None):
    temp=path.with_name(path.name+'.compression-new')
    temp.write_bytes(data);temp.chmod(mode)
    if owner:os.chown(temp,*owner)
    temp.replace(path)


def verify():
    for name,expected in json.loads((HERE/'manifest.json').read_text())['files'].items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=expected:raise ValueError('Package checksum mismatch: '+name)


def validate_helpers(engine,tier):
    required={engine:{'archive_root','library_source','locations','lock','checksum','encode','publish','probe','eligibility','save_record','read_record','encoder_available'},
              tier:{'mount_details','nas_lock','safe_path','regular','digest','sync_dir'}}
    for path,names in required.items():
        actual={n.name for n in ast.parse(path.read_text(encoding='utf-8')).body if isinstance(n,ast.FunctionDef)}
        if not names<=actual:raise ValueError('Required existing helper API unavailable: '+path.name)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',action='store_true')
    parser.add_argument('--stack',type=Path,default=Path('/opt/pc-game-archive'))
    parser.add_argument('--source',type=Path);parser.add_argument('--output',type=Path)
    args=parser.parse_args();verify()
    if args.source:
        if not args.output:parser.error('--source requires --output')
        args.output.write_text(patch_portal(args.source.read_text(encoding='utf-8')),encoding='utf-8');return
    stack=args.stack.resolve();portal=stack/'status/server.py';control=Path('/usr/local/sbin/pcga-control')
    candidate=patch_portal(portal.read_text(encoding='utf-8'));control_candidate=patch_control(control.read_text(encoding='utf-8'))
    validate_helpers(Path('/usr/local/sbin/pcga-low-loss-encode'),Path('/usr/local/sbin/pcga-low-loss-tier'))
    updates={portal:(candidate.encode(),portal.stat().st_mode&0o777),control:(control_candidate.encode(),0o755),
             Path('/usr/local/sbin/pcga-compression'):((HERE/'components/pcga-compression').read_bytes(),0o755),
             Path('/etc/systemd/system/pcga-compression.service'):((HERE/'components/pcga-compression.service').read_bytes(),0o644)}
    print('Plan: PCGA 0.21.1 compression panel, authenticated queue API and background worker. Defaults stay off; no media is queued by installation.')
    command=compose(stack);run(command+['config','--quiet'],stack)
    if args.check:print('Preflight passed. No stack files changed.');return
    if os.name!='posix' or os.geteuid()!=0:raise SystemExit('Run on the Linux appliance with sudo.')
    prior_active=run(['systemctl','is-active','pcga-compression.service'],stack,False).stdout.strip()=='active'
    prior_enabled=run(['systemctl','is-enabled','pcga-compression.service'],stack,False).stdout.strip()=='enabled'
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup=Path('/var/backups/pc-game-archive')/('v0.21.1-'+stamp);backup.mkdir(parents=True,mode=0o700)
    original={}
    for index,path in enumerate(updates):
        if path.is_symlink():raise ValueError('Refusing a symlinked install target: '+str(path))
        original[path]=(path.read_bytes(),path.stat().st_mode&0o777,(path.stat().st_uid,path.stat().st_gid)) if path.exists() else None
        if original[path]:(backup/str(index)).write_bytes(original[path][0])
    atomic(backup/'manifest.json',json.dumps([{'path':str(path),'backup':str(index) if original[path] else None,'mode':original[path][1] if original[path] else None,'owner':original[path][2] if original[path] else None} for index,path in enumerate(updates)]).encode(),0o600)
    restart=command+['up','-d','--no-deps','--no-build','--pull','never','--force-recreate','pcga-status']
    print('Backup:',backup)
    try:
        for path,(data,mode) in updates.items():atomic(path,data,mode,original[path][2] if original[path] else (0,0))
        run(['systemctl','daemon-reload'],stack);run(['systemctl','restart','pcga-control.service'],stack)
        run(['systemctl','enable','--now','pcga-compression.service'],stack);run(restart,stack)
        context=ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt')
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=context))
        for attempt in range(20):
            try:
                with opener.open('https://127.0.0.1:8443/api/status',timeout=15) as r:
                    if json.load(r).get('version')!=VERSION:raise ValueError('Portal did not load 0.21.1')
                request=urllib.request.Request('https://127.0.0.1:8443/api/control/action',data=b'{"action":"compression-state"}',headers={'Content-Type':'application/json'})
                with opener.open(request,timeout=20) as r:
                    status=json.load(r)
                    if not status.get('ok') or status.get('worker',{}).get('stale',True):raise ValueError('Compression worker unavailable')
                break
            except Exception:
                if attempt==19:raise
                time.sleep(2)
    except BaseException:
        run(['systemctl','stop','pcga-compression.service'],stack,False)
        for path,old in reversed(list(original.items())):
            if old:atomic(path,*old)
            else:path.unlink(missing_ok=True)
        run(['systemctl','daemon-reload'],stack)
        if not prior_enabled:run(['systemctl','disable','pcga-compression.service'],stack,False)
        if prior_active:run(['systemctl','start','pcga-compression.service'],stack,False)
        run(['systemctl','restart','pcga-control.service'],stack);run(restart,stack)
        print('Original stack restored. Backup:',backup);raise
    print('PCGA 0.21.1 installed and verified. Ingest defaults remain opt-in.')


if __name__=='__main__':main()
