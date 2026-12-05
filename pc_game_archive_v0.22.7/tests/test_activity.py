import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import io
import unittest
from unittest.mock import patch as mockpatch

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE));sys.path.insert(0,str(HERE/'components'))
import patch
import storage_activity as activity

class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.state=mockpatch.object(activity,'STATE',self.root/'status');self.state.start()
    def tearDown(self):self.state.stop();self.temp.cleanup()
    def records(self):return [json.loads(p.read_text()) for p in activity.STATE.glob('*.json')]
    def test_hash_copy_and_complete_are_distinct(self):
        source=self.root/'original.bin';target=self.root/'copy.bin';source.write_bytes(b'backup-data'*(1<<18))
        with activity.tracking('original-offload',str(source)):
            with source.open('rb') as inp,target.open('wb') as out:activity.copy_stream(inp,out)
            self.assertEqual(self.records()[0]['phase'],'copying')
            self.assertEqual(activity.digest(target),hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertEqual(self.records()[0]['phase'],'verifying')
            activity.finish({'ok':True,'detail':'Verified'})
        self.assertEqual(self.records()[0]['state'],'complete');self.assertTrue(source.exists())
    def test_error_does_not_turn_into_success(self):
        with self.assertRaisesRegex(RuntimeError,'disk full'):
            with activity.tracking('nas-sync'):raise RuntimeError('disk full')
        self.assertEqual(self.records()[0]['state'],'error')
    def test_telemetry_write_failure_does_not_break_copy(self):
        source=self.root/'raw';dest=self.root/'copy';source.write_bytes(b'preserved')
        with mockpatch.object(activity,'save',side_effect=OSError('read-only')):
            with activity.tracking('original-offload'):
                with source.open('rb') as inp,dest.open('wb') as out:activity.copy_stream(inp,out)
                activity.finish({'ok':True})
        self.assertEqual(source.read_bytes(),dest.read_bytes())
    def test_dead_or_reused_pid_is_interrupted(self):
        with mockpatch.object(activity,'identity',return_value='original-boot:456'):
            with activity.tracking('nas-sync'):pass
        with mockpatch.object(activity,'identity',return_value='different-boot:123'),mockpatch.object(activity,'legacy_jobs'):
            jobs=activity.collect()['jobs']
        self.assertEqual(jobs[0]['state'],'interrupted');self.assertIsNone(jobs[0]['percent'])
    @unittest.skipUnless(os.name=='posix','Linux lock semantics required')
    def test_actual_nas_dispatch_tracks_success_and_failure(self):
        module=types.ModuleType('nas_fixture')
        exec(compile(patch.nas((HERE/'references/pcga-nas-storage').read_text()),'nas-fixture','exec'),module.__dict__)
        module.LOCK_FILE=self.root/'nas.lock';module.STATE_DIR=self.root/'nas-state'
        for command in ('sync','offload','archive','scheduled'):
            with mockpatch.object(sys,'argv',['nas',command]),mockpatch.object(module,'cfg',return_value={'enabled':True,'schedule_enabled':True,'mode':'mirror'}),mockpatch.object(module,'do_sync',return_value={'ok':True,'detail':'Copied'}),mockpatch.object(module,'do_offload',return_value={'ok':True,'detail':'Verified'}),mockpatch.object(sys,'stdout',new_callable=io.StringIO):
                self.assertEqual(module.main(),0)
        self.assertEqual(len(self.records()),4)
        self.assertTrue(all(j['state']=='complete' for j in self.records()))
        with mockpatch.object(sys,'argv',['nas','sync']),mockpatch.object(module,'cfg',return_value={}),mockpatch.object(module,'do_sync',side_effect=OSError('NAS unplugged')):
            with self.assertRaisesRegex(OSError,'NAS unplugged'):module.main()
        self.assertTrue(any(j['state']=='error' for j in self.records()))
    @unittest.skipUnless(os.name=='posix' and shutil.which('rsync'),'Linux rsync required')
    def test_real_rsync_copies_nested_files_and_preserves_hard_links(self):
        src=self.root/'movies';dest=self.root/'nas';src.mkdir();(src/'nested').mkdir()
        (src/'nested/raw file.mkv').write_bytes(os.urandom(1024*1024));os.link(src/'nested/raw file.mkv',src/'hardlink.mkv')
        (src/'PCGA-NAS').mkdir();(src/'PCGA-NAS/skip').write_text('exclude')
        observed=[];emit=activity.emit
        def report(**values):observed.append(values);return emit(**values)
        with activity.tracking('nas-sync'),mockpatch.object(activity,'emit',side_effect=report):
            ok,detail=activity.rsync_one(src,dest)
            self.assertTrue(ok,detail);activity.finish({'ok':ok,'detail':detail})
        self.assertEqual((src/'nested/raw file.mkv').read_bytes(),(dest/'nested/raw file.mkv').read_bytes())
        self.assertEqual((dest/'hardlink.mkv').stat().st_ino,(dest/'nested/raw file.mkv').stat().st_ino)
        self.assertFalse((dest/'PCGA-NAS').exists());self.assertTrue((src/'nested/raw file.mkv').exists())
        self.assertEqual(self.records()[0]['state'],'complete')
        self.assertTrue(any(v.get('current_file','').endswith('.mkv') for v in observed))
        self.assertTrue(any(v.get('bytes_done',0)>0 and v.get('percent')==100 for v in observed))

class PatchTests(unittest.TestCase):
    def test_supported_sources_compile_and_repeat_safely(self):
        for name,fn in [('portal-0.22.6.py',patch.portal),('pcga-control-0.22.6',patch.control),('pcga-nas-storage',patch.nas),('pcga-low-loss-tier',patch.tier)]:
            source=(HERE/'references'/name).read_text(encoding='utf-8');fixed=fn(source)
            compile(fixed,name,'exec');self.assertEqual(fn(fixed),fixed)
    def test_installer_waits_for_nas_job_without_stopping_it(self):
        import fcntl,install
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'nas.lock'
            with path.open('a') as held:
                fcntl.flock(held,fcntl.LOCK_EX)
                with self.assertRaisesRegex(SystemExit,'still running'):
                    with install.nas_upgrade_lock(path):self.fail('entered while NAS job holds lock')
            with install.nas_upgrade_lock(path):pass

    def test_tier_verification_and_predelete_guards_preserved(self):
        source=(HERE/'references/pcga-low-loss-tier').read_text();fixed=patch.tier(source)
        for text in ['if before_delete: before_delete(meta, local, remote, endpoint)','if still_endpoint != endpoint:','if regular(remote).st_size != source_bytes or digest(remote) != source_hash:','local.unlink()']:
            self.assertEqual(fixed.count(text),source.count(text))
    def test_nas_lock_dispatch_and_no_delete_rsync_preserved(self):
        source=patch.nas((HERE/'references/pcga-nas-storage').read_text())
        self.assertIn('fcntl.flock(lock.fileno(), fcntl.LOCK_EX)',source)
        self.assertIn('elif command == "archive": result=do_offload(c, force=True)',source)
        self.assertNotIn('--delete',Path(activity.__file__).read_text())

if __name__=='__main__':unittest.main()
