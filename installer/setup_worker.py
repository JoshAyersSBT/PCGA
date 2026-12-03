#!/usr/bin/env python3
"""Privileged setup worker. Local Unix RPC; the web service runs as the operator."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import pwd
import secrets
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import time

import main as engine
from setup_schema import validate_preferences, cli_arguments

MAX_RPC = 65536


class Coordinator:
    def __init__(self, defaults, *, allow_fresh=False, execute=engine.execute):
        self.defaults = defaults
        self.allow_fresh = allow_fresh
        self.execute = execute
        self.lock = threading.Lock()
        self.active = False
        self.result = {'phase':'preferences', 'detail':'Choose preferences, then check the installation plan.'}
        self.plan = None
        self.users = [u.pw_name for u in pwd.getpwall() if 1000 <= u.pw_uid < 65534 and u.pw_shell not in ('/usr/sbin/nologin', '/bin/false')]
        self.drives = sorted('/dev/'+p.name for p in Path('/sys/class/block').glob('sr*'))

    def state(self):
        data = dict(self.result, active=self.active)
        try:
            journal = engine.load_journal()
            if journal:
                stages = engine.steps_for(journal['start_version'], journal['fresh'])
                data.update(completed=len(journal.get('completed', [])), total=len(stages), stage=journal.get('active_stage'))
                if not self.active and journal.get('status') in ('incomplete', 'running'):
                    data['can_resume'] = True
                elif not self.active and journal.get('status') == 'complete':
                    data.update(phase='complete', detail='The saved installation passed its activation checks. Continue configuration in the PCGA portal.')
        except (OSError, ValueError):
            data['detail'] = 'The private setup journal needs operator attention.'
        return data

    def dispatch(self, request):
        if not isinstance(request, dict) or set(request)-{'operation', 'preferences', 'plan_id'}:
            return {'ok':False, 'detail':'Unknown setup request fields.'}
        operation = request.get('operation')
        allowed={'state':{'operation'},'plan':{'operation','preferences'},'install':{'operation','plan_id'},'resume':{'operation'}}
        if operation not in allowed or set(request)-allowed[operation]:
            return {'ok':False,'detail':'Unknown fields for this setup operation.'}
        if operation == 'state':
            return {'ok':True, 'state':self.state(), 'users':self.users, 'drives':self.drives,
                    'defaults':self.defaults, 'target':engine.TARGET, 'current_version':engine.read_version(engine.STACK/'status/server.py')}
        if operation == 'plan':
            if self.active:
                return {'ok':False, 'detail':'Installation is already running.'}
            preferences, errors = validate_preferences(request.get('preferences'), users=self.users, drives=self.drives)
            if errors:
                return {'ok':False, 'errors':errors, 'detail':'Check the highlighted preferences.'}
            args = engine.parser().parse_args(cli_arguments(preferences))
            args.experimental_fresh = self.allow_fresh
            version = engine.read_version(engine.STACK/'status/server.py')
            issues = engine.host_issues(args, version)
            issues += engine.resource_issues(args, version is None)
            try:
                stages = engine.steps_for(version, version is None)
                engine.verify_sources()
            except (engine.SetupError, OSError, ValueError) as error:
                stages = [];issues.append(str(error))
            identifier = secrets.token_urlsafe(24)
            self.plan = {'id':identifier, 'preferences':preferences, 'version':version, 'created':time.monotonic(), 'issues':issues,
                         'manifest_sha':hashlib.sha256((engine.ROOT/'installer/manifest.json').read_bytes()).hexdigest()}
            return {'ok':not bool(issues), 'plan_id':identifier, 'issues':issues, 'target':engine.TARGET,
                    'stages':[s['to'] for s in stages], 'preferences':preferences,
                    'detail':'Ready for review.' if not issues else 'Resolve these host requirements before installing.'}
        if operation not in ('install', 'resume'):
            return {'ok':False, 'detail':'Unsupported setup operation.'}
        with self.lock:
            if self.active:
                return {'ok':True, 'state':self.state(), 'already_running':True}
            if operation == 'resume':
                saved = engine.load_journal()
                if not saved or saved.get('status') not in ('incomplete', 'running'):
                    return {'ok':False, 'detail':'No incomplete setup is available to resume.'}
                preferences = {key:value for key,value in saved['settings'].items() if key in {'storage','admin_user','gpu','media_drives','enable_immich','lan_ip','skip_nvidia_driver'}}
                preferences['lan_ip'] = preferences.get('lan_ip') or ''
                args = engine.parser().parse_args(cli_arguments(preferences)+['--resume'])
                version = engine.read_version(engine.STACK/'status/server.py')
                if engine.host_issues(args, version):
                    return {'ok':False,'detail':'The host requirements changed. Review setup from the server terminal.'}
            else:
                if not self.plan or request.get('plan_id') != self.plan['id'] or self.plan['issues'] or time.monotonic()-self.plan['created'] > 900:
                    return {'ok':False, 'detail':'Check the plan again before installing.'}
                version = engine.read_version(engine.STACK/'status/server.py')
                if version != self.plan['version']:
                    return {'ok':False, 'detail':'The installed version changed. Check the plan again.'}
                if self.plan['manifest_sha'] != hashlib.sha256((engine.ROOT/'installer/manifest.json').read_bytes()).hexdigest():
                    return {'ok':False,'detail':'The installer sources changed. Check the plan again.'}
                args = engine.parser().parse_args(cli_arguments(self.plan['preferences']))
            engine.verify_sources()
            self.active = True
            self.result = {'phase':'installing', 'detail':'Installing the reviewed plan. This continues if you close the browser.'}
            thread = threading.Thread(target=self.run, args=(args, version), daemon=False)
            thread.start()
        return {'ok':True, 'state':self.state()}

    def run(self, args, version):
        try:
            self.execute(args, version)
            self.result = {'phase':'complete', 'detail':'PCGA activation checks passed. Open its HTTPS portal and complete account, certificate and library configuration.'}
        except Exception as error:
            self.result = {'phase':'needs_attention', 'detail':str(error)}
        finally:
            self.active = False


class WorkerServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


class RpcHandler(socketserver.StreamRequestHandler):
    def handle(self):
        _, uid, _ = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
        if uid != self.server.operator_uid:
            return
        self.request.settimeout(40)
        raw = self.rfile.readline(MAX_RPC+1)
        if len(raw) > MAX_RPC or not raw.endswith(b'\n'):
            return
        try:
            result = self.server.coordinator.dispatch(json.loads(raw))
        except Exception:
            result = {'ok':False, 'detail':'Setup could not complete that request. Check the server terminal.'}
        self.wfile.write(json.dumps(result).encode()+b'\n')


def launch(args):
    if not 1024 <= args.setup_port <= 65535:
        raise engine.SetupError('Choose a setup port from 1024 to 65535.')
    operator = pwd.getpwnam(args.admin_user)
    if operator.pw_uid == 0:
        raise engine.SetupError('The setup web app must run as a regular administrator, not root.')
    with socket.socket() as probe:
        try:probe.bind(('127.0.0.1',args.setup_port))
        except OSError:raise engine.SetupError('The setup port is occupied. Choose another --setup-port.') from None
    # A per-session root-owned directory makes stale sockets and symlink
    # replacement distinct from an authorized new setup session.
    import tempfile
    session = Path(tempfile.mkdtemp(prefix='pcga-setup-', dir='/run'))
    os.chown(session, 0, operator.pw_gid);session.chmod(0o710)
    socket_path = session/'worker.sock'
    defaults = {'storage':str(args.storage), 'admin_user':args.admin_user, 'gpu':args.gpu,
                'media_drives':args.media_drive, 'enable_immich':not args.no_immich,
                'lan_ip':args.lan_ip or '', 'skip_nvidia_driver':args.skip_nvidia_driver}
    installed_root=Path('/etc/pc-game-archive/archive-root')
    if engine.read_version(engine.STACK/'status/server.py') is not None and installed_root.is_file():
        defaults['storage']=installed_root.read_text().strip()
    server = WorkerServer(str(socket_path), RpcHandler)
    server.operator_uid = operator.pw_uid;server.coordinator = Coordinator(defaults, allow_fresh=args.experimental_fresh)
    os.chown(socket_path, operator.pw_uid, operator.pw_gid);socket_path.chmod(0o600)
    thread = threading.Thread(target=server.serve_forever, daemon=True);thread.start()
    token = secrets.token_urlsafe(32)
    config = session/'web.json'
    config.write_text(json.dumps({'socket':str(socket_path), 'port':args.setup_port, 'token':token}))
    os.chown(config, operator.pw_uid, operator.pw_gid);config.chmod(0o600)
    process = None
    try:
        process = subprocess.Popen([sys.executable, str(engine.ROOT/'installer/setup_web.py'), '--config', str(config)],
                                   user=operator.pw_uid, group=operator.pw_gid, extra_groups=[])
        print(f'PCGA setup: http://127.0.0.1:{args.setup_port}/?token={token}', flush=True)
        print(f'For SSH access, forward this port: ssh -L {args.setup_port}:127.0.0.1:{args.setup_port} {args.admin_user}@SERVER', flush=True)
        print('The web app runs as '+args.admin_user+'; a separate local worker performs installation. Keep this terminal open.', flush=True)
        if process.wait() != 0:
            raise engine.SetupError('The setup web service exited. Use a checkout readable by the selected administrator and an available setup port.')
    finally:
        if process and process.poll() is None:
            process.terminate();process.wait(timeout=10)
        while server.coordinator.active:
            print('Finishing the active install stage before stopping the setup worker…', flush=True)
            time.sleep(5)
        server.shutdown();server.server_close()
        config.unlink(missing_ok=True);socket_path.unlink(missing_ok=True);session.rmdir()
