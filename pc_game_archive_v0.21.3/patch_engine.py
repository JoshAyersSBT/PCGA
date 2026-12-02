"""Narrowly extend the existing verified encoder; retain its preservation checks."""
import ast
from pathlib import Path

HERE=Path(__file__).resolve().parent
MARKER='# PCGA partitioned encoder 0.21.3'


def function(source, name):
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(nodes)!=1: raise ValueError('Unsupported encoder function: '+name)
    return nodes[0]


def replace(source,node,value):
    lines=source.splitlines(keepends=True);lines[node.lineno-1:node.end_lineno]=[value+'\n'];return ''.join(lines)


def patch(source):
    if MARKER in source:return source
    support=(HERE/'engine_support.py').read_text(encoding='utf-8')
    node=function(source,'lock');body=''.join(source.splitlines(keepends=True)[node.lineno-1:node.end_lineno])
    if body.count('def lock(root):')!=1 or body.count('fcntl.flock(f, fcntl.LOCK_EX)')!=1:raise ValueError('Unsupported storage lock')
    body=body.replace('def lock(root):','def lock(root, shared=False):').replace('fcntl.flock(f, fcntl.LOCK_EX)','fcntl.flock(f, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)')
    source=replace(source,node,body.rstrip())
    source=replace(source,function(source,'checksum'),"def checksum(path, progress=None):\n    return checksum_with_progress(path, progress)")
    node=function(source,'encode');body=''.join(source.splitlines(keepends=True)[node.lineno-1:node.end_lineno])
    changes=[
        ("def encode(root, source, codec='hevc', quality='balanced', min_savings=10., progress=None):",
         "def encode(root, source, codec='hevc', quality='balanced', min_savings=10., progress=None, threads=2, cpu_ids=None):"),
        ('    with lock(root):',"    if progress: progress(new_state('encode',rel,'preparing',phase='waiting_storage',percent=None,eta_seconds=None))\n    with source_lock(root, rel), lock(root, shared=True):"),
        ('        before = probe(src); v = eligibility(before)',
         "        if progress: progress(new_state('encode',rel,'probing',phase='probing',percent=None))\n        before = probe(src); v = eligibility(before)"),
        ("        cmd = ['ffmpeg'", "        threads = max(1, min(8, int(threads)))\n        opts += ['-threads:v:0',str(threads)]\n        opts += ['-x265-params',f'pools=none:frame-threads={threads}'] if codec == 'hevc' else ['-svtav1-params',f'lp={threads}:pin=0']\n        cmd = ['ffmpeg'"),
        ("               '-i',str(src)","               '-threads',str(threads),'-i',str(src)"),
        ('        source_hash = checksum(src)',
         "        if cpu_ids:\n            if not shutil.which('taskset'): fail('CPU partition tool taskset is unavailable')\n            if any(not isinstance(cpu,int) or cpu<0 for cpu in cpu_ids): fail('invalid CPU partition')\n            cmd = ['taskset','-c',','.join(str(cpu) for cpu in cpu_ids),*cmd]\n        source_hash = checksum(src, stage_progress(progress,rel,'reading_original'))"),
        ("if progress: progress(new_state('encode',rel,'encoding',codec=codec,quality=quality,percent=0))",
         "if progress: progress(new_state('encode',rel,'encoding',phase='encoding',codec=codec,quality=quality,percent=0,eta_seconds=None))"),
        ('            checks = compare_streams(before, probe(tmp), codec)',
         "            if progress: progress(new_state('encode',rel,'verifying',phase='checking_streams',percent=None,eta_seconds=None))\n            checks = compare_streams(before, probe(tmp), codec)"),
        ('or checksum(src) != source_hash:',"or checksum(src, stage_progress(progress,rel,'verifying_original','verifying')) != source_hash:"),
        ('            digest = checksum(tmp)',"            digest = checksum(tmp, stage_progress(progress,rel,'verifying_output','verifying'))")
    ]
    for old,new in changes:
        if body.count(old)!=1:raise ValueError('Unsupported encoder structure near '+old[:70])
        body=body.replace(old,new,1)
    start=body.find('                    for line in proc.stdout or []:')
    end=body.find('                    exit_code=proc.wait(timeout=90)',start)
    if start<0 or end<0:raise ValueError('Unsupported FFmpeg progress loop')
    body=body[:start]+"                    for state in ffmpeg_progress(proc.stdout, duration, rel):\n                        if progress: progress(state)\n"+body[end:]
    spawn='                proc = subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=errors,text=True,bufsize=1)'
    if body.count(spawn)!=1:raise ValueError('Unsupported FFmpeg subprocess')
    body=body.replace(spawn,spawn+"\n                if progress: progress(new_state('encode',rel,'encoding',phase='encoding',percent=0,ffmpeg_pid=proc.pid,eta_seconds=None))",1)
    source=replace(source,node,support+'\n\n'+body.rstrip())
    node=function(source,'publish');body=''.join(source.splitlines(keepends=True)[node.lineno-1:node.end_lineno])
    for old,new in [
        ('def publish(root, source):','def publish(root, source, progress=None):'),
        ('    with lock(root):',"    if progress: progress(new_state('publish',rel,'publishing',phase='waiting_storage',percent=None,eta_seconds=None))\n    with source_lock(root, rel), lock(root, shared=True):"),
        ('checksum(staged)',"checksum(staged,stage_progress(progress,rel,'verifying_staged','verifying'))"),
        ('checksum(src)',"checksum(src,stage_progress(progress,rel,'verifying_publication_source','verifying'))")]:
        if body.count(old)!=1:raise ValueError('Unsupported publication structure near '+old)
        body=body.replace(old,new,1)
    source=replace(source,node,body.rstrip())
    source+='\n'+MARKER+'\n';compile(source,'pcga-low-loss-encode','exec');return source
