import copy
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'components'))
import nas_offload as offload
import storage_activity as activity

class PolicyTests(unittest.TestCase):
    def test_both_windows_and_exact_boundaries(self):
        now=1000*86400;c={'min_age_days':14,'min_access_age_days':60}
        def st(modified,accessed):return SimpleNamespace(st_mode=0o100644,st_mtime=now-modified*86400,st_atime=now-accessed*86400)
        for modified,accessed,reason in [(13,100,'modified_recently'),(20,59,'accessed_recently'),(14,60,None),(15,61,None)]:
            self.assertEqual(offload.protected(st(modified,accessed),c,now),reason)
        self.assertEqual(offload.protected(st(1001,61),c,now),'unknown_time')

class OffloadTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name);self.root=self.base/'archive';self.nas=self.base/'nas'
        (self.root/'media/library/movies').mkdir(parents=True);self.nas.mkdir()
        self.cfg={'enabled':True,'mode':'offload','protocol':'smb','host':'fixture','share':'Backup','base_dir':'PCGA','libraries':['movies'],'min_age_days':14,'min_access_age_days':60,'local_reserve_gib':100}
        self.current=copy.deepcopy(self.cfg);self.saved=[];self.states=[];self.hook=None;self.bad_read=False;self.options='rw,relatime'
        self.g={'archive_root':lambda:self.root,'cfg':lambda:copy.deepcopy(self.current),'MOUNT':self.nas,'COMPOSE_NAS':self.base/'compose.nas.yml','LIBRARY_REL':{'movies':Path('media/library/movies')},'CONTAINER_PATHS':{'movies':'/media/movies'},'mounted':lambda:True,'remote_spec':lambda c:'//fixture/Backup','run':self.host_run,'reconcile':self.reconcile,'sha256':activity.digest,'update_state':self.state}
        self.patches=[patch.object(activity,'STATE',self.base/'activity'),patch.object(offload,'load_tier',return_value=SimpleNamespace(copy_verified=self.transfer))]
        for item in self.patches:item.start()
    def tearDown(self):
        for item in reversed(self.patches):item.stop()
        self.temp.cleanup()
    def host_run(self,args,timeout=30):
        import json
        if args[0]=='findmnt':
            fs={'options':self.options} if '--target' in args else {'source':'//fixture/Backup','fstype':'cifs'}
            return SimpleNamespace(returncode=0,stdout=json.dumps({'filesystems':[fs]}))
        if args[0]=='docker':
            if self.hook:self.hook()
            if 'stat' in args:
                path=self.nas/'PCGA/media/library/movies'/Path(args[-1]).name;st=path.stat()
                return SimpleNamespace(returncode=int(self.bad_read),stdout=f'{st.st_dev}:{st.st_ino}:{st.st_size}\n')
            return SimpleNamespace(returncode=int(self.bad_read),stdout='')
        raise AssertionError(args)
    def reconcile(self,c):self.g['COMPOSE_NAS'].write_text('services: {}');return {'ok':True}
    def state(self,**values):self.states.append(values);return values
    def source(self,name='cold.mkv',modified=20,accessed=70):
        p=self.root/'media/library/movies'/name;p.write_bytes(b'original-data'*5000)
        now=time.time();os.utime(p,(now-accessed*86400,now-modified*86400));return p
    def remote(self,src):return self.nas/'PCGA/media/library/movies'/src.name
    def transfer(self,src,dest,digest,size):
        self.saved.append(src);dest.parent.mkdir(parents=True,exist_ok=True)
        with activity.open_read(src) as inp,dest.open('xb') as out:activity.copy_stream(inp,out)
        self.assertEqual(activity.digest(dest),digest);self.assertEqual(dest.stat().st_size,size)
    def execute(self,force=True):
        with activity.tracking('nas-offload'):return offload.offload(self.cfg,force,self.g)
    def test_recent_modified_or_accessed_files_never_transfer(self):
        first=self.source('new.mkv',modified=13);second=self.source('hot.mkv',accessed=59)
        result=self.execute();self.assertTrue(result['ok']);self.assertEqual(self.saved,[])
        self.assertTrue(first.exists() and second.exists());self.assertIn('none transferred',result['detail'])
    def test_verified_cold_file_is_removed_and_checks_preserve_atime(self):
        src=self.source();atime=src.stat().st_atime_ns
        expected=activity.digest(src);self.assertEqual(src.stat().st_atime_ns,atime)
        result=self.execute();self.assertTrue(result['ok'],result);self.assertFalse(src.exists())
        self.assertEqual(activity.digest(self.remote(src)),expected);self.assertEqual(result['deleted_files'],1)
    def test_existing_different_nas_copy_is_never_overwritten(self):
        src=self.source();dest=self.remote(src);dest.parent.mkdir(parents=True);dest.write_bytes(b'other-original')
        result=self.execute();self.assertFalse(result['ok']);self.assertTrue(src.exists());self.assertEqual(dest.read_bytes(),b'other-original')
    def test_new_access_during_readability_check_retains_local_file(self):
        src=self.source();self.hook=lambda:os.utime(src,(time.time(),src.stat().st_mtime))
        result=self.execute();self.assertTrue(src.exists());self.assertEqual(result['deleted_files'],0)
    def test_policy_changed_before_unlink_retains_local_file(self):
        src=self.source();self.hook=lambda:self.current.update(min_access_age_days=90)
        result=self.execute();self.assertFalse(result['ok']);self.assertTrue(src.exists())
    def test_jellyfin_unreadable_copy_retains_local_file(self):
        src=self.source();self.bad_read=True;result=self.execute();self.assertTrue(src.exists());self.assertFalse(result['ok'])
    def test_busy_encoder_source_is_skipped(self):
        src=self.source()
        with offload.source_guard(self.root,Path('movies')/src.name):result=self.execute()
        self.assertTrue(src.exists());self.assertEqual(self.saved,[]);self.assertIn('busy_with_encoder',result['protected'])
    def test_noatime_filesystem_keeps_local_files(self):
        src=self.source();self.options='rw,noatime';result=self.execute()
        self.assertFalse(result['ok']);self.assertEqual(self.saved,[]);self.assertTrue(src.exists())
    def test_space_is_reclaimed_before_next_file_and_stops_at_reserve(self):
        first=self.source('first.mkv');second=self.source('second.mkv');reserve=100*1024**3
        with patch.object(offload,'available',side_effect=[0,0,reserve,reserve,reserve]):result=self.execute(force=False)
        self.assertEqual(result['deleted_files'],1);self.assertEqual(sum(p.exists() for p in [first,second]),1)

if __name__=='__main__':unittest.main()
