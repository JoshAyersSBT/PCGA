"""Isolated native FFmpeg preflight. Never reads the managed media library."""
import importlib.machinery, importlib.util
from concurrent.futures import ThreadPoolExecutor
import json, os
from pathlib import Path
import subprocess, tempfile, threading, time

HERE=Path(__file__).resolve().parents[1]
loader=importlib.machinery.SourceFileLoader('smoke_engine',str(HERE/'components/pcga-low-loss-encode'))
spec=importlib.util.spec_from_loader(loader.name,loader);e=importlib.util.module_from_spec(spec);loader.exec_module(e)
e.MIN_AGE=0
assert all(e.encoder_available(codec) for codec in ('hevc','av1')), 'Both configured native encoders are required'
cpus=sorted(os.sched_getaffinity(0))
assert len(cpus)>=2, 'Parallel encoder validation requires two host CPUs'
barrier=threading.Barrier(2);events={};violations=[];seen={};guard=threading.Lock()
e.PROFILES['hevc']['balanced']=('libx265','20','ultrafast')
e.PROFILES['av1']['balanced']=('libsvtav1','28','10')
with tempfile.TemporaryDirectory(prefix='pcga-pool-smoke-') as folder:
    root=Path(folder);library=root/'media/library/movies';library.mkdir(parents=True)
    seed=library/'seed.mkv'
    subprocess.run(['taskset','-c',str(cpus[0]),'ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=640x360:rate=24','-t','6','-c:v','ffv1','-threads','1',str(seed)],check=True,timeout=90)
    assert seed.stat().st_size>1<<20
    def run(codec,cpu):
        os.sched_setaffinity(threading.get_native_id(),{cpu})
        path=library/(codec+'.mkv');path.write_bytes(seed.read_bytes());original=e.checksum(path)
        rows=[];stop=threading.Event();watcher=None
        def inspect(pid):
            while not stop.is_set():
                for task in Path('/proc/'+str(pid)+'/task').glob('*'):
                    try:
                        affinity=os.sched_getaffinity(int(task.name))
                        if not affinity<={cpu}:violations.append((codec,sorted(affinity)))
                        seen[codec]=True
                    except ProcessLookupError:pass
                stop.wait(.02)
        def progress(state):
            nonlocal watcher
            rows.append(state)
            if state.get('phase')=='encoding' and 'ffmpeg_pid' not in state and watcher is None:
                barrier.wait(timeout=90)
            if state.get('ffmpeg_pid'):
                watcher=threading.Thread(target=inspect,args=(state['ffmpeg_pid'],));watcher.start()
        try:result=e.encode(root,'movies/'+codec+'.mkv',codec,min_savings=0,progress=progress,threads=1,cpu_ids=[cpu])
        finally:
            stop.set()
            if watcher:watcher.join()
        assert result['state']=='encoded',result
        assert e.checksum(path)==original
        assert {'reading_original','encoding','verifying_output'}<={row.get('phase') for row in rows}
        assert any(row.get('speed_x',0)>0 for row in rows)
        assert any(row.get('bytes_done',0)>0 for row in rows)
        events[codec]={'events':len(rows),'source_bytes':path.stat().st_size,'result':result['state'],'cpu':cpu}
        return original
    with ThreadPoolExecutor(2) as pool:
        futures={codec:pool.submit(run,codec,cpu) for codec,cpu in zip(('hevc','av1'),cpus[:2])}
        originals={codec:future.result(timeout=180) for codec,future in futures.items()}
    assert not violations,violations[:4]
    assert all(seen.get(codec) for codec in ('hevc','av1'))
    os.environ['PCGA_DISABLE_JELLYFIN_REFRESH']='1'
    for codec in originals:
        source='movies/'+codec+'.mkv'
        assert e.publish(root,source)['state']=='published'
        assert e.rollback(root,source)['state']=='encoded'
        assert e.checksum(library/(codec+'.mkv'))==originals[codec]
print('Native parallel HEVC/AV1 checks passed: '+json.dumps(events))
