"""Cold-file offload: filter before transfer, verify, then reclaim one file at a time."""
from contextlib import contextmanager
import fcntl
import hashlib
import importlib.machinery
import importlib.util
import json
import math
import os
from pathlib import Path
import stat
import time
import storage_activity as activity


def protected(st, cfg, now=None):
    now=time.time() if now is None else now
    if not stat.S_ISREG(st.st_mode):return 'not_regular'
    if not all(math.isfinite(value) and value>0 and value<=now for value in (st.st_mtime,st.st_atime)):
        return 'unknown_time'
    if now-st.st_mtime < cfg['min_age_days']*86400:return 'modified_recently'
    if now-st.st_atime < cfg['min_access_age_days']*86400:return 'accessed_recently'
    return None


def available(root):
    value=os.statvfs(root)
    return max(0,value.f_bavail*value.f_frsize)


def fingerprint(st):
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns


def regular(path,boundary):
    if not path.is_relative_to(boundary):raise ValueError('Path outside managed library')
    for node in [path,*path.parents]:
        if node.is_symlink():raise ValueError('Symlink refused')
        if node==boundary:break
    value=path.lstat()
    if not stat.S_ISREG(value.st_mode):raise ValueError('Not a regular file')
    return value


@contextmanager
def source_guard(root,relative):
    """Use the encoder's source/storage locks without reversing its blocking order."""
    cold=root/'media/cold-archive';directory=cold/'.encode-locks'
    if cold.is_symlink() or directory.is_symlink():raise ValueError('Symlinked lock directory')
    directory.mkdir(parents=True,exist_ok=True)
    handles=[]
    try:
        for path,mode in [(directory/(hashlib.sha256(str(relative).encode()).hexdigest()+'.lock'),fcntl.LOCK_EX),
                          (cold/'.pcga-media-storage.lock',fcntl.LOCK_SH)]:
            descriptor=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
            handle=os.fdopen(descriptor,'a+');handles.append(handle)
            fcntl.flock(handle,mode|fcntl.LOCK_NB)
        yield
    finally:
        for handle in reversed(handles):handle.close()


def endpoint(g,c):
    if not g['mounted']():raise ValueError('NAS unmounted; local file retained')
    p=g['run'](['findmnt','--json','--mountpoint',str(g['MOUNT']),'-o','SOURCE,FSTYPE,TARGET'],timeout=10)
    files=json.loads(p.stdout).get('filesystems',[])
    if p.returncode or len(files)!=1 or files[0]['source']!=g['remote_spec'](c):raise ValueError('NAS endpoint mismatch; local file retained')
    return files[0]['source'],files[0]['fstype'],os.stat(g['MOUNT']).st_dev


def load_tier():
    path='/usr/local/sbin/pcga-low-loss-tier'
    spec=importlib.util.spec_from_loader('offload_copy_tier',importlib.machinery.SourceFileLoader('offload_copy_tier',path))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def check_policy(g,c,st,lib):
    current=g['cfg']()
    keys=('protocol','host','share','base_dir','mode','enabled','min_age_days','min_access_age_days','libraries','local_reserve_gib')
    if any(current.get(key)!=c.get(key) for key in keys):raise ValueError('NAS policy changed; remaining local files retained')
    if not current['enabled'] or current['mode']!='offload' or lib not in current['libraries']:
        raise ValueError('Offload no longer enabled for this library')
    return protected(st,current)


def offload(c,force,g):
    if not c['enabled'] or c['mode']!='offload':return dict(ok=False,detail='Select enabled Smart offload before removing local copies.')
    root=g['archive_root']();library=root/'media/library';reserve=c['local_reserve_gib']*1024**3
    before=available(root);counts={};candidates=[]
    def skipped(reason,size=0):
        record=counts.setdefault(reason,{'files':0,'bytes':0});record['files']+=1;record['bytes']+=size
    # noatime cannot tell whether a file was recently used: fail closed.
    mount=g['run'](['findmnt','--json','--target',str(library),'-o','OPTIONS'],timeout=10)
    try:options=json.loads(mount.stdout)['filesystems'][0]['options'].split(',')
    except (ValueError,KeyError,IndexError):return dict(ok=False,detail='Cannot verify access-time tracking; local files retained.')
    if 'noatime' in options:return dict(ok=False,detail='Local filesystem uses noatime; recent access cannot be verified. Local files retained.')
    for lib in c['libraries']:
        base=root/g['LIBRARY_REL'][lib]
        if base.is_symlink():continue
        for parent,dirs,names in os.walk(base,followlinks=False):
            dirs[:]=[d for d in dirs if d!='PCGA-NAS' and not (Path(parent)/d).is_symlink()]
            for name in names:
                src=Path(parent)/name
                try:
                    st=regular(src,library);reason=protected(st,c)
                    if reason:skipped(reason,st.st_size);continue
                    candidates.append((st.st_mtime,src,lib))
                except (OSError,ValueError):skipped('unreadable_or_symlink')
    deleted=0;logical=0;errors=[]
    if candidates and (force or before<reserve):
        result=g['reconcile'](c)
        if not result.get('ok'):return result
        if not g['COMPOSE_NAS'].is_file():return dict(ok=False,detail='NAS active library is not attached; local files retained.')
        initial=endpoint(g,c);tier=load_tier()
        for _,src,lib in sorted(candidates,key=lambda row:row[0]):
            if not force and available(root)>=reserve:break
            try:
                with source_guard(root,src.relative_to(library)):
                    st=regular(src,library);reason=check_policy(g,c,st,lib)
                    if reason:skipped(reason,st.st_size);continue
                    dest=g['MOUNT']/c['base_dir']/g['LIBRARY_REL'][lib]/src.relative_to(root/g['LIBRARY_REL'][lib])
                    if endpoint(g,c)!=initial:raise ValueError('NAS changed during offload')
                    digest=g['sha256'](src)
                    if dest.exists() or dest.is_symlink():
                        remote=regular(dest,g['MOUNT'])
                        if remote.st_size!=st.st_size or g['sha256'](dest)!=digest:
                            raise ValueError('Existing NAS copy differs; neither copy overwritten')
                    else:
                        tier.copy_verified(src,dest,digest,st.st_size)
                    remote=regular(dest,g['MOUNT']);remote_id=fingerprint(remote)
                    latest=regular(src,library);reason=check_policy(g,c,latest,lib)
                    if reason:skipped(reason,latest.st_size);continue
                    if fingerprint(latest)!=fingerprint(st):raise ValueError('Local file changed while copying')
                    if endpoint(g,c)!=initial or fingerprint(regular(dest,g['MOUNT']))!=remote_id:
                        raise ValueError('NAS copy changed before local removal')
                    # Prove Jellyfin can read the actual NAS path before removing its local counterpart.
                    container_path=g['CONTAINER_PATHS'][lib]+'/PCGA-NAS/'+str(src.relative_to(root/g['LIBRARY_REL'][lib]))
                    readable=g['run'](['docker','exec','jellyfin','test','-r',container_path],timeout=20)
                    if readable.returncode:raise ValueError('Jellyfin cannot access the NAS copy; local file retained')
                    visible=g['run'](['docker','exec','jellyfin','stat','-c','%d:%i:%s','--',container_path],timeout=20)
                    if visible.returncode or visible.stdout.strip()!=f'{remote.st_dev}:{remote.st_ino}:{remote.st_size}':
                        raise ValueError('Jellyfin NAS mount differs from the verified file; local file retained')
                    latest=regular(src,library)
                    if check_policy(g,c,latest,lib) or fingerprint(latest)!=fingerprint(st):
                        skipped('accessed_or_changed_during_verification',latest.st_size);continue
                    if endpoint(g,c)!=initial or fingerprint(regular(dest,g['MOUNT']))!=remote_id:
                        raise ValueError('NAS copy changed during readability check')
                    activity.emit(force=True,state='running',phase='reclaiming',current_file=str(src),percent=None,
                                  detail='Cold file verified and readable on NAS; reclaiming local space')
                    src.unlink();deleted+=1;logical+=st.st_size
                    fd=os.open(src.parent,os.O_RDONLY|os.O_DIRECTORY)
                    try:os.fsync(fd)
                    finally:os.close(fd)
                    g['update_state'](last_offload_deleted_files=deleted,last_offload_deleted_bytes=logical,
                                      last_offload_available_bytes=available(root))
            except BlockingIOError:skipped('busy_with_encoder')
            except Exception as error:
                errors.append(str(src)+': '+str(error))
                if len(errors)>=10:break
    after=available(root)
    protected_count=sum(v['files'] for v in counts.values())
    detail=f'Offloaded {deleted} verified file(s), {logical/1024**3:.2f} GiB logical. Local available space: {before/1024**3:.2f} → {after/1024**3:.2f} GiB. {protected_count} file(s) protected or busy.'
    if not candidates:detail+=' No files meet both the '+str(c['min_age_days'])+'-day modified-age and '+str(c['min_access_age_days'])+'-day access-age requirements; none transferred.'
    state=g['update_state'](last_offload_at=time.time(),last_offload_deleted_files=deleted,last_offload_deleted_bytes=logical,
        last_offload_available_before=before,last_offload_available_bytes=after,last_offload_protected=counts,last_offload_errors=errors,last_offload_detail=detail)
    return dict(ok=not errors,action='nas-archive' if force else 'nas-offload',detail=detail,deleted_files=deleted,deleted_bytes=logical,
                available_before=before,available_after=after,protected=counts,errors=errors,state=state)
