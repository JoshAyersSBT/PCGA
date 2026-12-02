import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

import test_compression as fixtures
c,load,ROOT=fixtures.c,fixtures.load,fixtures.ROOT

spec=importlib.util.spec_from_file_location('engine_patcher',ROOT/'patch_engine.py');patcher=importlib.util.module_from_spec(spec);spec.loader.exec_module(patcher)


class PoolTests(unittest.TestCase):
    setUp=fixtures.CompressionTests.setUp
    tearDown=fixtures.CompressionTests.tearDown
    file=fixtures.CompressionTests.file
    job=fixtures.CompressionTests.job
    stored=fixtures.CompressionTests.stored
    rpc=fixtures.CompressionTests.rpc

    def test_disjoint_cpu_sets_and_caps(self):
        with patch.object(c.os,'sched_getaffinity',return_value=set(range(10,22)),create=True):
            parts=c.cpu_partitions(4)
        self.assertEqual(len(parts),4);self.assertEqual(len(set(sum(parts,[]))),8)
        for i,a in enumerate(parts):
            for b in parts[i+1:]:self.assertFalse(set(a)&set(b))
        with patch.object(c.os,'sched_getaffinity',return_value={7},create=True):self.assertEqual(c.cpu_partitions(4),[[7]])

    def test_atomic_claims_do_not_duplicate_source(self):
        path=self.file();first=self.job(path)
        with c.transaction() as data:
            row={'source':first['source'],'fingerprint':[first['fingerprint'][0]+1,first['fingerprint'][1]]}
            c.enqueue(data,row,first['settings'],'bulk')
        with ThreadPoolExecutor(2) as pool:
            claims=list(pool.map(lambda n:c.claim_job(n,[n],self.root,1<<40,1<<40),(1,2)))
        self.assertEqual(sum(job is not None for job in claims),1)

    def test_memory_and_disk_gate_can_retry(self):
        path=self.file();job=self.job(path)
        self.assertIsNone(c.claim_job(1,[0],self.root,free_bytes=1,available_memory=1<<40))
        self.assertEqual(self.stored(job)['state'],'waiting_resources')
        c.update_item(job['id'],retry_after=0)
        self.assertIsNone(c.claim_job(1,[0],self.root,free_bytes=1<<40,available_memory=1))
        c.update_item(job['id'],retry_after=0)
        self.assertIsNotNone(c.claim_job(1,[0],self.root,free_bytes=1<<40,available_memory=1<<40))

    def test_real_scheduler_overlaps_two_worker_threads(self):
        if len(c.cpu_partitions(2))<2:self.skipTest('Host has only one CPU available for compression')
        a=self.job(self.file('a.mkv'));b=self.job(self.file('b.mkv'))
        rendezvous=threading.Barrier(2);observed=[]
        def process(engine,tier,root,job):
            observed.append((job['worker_slot'],set(job['cpu_ids'])))
            rendezvous.wait(timeout=10)
            c.update_item(job['id'],state='encoded',phase='complete',percent=100)
        with patch.object(c,'module',side_effect=[self.engine,self.tier]),patch.object(c,'memory_available',return_value=1<<40),patch.object(c,'process',side_effect=process):c.worker(once=True)
        self.assertEqual(len(observed),2);self.assertFalse(observed[0][1]&observed[1][1])
        self.assertEqual(self.stored(a)['state'],'encoded');self.assertEqual(self.stored(b)['state'],'encoded')

    def test_upgrade_marker_requeues_authorized_job(self):
        job=self.job(self.file());c.update_item(job['id'],state='checking')
        c.atomic(c.STATE/'requeue-on-upgrade.json',{'ids':[job['id']]})
        def finish(engine,tier,root,item):c.update_item(item['id'],state='encoded',phase='complete',percent=100)
        with patch.object(c,'module',side_effect=[self.engine,self.tier]),patch.object(c,'memory_available',return_value=1<<40),patch.object(c,'process',side_effect=finish):c.worker(once=True)
        self.assertEqual(self.stored(job)['state'],'encoded');self.assertFalse((c.STATE/'requeue-on-upgrade.json').exists())

    def test_activation_pause_does_not_start_jobs(self):
        job=self.job(self.file());(c.STATE/'.deployment-pause').write_text('0.21.3')
        with patch.object(c,'module',side_effect=[self.engine,self.tier]),patch.object(c,'process') as process:c.worker(once=True)
        process.assert_not_called();self.assertEqual(self.stored(job)['state'],'queued')
        self.assertTrue(self.rpc('state')['pool']['paused'])

    def test_preparation_progress_is_measured(self):
        path=self.file();events=[]
        digest=self.engine.checksum(path,self.engine.stage_progress(events.append,'movies/one.mkv','reading_original'))
        self.assertEqual(digest,hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(events[0]['percent'],0);self.assertEqual(events[-1]['percent'],100)
        self.assertEqual(events[-1]['bytes_done'],path.stat().st_size)
        self.assertEqual(events[-1]['phase'],'reading_original')

    def test_ffmpeg_progress_speed_and_eta(self):
        stream=io.StringIO('out_time_us=30000000\nspeed=2.0x\nfps=48\ntotal_size=123456\nprogress=continue\n')
        result=list(self.engine.ffmpeg_progress(stream,60,'movies/one.mkv'))[0]
        self.assertEqual(result['percent'],50);self.assertEqual(result['eta_seconds'],15);self.assertEqual(result['speed_x'],2)

    @unittest.skipUnless(os.name=='posix','Real Linux flock semantics')
    def test_source_locks_and_shared_storage_overlap(self):
        barrier=threading.Barrier(2)
        def reader(name):
            with self.engine.source_lock(self.root,Path('movies')/name),self.engine.lock(self.root,shared=True):barrier.wait(timeout=4)
        with ThreadPoolExecutor(2) as pool:list(pool.map(reader,['a.mkv','b.mkv']))
        entered=threading.Event();release=threading.Event()
        def holding():
            with self.engine.source_lock(self.root,Path('movies/a.mkv')):entered.set();release.wait(4)
        with ThreadPoolExecutor(2) as pool:
            first=pool.submit(holding);self.assertTrue(entered.wait(2));second_entered=threading.Event()
            def second():
                with self.engine.source_lock(self.root,Path('movies/a.mkv')):second_entered.set()
            second=pool.submit(second);time.sleep(.1);self.assertFalse(second_entered.is_set());release.set();first.result();second.result()
        self.assertTrue(second_entered.is_set())

    def test_worker_count_validation(self):
        for value in (0,5,2.5,'2',True):
            with self.assertRaises(ValueError):c.normalize({'workers':value})
        self.assertEqual(c.normalize({})['workers'],2)


class EnginePatchTests(unittest.TestCase):
    def test_guarded_idempotent_engine_patch(self):
        original=(ROOT/'references/pcga-low-loss-encode').read_text(encoding='utf-8');result=patcher.patch(original)
        self.assertEqual(patcher.patch(result),result);compile(result,'engine','exec')
        self.assertIn('source_lock(root, rel), lock(root, shared=True)',result)
        self.assertIn('taskset',result)
        self.assertIn("'verifying_publication_source'",result)
        for name in ('eligibility','compare_streams','rollback','relative_file','library_source'):
            before=patcher.function(original,name);after=patcher.function(result,name)
            self.assertEqual(ast.dump(before),ast.dump(after))


if __name__=='__main__':unittest.main()
