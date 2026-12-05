"""Shared file-transfer telemetry; transfer and verification rules stay in their owners."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import re
import select
import subprocess
import time
import uuid

STATE = Path('/var/lib/pc-game-archive/storage-activity')
CURRENT = ContextVar('storage_activity', default=None)
TERMINAL = {'complete', 'error', 'interrupted'}


def identity(pid):
    try:
        raw = Path('/proc/' + str(int(pid)) + '/stat').read_text()
        fields = raw[raw.rfind(')') + 2:].split()
        if fields[0] == 'Z':
            return None
        return Path('/proc/sys/kernel/random/boot_id').read_text().strip() + ':' + fields[19]
    except (OSError, ValueError, TypeError, IndexError):
        return None


def save(data):
    STATE.mkdir(parents=True, exist_ok=True, mode=0o755)
    path = STATE / (data['id'] + '.json')
    tmp = STATE / (data['id'] + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with tmp.open('x', encoding='utf-8') as out:
            os.chmod(tmp, 0o644)
            json.dump(data, out)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


class Activity:
    def __init__(self, kind, source=''):
        now = time.time()
        self.data = dict(id=uuid.uuid4().hex, kind=kind, pid=os.getpid(),
                         identity=identity(os.getpid()), started_at=now, updated_at=now,
                         state='waiting', phase='waiting', current_file=str(source),
                         percent=None, bytes_done=0, bytes_total=None, detail='Waiting for storage lock')
        self.last_write = 0

    def update(self, force=False, **values):
        changed = any(self.data.get(k) != values.get(k) for k in ('phase', 'current_file') if k in values)
        self.data.update(values, updated_at=time.time())
        if force or changed or time.monotonic() - self.last_write >= 1:
            self.last_write = time.monotonic()
            # Telemetry failures must never change copying or deletion decisions.
            try:
                save(self.data)
            except OSError:
                pass


def emit(**values):
    activity = CURRENT.get()
    if activity:
        activity.update(**values)


@contextmanager
def tracking(kind, source=''):
    if CURRENT.get() is not None:
        yield CURRENT.get()
        return
    activity = Activity(kind, source)
    token = CURRENT.set(activity)
    activity.update(force=True)
    try:
        yield activity
    except BaseException as exc:
        activity.update(force=True, state='error' if isinstance(exc, Exception) else 'interrupted',
                        phase='error', percent=None, detail=str(exc)[:700] or type(exc).__name__, finished_at=time.time())
        raise
    finally:
        CURRENT.reset(token)


def finish(result):
    ok = result.get('ok', False)
    emit(force=True, state='complete' if ok else 'error', phase='complete' if ok else 'error',
         percent=100 if ok else None, detail=result.get('detail') or result.get('error') or ('Completed' if ok else 'Failed'),
         finished_at=time.time())


def tracked(kind):
    def decorate(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            with tracking(kind, args[1] if len(args) > 1 else kwargs.get('source', '')):
                result = fn(*args, **kwargs)
                finish(result)
                return result
        return wrapper
    return decorate


def digest(path):
    path = Path(path)
    total = path.stat().st_size
    emit(state='running', phase='verifying', current_file=str(path), percent=0 if total else None,
         bytes_done=0, bytes_total=total, detail='Verifying checksum')
    done = 0
    h = hashlib.sha256()
    with open_read(path) as stream:
        for chunk in iter(lambda: stream.read(4 << 20), b''):
            h.update(chunk)
            done += len(chunk)
            emit(bytes_done=done, percent=min(100, done * 100 / total) if total else None)
    return h.hexdigest()


def copy_stream(inp, out, length=4 << 20):
    total = os.fstat(inp.fileno()).st_size
    emit(state='running', phase='copying', current_file=str(inp.name), percent=0 if total else None,
         bytes_done=0, bytes_total=total, detail='Backing up original to NAS')
    done = 0
    for chunk in iter(lambda: inp.read(length), b''):
        out.write(chunk)
        done += len(chunk)
        emit(bytes_done=done, percent=min(100, done * 100 / total) if total else None)


def rsync_one(src, dest):
    """Keep library-level rsync semantics, including hard links and partial files."""
    dest.mkdir(parents=True, exist_ok=True)
    emit(state='running', phase='scanning', current_file='', percent=None,
         bytes_done=0, bytes_total=None, detail='Scanning ' + src.name)
    cmd = ['rsync', '-aH', '--partial', '--stats', '--protect-args', '--exclude', 'PCGA-NAS/',
           '--open-noatime', '--progress', '--outbuf=L', '--out-format=PCGA-FILE:%n', str(src) + '/', str(dest) + '/']
    tail = ''
    pending = b''
    started = time.monotonic()
    progress = re.compile(r'^\s*([\d,]+)\s+(\d+)%\s+')
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
        try:
            while True:
                if time.monotonic() - started > 86400:
                    raise TimeoutError('NAS library copy exceeded 24 hours')
                if not select.select([process.stdout], [], [], 1)[0]:
                    emit()
                    continue
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk:
                    break
                pending += chunk
                parts = re.split(b'[\r\n]', pending)
                pending = parts.pop()
                for raw in parts:
                    line = raw.decode('utf-8', 'replace')
                    tail = (tail + '\n' + line)[-6000:]
                    if line.startswith('PCGA-FILE:'):
                        name = line.removeprefix('PCGA-FILE:')
                        emit(state='running', phase='copying', current_file=name, percent=None,
                             bytes_done=0, bytes_total=None, detail='Mirroring ' + src.name + ' to NAS')
                    elif match := progress.match(line):
                        done, percent = int(match[1].replace(',', '')), int(match[2])
                        emit(bytes_done=done, percent=percent,
                             bytes_total=round(done * 100 / percent) if percent else None)
                if len(pending) > 65536:
                    pending = pending[-65536:]
            code = process.wait(timeout=10)
            return code == 0, (tail + '\n' + pending.decode('utf-8', 'replace'))[-6000:]
        except BaseException:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            raise


def legacy_jobs(existing):
    """Show a pre-update copy without restarting it or inventing a percentage."""
    units = ['pcga-nas-manual-sync.service', 'pcga-nas-manual-offload.service',
             'pcga-nas-manual-archive.service', 'pcga-nas-sync.service']
    result = subprocess.run(['systemctl', 'show', *units, '--property=Id,MainPID,ActiveState'],
                            capture_output=True, text=True, timeout=5)
    for block in result.stdout.strip().split('\n\n'):
        fields = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
        pid = int(fields.get('MainPID') or 0)
        if fields.get('ActiveState') != 'active' or not pid or any(not j.get('legacy') and j.get('pid') == pid and j.get('identity') == identity(pid) for j in existing):
            continue
        ident = identity(pid)
        if not ident:
            continue
        unit = fields.get('Id', '')
        kind = 'nas-archive' if 'archive' in unit else 'nas-offload' if 'offload' in unit else 'nas-sync'
        if unit == 'pcga-nas-sync.service':
            try:
                cfg = json.loads(Path('/etc/pc-game-archive/appliance.json').read_text())
                if cfg.get('nas', {}).get('mode') == 'offload':kind = 'nas-offload'
            except (OSError, ValueError):
                pass
        key = 'legacy-' + str(pid) + '-' + ident.split(':')[-1]
        prior = next((j for j in existing if j['id'] == key), None)
        uptime = float(Path('/proc/uptime').read_text().split()[0])
        started = time.time() - uptime + int(ident.split(':')[-1]) / os.sysconf('SC_CLK_TCK')
        data = prior or dict(id=key, kind=kind, pid=pid, identity=ident, legacy=True, started_at=started)
        data.update(state='running', phase='copying', current_file='', percent=None,
                    updated_at=time.time(), detail='Job is running. Detailed file progress is available for newly started jobs.')
        try:
            save(data)
        except OSError:
            pass
        if prior is None:existing.append(data)


def collect():
    jobs = []
    if STATE.exists():
        for path in sorted(STATE.glob('*.json'), key=lambda p: p.stat().st_mtime, reverse=True)[:200]:
            try:
                if not path.is_symlink():
                    data = json.loads(path.read_text())
                    if isinstance(data, dict) and isinstance(data.get('id'), str) and re.fullmatch(r'[a-zA-Z0-9-]{1,100}', data['id']) and data.get('state') and data.get('identity') and isinstance(data.get('pid'), int):
                        jobs.append(data)
            except (OSError, ValueError):
                pass
    try:
        legacy_jobs(jobs)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    out = []
    for data in jobs:
        if data['state'] not in TERMINAL and identity(data.get('pid')) != data.get('identity'):
            if data.get('legacy'):
                try:
                    state = json.loads(Path('/var/lib/pc-game-archive/nas/state.json').read_text())
                    key = 'last_offload_at' if data['kind'] in {'nas-offload','nas-archive'} else 'last_sync_at'
                    clean = not state.get('last_offload_errors') if key == 'last_offload_at' else state.get('last_sync_ok')
                    if state.get(key, 0) >= data['started_at'] and clean:
                        data.update(state='complete', phase='complete', percent=100, finished_at=state[key], detail='NAS job completed.')
                except (OSError, ValueError):
                    pass
            if data['state'] not in TERMINAL:
                data.update(state='interrupted', phase='error', percent=None, finished_at=time.time(), detail='Job stopped before reporting completion. Check NAS job logs.')
            try:
                save(data)
            except OSError:
                pass
        if data['state'] not in TERMINAL or time.time() - data.get('finished_at', data['updated_at']) <= 600:
            data['stalled'] = data['state'] not in TERMINAL and time.time() - data['updated_at'] > 30
            out.append(data)
    # An already-running retention worker may still have the old tier module loaded.
    try:
        retention = json.loads(Path('/var/lib/pc-game-archive/compression-retention/state.json').read_text())
        for key, item in retention.get('items', {}).items():
            state = item.get('state')
            if state not in {'backing_up', 'verifying', 'offloaded', 'retained'}:continue
            if time.time() - item.get('updated_at', 0) > 600:continue
            source = item.get('source', '')
            if any(j.get('kind') == 'original-offload' and (not j.get('current_file') or j.get('current_file','').endswith(source)) for j in out):continue
            terminal = state in {'offloaded','retained'}
            out.append(dict(id='retention-'+key,kind='original-offload',current_file=source,
                state='complete' if state=='offloaded' else 'error' if state=='retained' else 'running',
                phase='verifying' if state=='verifying' else 'copying',percent=100 if state=='offloaded' else None,
                detail=item.get('detail',''),updated_at=item['updated_at'],finished_at=item['updated_at'] if terminal else None))
    except (OSError, ValueError, TypeError):
        pass
    return dict(ok=True, version='0.22.7', generated_at=time.time(), jobs=sorted(out,key=lambda j:j.get('updated_at',0),reverse=True))


def open_read(path):
    descriptor=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NOATIME)
    return os.fdopen(descriptor,"rb")
