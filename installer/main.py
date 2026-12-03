#!/usr/bin/env python3
"""Guided, checkpointed PCGA setup. --check is read-only; --apply changes the host."""
from __future__ import annotations
import argparse
import ast
import hashlib
import ipaddress
import json
import os
import re
from pathlib import Path
import platform
import pwd
import shlex
import shutil
import ssl
import socket
import subprocess
import sys
import time
import urllib.request

if __name__ == '__main__':
    sys.modules.setdefault('main', sys.modules[__name__])

ROOT = Path(__file__).resolve().parents[1]
TARGET = '0.22.4'
STACK = Path('/opt/pc-game-archive')
STATE = Path('/var/lib/pc-game-archive/installer')
VERSIONS = ['0.20.0', '0.21.0', '0.21.1', '0.21.2', '0.21.3', '0.21.4', '0.21.5', '0.21.6', '0.22.0', '0.22.1', '0.22.2', '0.22.3', TARGET]
BOOT_MARKER = '# ----- Start services --------------------------------------------------------'


class SetupError(Exception):
    pass


def read_version(path):
    if not path.exists():
        return None
    nodes = [n for n in ast.parse(path.read_text(encoding='utf-8')).body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'VERSION' for t in n.targets)]
    if len(nodes) != 1 or not isinstance(ast.literal_eval(nodes[0].value), str):
        raise SetupError('Installed portal has no recognized version declaration.')
    return ast.literal_eval(nodes[0].value)


def verify_sources(root=ROOT):
    manifest = json.loads((root/'installer/manifest.json').read_text())
    for name, expected in manifest['files'].items():
        path = root/name
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
            raise SetupError('Missing or unsafe installer source: '+name)
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise SetupError('Installer source checksum mismatch: '+name)
    return manifest


def package_path(version, root=ROOT):
    return root/('installer/payload/pc_game_archive_v'+version if version == '0.20.0' else 'pc_game_archive_v'+version)


def steps_for(version, fresh=False, root=ROOT):
    if fresh:
        stages = [{'id': 'bootstrap', 'from': None, 'to': '0.19.76', 'command': []}]
        start = 0
    else:
        if version not in VERSIONS:
            raise SetupError('Unsupported starting version '+str(version)+'. Use its documented migration; version guards are not bypassed.')
        stages = []
        start = VERSIONS.index(version)+1
    previous = '0.19.76' if fresh else version
    for version in VERSIONS[start:]:
        folder = package_path(version, root)
        command = ['python3', str(folder/'install.py')] if version == '0.21.0' else ['bash', str(folder/('upgrade_to_v'+version+'.sh'))]
        stages.append({'id': version, 'from': previous, 'to': version, 'command': command})
        previous = version
    return stages


def host_issues(args, version, *, system=None, machine=None, os_release=None, systemd=None):
    system = platform.system() if system is None else system
    machine = platform.machine() if machine is None else machine
    if os_release is None:
        os_release = dict(line.split('=', 1) for line in Path('/etc/os-release').read_text().splitlines() if '=' in line) if Path('/etc/os-release').exists() else {}
    systemd = Path('/run/systemd/system').is_dir() if systemd is None else systemd
    issues = []
    if system != 'Linux' or machine not in ('x86_64', 'amd64'):
        issues.append('This installer targets an x86-64 Linux host.')
    if os_release.get('ID', '').strip('"') != 'ubuntu' or os_release.get('VERSION_ID', '').strip('"') != '24.04':
        issues.append('Use Ubuntu 24.04 LTS; other hosts have not been validated for this bootstrap.')
    if not systemd:
        issues.append('A booted systemd host is required; a plain container is insufficient.')
    if not args.storage.is_absolute() or args.storage == Path('/') or not re.fullmatch(r'/[A-Za-z0-9_./-]+', str(args.storage)) or '..' in args.storage.parts:
        issues.append('Use an absolute storage path other than /, without spaces, parent traversal or shell/YAML characters.')
    if version is None and not args.experimental_fresh:
        issues.append('Fresh provisioning is experimental. Review its plan, then explicitly select --experimental-fresh.')
    if version is None and (STACK/'.env').exists() and not args.resume:
        issues.append('An unrecognized/partial stack exists. Use its matching --resume journal or recover it first.')
    if args.lan_ip:
        try:
            address=ipaddress.IPv4Address(args.lan_ip)
            if not any(address in ipaddress.IPv4Network(block) for block in ['10.0.0.0/8','172.16.0.0/12','192.168.0.0/16']):raise ValueError()
        except ValueError:issues.append('The reserved server address must be a private RFC1918 IPv4 address.')
    return issues


def resource_issues(args, fresh):
    issues = []
    if not fresh:
        saved_root = Path('/etc/pc-game-archive/archive-root')
        if saved_root.is_file() and Path(saved_root.read_text().strip()) != args.storage:
            issues.append('Storage differs from the installed archive root. Reuse its path; setup does not migrate libraries.')
        return issues
    if not args.resume and STACK.exists() and any(STACK.iterdir()):
        issues.append('The stack directory is not empty. Recover or migrate that installation instead of creating a new one over it.')
    if not args.resume and any(p.exists() for p in [STACK/'.env', Path('/usr/local/sbin/pcga-control')]):
        issues.append('An existing or partial appliance must use its supported upgrade/resume path.')
    existing = args.storage
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    if existing.exists() and shutil.disk_usage(existing).free < 20*1024**3:
        issues.append('The selected storage filesystem needs at least 20 GiB free for bootstrap headroom; content needs additional space.')
    if shutil.disk_usage('/').free < 20*1024**3:
        issues.append('The host filesystem needs at least 20 GiB free for packages and container-image headroom.')
    if not args.resume:
        ports = [8443,9443,8098,8096,8082]+([2283] if not args.no_immich else [])+([8081] if args.media_drive else [])
        for port in ports:
            with socket.socket() as probe:
                try:probe.bind(('0.0.0.0',port))
                except OSError:issues.append('Required fresh-install port is already occupied: '+str(port))
    return issues


def save_journal(data, state=STATE):
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    if state.is_symlink() or (state/'state.json').is_symlink():
        raise SetupError('Refusing a symlinked installer journal.')
    state.chmod(0o700)
    temp = state/'state.json.new'
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(data, stream, indent=2);stream.flush();os.fsync(stream.fileno())
        temp.replace(state/'state.json')
    finally:
        temp.unlink(missing_ok=True)


def load_journal(state=STATE):
    path = state/'state.json'
    if path.is_symlink():
        raise SetupError('Refusing a symlinked installer journal.')
    return json.loads(path.read_text()) if path.exists() else None


def settings(args):
    return {'storage': str(args.storage), 'admin_user': args.admin_user, 'gpu': args.gpu,
            'media_drives': args.media_drive, 'skip_nvidia_driver': args.skip_nvidia_driver,
            'lan_ip': args.lan_ip, 'enable_immich': not args.no_immich, 'target': TARGET}


def bootstrap_command(args, state=STATE, root=ROOT):
    source = (root/'pc_game_archive_v0.19.13/pc_game_archive_setup_v0.17.53-base.sh').read_text()
    if source.count(BOOT_MARKER) != 1:
        raise SetupError('Unrecognized bootstrap activation boundary.')
    release = 'RELEASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"'
    if source.count(release) != 1:
        raise SetupError('Unrecognized bootstrap component source.')
    source = source.replace(release, 'RELEASE_DIR='+shlex.quote(str(root/'installer/payload/bootstrap-0.19.76')), 1)
    # The historical base incorrectly couples the shared portal/control plane
    # to optical ripping. A fresh media/game-only host still needs both.
    portal_gate = 'chmod 0755 "$STACK_DIR/status/server.py"\n\nif [[ $ARM_CONFIG_CREATED -eq 1 ]]; then'
    if source.count(portal_gate) != 1:
        raise SetupError('Unrecognized shared portal provisioning boundary.')
    source = source.replace(portal_gate, 'chmod 0755 "$STACK_DIR/status/server.py"\n\nif [[ -f "$STACK_DIR/status/server.py" ]]; then', 1)
    # The old release stays immutable. Generate an owned fresh-install program
    # with a complete golden component overlay before any containers start.
    hook = 'python3 '+shlex.quote(str(root/'installer/provision.py'))+' seed --root '+shlex.quote(str(root))+' --journal '+shlex.quote(str(state/'state.json'))+'\n'
    source = source.replace(BOOT_MARKER, hook+BOOT_MARKER, 1)
    source += '\nif [[ "$REBOOT_REQUIRED" -eq 1 ]]; then cat /proc/sys/kernel/random/boot_id > '+shlex.quote(str(state/'reboot-needed'))+'; fi\n'
    path = state/'bootstrap.sh'
    path.write_text(source, encoding='utf-8', newline='\n');path.chmod(0o700)
    command = ['bash', str(path), '--storage', str(args.storage), '--admin-user', args.admin_user, '--gpu', args.gpu]
    if args.skip_nvidia_driver:
        command.append('--skip-nvidia-driver')
    if args.no_immich:
        command.append('--no-immich')
    if args.media_drive:
        for drive in args.media_drive:
            command += ['--media-drive', drive]
    else:
        command.append('--no-media-ripper')
    return command


def archive_api(operation, **payload):
    context = ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt')
    body = json.dumps(dict(payload, action='archive-'+operation)).encode()
    req = urllib.request.Request('https://127.0.0.1:8443/api/control/action', data=body, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, context=context, timeout=30) as response:
        data = json.load(response)
    if data.get('ok') is not True:
        raise SetupError('Archive API did not accept '+operation)
    return data


def pause_archive(data, persist, api=archive_api, sleeper=time.sleep):
    snapshot = api('state')
    data['review_archive_ids'] = sorted(set(data.get('review_archive_ids', [])) | {job['id'] for job in snapshot.get('jobs', []) if job['state']=='review'})
    ids = [job['id'] for job in snapshot.get('jobs', []) if job['state'] in ('queued', 'running')]
    data['paused_archive_ids'] = sorted(set(data.get('paused_archive_ids', [])) | set(ids));persist(data)
    for identifier in ids:
        api('cancel', id=identifier)
    for _ in range(90):
        active = [j for j in api('state').get('jobs', []) if j['id'] in ids and j['state'] in ('queued', 'running')]
        if not active:
            return
        sleeper(2)
    raise SetupError('Archive jobs have not reached a checkpoint. Staging is retained; rerun with --resume after they pause.')


def resume_archive(data, persist, api=archive_api):
    retained = []
    for identifier in data.get('paused_archive_ids', []):
        try:
            job = api('state', id=identifier).get('job') or {}
            if job.get('state') == 'paused':
                api('retry', id=identifier)
        except Exception:
            retained.append(identifier)
            print('Archive job retained; resume it in the portal:', identifier, flush=True)
    data['paused_archive_ids'] = retained;persist(data)
    if data.get('review_archive_ids'):
        try:
            current = api('state')
            if current.get('worker',{}).get('version') == TARGET:
                for identifier in data['review_archive_ids']:
                    job=api('state',id=identifier).get('job') or {}
                    if job.get('state')=='review':api('retry',id=identifier)
                data['review_archive_ids']=[];persist(data)
        except Exception:
            print('Retained review items can be rechecked in the portal.', flush=True)


def health(version):
    context = ssl.create_default_context(cafile='/etc/pc-game-archive/tls/pcga-ca.crt')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
    for attempt in range(30):
        try:
            with opener.open('https://127.0.0.1:8443/api/status', timeout=15) as response:
                if json.load(response).get('version') != version:
                    raise SetupError('Portal health version does not match '+version)
            if version == TARGET:
                for action, worker_version in [('compression-state','0.21.3'),('archive-state',TARGET)]:
                    req=urllib.request.Request('https://127.0.0.1:8443/api/control/action',data=json.dumps({'action':action}).encode(),headers={'Content-Type':'application/json'})
                    with opener.open(req,timeout=20) as response:data=json.load(response)
                    if not data.get('ok') or data.get('worker',{}).get('version') != worker_version or data.get('worker',{}).get('stale',False):
                        raise SetupError('A background worker did not pass activation checks: '+action)
            return
        except Exception:
            if attempt == 29:
                raise SetupError('Portal activation could not be verified. Inspect the stage log; rerun with --resume.') from None
            time.sleep(2)


def execute(args, version, *, runner=None, verify=health, state=STATE, root=ROOT):
    import fcntl
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    if state.is_symlink():
        raise SetupError('Refusing a symlinked installer state directory.')
    with (state/'install.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SetupError('Another PCGA installation is already running.') from None
        data = load_journal(state)
        if data and data.get('status') != 'complete':
            if not args.resume:
                raise SetupError('An unfinished setup exists. Review its private logs and rerun with --resume.')
            if data['settings'] != settings(args):
                raise SetupError('Resume options differ from the saved plan. Reuse the same storage/admin/GPU/drive choices.')
            if data.get('source_manifest') != hashlib.sha256((root/'installer/manifest.json').read_bytes()).hexdigest():
                raise SetupError('Installer sources changed since setup began. Resume from the original checkout/bundle.')
        else:
            data = {'target': TARGET, 'fresh': version is None, 'start_version': version,
                    'settings': settings(args), 'completed': [], 'status': 'running', 'paused_archive_ids': [],
                    'source_manifest':hashlib.sha256((root/'installer/manifest.json').read_bytes()).hexdigest()}
        persist = lambda value: save_journal(value, state)
        persist(data)
        stages = steps_for(data['start_version'], data['fresh'], root)
        try:
            for index, stage in enumerate(stages, 1):
                if stage['id'] in data['completed']:
                    continue
                actual = read_version(STACK/'status/server.py')
                allowed = {stage['from'], stage['to']}
                if stage['id'] == 'bootstrap':
                    allowed |= {None, '0.17.53'}
                    reboot = state/'reboot-needed'
                    if reboot.exists():
                        if reboot.read_text().strip() == Path('/proc/sys/kernel/random/boot_id').read_text().strip():
                            raise SetupError('Reboot this host to activate the driver, then resume setup.')
                        reboot.unlink()
                if actual not in allowed:
                    raise SetupError('Installed version changed outside this plan: '+str(actual))
                data.update(status='running', active_stage=stage['id']);persist(data)
                print(f'[{index}/{len(stages)}] Installing {stage["to"]}…', flush=True)
                if stage['to'] in ('0.22.1', '0.22.4'):
                    pause_archive(data, persist)
                command = bootstrap_command(args, state, root) if stage['id'] == 'bootstrap' else stage['command']
                if stage['id'] == '0.20.0' and args.lan_ip:
                    command += ['--lan-ip', args.lan_ip]
                log_path = state/('stage-'+stage['id']+'.log')
                if runner:
                    result = runner(command, log_path)
                else:
                    with log_path.open('a') as output:
                        log_path.chmod(0o600)
                        result = subprocess.run(command, cwd=root, stdout=output, stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1')).returncode
                if result:
                    raise SetupError('Stage '+stage['id']+' failed. Private log: '+str(log_path)+'. Fix the reported issue, then rerun with --resume.')
                if stage['id'] == 'bootstrap' and (state/'reboot-needed').exists():
                    raise SetupError('Driver installation requires a reboot. Reboot this host, then resume setup with the same checkout.')
                verify(stage['to'])
                data['completed'].append(stage['id']);persist(data)
                print('  Verified '+stage['to'], flush=True)
            verify(TARGET)
            data.update(status='complete', active_stage=None);persist(data)
        except BaseException:
            data['status'] = 'incomplete';persist(data)
            raise
        finally:
            resume_archive(data, persist)
    print('PCGA '+TARGET+' is active. Open the HTTPS portal; install its public CA on each client. Account and firmware configuration remain explicit.', flush=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--check', '--plan', action='store_true', help='Verify sources and show a read-only host/upgrade plan')
    p.add_argument('--apply', action='store_true', help='Apply the reviewed plan')
    p.add_argument('--yes', action='store_true', help='Confirm the installation plan non-interactively')
    p.add_argument('--resume', action='store_true', help='Continue the saved incomplete plan with the same options')
    p.add_argument('--experimental-fresh', action='store_true', help='Explicitly enable the fresh-host bootstrap preview')
    p.add_argument('--storage', type=Path, default=Path('/srv/pc-game-archive'))
    p.add_argument('--admin-user', default=os.environ.get('SUDO_USER') or os.environ.get('USER') or '')
    p.add_argument('--gpu', choices=['auto', 'amd', 'intel', 'nvidia', 'none'], default='auto')
    p.add_argument('--media-drive', action='append', default=[])
    p.add_argument('--skip-nvidia-driver', action='store_true')
    p.add_argument('--lan-ip', help='Private reserved server IPv4 address for 0.20.0 provisioning')
    p.add_argument('--no-immich', action='store_true', help='Omit the optional photo service during a fresh install')
    p.add_argument('--web', action='store_true', help='Open the separate local web setup service')
    p.add_argument('--setup-port', type=int, default=8787, help='Loopback web setup port (default 8787)')
    return p


def main():
    if sys.version_info < (3, 11):
        raise SetupError('Python 3.11 or newer is required.')
    args = parser().parse_args()
    if args.check and args.apply:
        raise SetupError('Choose either --check or --apply.')
    print('Checking bundled source checksums…', flush=True)
    verify_sources()
    version = read_version(STACK/'status/server.py')
    if args.web:
        if args.check or args.apply:
            raise SetupError('--web is a setup session; use --check separately for a read-only CLI report.')
        if os.geteuid() != 0:
            os.execvp('sudo', ['sudo', '--', sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]])
        from setup_worker import launch
        launch(args)
        return
    if args.resume and os.geteuid() != 0 and not args.check:
        # Private journal options are read only after elevation. Resume does not
        # ask the user to recreate a long list of flags from memory.
        os.execvp('sudo', ['sudo', '--', sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]])
    if args.resume and os.geteuid() == 0:
        saved = load_journal()
        if not saved:
            raise SetupError('There is no saved installation to resume.')
        config = saved['settings']
        args.storage = Path(config['storage']);args.admin_user = config['admin_user'];args.gpu = config['gpu']
        args.media_drive = config['media_drives'];args.skip_nvidia_driver = config['skip_nvidia_driver'];args.lan_ip = config['lan_ip']
        args.no_immich = not config.get('enable_immich', True)
        args.experimental_fresh = saved['fresh']
    interactive = not args.check and not args.apply and sys.stdin.isatty()
    if interactive and version is None:
        print('Fresh setup preview: provisions host packages, services and a local CA. No disks are formatted.')
        args.storage = Path(input('Library storage [/srv/pc-game-archive]: ').strip() or str(args.storage))
        args.admin_user = input('Regular administrator ['+args.admin_user+']: ').strip() or args.admin_user
        args.gpu = input('GPU auto/amd/intel/nvidia/none ['+args.gpu+']: ').strip() or args.gpu
        if args.gpu not in ('auto', 'amd', 'intel', 'nvidia', 'none'):
            raise SetupError('Unrecognized GPU selection.')
    issues = host_issues(args, version)
    issues += resource_issues(args, version is None)
    if version is not None and version not in VERSIONS and not args.resume:
        issues.append('This installed version is outside the supported automatic upgrade path.')
    if args.admin_user in ('', 'root'):
        issues.append('Select a regular administrator with --admin-user.')
    else:
        try: pwd.getpwnam(args.admin_user)
        except KeyError: issues.append('The selected administrator account does not exist.')
    for drive in args.media_drive:
        if not drive.startswith('/dev/sr') or not Path(drive).exists():
            issues.append('Optical drive is not an existing /dev/srN device: '+drive)
    try: stages = steps_for(saved['start_version'], saved['fresh']) if args.resume and os.geteuid()==0 else steps_for(version, version is None)
    except SetupError: stages = []
    print(json.dumps({'current_version': version, 'target': TARGET, 'storage': str(args.storage),
                      'stages': [s['to'] for s in stages], 'issues': issues,
                      'fresh_status': 'experimental; no fresh-VM/hardware activation has been performed'}, indent=2))
    if args.check:
        if issues: raise SetupError('Preflight found the issues above; no host changes were made.')
        return
    if issues:
        raise SetupError('Resolve the preflight issues before applying setup.')
    if not args.yes:
        if not sys.stdin.isatty() or input('Apply this plan? Type INSTALL to continue: ').strip() != 'INSTALL':
            raise SetupError('Setup was not confirmed; no host changes were made.')
    if os.geteuid() != 0:
        forwarded = [arg for arg in sys.argv[1:] if arg not in ('--check', '--plan')]
        forwarded += ['--apply', '--yes', '--storage', str(args.storage), '--admin-user', args.admin_user, '--gpu', args.gpu]
        os.execvp('sudo', ['sudo', '--', sys.executable, str(Path(__file__).resolve()), *forwarded])
    execute(args, version)


if __name__ == '__main__':
    try:
        main()
    except (SetupError, OSError, ValueError) as error:
        print('PCGA setup: '+str(error), file=sys.stderr)
        sys.exit(1)
